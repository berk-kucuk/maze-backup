"""Main window: the backups in a sidebar, one page per backup, the tray and
the disk watcher."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

from PyQt6.QtCore import QFileSystemWatcher, QSize, Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QListWidget,
                             QListWidgetItem, QMainWindow, QMenu, QStackedWidget,
                             QSystemTrayIcon, QVBoxLayout, QWidget)

from .. import APP_ID, APP_NAME, __version__, engine, paths, schedule, secrets, targets
from ..config import Store
from . import i18n, icons, workers
from .i18n import ago, error_text, size, tr
from .planpage import PlanPage
from .settings_page import SettingsPage
from .status import plan_state
from .theme import get_stylesheet
from .versions import unmount_all
from .chrome import GlassRoot, TitleBar, confirm, make_frameless
from .theme import color
from .widgets import Choice, ElidedLabel, Note, button, label
from .wizard import BackupWizard, PasswordPrompt

RECONNECT_MIN_AGE = 3600      # a re-plugged disk is backed up again after an hour
ID_ROLE = Qt.ItemDataRole.UserRole


class StatusIcon(QLabel):
    """State as a glyph, not a colour: done, running, attention, failed."""

    _ICONS = {"ok": ("check-circle", "text"), "running": ("refresh", "text"),
              "warn": ("alert", "text_mid"), "error": ("error", "text"), "idle": ("clock", "text_dim")}

    def __init__(self):
        super().__init__()
        self.setFixedSize(16, 18)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.setContentsMargins(0, 2, 0, 0)
        self._kind = None
        self.set("idle")

    def set(self, kind: str):
        if kind == self._kind:
            return
        self._kind = kind
        name, tok = self._ICONS.get(kind, self._ICONS["idle"])
        self.setPixmap(icons.pixmap(name, color(tok), 15))


class PlanRow(QWidget):
    """A backup in the sidebar: status dot, name, one line of state."""

    def __init__(self, name: str):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 8, 10, 8)
        h.setSpacing(10)
        self.dot = StatusIcon()
        h.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.name = ElidedLabel(name, "plan_row_name", Qt.TextElideMode.ElideRight)
        self.sub = ElidedLabel("", "plan_row_sub", Qt.TextElideMode.ElideRight)
        col.addWidget(self.name)
        col.addWidget(self.sub)
        h.addLayout(col, 1)
        for w in (self, self.dot, self.name, self.sub):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class Welcome(QWidget):
    """First run: what Maze Backup does and the two ways in."""

    def __init__(self, on_new, on_restore):
        super().__init__()
        self.setObjectName("page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 40, 40, 40)
        outer.addStretch(2)
        col = QWidget()
        col.setMaximumWidth(560)
        v = QVBoxLayout(col)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(88))
        v.addWidget(logo)
        v.addSpacing(28)
        v.addWidget(label(tr("welcome_title"), "welcome_title"))
        v.addSpacing(10)
        v.addWidget(label(tr("welcome_text"), "muted", wrap=True))
        v.addSpacing(28)
        new = Choice("plus", tr("welcome_new"), tr("welcome_new_d"), checkable=False)
        new.clicked.connect(on_new)
        rest = Choice("restore", tr("welcome_restore"), tr("welcome_restore_d"), checkable=False)
        rest.clicked.connect(on_restore)
        v.addWidget(new)
        v.addSpacing(10)
        v.addWidget(rest)
        self.notes = QVBoxLayout()
        self.notes.setContentsMargins(0, 20, 0, 0)
        v.addLayout(self.notes)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(col, 4)
        h.addStretch(1)
        outer.addLayout(h)
        outer.addStretch(3)


class MainWindow(QMainWindow):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.runs = workers.RunManager(lambda: self.store.settings)
        self.runs.started.connect(lambda _pid: self._refresh_soon())
        self.runs.progress.connect(self._on_progress)
        self.runs.finished.connect(self._on_finished)
        self.quitting = False
        self.tray: QSystemTrayIcon | None = None
        self._disk_seen: dict[str, bool] = {}
        self._next: dict[str, float | None] = {}
        self._next_at = 0.0
        self.pages: dict[str, PlanPage] = {}
        self.rows = {}
        self._current = ""

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icons.app_icon())
        make_frameless(self)
        self.resize(1200, 780)
        self.setMinimumSize(940, 600)
        self._build()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)
        self.disk_timer = QTimer(self)
        self.disk_timer.timeout.connect(self._watch_disks)
        self.disk_timer.start(4000)
        self._watch_disks(initial=True)
        paths.ensure_dirs()
        if not paths.HISTORY_FILE.exists():
            paths.HISTORY_FILE.touch(mode=0o600)
        self.fs = QFileSystemWatcher(self)
        self.fs.addPath(str(paths.HISTORY_FILE))
        self.fs.fileChanged.connect(self._history_changed)

    # ── layout ───────────────────────────────────────────────────────

    def _build(self):
        central = GlassRoot()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        self.titlebar = TitleBar(APP_NAME)
        self.titlebar.close_clicked.connect(self.close)
        outer.addWidget(self.titlebar)
        root = QHBoxLayout()
        root.setContentsMargins(10, 0, 10, 10)
        root.setSpacing(10)
        outer.addLayout(root, 1)

        side = QFrame()
        side.setObjectName("glass")
        side.setFixedWidth(260)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 16, 10, 10)
        sv.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 4, 0)
        head.addWidget(label(tr("side_backups"), "side_heading"))
        head.addStretch(1)
        self.add_btn = button("", "plus", "flat")
        self.add_btn.setToolTip(tr("new_plan"))
        self.add_btn.setFixedSize(28, 28)
        self.add_btn.setStyleSheet("min-height: 28px; max-height: 28px; padding: 0;")
        self.add_btn.clicked.connect(self.new_plan)
        head.addWidget(self.add_btn)
        sv.addLayout(head)
        sv.addSpacing(6)

        self.plan_list = QListWidget()
        self.plan_list.setObjectName("plans")
        self.plan_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.plan_list.currentItemChanged.connect(self._plan_clicked)
        sv.addWidget(self.plan_list, 1)

        sv.addSpacing(8)
        self.restore_item = button(tr("side_restore"), "restore", "side_item")
        self.restore_item.clicked.connect(self.attach_backup)
        self.settings_item = button(tr("nav_settings"), "settings", "side_item")
        self.settings_item.setCheckable(True)
        self.settings_item.clicked.connect(lambda: self.show_page("settings"))
        sv.addWidget(self.restore_item)
        sv.addWidget(self.settings_item)
        root.addWidget(side)

        panel = QFrame()
        panel.setObjectName("glass")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        self.stack.setObjectName("pages")
        pl.addWidget(self.stack)
        self.welcome = Welcome(self.new_plan, self.attach_backup)
        self.settings_page = SettingsPage(self.store)
        self.settings_page.changed.connect(self._setting_changed)
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.settings_page)
        root.addWidget(panel, 1)
        self.setCentralWidget(central)

        self.pages = {}
        self._fill_list()
        self._update_notes()
        target = self._current if (self._current == "settings" or self.store.get(self._current)) else ""
        if not target and self.store.plans:
            target = self.store.plans[0].id
        self.show_page(target or "welcome")

    def _fill_list(self):
        self.plan_list.blockSignals(True)
        self.plan_list.clear()
        self.rows = {}
        for p in self.store.plans:
            it = QListWidgetItem()
            it.setData(ID_ROLE, p.id)
            w = PlanRow(p.name)
            it.setSizeHint(QSize(0, 52))
            self.plan_list.addItem(it)
            self.plan_list.setItemWidget(it, w)
            self.rows[p.id] = w
        self.plan_list.blockSignals(False)

    def _page_for(self, plan_id: str) -> PlanPage | None:
        plan = self.store.get(plan_id)
        if not plan:
            return None
        page = self.pages.get(plan_id)
        if page is None:
            page = PlanPage(self.store, plan)
            page.run.connect(self.run_plan)
            page.stop.connect(self.runs.stop)
            page.action.connect(self.plan_action)
            page.need_password.connect(self.ask_password)
            page.save_requested.connect(lambda p, pid=plan_id: self._save_plan(pid, p))
            self.stack.addWidget(page)
            self.pages[plan_id] = page
        return page

    def show_page(self, key: str):
        self._current = key
        self.settings_item.setChecked(key == "settings")
        if key == "welcome":
            self.plan_list.clearSelection()
            self.stack.setCurrentWidget(self.welcome)
        elif key == "settings":
            self.plan_list.blockSignals(True)
            self.plan_list.setCurrentRow(-1)
            self.plan_list.blockSignals(False)
            self.stack.setCurrentWidget(self.settings_page)
        else:
            page = self._page_for(key)
            if not page:
                return self.show_page("welcome")
            for i in range(self.plan_list.count()):
                if self.plan_list.item(i).data(ID_ROLE) == key:
                    self.plan_list.blockSignals(True)
                    self.plan_list.setCurrentRow(i)
                    self.plan_list.blockSignals(False)
            self.stack.setCurrentWidget(page)
            if page.stack.currentIndex() == 0:
                page.versions.ensure_loaded()
        self.refresh()

    def _plan_clicked(self, cur: QListWidgetItem | None, _prev):
        if cur is not None:
            self.show_page(cur.data(ID_ROLE))

    def _update_notes(self):
        while self.welcome.notes.count():
            w = self.welcome.notes.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not engine.restic_path():
            self.welcome.notes.addWidget(Note("error", tr("missing_restic_banner")))
        if self.store.load_error:
            self.welcome.notes.addWidget(Note("warn", tr("config_broken", path=self.store.load_error)))

    # ── state ────────────────────────────────────────────────────────

    def refresh(self):
        now = time.time()
        if now - self._next_at > 30:
            self._next = {p.id: schedule.next_run(p.id) for p in self.store.plans}
            self._next_at = now
        for p in self.store.plans:
            running = self.runs.running(p.id) or engine.is_running(p.id)
            st = plan_state(p, running)
            row = self.rows.get(p.id)
            if row:
                row.dot.set("idle" if p.restore_only and st.kind != "running" else st.kind)
                if running:
                    pr = self.runs.last_progress.get(p.id) or {}
                    pct = pr.get("percent_done")
                    sub = tr("side_running_pct", pct=int(float(pct) * 100)) if pct is not None \
                        else tr("st_running")
                elif p.restore_only:
                    sub = tr("restore_only")
                elif st.kind == "error":
                    sub = tr("st_error")
                elif st.last_ok:
                    sub = ago(st.last_ok["ts"])
                else:
                    sub = st.text
                row.sub.setText(sub)
            page = self.pages.get(p.id)
            if page and self.stack.currentWidget() is page:
                page.update_state(st, running, self.runs.last_progress.get(p.id), self._next.get(p.id))
        self._update_tray()

    def _refresh_soon(self):
        QTimer.singleShot(50, self.refresh)

    def _history_changed(self, path: str):
        if path not in self.fs.files():
            self.fs.addPath(path)
        self.refresh()
        page = self.pages.get(self._current)
        if page and page.stack.currentIndex() == 1:
            page.activity.refresh()

    def _on_progress(self, pid: str, p: dict):
        page = self.pages.get(pid)
        if page and self.stack.currentWidget() is page and page.prog.isVisible():
            page._progress(p)
        else:
            self.refresh()
        row = self.rows.get(pid)
        if row and p.get("percent_done") is not None:
            row.sub.setText(tr("side_running_pct", pct=int(float(p["percent_done"]) * 100)))

    def _on_finished(self, pid: str, result: dict):
        plan = self.store.get(pid)
        name = plan.name if plan else pid
        page = self.pages.get(pid)
        if result.get("ok"):
            s = result.get("summary") or {}
            if page:
                page.set_message(tr("done_ok", new=s.get("files_new") or 0, changed=s.get("files_changed") or 0,
                                    added=size(s.get("data_added_packed") or s.get("data_added") or 0)), "ok")
                page.versions.loaded = False
                if page.stack.currentIndex() == 0 and self.stack.currentWidget() is page:
                    page.versions.load()
            if self.store.settings.notify == "all":
                self.notify(tr("notify_ok_title"), tr("notify_ok_body", name=name))
        else:
            code = result.get("error", "failed")
            if page:
                page.set_message("")
            if code == "need-password" and plan:
                if self.ask_password(pid):
                    self.run_plan(pid)
                return
            if code not in ("cancelled", "busy") and self.store.settings.notify != "never":
                self.notify(tr("notify_fail_title"),
                            tr("notify_fail_body", name=name, reason=error_text(code)), error=True)
        self.refresh()
        if self.quitting and not self.runs.any_running():
            unmount_all()
            QApplication.quit()

    # ── actions ──────────────────────────────────────────────────────

    def new_plan(self):
        wiz = BackupWizard(self.store, parent=self)
        if wiz.exec() and wiz.result_plan:
            self._plans_changed(select=wiz.result_plan.id)
            if wiz.start_first:
                self.run_plan(wiz.result_plan.id)

    def attach_backup(self):
        """Connect an existing backup only to restore from it (new machine,
        lost disk…): destination, connection, password — no plan to run."""
        wiz = BackupWizard(self.store, attach=True, parent=self)
        if wiz.exec() and wiz.result_plan:
            self._plans_changed(select=wiz.result_plan.id)

    def ask_password(self, plan_id: str) -> bool:
        plan = self.store.get(plan_id)
        if not plan:
            return False
        dlg = PasswordPrompt(plan, self)
        if not dlg.exec():
            return False
        pw = dlg.pw.text()
        secrets.remember_for_session(plan_id, pw)
        if dlg.keep.isChecked() and secrets.store(plan_id, "repo", pw, f"Maze Backup — {plan.name}"):
            plan.password_saved = True
            self.store.upsert(plan)
        return True

    def run_plan(self, plan_id: str, trigger: str = "manual"):
        plan = self.store.get(plan_id)
        if not plan or plan.restore_only or self.runs.running(plan_id):
            return
        if secrets.repo_password(plan_id) is None:
            if trigger != "manual" or not self.ask_password(plan_id):
                return
        page = self.pages.get(plan_id)
        if page:
            page.set_message("")
        self.runs.start(plan, trigger)
        self.refresh()

    def run_all(self):
        for p in self.store.plans:
            if not p.restore_only:
                self.run_plan(p.id)

    def _save_plan(self, plan_id: str, plan):
        if plan is not None:
            self.store.upsert(plan)
            schedule.apply(plan)
        self._plans_changed(select=plan_id, tab=2)

    def plan_action(self, plan_id: str, action: str):
        plan = self.store.get(plan_id)
        if not plan:
            return
        if action == "verify":
            self.verify(plan_id)
        elif action in ("pause", "resume"):
            plan.enabled = action == "resume"
            self.store.upsert(plan)
            schedule.apply(plan)
            self._plans_changed(select=plan_id)
        elif action == "change_password_saved":
            secrets.clear(plan_id, "repo")
            plan.password_saved = False
            self.store.upsert(plan)
            self._plans_changed(select=plan_id, tab=2)
        elif action == "save_password":
            if self.ask_password(plan_id):
                self._plans_changed(select=plan_id, tab=2)
        elif action == "delete":
            text = tr("confirm_delete_restore" if plan.restore_only else "confirm_delete", name=plan.name)
            if not confirm(self, tr("remove_plan"), text, tr("remove_plan"), tr("cancel"), destructive=True):
                return
            self.runs.stop(plan_id)
            page = self.pages.get(plan_id)
            if page:
                page.versions.shutdown()
            schedule.remove(plan_id)
            secrets.clear_all(plan_id)
            if plan.target_type in ("nextcloud", "gdrive"):
                targets.remove_rclone_remote(plan)
            key = targets.ssh_key_path(plan_id)
            for p in (key, key.with_suffix(".pub"), targets.known_hosts_path(plan_id)):
                p.unlink(missing_ok=True)
            self.store.remove(plan_id)
            self._plans_changed()

    def verify(self, plan_id: str):
        plan = self.store.get(plan_id)
        pw = secrets.repo_password(plan_id)
        if pw is None:
            if not self.ask_password(plan_id):
                return
            pw = secrets.repo_password(plan_id)
        ctx = engine.Context(plan, pw, self.store.settings)
        page = self.pages.get(plan_id)
        if page:
            page.set_message(tr("verifying", name=plan.name), "info")
        self.refresh()
        started = time.time()

        def job(_e):
            with engine.PlanLock(plan_id):
                engine.check(ctx, "5%")

        def done(_r):
            engine.record({"plan": plan_id, "name": plan.name, "kind": "check", "ok": True,
                           "trigger": "manual", "duration": round(time.time() - started, 1)})
            if page:
                page.set_message(tr("verify_ok", name=plan.name), "ok")
            self.refresh()

        def failed(code, detail):
            engine.record({"plan": plan_id, "name": plan.name, "kind": "check", "ok": False,
                           "error": code, "detail": detail, "trigger": "manual"})
            if page:
                page.set_message(tr("verify_fail", name=plan.name, reason=error_text(code)), "error")
            self.refresh()

        workers.start(job, done, failed, parent=self)

    def _plans_changed(self, select: str | None = None, tab: int | None = None):
        cur = select or self._current
        for page in self.pages.values():
            self.stack.removeWidget(page)
            page.hide()
            page.deleteLater()
        self.pages = {}
        self._fill_list()
        self._next_at = 0
        if cur != "settings" and not self.store.get(cur):
            cur = self.store.plans[0].id if self.store.plans else "welcome"
        self.show_page(cur)
        if tab is not None and cur in self.pages:
            self.pages[cur].show_tab(tab)

    def _setting_changed(self, key: str):
        if key in ("theme", "language"):
            i18n.set_language(self.store.settings.language)
            QApplication.instance().setStyleSheet(get_stylesheet(self.store.settings.theme))
            self._current = "settings"
            self._build()
            self._build_tray()

    # ── disks plugged in ─────────────────────────────────────────────

    def _watch_disks(self, initial: bool = False):
        for plan in self.store.plans:
            uuid = plan.target.get("uuid") if plan.target_type == "local" else None
            if not uuid:
                continue
            present = targets.drive_present(uuid)
            was = self._disk_seen.get(plan.id)
            self._disk_seen[plan.id] = present
            if initial or was is None or was or not present:
                if was is not None and was != present:
                    self.refresh()
                continue
            self.refresh()
            if plan.restore_only or not (plan.enabled and plan.schedule.on_connect):
                continue
            last_ok = engine.last(plan.id, ok_only=True)
            if last_ok and time.time() - last_ok["ts"] < RECONNECT_MIN_AGE:
                continue
            if secrets.repo_password(plan.id) is None:
                continue
            self.notify(tr("notify_disk_title"), tr("notify_disk_body", name=plan.name))
            QTimer.singleShot(3000, lambda pid=plan.id: self.run_plan(pid, "connect"))

    # ── tray & notifications ─────────────────────────────────────────

    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return
        if self.tray is None:
            self.tray = QSystemTrayIcon(icons.app_icon(), self)
            self.tray.activated.connect(self._tray_activated)
        m = QMenu()
        m.addAction(tr("tray_open"), self.bring_up)
        m.addAction(tr("backup_all"), self.run_all)
        m.addSeparator()
        m.addAction(tr("tray_quit"), self.quit_app)
        self._tray_menu = m
        self.tray.setContextMenu(m)
        self.tray.setVisible(self.store.settings.run_in_tray)
        self._update_tray()

    def _update_tray(self):
        if not self.tray:
            return
        running = [self.store.get(p).name for p in list(self.runs._runs) if self.store.get(p)]
        tip = APP_NAME
        if running:
            tip += " — " + tr("st_running") + ": " + ", ".join(running)
        self.tray.setToolTip(tip)

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self.bring_up()

    def bring_up(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def notify(self, title: str, body: str, error: bool = False):
        if shutil.which("notify-send"):
            try:
                subprocess.Popen(["notify-send", "-a", APP_NAME, "-i", APP_ID,
                                  "-u", "critical" if error else "normal", title, body],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except OSError:
                pass
        if self.tray:
            self.tray.showMessage(title, body, icons.app_icon(), 6000)

    def changeEvent(self, e):
        if e.type() == QEvent.Type.WindowStateChange and hasattr(self, "titlebar"):
            self.titlebar.sync()
            self.centralWidget().update()
        super().changeEvent(e)

    def closeEvent(self, e):
        if not self.quitting and self.tray and self.store.settings.run_in_tray:
            e.ignore()
            self.hide()
            if not getattr(self, "_told_tray", False):
                self._told_tray = True
                self.notify(APP_NAME, tr("tray_still_running"))
            return
        if self.runs.any_running() and not self.quitting:
            if not confirm(self, APP_NAME, tr("confirm_quit_running"), tr("stop_and_quit"), tr("cancel")):
                e.ignore()
                return
            self.quitting = True
            self.runs.stop_all()
            e.ignore()
            return
        unmount_all()
        e.accept()
        QApplication.quit()

    def quit_app(self):
        if self.runs.any_running():
            self.bring_up()
            if not confirm(self, APP_NAME, tr("confirm_quit_running"), tr("stop_and_quit"), tr("cancel")):
                return
            self.quitting = True
            self.runs.stop_all()
            return
        self.quitting = True
        unmount_all()
        QApplication.quit()


def _single_instance(app: QApplication) -> QLocalServer | None:
    """Return a server if this is the first instance; otherwise ask the
    running one to show its window and return None."""
    name = f"{APP_ID}-{os.getuid()}"
    sock = QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(name)
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)
    return server


def _log_uncaught(kind, value, tb):
    """PyQt's default for an exception escaping a slot is qFatal() — the
    whole app dies. Log it instead and keep running."""
    import traceback
    text = "".join(traceback.format_exception(kind, value, tb))
    sys.stderr.write(text)
    try:
        paths.ensure_dirs()
        with open(paths.LOG_DIR / "gui-errors.log", "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def setup_app(app: QApplication, store: Store) -> None:
    """Style, font and language — shared by the app and the screenshot tool."""
    sys.excepthook = _log_uncaught
    app.aboutToQuit.connect(lambda: (unmount_all(), workers.shutdown()))
    # Fusion draws exactly what the stylesheet says; Breeze would repaint
    # combo arrows, spin boxes and focus frames its own way.
    app.setStyle("Fusion")
    i18n.set_language(store.settings.language)
    font = QFont("Inter")
    font.setPixelSize(13)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(font)
    app.setStyleSheet(get_stylesheet(store.settings.theme))
    app.setWindowIcon(icons.app_icon())


def run_gui(background: bool = False) -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    server = _single_instance(app)
    if server is None:
        return 0

    store = Store()
    setup_app(app, store)
    win = MainWindow(store)
    win._build_tray()

    def on_conn():
        c = server.nextPendingConnection()
        if c:
            c.readyRead.connect(win.bring_up)
            c.disconnected.connect(c.deleteLater)
    server.newConnection.connect(on_conn)

    if not (background and win.tray and store.settings.run_in_tray):
        win.show()
        if store.load_error:
            QTimer.singleShot(400, lambda: confirm(win, tr("config_broken_title"),
                                                   tr("config_broken", path=store.load_error),
                                                   tr("close"), ""))
    return app.exec()

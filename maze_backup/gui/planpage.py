"""One backup: header, one status line, and Versions / Activity / Settings."""

from __future__ import annotations

import copy

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLineEdit, QMenu, QSizePolicy,
                             QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                             QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from .. import schedule, secrets, targets
from ..config import Plan, Store
from . import icons
from .activity import ActivityView
from .editors import FilterEditor, FolderList, RetentionEditor, ScheduleEditor
from .i18n import ago, duration, size, tr, weekday_name, when
from .status import PlanState
from .theme import color
from .versions import VersionsView
from .widgets import Dot, ElidedLabel, Note, ScrollBody, button, field, hline, label, row


def schedule_text(plan: Plan) -> str:
    s = plan.schedule
    if plan.restore_only:
        return tr("restore_only")
    if not plan.enabled and s.mode != "manual":
        return tr("st_paused")
    if s.mode == "hourly":
        return tr("sch_hourly")
    if s.mode == "daily":
        return tr("sched_daily", t=s.time)
    if s.mode == "weekly":
        return tr("sched_weekly", d=weekday_name(s.weekday), t=s.time)
    if plan.target_type == "local" and s.on_connect and plan.target.get("uuid"):
        return tr("on_connect_hint")
    return tr("manual_only")


class PlanSettings(QWidget):
    """The Settings tab. Changes are collected and saved together."""

    save_requested = pyqtSignal(object)     # Plan
    password_action = pyqtSignal(str, str)  # plan id, "forget" | "save"
    verify_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)
    preview_requested = pyqtSignal(object)  # Plan with the filters as edited

    def __init__(self, plan: Plan):
        super().__init__()
        self.plan = plan
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(sc, 1)
        body = ScrollBody()
        sc.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 20, 24, 24)
        v.setSpacing(0)

        def section(title: str, sub: str = "") -> QVBoxLayout:
            box = QVBoxLayout()
            box.setSpacing(12)
            box.setContentsMargins(0, 0, 0, 0)
            box.addWidget(label(title, "h2"))
            if sub:
                box.addWidget(label(sub, "muted", wrap=True))
            wrap = QWidget()
            wrap.setMaximumWidth(720)
            wrap.setLayout(box)
            if v.count():
                v.addSpacing(24)
                v.addWidget(hline())
                v.addSpacing(24)
            v.addWidget(wrap)
            return box

        b = section(tr("plan_name"))
        self.name = QLineEdit(plan.name)
        self.name.setMaximumWidth(420)
        self.name.textChanged.connect(self._dirty)
        b.addWidget(self.name)

        if not plan.restore_only:
            b = section(tr("folders_title"), tr("folders_sub"))
            self.folders = FolderList(plan.sources)
            self.folders.changed.connect(self._dirty)
            b.addWidget(self.folders)

            b = section(tr("filters_title"), tr("filters_sub"))
            self.filters = FilterEditor(plan)
            self.filters.changed.connect(self._dirty)
            b.addWidget(self.filters)
            self.preview_btn = button(tr("preview_btn"), "eye")
            self.preview_btn.clicked.connect(lambda: self.preview_requested.emit(self._edited_plan()))
            self.preview_lbl = label("", "body", wrap=True)
            b.addLayout(row(self.preview_btn, None))
            b.addWidget(self.preview_lbl)

            b = section(tr("step_schedule"), tr("sch_sub"))
            self.sched = ScheduleEditor(plan.schedule,
                                        plan.target_type == "local" and bool(plan.target.get("uuid")))
            self.sched.changed.connect(self._dirty)
            b.addWidget(self.sched)

            b = section(tr("keep_title"), tr("keep_sub"))
            self.ret = RetentionEditor(plan.retention)
            self.ret.changed.connect(self._dirty)
            b.addWidget(self.ret)

        b = section(tr("enc_title"), "" if plan.restore_only else tr("enc_sub_settings"))
        saved = plan.password_saved
        if plan.restore_only:
            text = tr("pw_saved_restore") if saved else tr("pw_not_saved_restore")
        else:
            text = tr("pw_saved") if saved else tr("pw_not_saved")
        b.addWidget(label(text, "body", wrap=True))
        pw_btn = button(tr("change_password_saved") if saved else tr("save_password"))
        pw_btn.clicked.connect(lambda: self.password_action.emit(plan.id, "forget" if saved else "save"))
        b.addLayout(row(pw_btn, None))

        b = section(tr("verify"), tr("verify_sub"))
        ver = button(tr("verify_now"), "verify")
        ver.clicked.connect(lambda: self.verify_requested.emit(plan.id))
        b.addLayout(row(ver, None))

        b = section(tr("remove_title"), tr("remove_sub"))
        rm = button(tr("remove_plan"), name="danger")
        rm.clicked.connect(lambda: self.remove_requested.emit(plan.id))
        b.addLayout(row(rm, None))
        v.addStretch(1)

        # save bar
        bar = QWidget()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(0, 12, 24, 0)
        self.save_msg = label("", "small")
        self.revert_btn = button(tr("revert"), name="flat")
        self.revert_btn.clicked.connect(self._revert)
        self.save_btn = button(tr("save_changes"), name="primary")
        self.save_btn.clicked.connect(self._save)
        bl.addWidget(self.save_msg, 1)
        bl.addWidget(self.revert_btn)
        bl.addWidget(self.save_btn)
        outer.addWidget(hline())
        outer.addWidget(bar)
        self._set_dirty(False)

    def _edited_plan(self) -> Plan:
        p = copy.deepcopy(self.plan)
        if not p.restore_only:
            p.sources = self.folders.value() or p.sources
            self.filters.apply(p)
        return p

    def show_preview(self, text: str):
        self.preview_btn.setEnabled(True)
        self.preview_lbl.setText(text)

    def _dirty(self, *_):
        self._set_dirty(True)

    def _set_dirty(self, on: bool):
        self.save_btn.setEnabled(on)
        self.revert_btn.setVisible(on)
        self.save_msg.setText(tr("unsaved") if on else "")

    def _revert(self):
        self.save_requested.emit(None)

    def _save(self):
        p = copy.deepcopy(self.plan)
        name = self.name.text().strip()
        if not name:
            self.save_msg.setText(tr("need_name"))
            return
        p.name = name[:60]
        if not p.restore_only:
            folders = self.folders.value()
            if not folders:
                self.save_msg.setText(tr("need_source"))
                return
            p.sources = folders
            self.filters.apply(p)
            p.schedule = self.sched.value()
            p.retention = self.ret.value()
        self.save_requested.emit(p)


class PlanPage(QWidget):
    run = pyqtSignal(str)
    stop = pyqtSignal(str)
    action = pyqtSignal(str, str)           # plan id, action
    need_password = pyqtSignal(str)
    save_requested = pyqtSignal(object)

    def __init__(self, store: Store, plan: Plan):
        super().__init__()
        self.setObjectName("page")
        self.store, self.plan = store, plan
        v = QVBoxLayout(self)
        v.setContentsMargins(32, 28, 32, 20)
        v.setSpacing(0)

        # header
        head = QHBoxLayout()
        head.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.title = ElidedLabel(plan.name, "title", Qt.TextElideMode.ElideRight)
        col.addWidget(self.title)
        where = QHBoxLayout()
        where.setSpacing(6)
        ic = label()
        ic.setPixmap(icons.pixmap(icons.TARGET_ICONS.get(plan.target_type, "cloud"), color("text_mid"), 14))
        where.addWidget(ic)
        self.where = ElidedLabel(targets.describe(plan), "muted")
        where.addWidget(self.where, 1)
        col.addLayout(where)
        head.addLayout(col, 1)
        self.run_btn = button(tr("backup_now"), "upload", "primary")
        self.run_btn.clicked.connect(lambda: self.run.emit(self.plan.id))
        self.stop_btn = button(tr("stop"), "stop")
        self.stop_btn.clicked.connect(lambda: self.stop.emit(self.plan.id))
        self.more = QToolButton()
        self.more.setObjectName("more")
        self.more.setIcon(icons.icon("more", color("text_mid"), 18))
        self.more.setIconSize(QSize(18, 18))
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setMenu(self._menu())
        for w in (self.run_btn, self.stop_btn, self.more):
            head.addWidget(w, 0, Qt.AlignmentFlag.AlignTop)
        if plan.restore_only:
            self.run_btn.hide()
        v.addLayout(head)
        v.addSpacing(16)

        # status line
        st = QHBoxLayout()
        st.setSpacing(8)
        self.dot = Dot()
        self.status = label("", "status_text")
        self.status.setTextFormat(Qt.TextFormat.RichText)
        st.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        st.addWidget(self.status, 1)
        v.addLayout(st)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.hide()
        self.current = ElidedLabel("", "mono")
        self.current.hide()
        v.addSpacing(8)
        v.addWidget(self.prog)
        v.addSpacing(6)
        v.addWidget(self.current)
        self.note_box = QVBoxLayout()
        self.note_box.setContentsMargins(0, 4, 0, 0)
        v.addLayout(self.note_box)
        v.addSpacing(6)

        # tabs
        tabbar = QFrame()
        tabbar.setObjectName("tabbar")
        tabbar.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        tabs = QHBoxLayout(tabbar)
        tabs.setContentsMargins(4, 4, 4, 4)
        tabs.setSpacing(2)
        self.tab_group = QButtonGroup(self)
        self.tab_btns: list[QPushButton] = []
        for i, key in enumerate(("tab_versions", "tab_activity", "tab_settings")):
            b = QPushButton(tr(key))
            b.setObjectName("tab")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.tab_group.addButton(b, i)
            self.tab_btns.append(b)
            tabs.addWidget(b)
        v.addWidget(tabbar, 0, Qt.AlignmentFlag.AlignLeft)
        v.addSpacing(8)

        self.stack = QStackedWidget()
        self.versions = VersionsView(store, plan)
        self.versions.need_password.connect(self.need_password.emit)
        self.activity = ActivityView(plan.id)
        self.settings = PlanSettings(plan)
        self.settings.save_requested.connect(self.save_requested.emit)
        self.settings.password_action.connect(
            lambda pid, a: self.action.emit(pid, "change_password_saved" if a == "forget" else "save_password"))
        self.settings.verify_requested.connect(lambda pid: self.action.emit(pid, "verify"))
        self.settings.remove_requested.connect(lambda pid: self.action.emit(pid, "delete"))
        self.settings.preview_requested.connect(self._preview)
        for w in (self.versions, self.activity, self.settings):
            self.stack.addWidget(w)
        v.addWidget(self.stack, 1)
        self.tab_group.idClicked.connect(self.show_tab)
        self.show_tab(0)
        self._message = ""

    def _preview(self, edited: Plan):
        """Dry run with the filters as they are on screen (saved or not)."""
        from .. import engine
        from . import workers
        from .i18n import error_text
        s = self.settings
        if not hasattr(s, "preview_btn"):
            return
        pw = secrets.repo_password(self.plan.id)
        if pw is None:
            self.need_password.emit(self.plan.id)
            pw = secrets.repo_password(self.plan.id)
            if pw is None:
                return
        s.preview_btn.setEnabled(False)
        s.preview_lbl.setText(tr("preview_running"))
        ctx = engine.Context(edited, pw, self.store.settings)

        def done(summary):
            n = summary.get("total_files_processed") or 0
            text = tr("preview_result", n=f"{n:,}".replace(",", "."), size=size(summary.get("total_bytes_processed")))
            if summary.get("missing_sources"):
                text += " " + tr("preview_missing", paths=", ".join(summary["missing_sources"]))
            s.show_preview(text)

        def failed(code, _d):
            s.show_preview(error_text(code))

        def ev(e):
            if e.get("files_done") is not None:
                s.preview_lbl.setText(tr("preview_counting", n=e.get("files_done")))

        workers.start(lambda emit: engine.preview(ctx, emit), done, failed, ev, parent=self,
                      cancel=ctx.stop)

    def _menu(self) -> QMenu:
        m = QMenu(self)
        pid = self.plan.id
        tint = color("text_mid")
        m.addAction(icons.icon("verify", tint, 16), tr("verify"), lambda: self.action.emit(pid, "verify"))
        if not self.plan.restore_only and self.plan.schedule.mode != "manual":
            key = "pause" if self.plan.enabled else "resume"
            m.addAction(icons.icon("power", tint, 16), tr(key), lambda: self.action.emit(pid, key))
        m.addSeparator()
        m.addAction(icons.icon("trash", color("danger"), 16), tr("remove_plan"),
                    lambda: self.action.emit(pid, "delete"))
        return m

    def show_tab(self, i: int):
        self.tab_btns[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        if i == 0:
            self.versions.ensure_loaded()
        elif i == 1:
            self.activity.refresh()

    # ── state ────────────────────────────────────────────────────────

    def set_message(self, text: str, kind: str = ""):
        self._message = text
        self._message_kind = kind

    def update_state(self, st: PlanState, running: bool, progress: dict | None, next_ts: float | None):
        plan = self.plan
        self.run_btn.setVisible(not running and not plan.restore_only)
        self.stop_btn.setVisible(running)
        self.prog.setVisible(running)
        self.current.setVisible(running)
        while self.note_box.count():
            w = self.note_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        if running:
            self.dot.set("running")
            self._progress(progress or {})
            return
        self.dot.set(st.kind)
        parts: list[str] = []
        if plan.restore_only:
            parts.append(tr("restore_only_status"))
        elif st.kind == "error":
            parts.append(f"<span style='color:{color('danger')}'>{tr('st_error_line', reason=st.reason)}</span>")
        elif st.last_ok:
            parts.append(tr("backed_up_ago", when=ago(st.last_ok["ts"])))
        else:
            parts.append(tr("st_never"))
        if not plan.restore_only:
            if not st.disk_present:
                parts.append(tr("st_disk"))
            elif next_ts and plan.enabled and plan.schedule.mode != "manual":
                parts.append(tr("next_backup", when=when(next_ts)))
            else:
                parts.append(schedule_text(plan))
        self.status.setText("  ·  ".join(parts))
        if not plan.restore_only and plan.enabled and plan.schedule.mode != "manual" \
                and (schedule.last_error(plan.id) or next_ts is None):
            self.note_box.addWidget(Note("warn", tr("sched_failed")))
        if self._message:
            kind = getattr(self, "_message_kind", "") or "ok"
            self.note_box.addWidget(Note(kind, self._message))

    def _progress(self, p: dict):
        phase = p.get("phase", "connect")
        if phase == "backup" and "percent_done" in p:
            pct = float(p.get("percent_done") or 0)
            self.prog.setRange(0, 1000)
            self.prog.setValue(int(pct * 1000))
            bits = [tr("ph_backup_short"), f"{int(pct * 100)}%",
                    tr("of_size", done=size(p.get("bytes_done", 0)), total=size(p.get("total_bytes", 0)))]
            if p.get("seconds_remaining"):
                bits.append(tr("progress_eta", t=duration(p["seconds_remaining"])))
            self.status.setText("  ·  ".join(bits))
            self.current.setText((p.get("current_files") or [""])[0])
        else:
            self.prog.setRange(0, 0)
            self.status.setText(tr(f"ph_{phase}"))
            self.current.setText("")

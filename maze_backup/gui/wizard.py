"""Two wizards in one dialog.

New backup:      what → where → connect → encryption → schedule.
Restore only:    where → connect → password. Connects a backup that already
                 exists (made on another computer, or before a reinstall) so
                 its versions can be browsed and restored here. Nothing is ever
                 written to it and no schedule is created."""

from __future__ import annotations

import copy
import math
import os
import re
import secrets as pysecrets
import string
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment, QStandardPaths, Qt, QTime, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
                             QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QPlainTextEdit, QProgressBar, QRadioButton,
                             QScrollArea, QSpinBox, QStackedWidget, QTimeEdit, QVBoxLayout,
                             QWidget)

from .. import engine, schedule, secrets, targets
from ..config import Plan, Retention, Schedule, Store
from . import icons, workers
from .i18n import size, tr, weekday_name
from .theme import color
from .chrome import GlassDialog
from .editors import FilterEditor, RetentionEditor, ScheduleEditor
from .widgets import Banner, PasswordField, ScrollBody, Tile, button, clear_layout, hline, label


def _page(head: str, sub: str) -> tuple[QWidget, QVBoxLayout]:
    """A scrollable step page with a heading and an explanation."""
    w = QWidget()
    outer = QVBoxLayout(w)
    outer.setContentsMargins(0, 0, 0, 0)
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    outer.addWidget(sc)
    body = ScrollBody()
    sc.setWidget(body)
    v = QVBoxLayout(body)
    v.setContentsMargins(36, 32, 36, 24)
    v.setSpacing(14)
    v.addWidget(label(head, "title"))
    s = label(sub, "muted", wrap=True)
    s.setTextFormat(Qt.TextFormat.RichText)
    v.addWidget(s)
    v.addSpacing(8)
    return w, v


def _field(text: str, widget: QWidget) -> QVBoxLayout:
    box = QVBoxLayout()
    box.setSpacing(6)
    box.addWidget(label(text, "field_label"))
    box.addWidget(widget)
    return box


def password_strength(pw: str) -> int:
    """0..4 from an entropy estimate of the character classes and length."""
    if not pw:
        return 0
    pool = 0
    pool += 26 if re.search(r"[a-zçğıöşü]", pw) else 0
    pool += 26 if re.search(r"[A-ZÇĞİÖŞÜ]", pw) else 0
    pool += 10 if re.search(r"\d", pw) else 0
    pool += 33 if re.search(r"[^\w]", pw) else 0
    bits = len(pw) * math.log2(max(pool, 2))
    if len(set(pw)) <= 3:
        bits /= 3
    return 0 if bits < 28 else 1 if bits < 45 else 2 if bits < 60 else 3 if bits < 80 else 4


def generate_password() -> str:
    """Six groups of four from an unambiguous alphabet: ~124 bits, easy to
    copy down by hand (no 0/O, 1/l/I)."""
    alphabet = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")
    return "-".join("".join(pysecrets.choice(alphabet) for _ in range(4)) for _ in range(6))


class BackupWizard(GlassDialog):
    def __init__(self, store: Store, plan: Plan | None = None, attach: bool = False, parent=None):
        title_key = "wiz_title_attach" if attach else "wiz_title_edit" if plan is not None else "wiz_title_new"
        super().__init__(tr(title_key), parent, resizable=True)
        self.store = store
        self.editing = plan is not None
        self.attach = attach
        self.plan = copy.deepcopy(plan) if plan else Plan()
        if attach:
            self.plan.mode = "restore"
            self.plan.sources = []
            self.plan.schedule = Schedule(mode="manual", on_connect=False)
        self.result_plan: Plan | None = None
        self.start_first = False
        self.conn_ok = False
        self._gd_proc: QProcess | None = None
        self.resize(960, 700)
        self.setMinimumSize(820, 620)

        root = QHBoxLayout(self.body)
        root.setContentsMargins(10, 0, 10, 10)
        root.setSpacing(10)

        # step rail
        self.rail = QFrame()
        self.rail.setObjectName("rail")
        self.rail.setFixedWidth(220)
        rl = QVBoxLayout(self.rail)
        rl.setContentsMargins(18, 20, 14, 16)
        rl.setSpacing(12)
        self.step_keys = (["target", "connect", "encrypt"] if attach
                          else ["source", "schedule"] if self.editing
                          else ["source", "target", "connect", "encrypt", "schedule"])
        self.step_labels: list[tuple[QLabel, QLabel]] = []
        for i, key in enumerate(self.step_keys):
            row = QHBoxLayout()
            row.setSpacing(10)
            num = label(str(i + 1), "step_num")
            txt = label(tr(f"step_{key}_attach" if attach and key in ("target", "encrypt")
                           else f"step_{key}"), "step")
            row.addWidget(num)
            row.addWidget(txt, 1)
            rl.addLayout(row)
            self.step_labels.append((num, txt))
        rl.addStretch(1)
        enc = QHBoxLayout()
        lk = QLabel()
        lk.setPixmap(icons.pixmap("lock", color("text_dim"), 14))
        enc.addWidget(lk)
        enc.addWidget(label("AES-256 · restic", "dim"))
        enc.addStretch(1)
        rl.addLayout(enc)
        root.addWidget(self.rail)

        # content
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        foot = QFrame()
        foot.setObjectName("footer")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(28, 12, 16, 12)
        fl.setSpacing(8)
        self.err = label("", wrap=True)
        self.err.setStyleSheet(f"color: {color('danger')};")
        fl.addWidget(self.err, 1)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setFixedWidth(120)
        self.busy.hide()
        fl.addWidget(self.busy)
        self.cancel_btn = button(tr("cancel"), name="flat")
        self.cancel_btn.clicked.connect(self.reject)
        self.back_btn = button(tr("back"))
        self.back_btn.clicked.connect(self.go_back)
        self.next_btn = button(tr("next"), name="primary")
        self.next_btn.clicked.connect(self.go_next)
        fl.addWidget(self.cancel_btn)
        fl.addWidget(self.back_btn)
        fl.addWidget(self.next_btn)
        right.addWidget(foot)
        rw = QFrame()
        rw.setObjectName("glass")
        rw.setLayout(right)
        root.addWidget(rw, 1)

        self.pages: dict[str, QWidget] = {}
        for key in self.step_keys:
            page = getattr(self, f"_build_{key}")()
            self.pages[key] = page
            self.stack.addWidget(page)
        self.index = 0
        self._show(0)

    # ── navigation ───────────────────────────────────────────────────

    def _show(self, i: int):
        self.index = i
        key = self.step_keys[i]
        if key == "connect":
            self._prepare_connect()
        if key == "schedule":
            self.sched_editor.set_local_disk(self.plan.target_type == "local"
                                             and bool(self.plan.target.get("uuid")))
        self.stack.setCurrentWidget(self.pages[key])
        for j, (num, txt) in enumerate(self.step_labels):
            state = "current" if j == i else "done" if j < i else ""
            for w in (num, txt):
                w.setProperty("state", state)
                w.style().unpolish(w)
                w.style().polish(w)
            num.setText("✓" if j < i else str(j + 1))
        self.back_btn.setVisible(i > 0)
        last = i == len(self.step_keys) - 1
        self.next_btn.setText(tr("attach_connect") if (last and self.attach) else
                              tr("save") if (last and self.editing) else
                              tr("create") if last else tr("next"))
        self.err.setText("")

    def go_back(self):
        if self.index > 0:
            self._show(self.index - 1)

    def go_next(self):
        key = self.step_keys[self.index]
        problem = getattr(self, f"_validate_{key}")()
        if problem:
            self.err.setText(problem)
            return
        if self.index < len(self.step_keys) - 1:
            self._show(self.index + 1)
        else:
            self._finish()

    def _set_busy(self, on: bool, text: str = ""):
        self.busy.setVisible(on)
        for b in (self.next_btn, self.back_btn, self.cancel_btn):
            b.setEnabled(not on)
        self.err.setStyleSheet(f"color: {color('text_mid') if on else color('danger')};")
        self.err.setText(text)

    # ── step 1: source ───────────────────────────────────────────────

    def _build_source(self) -> QWidget:
        w, v = _page(tr("src_head"), tr("src_sub"))
        self.name_edit = QLineEdit(self.plan.name)
        self.name_edit.setPlaceholderText(tr("plan_name_ph"))
        v.addLayout(_field(tr("plan_name"), self.name_edit))
        v.addSpacing(6)
        v.addWidget(label(tr("folders_common"), "h2"))

        home = str(Path.home())
        loc = QStandardPaths.StandardLocation
        common = [
            ("home", "home", home),
            ("docs", "docs", QStandardPaths.writableLocation(loc.DocumentsLocation)),
            ("pics", "image", QStandardPaths.writableLocation(loc.PicturesLocation)),
            ("desktop", "desktop", QStandardPaths.writableLocation(loc.DesktopLocation)),
            ("music", "music", QStandardPaths.writableLocation(loc.MusicLocation)),
            ("videos", "video", QStandardPaths.writableLocation(loc.MoviesLocation)),
            ("downloads", "download", QStandardPaths.writableLocation(loc.DownloadLocation)),
        ]
        grid = QGridLayout()
        grid.setSpacing(10)
        self.folder_tiles: dict[str, Tile] = {}
        chosen = {os.path.realpath(os.path.expanduser(s)) for s in self.plan.sources}
        n = 0
        for key, ic, path in common:
            if not path or (key != "home" and (path == home or not os.path.isdir(path))):
                continue
            t = Tile(ic, tr(f"f_{key}"), path.replace(home, "~", 1), height=64)
            t.setChecked(os.path.realpath(path) in chosen)
            t.toggled.connect(self._home_exclusive(key))
            self.folder_tiles[path] = t
            grid.addWidget(t, n // 2, n % 2)
            n += 1
        v.addLayout(grid)
        v.addSpacing(6)

        v.addWidget(label(tr("folders_custom"), "h2"))
        self.custom_list = QListWidget()
        self.custom_list.setMaximumHeight(110)
        for s in self.plan.sources:
            if os.path.realpath(os.path.expanduser(s)) not in {os.path.realpath(p) for p in self.folder_tiles}:
                self.custom_list.addItem(QListWidgetItem(icons.icon("folder", color("text_mid")), s))
        v.addWidget(self.custom_list)
        row = QHBoxLayout()
        add = button(tr("add_folder"), "plus")
        add.clicked.connect(self._add_folder)
        rm = button(tr("remove"), "x", "flat")
        rm.clicked.connect(lambda: [self.custom_list.takeItem(self.custom_list.row(i))
                                    for i in self.custom_list.selectedItems()])
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(4)

        v.addSpacing(8)
        v.addWidget(label(tr("filters_title"), "h2"))
        v.addWidget(label(tr("filters_sub"), "muted", wrap=True))
        self.filters = FilterEditor(self.plan)
        v.addWidget(self.filters)
        v.addStretch(1)
        return w

    def _home_exclusive(self, key: str):
        def handler(on: bool):
            if not on:
                return
            home = str(Path.home())
            for path, tile in self.folder_tiles.items():
                if key == "home" and path != home:
                    tile.setChecked(False)
                elif key != "home" and path == home:
                    tile.setChecked(False)
        return handler

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("add_folder"), str(Path.home()))
        if d:
            self.custom_list.addItem(QListWidgetItem(icons.icon("folder", color("text_mid")), d))

    def _sources(self) -> list[str]:
        out = [p for p, t in self.folder_tiles.items() if t.isChecked()]
        out += [self.custom_list.item(i).text() for i in range(self.custom_list.count())]
        home = str(Path.home())
        return [p.replace(home, "~", 1) if p.startswith(home) else p for p in dict.fromkeys(out)]

    def _validate_source(self) -> str:
        if not self.name_edit.text().strip():
            return tr("need_name")
        if not self._sources():
            return tr("need_source")
        self.plan.name = self.name_edit.text().strip()[:60]
        self.plan.sources = self._sources()
        self.filters.apply(self.plan)
        return ""

    # ── step 2: target ───────────────────────────────────────────────

    def _build_target(self) -> QWidget:
        if self.attach:
            w, v = _page(tr("att_tgt_head"), tr("att_tgt_sub"))
        else:
            w, v = _page(tr("tgt_head"), tr("tgt_sub"))
        self.target_group = QButtonGroup(self)
        self.target_group.setExclusive(True)
        self.target_tiles: dict[str, Tile] = {}
        for kind, ic in (("local", "usb"), ("rsyncnet", "server"), ("nextcloud", "nextcloud"),
                         ("gdrive", "gdrive"), ("sftp", "server")):
            t = Tile(ic, tr(f"t_{kind}"), tr(f"t_{kind}_d"), height=72)
            self.target_group.addButton(t)
            self.target_tiles[kind] = t
            v.addWidget(t)
        self.target_tiles.get(self.plan.target.get("type", ""), self.target_tiles["local"]).setChecked(True)
        if not targets.rclone_available():
            v.addWidget(Banner("warn", tr("missing_rclone_banner")))
        v.addStretch(1)
        return w

    def _chosen_target(self) -> str:
        for k, t in self.target_tiles.items():
            if t.isChecked():
                return k
        return ""

    def _validate_target(self) -> str:
        kind = self._chosen_target()
        if not kind:
            return tr("need_target")
        if kind != self.plan.target.get("type"):
            self.plan.target = {"type": kind}
            self.conn_ok = False
        return ""

    # ── step 3: connect ──────────────────────────────────────────────

    def _build_connect(self) -> QWidget:
        self.conn_page = QWidget()
        self.conn_lay = QVBoxLayout(self.conn_page)
        self.conn_lay.setContentsMargins(0, 0, 0, 0)
        return self.conn_page

    def _prepare_connect(self):
        clear_layout(self.conn_lay)
        kind = self.plan.target_type
        builder = {"local": self._conn_local, "rsyncnet": self._conn_ssh, "sftp": self._conn_ssh,
                   "nextcloud": self._conn_nextcloud, "gdrive": self._conn_gdrive}[kind]
        page = builder()
        self.conn_lay.addWidget(page)

    def _status_line(self) -> QLabel:
        lb = label("", wrap=True)
        lb.setTextFormat(Qt.TextFormat.RichText)
        return lb

    def _set_status(self, lb: QLabel, ok: bool | None, text: str):
        if ok is None:
            lb.setStyleSheet(f"color: {color('text_mid')};")
        else:
            lb.setStyleSheet(f"color: {color('ok') if ok else color('danger')};")
        lb.setText(("✓  " if ok else "✕  " if ok is False else "") + text)

    # local disk
    def _conn_local(self) -> QWidget:
        w, v = _page(tr("c_local_head"), tr("c_local_sub"))
        self.drive_list = QListWidget()
        self.drive_list.setMinimumHeight(170)
        v.addWidget(self.drive_list)
        row = QHBoxLayout()
        rf = button(tr("refresh"), "refresh")
        rf.clicked.connect(self._fill_drives)
        fold = button(tr("choose_folder"), "folder")
        fold.clicked.connect(self._pick_target_folder)
        row.addWidget(rf)
        row.addWidget(fold)
        row.addStretch(1)
        v.addLayout(row)
        self._folder_field(v)
        v.addStretch(1)
        self._fill_drives()
        self.drive_list.currentItemChanged.connect(lambda *_: self._update_folder_preview())
        return w

    def _fill_drives(self):
        self.drive_list.clear()
        want = self.plan.target.get("uuid") or ""
        folder = self.plan.target.get("folder") or ""
        for d in targets.list_drives():
            if d.mountpoint:
                free = targets.free_space(d.mountpoint)
                sub = tr("drive_free", free=size(free), size=size(d.size))
            else:
                sub = tr("drive_unmounted")
            it = QListWidgetItem(icons.icon("usb", color("text"), 22),
                                 f"{d.display}   ·   {d.fstype}\n{sub}")
            it.setData(Qt.ItemDataRole.UserRole, {"uuid": d.uuid, "label": d.display})
            self.drive_list.addItem(it)
            if d.uuid == want:
                it.setSelected(True)
                self.drive_list.setCurrentItem(it)
        if folder:
            it = QListWidgetItem(icons.icon("folder", color("text"), 22),
                                 f"{folder}\n{tr('drive_free', free=size(targets.free_space(folder)), size='—')}")
            it.setData(Qt.ItemDataRole.UserRole, {"folder": folder, "label": folder})
            self.drive_list.addItem(it)
            self.drive_list.setCurrentItem(it)
        if self.drive_list.count() == 0:
            it = QListWidgetItem(tr("no_drives"))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.drive_list.addItem(it)
        self.drive_list.setIconSize(icons.pixmap("usb", "#000", 22).size())

    def _pick_target_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("choose_folder"), "/run/media")
        if d:
            self.plan.target = {"type": "local", "folder": d, "label": d}
            self._fill_drives()

    # ssh
    def _conn_ssh(self) -> QWidget:
        kind = self.plan.target_type
        w, v = _page(tr(f"c_ssh_head_{kind}"), tr("c_ssh_sub"))
        t = self.plan.target
        if kind == "rsyncnet":
            b = Banner("info", tr("c_rsync_hint"))
            v.addWidget(b)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.ssh_user = QLineEdit(t.get("user", ""))
        self.ssh_host = QLineEdit(t.get("host", ""))
        self.ssh_port = QSpinBox()
        self.ssh_port.setRange(1, 65535)
        self.ssh_port.setValue(int(t.get("port") or 22))
        if kind == "rsyncnet":
            self.ssh_user.setPlaceholderText("zh1234")
            self.ssh_host.setPlaceholderText("zh1234.rsync.net")
            self.ssh_user.textEdited.connect(self._rsync_host_hint)
        grid.addLayout(_field(tr("username"), self.ssh_user), 0, 0)
        grid.addLayout(_field(tr("host"), self.ssh_host), 0, 1)
        if kind == "sftp":
            grid.addLayout(_field(tr("port"), self.ssh_port), 0, 2)
        v.addLayout(grid)
        self._folder_field(v)
        for e in (self.ssh_user, self.ssh_host):
            e.textChanged.connect(lambda *_: self._update_folder_preview())
        v.addWidget(hline())

        # The server's identity is confirmed before the password goes anywhere.
        v.addSpacing(6)
        v.addWidget(label(tr("hk_head"), "h2"))
        hk_row = QHBoxLayout()
        self.hk_btn = button(tr("hk_check"), "shield")
        self.hk_btn.clicked.connect(self._check_host)
        hk_row.addWidget(self.hk_btn)
        hk_row.addStretch(1)
        v.addLayout(hk_row)
        self.hk_box = QVBoxLayout()
        self.hk_box.setSpacing(6)
        v.addLayout(self.hk_box)
        self._hk_lines = ""
        if targets.host_key_pinned(self.plan):
            self._show_host_ok()
        for e in (self.ssh_user, self.ssh_host):
            e.textEdited.connect(lambda *_: self._host_changed())
        self.ssh_port.valueChanged.connect(lambda *_: self._host_changed())

        self.ssh_pw = PasswordField()
        v.addLayout(_field(tr("account_password"), self.ssh_pw))
        row = QHBoxLayout()
        inst = button(tr("install_key"), "key", "primary")
        inst.clicked.connect(self._install_key)
        test = button(tr("test_conn"), "refresh")
        test.clicked.connect(self._test_ssh)
        row.addWidget(inst)
        row.addWidget(test)
        row.addStretch(1)
        v.addLayout(row)
        self.ssh_status = self._status_line()
        v.addWidget(self.ssh_status)
        if self.conn_ok:
            self._set_status(self.ssh_status, True, tr("conn_ok"))

        self.pub_box = QVBoxLayout()
        v.addLayout(self.pub_box)
        self._show_pubkey()
        v.addStretch(1)
        return w

    def _rsync_host_hint(self, text: str):
        if re.fullmatch(r"[a-z]{2}\d+", text.strip()) and \
                (not self.ssh_host.text() or self.ssh_host.text().endswith(".rsync.net")):
            self.ssh_host.setText(f"{text.strip()}.rsync.net")

    def _show_pubkey(self):
        clear_layout(self.pub_box)
        try:
            targets.ensure_ssh_key(self.plan.id)
        except Exception:  # noqa: BLE001 — ssh-keygen missing; shown via test errors
            return
        pub = targets.public_key(self.plan.id)
        if not pub:
            return
        self.pub_box.addWidget(label(tr("pubkey"), "muted"))
        row = QHBoxLayout()
        key = label(pub, "mono")
        key.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        key.setWordWrap(True)
        row.addWidget(key, 1)
        cp = button(tr("copy"), "copy")
        cp.clicked.connect(lambda: (QGuiApplication.clipboard().setText(pub), cp.setText(tr("copied"))))
        row.addWidget(cp, 0, Qt.AlignmentFlag.AlignTop)
        self.pub_box.addLayout(row)

    def _read_ssh(self) -> str:
        user, host = self.ssh_user.text().strip(), self.ssh_host.text().strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]+", user) or not re.fullmatch(r"[A-Za-z0-9.-]+", host):
            return tr("conn_fail", e=tr("username") + " / " + tr("host"))
        self.plan.target.update({"user": user, "host": host, "port": self.ssh_port.value(),
                                 "path": self._folder()})
        return ""

    # server identity (host key)
    def _host_changed(self):
        """Another server: whatever was confirmed for the old one no longer counts."""
        if self._hk_lines or targets.host_key_pinned(self.plan):
            targets.unpin_host_key(self.plan.id)
            self._hk_lines = ""
            self.conn_ok = False
            clear_layout(self.hk_box)

    def _show_host_ok(self):
        clear_layout(self.hk_box)
        st = self._status_line()
        self._set_status(st, True, tr("hk_trusted"))
        self.hk_box.addWidget(st)

    def _check_host(self):
        problem = self._read_ssh()
        if problem:
            self._set_status(self.ssh_status, False, problem)
            return
        targets.unpin_host_key(self.plan.id)
        self.conn_ok = False
        clear_layout(self.hk_box)
        st = self._status_line()
        self._set_status(st, None, tr("working_connect"))
        self.hk_box.addWidget(st)
        plan = self.plan

        def done(res):
            lines, prints, err = res
            clear_layout(self.hk_box)
            if not lines:
                st = self._status_line()
                self._set_status(st, False, tr("hk_failed", e=err[-200:]))
                self.hk_box.addWidget(st)
                return
            self._hk_lines = lines
            self.hk_box.addWidget(label(tr("hk_compare_" + ("rsyncnet" if plan.target_type == "rsyncnet"
                                                            else "sftp")), "muted", wrap=True))
            fp = label("\n".join(prints), "mono")
            fp.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.hk_box.addWidget(fp)
            agree = QCheckBox(tr("hk_agree"))
            agree.toggled.connect(self._trust_host)
            self.hk_box.addWidget(agree)

        workers.start(lambda _e: targets.scan_host_key(plan), done,
                      lambda c, d: self._set_status(st, False, tr("hk_failed", e=d or c)), parent=self)

    def _trust_host(self, on: bool):
        if on and self._hk_lines:
            try:
                targets.pin_host_key(self.plan, self._hk_lines)
            except (OSError, ValueError) as e:
                self._set_status(self.ssh_status, False, tr("hk_failed", e=str(e)))
        else:
            targets.unpin_host_key(self.plan.id)
            self.conn_ok = False

    def _need_host(self) -> bool:
        if targets.host_key_pinned(self.plan):
            return False
        self._set_status(self.ssh_status, False, tr("hk_first"))
        return True

    def _install_key(self):
        problem = self._read_ssh()
        if problem:
            self._set_status(self.ssh_status, False, problem)
            return
        if self._need_host():
            return
        pw = self.ssh_pw.text()
        plan = self.plan
        self._set_status(self.ssh_status, None, tr("working_connect"))

        def job(_emit):
            ok, err = targets.install_ssh_key(plan, pw)
            if ok:
                ok, err = targets.test_ssh(plan)
            return ok, err

        def done(res):
            ok, err = res
            self.conn_ok = ok
            self._set_status(self.ssh_status, ok, tr("key_installed") if ok else tr("key_failed", e=err[-200:]))
            self.ssh_pw.clear()

        workers.start(job, done, lambda c, d: self._set_status(self.ssh_status, False, tr("key_failed", e=d or c)),
                      parent=self)

    def _test_ssh(self):
        problem = self._read_ssh()
        if problem:
            self._set_status(self.ssh_status, False, problem)
            return
        if self._need_host():
            return
        plan = self.plan
        self._set_status(self.ssh_status, None, tr("working_connect"))

        def done(res):
            ok, err = res
            self.conn_ok = ok
            self._set_status(self.ssh_status, ok, tr("conn_ok") if ok else tr("conn_fail", e=err[-200:]))

        workers.start(lambda _e: targets.test_ssh(plan), done,
                      lambda c, d: self._set_status(self.ssh_status, False, tr("conn_fail", e=d or c)),
                      parent=self)

    # nextcloud
    def _conn_nextcloud(self) -> QWidget:
        w, v = _page(tr("c_nc_head"), tr("c_nc_sub"))
        t = self.plan.target
        self.nc_url = QLineEdit(t.get("url", ""))
        self.nc_url.setPlaceholderText("https://cloud.example.com")
        self.nc_user = QLineEdit(t.get("user", ""))
        self.nc_pw = PasswordField()
        v.addLayout(_field(tr("server_url"), self.nc_url))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.addLayout(_field(tr("username"), self.nc_user), 0, 0)
        grid.addLayout(_field(tr("app_password"), self.nc_pw), 0, 1)
        v.addLayout(grid)
        self._folder_field(v)
        self.nc_url.textChanged.connect(lambda *_: self._update_folder_preview())
        row = QHBoxLayout()
        test = button(tr("test_conn"), "refresh", "primary")
        test.clicked.connect(self._test_nextcloud)
        row.addWidget(test)
        row.addStretch(1)
        v.addLayout(row)
        self.nc_status = self._status_line()
        v.addWidget(self.nc_status)
        if not targets.rclone_available():
            v.addWidget(Banner("warn", tr("missing_rclone_banner")))
        v.addStretch(1)
        return w

    def _test_nextcloud(self):
        url, user, pw = self.nc_url.text().strip(), self.nc_user.text().strip(), self.nc_pw.text()
        if not url or not user or not pw:
            self._set_status(self.nc_status, False, tr("conn_fail", e=tr("server_url")))
            return
        self.plan.target.update({"url": url, "user": user, "path": self._folder()})
        plan = self.plan
        self._set_status(self.nc_status, None, tr("working_connect"))

        def job(_e):
            targets.configure_nextcloud(plan, pw)
            return targets.test_rclone(plan)

        def done(res):
            ok, err = res
            self.conn_ok = ok
            self._set_status(self.nc_status, ok, tr("conn_ok") if ok else tr("conn_fail", e=err[-200:]))

        workers.start(job, done, lambda c, d: self._set_status(self.nc_status, False, tr("conn_fail", e=d or c)),
                      parent=self)

    # google drive
    def _conn_gdrive(self) -> QWidget:
        w, v = _page(tr("c_gd_head"), tr("c_gd_sub"))
        self._folder_field(v)
        row = QHBoxLayout()
        self.gd_btn = button(tr("gd_signin"), "external", "primary")
        self.gd_btn.clicked.connect(self._gdrive_signin)
        row.addWidget(self.gd_btn)
        row.addStretch(1)
        v.addLayout(row)
        self.gd_status = self._status_line()
        v.addWidget(self.gd_status)
        if self.conn_ok or (targets.rclone_available() and targets.rclone_remote_configured(self.plan)):
            self.conn_ok = True
            self._set_status(self.gd_status, True, tr("gd_ok"))
        if not targets.rclone_available():
            self.gd_btn.setEnabled(False)
            v.addWidget(Banner("warn", tr("missing_rclone_banner")))
        v.addStretch(1)
        return w

    def _gdrive_signin(self):
        cmd, env = targets.gdrive_auth_command(self.plan)
        proc = QProcess(self)
        penv = QProcessEnvironment.systemEnvironment()
        for k, val in env.items():
            penv.insert(k, val)
        proc.setProcessEnvironment(penv)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.finished.connect(self._gdrive_done)
        self._gd_proc = proc
        self.gd_btn.setEnabled(False)
        self._set_status(self.gd_status, None, tr("gd_waiting"))
        proc.start(cmd[0], cmd[1:])
        # rclone must take the defaults for any question it has, never wait
        # on a terminal that is not there.
        proc.closeWriteChannel()

    def _gdrive_done(self, code: int, _status):
        self.gd_btn.setEnabled(True)
        ok = code == 0 and targets.rclone_remote_configured(self.plan)
        self.conn_ok = ok
        self._set_status(self.gd_status, ok, tr("gd_ok") if ok else tr("gd_fail"))
        self._gd_proc = None

    # ── the backup's own folder (every destination) ──────────────────

    def _suggest_folder(self) -> str:
        if self.attach:
            return ""
        safe = re.sub(r"[^\w .-]", "", self.plan.name, flags=re.UNICODE).strip() or "backup"
        return f"MazeBackup/{safe}"

    def _folder_field(self, v: QVBoxLayout) -> None:
        """One field, the same on every destination: the folder this backup
        is kept in. Each backup has a folder of its own, so backups never
        share a repository; the line under it shows the full location."""
        current = self.plan.target.get("path", "") or self._suggest_folder()
        self.folder_edit = QLineEdit(current)
        self.folder_edit.setPlaceholderText(tr("folder_ph"))
        # old names, still used by tests and the connection helpers
        self.local_path = self.ssh_path = self.nc_path = self.gd_path = self.folder_edit
        v.addSpacing(6)
        v.addWidget(label(tr("folder_title_attach" if self.attach else "folder_title"), "h2"))
        v.addWidget(label(tr("folder_hint_attach" if self.attach else "folder_hint"), "muted", wrap=True))
        v.addWidget(self.folder_edit)
        self.folder_preview = label("", "small", wrap=True)
        self.folder_preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.folder_preview)
        self.folder_edit.textChanged.connect(lambda *_: self._update_folder_preview())
        self._update_folder_preview()

    def _folder(self) -> str:
        """The folder as typed, normalised: no leading/trailing slashes, no
        empty or '..' parts (an absolute path is kept for SSH servers)."""
        raw = self.folder_edit.text().strip()
        absolute = raw.startswith("/") and self.plan.target_type in ("rsyncnet", "sftp")
        parts = [p.strip() for p in raw.replace("\\", "/").split("/") if p.strip() not in ("", ".")]
        if any(p == ".." for p in parts):
            return ""
        joined = "/".join(parts)
        return ("/" + joined) if (absolute and joined) else joined

    def _update_folder_preview(self):
        if not hasattr(self, "folder_preview"):
            return
        folder = self._folder()
        if not folder:
            self.folder_preview.setText("")
            return
        t = dict(self.plan.target, path=folder)
        kind = self.plan.target_type
        if kind == "local" and hasattr(self, "drive_list"):
            items = self.drive_list.selectedItems()
            data = items[0].data(Qt.ItemDataRole.UserRole) if items else None
            if data:
                t.update(data)
        if kind in ("rsyncnet", "sftp"):
            t.update(user=self.ssh_user.text().strip() or "…", host=self.ssh_host.text().strip() or "…")
        if kind == "nextcloud":
            t.update(url=self.nc_url.text().strip() or "…")
        preview = copy.deepcopy(self.plan)
        preview.target = t
        self.folder_preview.setText(tr("folder_preview", where=targets.describe(preview)))

    def _folder_conflict(self) -> str:
        """Name of another backup in Maze Backup that already uses this very
        destination folder ("" if none)."""
        if self.attach:
            return ""
        me = self.plan.target

        def ident(t: dict) -> tuple:
            kind = t.get("type")
            if kind == "local":
                where = t.get("uuid") or t.get("folder", "")
            elif kind in ("rsyncnet", "sftp"):
                where = (t.get("user", ""), t.get("host", "").lower(), int(t.get("port") or 22))
            elif kind == "nextcloud":
                where = (t.get("url", "").rstrip("/").lower(), t.get("user", ""))
            else:
                where = ""
            path = targets._clean_rel(t.get("path", "")) if kind != "sftp" or not str(
                t.get("path", "")).startswith("/") else t.get("path", "").rstrip("/")
            return kind, where, path.lower()

        mine = ident(me)
        for other in self.store.plans:
            if other.id != self.plan.id and not other.restore_only and ident(other.target) == mine:
                return other.name
        return ""

    def _validate_connect(self) -> str:
        kind = self.plan.target_type
        folder = self._folder()
        if not folder:
            return tr("need_folder") if not self.folder_edit.text().strip() else tr("bad_folder")
        if kind == "local":
            items = self.drive_list.selectedItems()
            data = items[0].data(Qt.ItemDataRole.UserRole) if items else None
            if not data:
                return tr("need_drive")
            self.plan.target = {"type": "local", **data, "path": folder}
        else:
            if kind in ("rsyncnet", "sftp"):
                problem = self._read_ssh()
                if problem:
                    return problem
            self.plan.target["path"] = folder
            if not self.conn_ok:
                return tr("need_conn")
        other = self._folder_conflict()
        if other:
            return tr("folder_in_use", name=other)
        return ""

    # ── step 4: encryption ───────────────────────────────────────────

    def _build_encrypt(self) -> QWidget:
        if self.attach:
            w, v = _page(tr("att_pw_head"), tr("att_pw_sub"))
        else:
            w, v = _page(tr("enc_head"), tr("enc_sub"))
        self.mode_new = QRadioButton(tr("enc_mode_new"))
        self.mode_existing = QRadioButton(tr("enc_mode_existing"))
        self.mode_new.setChecked(True)
        v.addWidget(self.mode_new)
        v.addWidget(self.mode_existing)
        if self.attach:
            self.mode_existing.setChecked(True)
            self.mode_new.hide()
            self.mode_existing.hide()
        v.addSpacing(4)
        self.pw1 = PasswordField()
        self.pw2 = PasswordField()
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.addLayout(_field(tr("password"), self.pw1), 0, 0)
        self.pw2_box = QWidget()
        b2 = _field(tr("password_again"), self.pw2)
        b2.setContentsMargins(0, 0, 0, 0)
        self.pw2_box.setLayout(b2)
        grid.addWidget(self.pw2_box, 0, 1)
        v.addLayout(grid)
        self.strength_row = QWidget()
        srow = QHBoxLayout(self.strength_row)
        srow.setContentsMargins(0, 0, 0, 0)
        self.strength = QProgressBar()
        self.strength.setRange(0, 4)
        self.strength.setValue(0)
        self.strength.setObjectName("strength_0")
        self.strength_lbl = label("", "dim")
        srow.addWidget(self.strength, 1)
        srow.addWidget(self.strength_lbl)
        gen = button(tr("generate"), "dice", "flat")
        gen.clicked.connect(self._generate)
        srow.addWidget(gen)
        v.addWidget(self.strength_row)
        self.pw1.textChanged.connect(self._update_strength)
        self.keep_pw = QCheckBox(tr("keep_in_keyring"))
        self.keep_pw.setChecked(secrets.available())
        self.keep_pw.setEnabled(secrets.available())
        v.addWidget(self.keep_pw)
        v.addSpacing(4)
        self.warn_banner = Banner("warn", tr("enc_warning"))
        v.addWidget(self.warn_banner)
        self.confirm = QCheckBox(tr("enc_confirm"))
        v.addWidget(self.confirm)
        self.mode_existing.toggled.connect(self._mode_changed)
        if self.attach:
            self._mode_changed(True)
            self.keep_pw.setText(tr("keep_in_keyring_restore"))
            self.keep_pw.setChecked(False)
        v.addStretch(1)
        return w

    def _mode_changed(self, existing: bool):
        for wdg in (self.pw2_box, self.strength_row, self.warn_banner, self.confirm):
            wdg.setVisible(not existing)

    def _update_strength(self, text: str):
        s = password_strength(text)
        self.strength.setValue(max(s, 1 if text else 0))
        self.strength.setObjectName(f"strength_{s}")
        self.strength.style().unpolish(self.strength)
        self.strength.style().polish(self.strength)
        self.strength_lbl.setText(tr(f"strength_{s}") if text else "")

    def _generate(self):
        pw = generate_password()
        self.pw1.setText(pw)
        self.pw2.setText(pw)
        self.pw1.setEchoMode(QLineEdit.EchoMode.Normal)
        self.pw2.setEchoMode(QLineEdit.EchoMode.Normal)

    def _validate_encrypt(self) -> str:
        if self.mode_existing.isChecked():
            return "" if self.pw1.text() else tr("pw_short")
        if len(self.pw1.text()) < 10:
            return tr("pw_short")
        if self.pw1.text() != self.pw2.text():
            return tr("pw_mismatch")
        if not self.confirm.isChecked():
            return tr("pw_confirm_needed")
        return ""

    # ── step 5: schedule ─────────────────────────────────────────────

    def _build_schedule(self) -> QWidget:
        w, v = _page(tr("sch_head"), tr("sch_sub"))
        self.sched_editor = ScheduleEditor(self.plan.schedule, self.plan.target_type == "local")
        v.addWidget(self.sched_editor)
        v.addSpacing(16)
        v.addWidget(label(tr("keep_title"), "h2"))
        v.addWidget(label(tr("keep_sub"), "muted", wrap=True))
        self.ret_editor = RetentionEditor(self.plan.retention)
        v.addWidget(self.ret_editor)
        if not self.editing:
            v.addSpacing(16)
            self.first_now = QCheckBox(tr("first_backup_now"))
            self.first_now.setChecked(True)
            v.addWidget(self.first_now)
        v.addStretch(1)
        return w

    def _validate_schedule(self) -> str:
        self.plan.schedule = self.sched_editor.value()
        self.plan.retention = self.ret_editor.value()
        return ""

    # ── finishing ────────────────────────────────────────────────────

    def _finish(self):
        plan = self.plan
        if self.editing:
            self.store.upsert(plan)
            schedule.apply(plan)
            self.result_plan = plan
            self.accept()
            return

        if self.attach and not plan.name:
            plan.name = attached_name(plan)
        password = self.pw1.text()
        existing = self.mode_existing.isChecked()
        keep = self.keep_pw.isChecked()
        plan.password_saved = keep
        store_settings = self.store.settings
        self._set_busy(True, tr("working_connect"))

        def job(emit):
            ctx = engine.Context(plan, password, store_settings)
            state = engine.probe(ctx)
            if existing:
                if state != "ok":
                    raise engine.BackupError(state if state != "no-repo" else "not-found")
            else:
                if state in ("ok", "wrong-password"):
                    # a backup already lives in this folder: a new backup gets
                    # a folder of its own instead of quietly joining it
                    raise engine.BackupError("exists-here")
                if state == "no-repo":
                    emit({"phase": "init"})
                    engine.init(ctx)
                elif state != "ok":
                    raise engine.BackupError(state)
            return True

        def done(_r):
            if keep:
                secrets.store(plan.id, "repo", password, f"Maze Backup — {plan.name}")
            else:
                secrets.remember_for_session(plan.id, password)
            self.store.upsert(plan)
            schedule.apply(plan)
            self.result_plan = plan
            self.start_first = getattr(self, "first_now", None) is not None and self.first_now.isChecked()
            self._set_busy(False)
            self.accept()

        def failed(code, detail):
            self._set_busy(False)
            from .i18n import error_text
            if code == "exists-here":
                self._show(self.step_keys.index("connect"))
                self.err.setStyleSheet(f"color: {color('danger')};")
                self.err.setText(tr("wiz_exists_here"))
            elif code == "not-found":
                self.err.setText(tr("wiz_not_found"))
            else:
                msg = error_text(code)
                if detail and code == "failed":
                    msg += f" — {detail.strip().splitlines()[-1][:160]}"
                self.err.setText(msg)

        def on_event(e):
            if e.get("phase") == "init":
                self.err.setText(tr("working_init"))

        workers.start(job, done, failed, on_event, parent=self)

    def reject(self):
        if self._gd_proc is not None:
            self._gd_proc.kill()
        # Clean up what a cancelled new plan left behind.
        if not self.editing and self.result_plan is None:
            if self.plan.target_type in ("nextcloud", "gdrive"):
                targets.remove_rclone_remote(self.plan)
                secrets.clear(self.plan.id, "nextcloud")
            key = targets.ssh_key_path(self.plan.id)
            if not self.conn_ok:
                for p in (key, key.with_suffix(".pub"), targets.known_hosts_path(self.plan.id)):
                    p.unlink(missing_ok=True)
        super().reject()


def attached_name(plan: Plan) -> str:
    """A readable default name for a connected backup (renamable later)."""
    t = plan.target
    kind = plan.target_type
    if kind == "local":
        lbl = t.get("label") or t.get("folder") or "USB"
        return Path(lbl).name or lbl if lbl.startswith("/") else lbl
    if kind == "rsyncnet":
        return f"rsync.net · {t.get('user', '')}"
    if kind == "sftp":
        return t.get("host", "SFTP")
    if kind == "nextcloud":
        return "Nextcloud"
    if kind == "gdrive":
        return "Google Drive"
    return kind


class PasswordPrompt(GlassDialog):
    def __init__(self, plan: Plan, parent=None):
        super().__init__(tr("pw_prompt_title"), parent)
        self.setMinimumWidth(460)
        v = QVBoxLayout(self.body)
        v.setContentsMargins(24, 4, 24, 20)
        v.setSpacing(12)
        v.addWidget(label(tr("pw_prompt_text", name=plan.name), "muted", wrap=True))
        self.pw = PasswordField()
        v.addWidget(self.pw)
        self.keep = QCheckBox(tr("save_password"))
        self.keep.setEnabled(secrets.available())
        v.addWidget(self.keep)
        row = QHBoxLayout()
        row.addStretch(1)
        c = button(tr("cancel"), name="flat")
        c.clicked.connect(self.reject)
        ok = button(tr("next"), name="primary")
        ok.clicked.connect(lambda: self.accept() if self.pw.text() else None)
        ok.setDefault(True)
        row.addWidget(c)
        row.addWidget(ok)
        v.addLayout(row)
        QTimer.singleShot(0, self.pw.setFocus)

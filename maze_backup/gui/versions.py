"""Versions: every snapshot of a backup, its files, and the two ways to get
them back — restore (download and decrypt into a folder) or open the backup
as a read-only folder that is decrypted on this computer as files are read.

Used for both kinds of entry: backups made from this computer and backups
only connected to restore from (for example on a new machine)."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QButtonGroup, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
                             QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar,
                             QRadioButton, QSplitter, QStackedWidget, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from .. import engine, paths, secrets
from ..config import Plan, Store
from . import icons, workers
from .i18n import error_text, month_name, size, tr, weekday_name, when
from .theme import color
from .chrome import GlassDialog, confirm
from .widgets import ElidedLabel, Note, button, hline, label, row

PATH_ROLE = Qt.ItemDataRole.UserRole
LOADED_ROLE = Qt.ItemDataRole.UserRole + 1
SEARCH_LIMIT = 500

# Backups opened as folders in this session: plan id → (process, mountpoint).
MOUNTS: dict[str, tuple[QProcess, str]] = {}


def unmount_all() -> None:
    for pid in list(MOUNTS):
        proc, mp = MOUNTS.pop(pid)
        engine.unmount(mp)
        proc.waitForFinished(3000)
        if proc.state() != QProcess.ProcessState.NotRunning:
            proc.kill()


def snap_ts(snap: dict) -> float:
    t = snap.get("time", "")
    try:
        base, _, rest = t.partition(".")
        tz = ""
        for sep in ("+", "-", "Z"):
            if sep in rest:
                tz = rest[rest.index(sep):]
                break
        if not rest and ("+" in base[19:] or base.endswith("Z")):
            base, tz = base[:19], base[19:]
        tz = "+00:00" if tz == "Z" else tz
        return datetime.fromisoformat(base + tz).timestamp()
    except ValueError:
        return 0.0


def _day_group(ts: float) -> str:
    d = datetime.fromtimestamp(ts).date()
    today = datetime.now().date()
    delta = (today - d).days
    if delta == 0:
        return tr("today")
    if delta == 1:
        return tr("yesterday")
    if delta < 7:
        return tr("this_week")
    if d.year == today.year:
        return f"{month_name(d.month)}"
    return str(d.year)


class VersionRow(QWidget):
    def __init__(self, snap: dict, latest: bool = False):
        super().__init__()
        ts = snap_ts(snap)
        dt = datetime.fromtimestamp(ts)
        days = (datetime.now().date() - dt.date()).days
        # The group heading already says Today / Yesterday / This week, so
        # those rows show the time; older rows show the date as well.
        if days < 7:
            day = dt.strftime("%H:%M") if days < 2 else f"{weekday_name(dt.weekday())} {dt.strftime('%H:%M')}"
        else:
            day = f"{dt.day} {month_name(dt.month)} · {dt.strftime('%H:%M')}"
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(day, "plan_row_name"))
        top.addStretch(1)
        if latest:
            top.addWidget(label(tr("latest"), "small"))
        v.addLayout(top)
        summ = snap.get("summary") or {}
        if summ.get("total_files_processed"):
            sub = tr("rs_files_count", n=f"{summ['total_files_processed']:,}".replace(",", "."),
                     size=size(summ.get("total_bytes_processed")))
        else:
            sub = snap.get("hostname", "")
        v.addWidget(label(sub, "plan_row_sub"))
        for w in self.findChildren(QWidget):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class RestoreDialog(GlassDialog):
    """Where to put the files, then the restore with its progress."""

    def __init__(self, plan: Plan, ctx: engine.Context, snap: dict, includes: list[str], parent=None):
        super().__init__(tr("restore"), parent)
        self.plan, self.ctx, self.snap, self.includes = plan, ctx, snap, includes
        self.setMinimumWidth(540)
        v = QVBoxLayout(self.body)
        v.setContentsMargins(24, 4, 24, 20)
        v.setSpacing(14)
        what = tr("rs_what_all") if not includes else tr("rs_what_some", n=len(includes))
        v.addWidget(label(tr("rs_what", what=what, when=when(snap_ts(snap))), "muted", wrap=True))

        self.to_new = QRadioButton(tr("rs_to_new"))
        self.to_orig = QRadioButton(tr("rs_to_orig"))
        g = QButtonGroup(self)
        g.addButton(self.to_new)
        g.addButton(self.to_orig)
        self.to_new.setChecked(True)
        v.addWidget(self.to_new)
        self.dest = QLineEdit("~/" + tr("rs_default_dir"))
        pick = button(tr("choose"), name="flat")
        pick.clicked.connect(self._pick)
        dest_row = row(self.dest, pick, stretch_at=0)
        dest_row.setContentsMargins(26, 0, 0, 0)
        v.addLayout(dest_row)
        v.addWidget(self.to_orig)
        orig_hint = label(tr("rs_orig_hint"), "dim", wrap=True)
        orig_hint.setContentsMargins(26, 0, 0, 0)
        v.addWidget(orig_hint)
        self.to_new.toggled.connect(lambda on: (self.dest.setEnabled(on), pick.setEnabled(on)))

        self.progress = QProgressBar()
        self.progress.hide()
        v.addWidget(self.progress)
        self.status = label("", "small", wrap=True)
        v.addWidget(self.status)

        v.addSpacing(4)
        self.cancel_btn = button(tr("cancel"), name="flat")
        self.cancel_btn.clicked.connect(self.reject)
        self.open_btn = button(tr("rs_open"), "folder")
        self.open_btn.hide()
        self.go_btn = button(tr("restore"), name="primary")
        self.go_btn.setDefault(True)
        self.go_btn.clicked.connect(self._go)
        v.addLayout(row(None, self.cancel_btn, self.open_btn, self.go_btn))
        self.target = ""

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, tr("rs_to_new"), os.path.expanduser(self.dest.text()))
        if d:
            home = str(Path.home())
            self.dest.setText("~" + d[len(home):] if d.startswith(home) else d)

    def _go(self):
        if self.go_btn.text() == tr("close"):
            self.accept()
            return
        if self.to_orig.isChecked():
            if not confirm(self, tr("restore"), tr("rs_orig_confirm", when=when(snap_ts(self.snap))),
                           tr("restore"), tr("cancel"), destructive=True):
                return
            self.target = "/"
        else:
            stamp = datetime.fromtimestamp(snap_ts(self.snap) or time.time()).strftime("%Y-%m-%d %H.%M")
            base = Path(os.path.expanduser(self.dest.text().strip() or "~/" + tr("rs_default_dir")))
            self.target = str(base / f"{self.plan.name.replace('/', '-')} {stamp}")
            Path(self.target).mkdir(parents=True, exist_ok=True)
        for w in (self.to_new, self.to_orig, self.dest, self.go_btn):
            w.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.status.setStyleSheet("")
        self.status.setText(tr("rs_working"))
        self.fit()
        started = time.time()
        plan, ctx, snap, target = self.plan, self.ctx, self.snap, self.target

        def ev(e):
            if e.get("type") == "progress" and e.get("percent_done") is not None:
                self.progress.setRange(0, 1000)
                self.progress.setValue(int(float(e["percent_done"]) * 1000))
                self.status.setText(tr("progress_line", pct=int(float(e["percent_done"]) * 100),
                                       done=size(e.get("bytes_restored", 0)),
                                       total=size(e.get("total_bytes", 0))))

        def done(summary):
            n = summary.get("files_restored") or summary.get("total_files") or 0
            engine.record({"plan": plan.id, "name": plan.name, "kind": "restore", "ok": True,
                           "trigger": "manual", "duration": round(time.time() - started, 1),
                           "summary": {"files_restored": n,
                                       "bytes_restored": summary.get("bytes_restored"),
                                       "target": target}})
            self.progress.setRange(0, 1)
            self.progress.setValue(1)
            self.status.setStyleSheet(f"color: {color('ok')};")
            self.status.setText(tr("rs_done", n=n, path=target))
            self.go_btn.setText(tr("close"))
            self.go_btn.setEnabled(True)
            self.cancel_btn.hide()
            if target != "/":
                self.open_btn.show()
                self.open_btn.clicked.connect(lambda: _xdg_open(target))
            self.fit()

        def failed(code, detail):
            engine.record({"plan": plan.id, "name": plan.name, "kind": "restore", "ok": False,
                           "error": code, "detail": detail, "trigger": "manual"})
            self.progress.hide()
            self.status.setStyleSheet(f"color: {color('danger')};")
            self.status.setText(error_text(code))
            for w in (self.to_new, self.to_orig, self.dest, self.go_btn):
                w.setEnabled(True)
            self.fit()

        workers.start(lambda emit: engine.restore(ctx, snap["id"], target, self.includes, emit),
                      done, failed, ev, parent=self, cancel=ctx.stop)


def _xdg_open(path: str) -> None:
    try:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


class VersionsView(QWidget):
    need_password = pyqtSignal(str)

    def __init__(self, store: Store, plan: Plan):
        super().__init__()
        self.setObjectName("page")
        self.store, self.plan = store, plan
        self.snaps: list[dict] = []
        self.children_of: dict[str, list[dict]] = {}
        self.all_nodes: list[dict] = []
        self.loaded = False
        self._ctx: engine.Context | None = None

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)

        # versions
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 16, 12, 12)
        lv.setSpacing(8)
        self.refresh_btn = button("", "refresh", "flat")
        self.refresh_btn.setToolTip(tr("refresh"))
        self.refresh_btn.setFixedWidth(34)
        self.refresh_btn.clicked.connect(self.load)
        self.count_lbl = label("", "small")
        lv.addLayout(row(self.count_lbl, None, self.refresh_btn))
        self.list = QListWidget()
        self.list.setObjectName("versions")
        self.list.currentRowChanged.connect(self._snap_selected)
        self.list_msg = label("", "muted", wrap=True)
        self.list_msg.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.list_msg.setContentsMargins(4, 8, 4, 0)
        # locked: the password is not in the keyring and was not given yet
        self.locked = QWidget()
        lk = QVBoxLayout(self.locked)
        lk.setContentsMargins(4, 8, 4, 0)
        lk.setSpacing(12)
        lk.addWidget(label(tr("locked_text"), "muted", wrap=True))
        unlock = button(tr("unlock"), "lock")
        unlock.clicked.connect(self.load)
        lk.addLayout(row(unlock, None))
        lk.addStretch(1)
        self.left_stack = QStackedWidget()
        self.left_stack.addWidget(self.list_msg)
        self.left_stack.addWidget(self.list)
        self.left_stack.addWidget(self.locked)
        lv.addWidget(self.left_stack, 1)
        left.setMinimumWidth(240)
        split.addWidget(left)

        # files
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(16, 16, 0, 12)
        rv.setSpacing(8)
        self.files_title = ElidedLabel(tr("rs_files"), "h2", Qt.TextElideMode.ElideRight)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("rs_search"))
        self.search.addAction(icons.icon("search", color("text_dim"), 16),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(self._search)
        rv.addLayout(row(self.files_title, self.search, stretch_at=0))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([tr("col_name"), tr("col_size"), tr("col_modified")])
        self.tree.setUniformRowHeights(True)
        self.tree.setIndentation(18)
        hh = self.tree.header()
        hh.setStretchLastSection(False)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.tree.itemExpanded.connect(self._expand)
        self.tree.itemChanged.connect(lambda *_: self._update_actions())
        self.tree_msg = label(tr("rs_pick"), "muted", wrap=True)
        self.tree_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.right_stack = QStackedWidget()
        self.right_stack.addWidget(self.tree_msg)
        self.right_stack.addWidget(self.tree)
        rv.addWidget(self.right_stack, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([280, 760])
        v.addWidget(split, 1)

        # action bar
        v.addWidget(hline())
        bar = QWidget()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(0, 12, 0, 0)
        bl.setSpacing(8)
        self.sel_lbl = label("", "small")
        self.err_lbl = label("", "small", wrap=True)
        self.err_lbl.setStyleSheet(f"color: {color('danger')};")
        self.mount_btn = button(tr("open_folder"), "folder")
        self.mount_btn.setToolTip(tr("open_folder_tip"))
        self.mount_btn.clicked.connect(self._toggle_mount)
        self.mount_btn.setVisible(engine.mount_available())
        self.restore_btn = button(tr("rs_restore_all"), "restore", "primary")
        self.restore_btn.clicked.connect(self._restore)
        bl.addWidget(self.sel_lbl)
        bl.addWidget(self.err_lbl, 1)
        bl.addWidget(self.mount_btn)
        bl.addWidget(self.restore_btn)
        v.addWidget(bar)
        self._set_msg(tr("rs_press_load"))
        self._update_actions()

    # ── loading ──────────────────────────────────────────────────────

    def _password(self) -> str | None:
        pw = secrets.repo_password(self.plan.id)
        if pw is None:
            self.need_password.emit(self.plan.id)
            pw = secrets.repo_password(self.plan.id)
        return pw

    def _set_msg(self, text: str):
        self.list_msg.setText(text)
        self.left_stack.setCurrentWidget(self.list_msg)

    def ensure_loaded(self):
        """Load when the tab is shown — but never pop a password prompt just
        for opening a page: without a known password, offer to unlock."""
        if self.loaded:
            return
        if secrets.repo_password(self.plan.id) is None:
            self.left_stack.setCurrentWidget(self.locked)
            self.tree_msg.setText(tr("locked_files"))
            self.right_stack.setCurrentWidget(self.tree_msg)
            return
        self.load()

    def load(self):
        pw = self._password()
        if pw is None:
            self.left_stack.setCurrentWidget(self.locked)
            return
        self.loaded = True
        self._ctx = engine.Context(self.plan, pw, self.store.settings)
        self.list.clear()
        self.tree.clear()
        self.right_stack.setCurrentWidget(self.tree_msg)
        self.err_lbl.setText("")
        self._set_msg(tr("rs_loading"))
        self.refresh_btn.setEnabled(False)
        ctx = self._ctx

        def done(snaps):
            self.refresh_btn.setEnabled(True)
            self.snaps = snaps
            self.list.clear()
            if not snaps:
                self._set_msg(tr("rs_no_snap"))
                return
            group = None
            self.count_lbl.setText(tr("n_versions", n=len(snaps)))
            for i, s in enumerate(snaps):
                g = _day_group(snap_ts(s))
                if g != group:
                    group = g
                    head = QListWidgetItem(g)
                    head.setFlags(Qt.ItemFlag.NoItemFlags)
                    head.setForeground(self.palette().placeholderText())
                    head.setSizeHint(QSize(0, 30))
                    self.list.addItem(head)
                it = QListWidgetItem()
                it.setData(PATH_ROLE, s["id"])
                w = VersionRow(s, latest=(i == 0))
                it.setSizeHint(w.sizeHint())
                self.list.addItem(it)
                self.list.setItemWidget(it, w)
            self.left_stack.setCurrentWidget(self.list)
            first = next(i for i in range(self.list.count()) if self.list.item(i).data(PATH_ROLE))
            self.list.setCurrentRow(first)

        def failed(code, detail):
            self.refresh_btn.setEnabled(True)
            self.loaded = False
            self._set_msg(error_text(code))

        workers.start(lambda _e: engine.snapshots(ctx), done, failed, parent=self, cancel=ctx.stop)

    def _current_snap(self) -> dict | None:
        it = self.list.currentItem()
        sid = it.data(PATH_ROLE) if it else None
        return next((s for s in self.snaps if s["id"] == sid), None)

    def _snap_selected(self, _row: int):
        snap = self._current_snap()
        self.tree.clear()
        self.search.clear()
        self._update_actions()
        if not snap or not self._ctx:
            return
        self.files_title.setText(tr("rs_files_of", when=when(snap_ts(snap))))
        self.tree_msg.setText(tr("rs_loading_files"))
        self.right_stack.setCurrentWidget(self.tree_msg)
        ctx, sid = self._ctx, snap["id"]

        def job(_e):
            nodes: list[dict] = []
            engine.list_files(ctx, sid, nodes.append)
            return nodes

        def done(nodes):
            cur = self._current_snap()
            if not cur or cur["id"] != sid:
                return
            self.children_of = {}
            self.all_nodes = nodes
            for n in nodes:
                parent = os.path.dirname(n.get("path", "")) or "/"
                self.children_of.setdefault(parent, []).append(n)
            self.tree.blockSignals(True)
            self._populate(None, self._roots())
            self.tree.blockSignals(False)
            # open the first levels now that itemExpanded can load children
            if self.tree.topLevelItemCount() <= 3:
                for i in range(self.tree.topLevelItemCount()):
                    self.tree.topLevelItem(i).setExpanded(True)
            self.right_stack.setCurrentWidget(self.tree)
            self._update_actions()

        def failed(code, _d):
            self.tree_msg.setText(error_text(code))

        workers.start(job, done, failed, parent=self, cancel=ctx.stop)

    # ── tree ─────────────────────────────────────────────────────────

    def _roots(self) -> list[dict]:
        """Skip the chain of single folders (/ → home → user) so the tree
        starts at what was backed up."""
        path = "/"
        while True:
            kids = self.children_of.get(path, [])
            if len(kids) == 1 and kids[0].get("type") == "dir":
                path = kids[0]["path"]
                continue
            if path == "/":
                return kids
            return [n for n in self.all_nodes if n.get("path") == path] or kids

    def _item(self, n: dict, state: Qt.CheckState) -> QTreeWidgetItem:
        is_dir = n.get("type") == "dir"
        mtime = n.get("mtime", "")[:16].replace("T", " ")
        it = QTreeWidgetItem([n.get("name") or n.get("path", ""), "" if is_dir else size(n.get("size")), mtime])
        it.setIcon(0, icons.icon("folder" if is_dir else "file",
                                 color("accent") if is_dir else color("text_mid"), 16))
        it.setData(0, PATH_ROLE, n.get("path"))
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable |
                    (Qt.ItemFlag.ItemIsAutoTristate if is_dir else Qt.ItemFlag.NoItemFlags))
        it.setCheckState(0, state)
        dim = self.palette().placeholderText()
        it.setForeground(1, dim)
        it.setForeground(2, dim)
        if is_dir and self.children_of.get(n.get("path")):
            it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        return it

    def _populate(self, parent: QTreeWidgetItem | None, nodes: list[dict]):
        state = parent.checkState(0) if parent else Qt.CheckState.Unchecked
        if state == Qt.CheckState.PartiallyChecked:
            state = Qt.CheckState.Unchecked
        nodes = sorted(nodes, key=lambda n: (n.get("type") != "dir", (n.get("name") or "").lower()))
        items = [self._item(n, state) for n in nodes]
        if parent is None:
            self.tree.addTopLevelItems(items)
        else:
            parent.addChildren(items)
            parent.setData(0, LOADED_ROLE, True)

    def _expand(self, item: QTreeWidgetItem):
        if item.data(0, LOADED_ROLE):
            return
        self.tree.blockSignals(True)
        self._populate(item, self.children_of.get(item.data(0, PATH_ROLE), []))
        self.tree.blockSignals(False)

    def _search(self, text: str):
        text = text.strip().lower()
        self.tree.blockSignals(True)
        self.tree.clear()
        if not text:
            if self.children_of:
                self._populate(None, self._roots())
        else:
            hits = [n for n in self.all_nodes if text in (n.get("name") or "").lower()][:SEARCH_LIMIT]
            for n in hits:
                it = self._item({**n, "name": n.get("path")}, Qt.CheckState.Unchecked)
                it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicator)
                self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        self._update_actions()

    def _checked(self) -> list[str]:
        out: list[str] = []

        def walk(it: QTreeWidgetItem):
            st = it.checkState(0)
            if st == Qt.CheckState.Checked:
                out.append(it.data(0, PATH_ROLE))
            elif st == Qt.CheckState.PartiallyChecked:
                for i in range(it.childCount()):
                    walk(it.child(i))

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))
        return [p for p in out if p]

    def _update_actions(self):
        snap = self._current_snap()
        picked = self._checked() if snap else []
        self.restore_btn.setEnabled(bool(snap))
        self.restore_btn.setText(tr("rs_restore_some", n=len(picked)) if picked else tr("rs_restore_all"))
        self.sel_lbl.setText(tr("rs_selected", n=len(picked)) if picked else "")
        mounted = self.plan.id in MOUNTS
        self.mount_btn.setText(tr("close_folder") if mounted else tr("open_folder"))
        self.mount_btn.setEnabled(bool(self.snaps) or mounted)

    # ── getting files back ───────────────────────────────────────────

    def _restore(self):
        snap = self._current_snap()
        if not snap or not self._ctx:
            return
        RestoreDialog(self.plan, self._ctx, snap, self._checked(), self).exec()

    def _toggle_mount(self):
        pid = self.plan.id
        if pid in MOUNTS:
            proc, mp = MOUNTS.pop(pid)
            engine.unmount(mp)
            proc.waitForFinished(3000)
            self._update_actions()
            return
        if not self._ctx:
            return
        mp = str(paths.CACHE_DIR / "open" / self.plan.name.replace("/", "-"))
        if os.path.ismount(mp):
            engine.unmount(mp)
        try:
            cmd, env = engine.mount_command(self._ctx, mp)
        except (engine.BackupError, OSError) as e:
            self.err_lbl.setText(error_text(getattr(e, "code", "failed")))
            return
        # No parent: the process is tracked in MOUNTS and must outlive this
        # page if it is deleted while the backup is open as a folder.
        proc = QProcess()
        penv = QProcessEnvironment()
        for k, val in env.items():
            penv.insert(k, val)
        proc.setProcessEnvironment(penv)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        MOUNTS[pid] = (proc, mp)
        self.mount_btn.setEnabled(False)
        self.mount_btn.setText(tr("opening_folder"))
        proc.finished.connect(workers._guarded(self, lambda *_: self._mount_ended(pid, proc)))
        proc.start(cmd[0], cmd[1:])
        snap = self._current_snap()
        self._wait_mount(mp, snap, time.time())

    def shutdown(self):
        """The backup is being removed: stop its work, close its folder."""
        if self._ctx:
            self._ctx.stop()
        if self.plan.id in MOUNTS:
            proc, mp = MOUNTS.pop(self.plan.id)
            engine.unmount(mp)
            proc.waitForFinished(3000)
            if proc.state() != QProcess.ProcessState.NotRunning:
                proc.kill()

    def _wait_mount(self, mp: str, snap: dict | None, started: float):
        if sip.isdeleted(self) or self.plan.id not in MOUNTS:
            return
        # restic's layout: snapshots/<time>/…, snapshots/latest, ids/<id>/…
        # The chosen version is opened by its id, which cannot be confused
        # by time zones or two versions in the same minute.
        root = Path(mp)
        if os.path.ismount(mp) and (root / "snapshots").is_dir():
            target = root / "snapshots"
            if snap and (root / "ids" / snap.get("short_id", "")).is_dir():
                target = root / "ids" / snap["short_id"]
            _xdg_open(str(target))
            self._update_actions()
            return
        if time.time() - started > 60:
            proc, _ = MOUNTS.pop(self.plan.id, (None, None))
            if proc:
                proc.kill()
            self.err_lbl.setText(tr("open_folder_failed"))
            self._update_actions()
            return
        QTimer.singleShot(300, lambda: self._wait_mount(mp, snap, started))

    def _mount_ended(self, pid: str, proc: QProcess):
        if pid in MOUNTS and MOUNTS[pid][0] is proc:
            out = bytes(proc.readAll()).decode(errors="replace")
            MOUNTS.pop(pid, None)
            if proc.exitCode() != 0 and out.strip():
                self.err_lbl.setText(error_text(engine.classify(out)))
        self._update_actions()

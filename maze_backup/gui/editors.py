"""Editors shared by the new-backup wizard and a backup's Settings tab."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QTime, pyqtSignal
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QGridLayout,
                             QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QRadioButton,
                             QSpinBox, QTimeEdit, QVBoxLayout, QWidget)

from ..config import Retention, Schedule
from . import icons
from .i18n import tr, weekday_name
from .theme import color
from .widgets import button, label, row


class ScheduleEditor(QWidget):
    """Manual / hourly / daily at HH:MM / weekly on DAY at HH:MM, with the
    time controls in one aligned column."""

    changed = pyqtSignal()

    def __init__(self, sched: Schedule, local_disk: bool):
        super().__init__()
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)
        g.setColumnMinimumWidth(0, 200)
        self.group = QButtonGroup(self)
        self.radios: dict[str, QRadioButton] = {}
        for r, mode in enumerate(("manual", "hourly", "daily", "weekly")):
            rb = QRadioButton(tr(f"sch_{mode}"))
            self.group.addButton(rb)
            self.radios[mode] = rb
            g.addWidget(rb, r, 0)
            rb.toggled.connect(self._sync)
        self.day = QComboBox()
        for i in range(7):
            self.day.addItem(weekday_name(i))
        self.day.setCurrentIndex(sched.weekday % 7)
        self.day.setFixedWidth(150)
        self.time_daily = QTimeEdit(QTime.fromString(sched.time, "HH:mm"))
        self.time_weekly = QTimeEdit(QTime.fromString(sched.time, "HH:mm"))
        for t in (self.time_daily, self.time_weekly):
            t.setDisplayFormat("HH:mm")
            t.setFixedWidth(96)
            t.timeChanged.connect(lambda *_: self.changed.emit())
        self.day.currentIndexChanged.connect(lambda *_: self.changed.emit())
        g.addLayout(row(label(tr("at_time"), "small"), self.time_daily, None), 2, 1)
        g.addLayout(row(self.day, label(tr("at_time"), "small"), self.time_weekly, None), 3, 1)
        g.setColumnStretch(1, 1)
        v = QVBoxLayout()
        v.setSpacing(6)
        v.setContentsMargins(0, 8, 0, 0)
        self.on_connect = QCheckBox(tr("sch_on_connect"))
        self.on_connect.setChecked(sched.on_connect)
        self.on_connect.setVisible(local_disk)
        self.ac_only = QCheckBox(tr("sch_ac_only"))
        self.ac_only.setChecked(sched.on_ac_only)
        for c in (self.on_connect, self.ac_only):
            c.toggled.connect(lambda *_: self.changed.emit())
            v.addWidget(c)
        g.addLayout(v, 4, 0, 1, 2)
        self.radios.get(sched.mode, self.radios["daily"]).setChecked(True)
        self._sync()

    def set_local_disk(self, local: bool):
        self.on_connect.setVisible(local)

    def _sync(self, *_):
        mode = self.mode()
        self.time_daily.setEnabled(mode == "daily")
        self.day.setEnabled(mode == "weekly")
        self.time_weekly.setEnabled(mode == "weekly")
        self.ac_only.setEnabled(mode != "manual")
        self.changed.emit()

    def mode(self) -> str:
        return next((m for m, rb in self.radios.items() if rb.isChecked()), "daily")

    def value(self) -> Schedule:
        mode = self.mode()
        t = self.time_weekly.time() if mode == "weekly" else self.time_daily.time()
        return Schedule(mode=mode, time=t.toString("HH:mm"), weekday=self.day.currentIndex(),
                        on_connect=self.on_connect.isChecked() and self.on_connect.isVisible(),
                        on_ac_only=self.ac_only.isChecked())


class RetentionEditor(QWidget):
    changed = pyqtSignal()

    def __init__(self, ret: Retention):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        h = QHBoxLayout()
        h.setSpacing(20)
        self.spins: dict[str, QSpinBox] = {}
        for key, val in (("daily", ret.daily), ("weekly", ret.weekly), ("monthly", ret.monthly),
                         ("yearly", ret.yearly)):
            sp = QSpinBox()
            sp.setRange(0, 999)
            sp.setValue(val)
            sp.setFixedWidth(84)
            sp.valueChanged.connect(lambda *_: self.changed.emit())
            self.spins[key] = sp
            h.addLayout(row(sp, label(tr(f"keep_{key}"), "small")))
        h.addStretch(1)
        v.addLayout(h)
        self.forever = QCheckBox(tr("keep_forever"))
        self.forever.setChecked(ret.is_unlimited())
        self.forever.toggled.connect(self._sync)
        v.addWidget(self.forever)
        self._sync()

    def _sync(self, *_):
        for sp in self.spins.values():
            sp.setEnabled(not self.forever.isChecked())
        self.changed.emit()

    def value(self) -> Retention:
        if self.forever.isChecked():
            return Retention(0, 0, 0, 0)
        r = Retention(*(self.spins[k].value() for k in ("daily", "weekly", "monthly", "yearly")))
        return r


class FolderList(QWidget):
    """The folders a backup includes: a list with Add and Remove."""

    changed = pyqtSignal()

    def __init__(self, folders: list[str]):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.list = QListWidget()
        self.list.setObjectName("plain")
        self.list.setMinimumHeight(120)
        self.list.setMaximumHeight(200)
        for f in folders:
            self._add_item(f)
        v.addWidget(self.list)
        add = button(tr("add_folder"), "plus")
        add.clicked.connect(self._add)
        rm = button(tr("remove"), name="flat")
        rm.clicked.connect(self._remove)
        v.addLayout(row(add, rm, None))

    def _add_item(self, path: str):
        self.list.addItem(QListWidgetItem(icons.icon("folder", color("text_mid"), 16), path))

    def _add(self):
        d = QFileDialog.getExistingDirectory(self, tr("add_folder"), str(Path.home()))
        if d:
            home = str(Path.home())
            self._add_item("~" + d[len(home):] if d.startswith(home) else d)
            self.changed.emit()

    def _remove(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self.changed.emit()

    def value(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]


class FilterEditor(QWidget):
    """What is left out of a backup: hidden items (with exceptions),
    caches, large files and custom patterns."""

    changed = pyqtSignal()

    def __init__(self, plan):
        super().__init__()
        from ..config import HIDDEN_CHOICES
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        self.skip_hidden = QCheckBox(tr("skip_hidden"))
        self.skip_hidden.setChecked(plan.skip_hidden)
        v.addWidget(self.skip_hidden)
        hint = label(tr("skip_hidden_hint"), "small", wrap=True)
        hint.setContentsMargins(26, 0, 0, 0)
        v.addWidget(hint)

        self.keep_box = QWidget()
        kb = QVBoxLayout(self.keep_box)
        kb.setContentsMargins(26, 4, 0, 4)
        kb.setSpacing(8)
        kb.addWidget(label(tr("keep_anyway"), "field_label"))
        self.keep_grid = QGridLayout()
        self.keep_grid.setHorizontalSpacing(24)
        self.keep_grid.setVerticalSpacing(6)
        kb.addLayout(self.keep_grid)
        self.keep_checks: dict[str, QCheckBox] = {}
        names = list(HIDDEN_CHOICES) + [k for k in plan.hidden_keep if k not in HIDDEN_CHOICES]
        for name in names:
            self._add_keep(name, name in plan.hidden_keep)
        self.other = QLineEdit()
        self.other.setPlaceholderText(tr("add_hidden_ph"))
        self.other.setFixedWidth(220)
        add = button(tr("add_hidden"), "plus", "flat")
        add.clicked.connect(self._add_other)
        self.other.returnPressed.connect(self._add_other)
        kb.addLayout(row(self.other, add, None))
        self.keep_err = label("", "small")
        kb.addWidget(self.keep_err)
        v.addWidget(self.keep_box)
        self.skip_hidden.toggled.connect(self._sync)

        v.addSpacing(4)
        self.skip_caches = QCheckBox(tr("skip_caches"))
        self.skip_caches.setChecked(plan.skip_caches)
        v.addWidget(self.skip_caches)
        h2 = label(tr("skip_caches_hint"), "small", wrap=True)
        h2.setContentsMargins(26, 0, 0, 0)
        v.addWidget(h2)

        v.addSpacing(4)
        self.max_mb = QSpinBox()
        self.max_mb.setRange(0, 1_000_000)
        self.max_mb.setSingleStep(100)
        self.max_mb.setSuffix(" MB")
        self.max_mb.setSpecialValueText(tr("max_size_none"))
        self.max_mb.setValue(plan.max_file_mb)
        self.max_mb.setFixedWidth(150)
        v.addLayout(row(label(tr("max_size"), "body"), self.max_mb, None, spacing=12))

        v.addSpacing(4)
        from PyQt6.QtWidgets import QPlainTextEdit
        self.excl = QPlainTextEdit("\n".join(plan.excludes))
        self.excl.setPlaceholderText(tr("excludes_ph"))
        self.excl.setFixedHeight(84)
        v.addWidget(label(tr("excludes"), "field_label"))
        v.addWidget(self.excl)
        v.addWidget(label(tr("excludes_hint"), "small", wrap=True))

        for w in (self.skip_hidden, self.skip_caches):
            w.toggled.connect(lambda *_: self.changed.emit())
        self.max_mb.valueChanged.connect(lambda *_: self.changed.emit())
        self.excl.textChanged.connect(self.changed.emit)
        self._sync()

    def _add_keep(self, name: str, checked: bool):
        key = "hk_" + name.lstrip(".").replace("-", "_")
        from .i18n import EN
        text = tr(key) if key in EN else name
        cb = QCheckBox(f"{text}  ·  ~/{name}" if key in EN else f"~/{name}")
        cb.setChecked(checked)
        cb.toggled.connect(lambda *_: self.changed.emit())
        n = len(self.keep_checks)
        self.keep_grid.addWidget(cb, n // 2, n % 2)
        self.keep_checks[name] = cb

    def _add_other(self):
        name = self.other.text().strip().removeprefix("~/").strip("/")
        if not name.startswith(".") or "/" in name or name in (".", ".."):
            self.keep_err.setText(tr("add_hidden_bad"))
            return
        self.keep_err.setText("")
        if name in self.keep_checks:
            self.keep_checks[name].setChecked(True)
        else:
            self._add_keep(name, True)
        self.other.clear()
        self.changed.emit()

    def _sync(self, *_):
        self.keep_box.setEnabled(self.skip_hidden.isChecked())

    def apply(self, plan) -> None:
        plan.skip_hidden = self.skip_hidden.isChecked()
        plan.hidden_keep = [n for n, cb in self.keep_checks.items() if cb.isChecked()]
        plan.skip_caches = self.skip_caches.isChecked()
        plan.max_file_mb = self.max_mb.value()
        plan.excludes = [x.strip() for x in self.excl.toPlainText().splitlines() if x.strip()]

"""App settings: one row per setting — name and explanation on the left,
the control on the right."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QScrollArea, QSpinBox,
                             QVBoxLayout, QWidget)

from .. import __version__, engine
from ..config import Store
from .i18n import LANGUAGES, tr
from .theme import color
from .widgets import ScrollBody, hline, label

AUTOSTART = Path.home() / ".config" / "autostart" / "maze-backup.desktop"
SYSTEM_AUTOSTART = Path("/etc/xdg/autostart/maze-backup.desktop")


def autostart_enabled() -> bool:
    if AUTOSTART.exists():
        return "Hidden=true" not in AUTOSTART.read_text(errors="ignore")
    return SYSTEM_AUTOSTART.exists()


def set_autostart(on: bool) -> None:
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    if on and SYSTEM_AUTOSTART.exists():
        AUTOSTART.unlink(missing_ok=True)
        return
    from ..schedule import _launcher
    AUTOSTART.write_text(f"""[Desktop Entry]
Type=Application
Name=Maze Backup
Exec={_launcher()} --background
Icon=maze-backup
Terminal=false
X-GNOME-Autostart-enabled={'true' if on else 'false'}
{'' if on else 'Hidden=true'}
""")


class SettingsPage(QWidget):
    changed = pyqtSignal(str)          # name of the setting that changed

    def __init__(self, store: Store):
        super().__init__()
        self.setObjectName("page")
        self.store = store
        s = store.settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(sc)
        body = ScrollBody()
        sc.setWidget(body)
        page = QVBoxLayout(body)
        page.setContentsMargins(32, 28, 32, 32)
        page.setSpacing(0)
        col = QWidget()
        col.setMaximumWidth(760)
        self.v = QVBoxLayout(col)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(0)
        page.addWidget(col)
        page.addStretch(1)

        self.v.addWidget(label(tr("set_title"), "title"))
        self.v.addSpacing(4)
        self.v.addWidget(label(tr("set_sub"), "muted"))

        self._section(tr("g_look"))
        self.lang = QComboBox()
        for code, name in LANGUAGES:
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(self.lang.findData(s.language), 0))
        self.lang.currentIndexChanged.connect(lambda: self._set("language", self.lang.currentData()))
        self._row(tr("language"), "", self.lang)
        self.theme = QComboBox()
        self.theme.addItem(tr("theme_dark"), "dark")
        self.theme.addItem(tr("theme_light"), "light")
        self.theme.setCurrentIndex(max(self.theme.findData(s.theme), 0))
        self.theme.currentIndexChanged.connect(lambda: self._set("theme", self.theme.currentData()))
        self._row(tr("theme"), "", self.theme)

        self._section(tr("g_behaviour"))
        self.tray = QCheckBox()
        self.tray.setChecked(s.run_in_tray)
        self.tray.toggled.connect(lambda on: self._set("run_in_tray", on))
        self._row(tr("tray"), tr("tray_hint"), self.tray)
        self.auto = QCheckBox()
        self.auto.setChecked(autostart_enabled())
        self.auto.toggled.connect(set_autostart)
        self._row(tr("autostart"), "", self.auto)
        self.notify = QComboBox()
        for key in ("all", "errors", "never"):
            self.notify.addItem(tr(f"notify_{key}"), key)
        self.notify.setCurrentIndex(max(self.notify.findData(s.notify), 0))
        self.notify.currentIndexChanged.connect(lambda: self._set("notify", self.notify.currentData()))
        self._row(tr("notify"), "", self.notify)

        self._section(tr("g_network"))
        self.up = self._limit_spin(s.limit_upload_kib)
        self.up.valueChanged.connect(lambda n: self._set("limit_upload_kib", n))
        self._row(tr("limit_up"), tr("limit_hint"), self.up)
        self.down = self._limit_spin(s.limit_download_kib)
        self.down.valueChanged.connect(lambda n: self._set("limit_download_kib", n))
        self._row(tr("limit_down"), "", self.down)

        self._section(tr("g_integrity"))
        self.check = QSpinBox()
        self.check.setRange(0, 365)
        self.check.setSuffix(tr("days"))
        self.check.setSpecialValueText(tr("never_check"))
        self.check.setValue(s.check_interval_days)
        self.check.valueChanged.connect(lambda n: self._set("check_interval_days", n))
        self._row(tr("check_every"), tr("check_hint"), self.check)

        self._section(tr("g_engine"))
        vers = engine.tool_versions()
        for tool in ("restic", "rclone"):
            ok = bool(vers.get(tool))
            val = label(vers.get(tool) if ok else tr("not_installed"), "body")
            val.setStyleSheet(f"color: {color('text') if ok else color('danger')};")
            self._row(tr(f"engine_{tool}"), "", val)
        if not all(vers.values()):
            self.v.addSpacing(8)
            self.v.addWidget(label(tr("install_hint"), "mono"))

        self._section(tr("g_about"))
        self.v.addWidget(label(tr("about_text", v=__version__), "muted", wrap=True))

    def _section(self, title: str):
        self.v.addSpacing(32)
        self.v.addWidget(label(title, "h2"))
        self.v.addSpacing(8)

    def _row(self, title: str, hint: str, control: QWidget):
        self.v.addWidget(hline())
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 12, 0, 12)
        h.setSpacing(24)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, "body"))
        if hint:
            col.addWidget(label(hint, "small", wrap=True))
        h.addLayout(col, 1)
        if isinstance(control, (QComboBox, QSpinBox)):
            control.setFixedWidth(200)
        h.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        self.v.addWidget(w)

    def _limit_spin(self, value: int) -> QSpinBox:
        sp = QSpinBox()
        sp.setRange(0, 1_000_000)
        sp.setSingleStep(256)
        sp.setSuffix(" KiB/s")
        sp.setSpecialValueText(tr("unlimited"))
        sp.setValue(value)
        return sp

    def _set(self, key: str, value):
        setattr(self.store.settings, key, value)
        self.store.save()
        self.changed.emit(key)

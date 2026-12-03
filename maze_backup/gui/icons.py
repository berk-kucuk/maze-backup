"""Icons: Phosphor (regular weight, MIT — see phosphor/LICENSE), tinted on
demand so they follow the theme; and the Maze Backup logo."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

_PHOSPHOR = Path(__file__).parent / "phosphor"

# app name → Phosphor icon
_MAP = {
    "overview": "squares-four", "restore": "clock-counter-clockwise", "activity": "pulse",
    "settings": "gear-six", "usb": "usb", "disk": "hard-drive", "server": "hard-drives",
    "cloud": "cloud", "nextcloud": "cloud", "gdrive": "google-drive-logo",
    "plus": "plus", "play": "play", "stop": "stop", "more": "dots-three",
    "folder": "folder-simple", "folder-open": "folder-open", "file": "file", "docs": "file-text",
    "shield": "shield-check", "alert": "warning", "error": "x-circle", "lock": "lock-simple",
    "key": "key", "check": "check", "check-circle": "check-circle", "x": "x",
    "refresh": "arrows-clockwise", "eye": "eye", "eye-off": "eye-slash", "clock": "clock",
    "calendar": "calendar-blank", "upload": "cloud-arrow-up", "edit": "pencil-simple",
    "trash": "trash", "verify": "seal-check", "home": "house", "search": "magnifying-glass",
    "dice": "dice-five", "copy": "copy", "external": "arrow-square-out", "power": "power",
    "image": "image", "music": "music-notes", "video": "video", "download": "download-simple",
    "desktop": "desktop", "info": "info", "caret-down": "caret-down", "caret-right": "caret-right",
    "sliders": "sliders-horizontal", "cloud-check": "cloud-check",
    "win-min": "minus", "win-max": "square", "win-restore": "copy-simple", "win-close": "x",
}

TARGET_ICONS = {"local": "usb", "rsyncnet": "server", "sftp": "server",
                "nextcloud": "nextcloud", "gdrive": "gdrive"}


@lru_cache(maxsize=None)
def _svg(name: str) -> str:
    path = _PHOSPHOR / f"{_MAP.get(name, name)}.svg"
    try:
        return path.read_text()
    except OSError:
        return (_PHOSPHOR / "file.svg").read_text()


@lru_cache(maxsize=1024)
def pixmap(name: str, color: str, size: int = 18, width: float = 0, dpr: float = 2.0) -> QPixmap:
    svg = _svg(name).replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    px.setDevicePixelRatio(dpr)
    return px


def icon(name: str, color: str, size: int = 18) -> QIcon:
    return QIcon(pixmap(name, color, size))


_LOGO_DIR = Path(__file__).parent / "logo"


def app_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 22, 24, 32, 48, 64, 128, 256, 512):
        p = _LOGO_DIR / f"maze-backup-{s}.png"
        if p.exists():
            ic.addFile(str(p))
    if ic.isNull():
        svg = _LOGO_DIR / "maze-backup.svg"
        if svg.exists():
            ic = QIcon(str(svg))
    return ic


def logo_pixmap(size: int) -> QPixmap:
    """The Maze Backup app icon (the Cloud Maze on its black tile) — the
    same artwork as in the launcher, rendered sharply at ``size``."""
    svg = _LOGO_DIR / "maze-backup.svg"
    if not svg.exists():
        return QPixmap()
    renderer = QSvgRenderer(str(svg))
    dpr = 3.0
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    renderer.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    px.setDevicePixelRatio(dpr)
    return px


def glyph_pixmap(height: int) -> QPixmap:
    """Kept for callers; the app now shows the real app icon everywhere."""
    return logo_pixmap(height)

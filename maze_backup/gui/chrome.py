"""Window chrome: no desktop title bar — the app draws its own.

GlassRoot     the window background: OLED black with soft monochrome light,
              rounded corners and a hairline edge; resizes from its edges.
TitleBar      the app bar: the Maze Backup icon and name on the left, window
              buttons on the right; drag to move, double-click to maximise.
GlassDialog   a frameless dialog with the same glass and a small title bar.
confirm()     a yes/no question in a GlassDialog (no system message box).

Moving and resizing go through the compositor (startSystemMove /
startSystemResize), so they behave natively on Wayland and X11.
"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from . import icons
from .theme import color, palette

RADIUS = 14
EDGE = 6          # grab margin for resizing


def _edges(w: QWidget, pos: QPoint) -> Qt.Edge:
    e = Qt.Edge(0)
    if pos.x() <= EDGE:
        e |= Qt.Edge.LeftEdge
    if pos.x() >= w.width() - EDGE:
        e |= Qt.Edge.RightEdge
    if pos.y() <= EDGE:
        e |= Qt.Edge.TopEdge
    if pos.y() >= w.height() - EDGE:
        e |= Qt.Edge.BottomEdge
    return e


_CURSORS = {
    Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor, Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor, Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
}


class GlassRoot(QWidget):
    """Paints the glass background and handles edge resizing."""

    def __init__(self, resizable: bool = True, blobs: bool = True):
        super().__init__()
        self.setObjectName("glass_root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setMouseTracking(True)
        self.resizable = resizable
        self.blobs = blobs

    def _square(self) -> bool:
        w = self.window()
        return bool(w.windowState() & (Qt.WindowState.WindowMaximized | Qt.WindowState.WindowFullScreen))

    def paintEvent(self, _e):
        pal = palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = 0 if self._square() else RADIUS
        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)
        p.setClipPath(path)
        p.fillPath(path, QColor(pal["bg"]))
        if self.blobs:
            # soft monochrome light, the "glass" sits on top of it
            w, h = self.width(), self.height()
            for cx, cy, rr, a in ((0.12, 0.05, 0.55, pal["glow1"]), (0.92, 0.18, 0.45, pal["glow2"]),
                                  (0.55, 1.05, 0.65, pal["glow2"])):
                g = QRadialGradient(QPointF(w * cx, h * cy), max(w, h) * rr)
                c = QColor(pal["glow_color"])  # noqa: plain hex
                c.setAlphaF(a)
                g.setColorAt(0, c)
                c2 = QColor(c)
                c2.setAlphaF(0)
                g.setColorAt(1, c2)
                p.fillRect(self.rect(), g)
        p.setClipping(False)
        pen = QPen(QColor(color("window_edge")))
        pen.setWidthF(1)
        p.setPen(pen)
        p.drawPath(path)
        p.end()

    def mouseMoveEvent(self, e):
        if self.resizable and not self._square() and not e.buttons():
            ed = _edges(self, e.position().toPoint())
            if ed in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif ed in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
                self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif ed in _CURSORS:
                self.setCursor(_CURSORS[ed])
            else:
                self.unsetCursor()
        super().mouseMoveEvent(e)

    def mousePressEvent(self, e):
        if self.resizable and not self._square() and e.button() == Qt.MouseButton.LeftButton:
            ed = _edges(self, e.position().toPoint())
            if ed and self.window().windowHandle():
                self.window().windowHandle().startSystemResize(ed)
                return
        super().mousePressEvent(e)


class WinButton(QPushButton):
    def __init__(self, icon_name: str, name: str = "win_btn"):
        super().__init__()
        self.setObjectName(name)
        self.setFixedSize(QSize(34, 28))
        self.setIconSize(QSize(14, 14))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.set_icon(icon_name)

    def set_icon(self, name: str):
        self.setIcon(icons.icon(name, color("text_mid"), 14))


class TitleBar(QWidget):
    """The app bar. ``logo`` shows the Maze Backup icon and name on the left."""

    close_clicked = pyqtSignal()

    def __init__(self, title: str = "", logo: bool = True, minmax: bool = True):
        super().__init__()
        self.setObjectName("titlebar")
        self.setFixedHeight(58 if logo else 50)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 0, 10, 0)
        h.setSpacing(12)
        if logo:
            mark = QLabel()
            mark.setPixmap(icons.logo_pixmap(38))
            mark.setFixedSize(38, 38)
            h.addWidget(mark)
        self.title = QLabel(title)
        self.title.setObjectName("titlebar_app" if logo else "titlebar_title")
        h.addWidget(self.title)
        h.addStretch(1)
        self.min_btn = self.max_btn = None
        if minmax:
            self.min_btn = WinButton("win-min")
            self.min_btn.clicked.connect(lambda: self.window().showMinimized())
            self.max_btn = WinButton("win-max")
            self.max_btn.clicked.connect(self.toggle_max)
            h.addWidget(self.min_btn)
            h.addWidget(self.max_btn)
        self.close_btn = WinButton("win-close", "win_close")
        self.close_btn.clicked.connect(self.close_clicked.emit)
        h.addWidget(self.close_btn)

    def toggle_max(self):
        w = self.window()
        if w.isMaximized():
            w.showNormal()
        else:
            w.showMaximized()

    def sync(self):
        if self.max_btn:
            self.max_btn.set_icon("win-restore" if self.window().isMaximized() else "win-max")

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemMove()
            return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.max_btn and e.button() == Qt.MouseButton.LeftButton:
            self.toggle_max()


def make_frameless(w: QWidget) -> None:
    w.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)


class GlassDialog(QDialog):
    """A frameless dialog: glass background, title bar with a close button.
    Build the content into ``self.body``.

    A fixed-size dialog is measured before it is shown: Qt does not apply
    height-for-width to a top-level window, so a word-wrapped message was
    sized from a one-line guess and came out clipped (and a dialog that was
    never resized opened at the default 640×480). ``fit()`` lays the content
    out at the real width, gives every wrapped label the height its text
    needs there, and fixes the window to the result; call it again after
    content grows."""

    def __init__(self, title: str, parent=None, resizable: bool = False):
        super().__init__(parent)
        self._resizable = resizable
        make_frameless(self)
        self.setWindowTitle(title)
        self.setModal(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.root = GlassRoot(resizable=resizable, blobs=False)
        outer.addWidget(self.root)
        v = QVBoxLayout(self.root)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        self.titlebar = TitleBar(title, logo=False, minmax=False)
        self.titlebar.close_clicked.connect(self.reject)
        v.addWidget(self.titlebar)
        self.body = QWidget()
        self.body.setObjectName("dialog_body")
        v.addWidget(self.body, 1)

    def fit(self) -> None:
        if self._resizable:
            return
        width = max(self.minimumWidth(), 420)
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.resize(width, max(self.height(), 100))
        lay = self.layout()
        wrapped = [lbl for lbl in self.findChildren(QLabel) if lbl.wordWrap() and lbl.isVisibleTo(self)]
        for lbl in wrapped:
            lbl.setMinimumHeight(0)
        # Lay out, give each wrapped label the height its text needs at the
        # width it actually got, fix the window to that, and repeat until
        # nothing moves — a label's width can shift once the window settles.
        for _ in range(6):
            lay.activate()
            changed = False
            for lbl in wrapped:
                need = lbl.heightForWidth(lbl.width()) if lbl.width() > 0 else 0
                if need > 0 and lbl.minimumHeight() != need:
                    lbl.setMinimumHeight(need)
                    changed = True
            lay.activate()
            height = max(lay.totalMinimumSize().height(), lay.totalSizeHint().height())
            if changed or self.height() != height:
                self.setFixedSize(width, height)
            else:
                break

    def showEvent(self, e):
        self.fit()
        super().showEvent(e)


def confirm(parent: QWidget, title: str, text: str, yes: str, no: str, destructive: bool = False) -> bool:
    from .widgets import button, label, row
    d = GlassDialog(title, parent)
    d.setMinimumWidth(440)
    v = QVBoxLayout(d.body)
    v.setContentsMargins(24, 4, 24, 20)
    v.setSpacing(18)
    msg = label(text, "body", wrap=True)
    v.addWidget(msg)
    no_btn = button(no, name="flat")
    no_btn.clicked.connect(d.reject)
    yes_btn = button(yes, name="danger" if destructive else "primary")
    yes_btn.clicked.connect(d.accept)
    yes_btn.setDefault(True)
    no_btn.setVisible(bool(no))
    v.addLayout(row(None, no_btn, yes_btn))
    return d.exec() == QDialog.DialogCode.Accepted

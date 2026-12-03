"""Small building blocks shared by the pages."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QPainter
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit, QPushButton,
                             QSizePolicy, QVBoxLayout, QWidget)

from . import icons
from .theme import color


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    if wrap:
        lb.setWordWrap(True)
    return lb


def button(text: str, icon: str = "", name: str = "", icon_color: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if icon:
        tint = icon_color or (color("on_text") if name == "primary" else
                              color("text_mid") if name in ("flat", "side_item") else color("text"))
        b.setIcon(icons.icon(icon, tint, 16))
        b.setIconSize(QSize(16, 16))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("hairline")
    f.setFrameShape(QFrame.Shape.NoFrame)
    return f


def row(*widgets, spacing: int = 8, stretch_at: int | None = None) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(spacing)
    for i, w in enumerate(widgets):
        if w is None:
            h.addStretch(1)
        elif isinstance(w, QLayout):
            h.addLayout(w)
        else:
            h.addWidget(w, 1 if stretch_at == i else 0)
    return h


def field(caption: str, widget: QWidget, hint: str = "") -> QVBoxLayout:
    v = QVBoxLayout()
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(6)
    v.addWidget(label(caption, "field_label"))
    v.addWidget(widget)
    if hint:
        v.addWidget(label(hint, "dim", wrap=True))
    return v


class Dot(QLabel):
    """State as a monochrome glyph: done, running, attention, failed."""

    _ICONS = {"ok": ("check-circle", "text"), "running": ("refresh", "text"),
              "warn": ("alert", "text_mid"), "error": ("error", "text"), "idle": ("clock", "text_dim")}

    def __init__(self, kind: str = "idle", size: int = 16):
        super().__init__()
        self._size = size
        self.setFixedSize(size, size)
        self._kind = None
        self.set(kind)

    def set(self, kind: str):
        if kind == self._kind:
            return
        self._kind = kind
        name, tok = self._ICONS.get(kind, self._ICONS["idle"])
        self.setPixmap(icons.pixmap(name, color(tok), self._size))


class Note(QFrame):
    """A tinted message strip: icon, text, optional action."""

    def __init__(self, kind: str, text: str, action: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName(f"note_{kind}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 12, 10)
        lay.setSpacing(10)
        ic = {"info": "lock", "warn": "alert", "error": "error", "ok": "check"}[kind]
        tint = {"info": "accent", "warn": "warn", "error": "danger", "ok": "ok"}[kind]
        icl = QLabel()
        icl.setPixmap(icons.pixmap(ic, color(tint), 16))
        icl.setFixedWidth(18)
        icl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        icl.setContentsMargins(0, 1, 0, 0)
        lay.addWidget(icl)
        self.text = label(text, "body", wrap=True)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setOpenExternalLinks(True)
        lay.addWidget(self.text, 1)
        self.action: QPushButton | None = None
        if action:
            self.action = button(action)
            lay.addWidget(self.action, 0, Qt.AlignmentFlag.AlignVCenter)


# Old names, still used by the wizard.
Banner = Note


class ElidedLabel(QLabel):
    """One line that shortens itself with … instead of widening its parent;
    the full text is in the tooltip."""

    def __init__(self, text: str = "", name: str = "",
                 mode: Qt.TextElideMode = Qt.TextElideMode.ElideMiddle):
        super().__init__()
        if name:
            self.setObjectName(name)
        self._full = ""
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)
        self.setText(text)

    def setText(self, text: str):
        self._full = text or ""
        self.setToolTip(self._full if len(self._full) > 40 else "")
        self._elide()

    def text(self) -> str:
        return self._full

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(self._full, self._mode, max(self.width(), 40)))


class PasswordField(QLineEdit):
    def __init__(self, placeholder: str = ""):
        super().__init__()
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setPlaceholderText(placeholder)
        self._eye = QAction(icons.icon("eye", color("text_mid"), 16), "", self)
        self._eye.triggered.connect(self.toggle)
        self.addAction(self._eye, QLineEdit.ActionPosition.TrailingPosition)

    def toggle(self):
        hidden = self.echoMode() == QLineEdit.EchoMode.Password
        self.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)


class Choice(QPushButton):
    """A large checkable option: icon, title and one line of explanation."""

    def __init__(self, icon_name: str, title: str, text: str, height: int = 68,
                 checkable: bool = True):
        super().__init__()
        self.setObjectName("choice")
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._height = height
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(14)
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedWidth(24)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon = icon_name
        lay.addWidget(self.icon_lbl)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = label(title, "choice_title")
        d = label(text, "choice_text", wrap=True)
        for w in (self.icon_lbl, t, d):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        col.addWidget(t)
        col.addWidget(d)
        lay.addLayout(col, 1)
        self._restyle(False)
        self.toggled.connect(self._restyle)

    def _restyle(self, on: bool):
        self.icon_lbl.setPixmap(icons.pixmap(self._icon, color("accent") if on else color("text"), 22))

    # A QPushButton sizes itself from its own text, not from a child layout.
    def sizeHint(self) -> QSize:
        hint = self.layout().sizeHint()
        return QSize(max(hint.width(), 220), max(self._height, hint.height()))

    def minimumSizeHint(self) -> QSize:
        return QSize(180, max(self._height, self.layout().minimumSize().height()))


Tile = Choice


class ScrollBody(QWidget):
    """The widget inside a QScrollArea. A scroll area sizes its widget from
    the size hint, which ignores how tall word-wrapped text becomes at the
    actual width — so content got squeezed and buttons clipped. This body
    keeps its minimum height at the real height for its current width."""

    def __init__(self):
        super().__init__()
        self.setObjectName("page")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def event(self, e):
        # Content that grows later (a result line, a section shown) arrives
        # as a layout request, not a resize — re-fit then too.
        done = super().event(e)
        if e.type() == QEvent.Type.LayoutRequest:
            self._fit()
        return done

    def _fit(self):
        lay = self.layout()
        if lay is not None:
            lay.activate()
            h = lay.heightForWidth(self.width()) if lay.hasHeightForWidth() else lay.sizeHint().height()
            h = max(h, lay.minimumSize().height(), lay.sizeHint().height())
            if h > 0 and h != self.minimumHeight():
                self.setMinimumHeight(h)


class ClickableLabel(QLabel):
    clicked = pyqtSignal()

    def mouseReleaseEvent(self, e):
        self.clicked.emit()
        super().mouseReleaseEvent(e)

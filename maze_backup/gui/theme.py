"""Application stylesheet — monochrome glass.

Strictly black, white and greys: no accent hue anywhere. The window is OLED
black with soft white light behind frosted panels (translucent white fill,
hairline white edge). Primary actions are white with black text; selection,
focus and progress are white; state is told by icon and weight, not colour.

One control height (36 px), radii 10 / 14 / 16, spacing on a 4 px grid.
Every control part is styled explicitly (the app runs on the Fusion style)
so the look is the same on Plasma, GNOME or anything else.
"""

from pathlib import Path

_BASE = """
* {{ font-family: "Inter", "Noto Sans", sans-serif; }}

QWidget {{
    font-size: 13px;
    color: {text};
    background-color: transparent;
    selection-background-color: {sel_strong};
    selection-color: {text};
}}
QDialog, QWidget#dialog_body, QWidget#page, QStackedWidget#pages {{ background: transparent; }}

QToolTip {{
    background-color: {menu_bg}; color: {text};
    border: 1px solid {glass_edge}; padding: 6px 8px; border-radius: 8px;
}}

/* ── window chrome ──────────────────────────────────────────────── */

QWidget#titlebar {{ background: transparent; }}
QLabel#titlebar_title {{ color: {text}; font-size: 13px; font-weight: 600; }}
QLabel#titlebar_app {{ color: {text}; font-size: 16px; font-weight: 600; letter-spacing: 0.2px; }}
QPushButton#win_btn, QPushButton#win_close {{
    background: transparent; border: none; border-radius: 8px;
    min-height: 28px; max-height: 28px; padding: 0;
}}
QPushButton#win_btn:hover {{ background-color: {hover}; }}
QPushButton#win_close:hover {{ background-color: {close_hover}; }}

QFrame#glass {{
    background-color: {glass}; border: 1px solid {glass_edge}; border-radius: 16px;
}}
QFrame#glass_soft {{
    background-color: {glass_soft}; border: 1px solid {glass_edge}; border-radius: 14px;
}}

/* ── sidebar ────────────────────────────────────────────────────── */

QLabel#side_heading {{ color: {text_dim}; font-size: 12px; font-weight: 600; padding: 0 10px; }}
QListWidget#plans {{ background: transparent; border: none; outline: none; padding: 0; }}
QListWidget#plans::item {{ border: none; padding: 0; margin: 0 0 2px 0; border-radius: 10px; }}
QListWidget#plans::item:hover {{ background-color: {hover}; }}
QListWidget#plans::item:selected {{ background-color: {selected}; }}
QLabel#plan_row_name {{ color: {text}; font-size: 13px; font-weight: 500; }}
QLabel#plan_row_sub {{ color: {text_mid}; font-size: 12px; }}

QPushButton#side_item {{
    background: transparent; border: none; border-radius: 10px;
    color: {text_mid}; text-align: left; padding: 0 12px; min-height: 36px; max-height: 36px;
    font-size: 13px; font-weight: 500;
}}
QPushButton#side_item:hover {{ background-color: {hover}; color: {text}; }}
QPushButton#side_item:checked {{ background-color: {selected}; color: {text}; }}

/* ── text ───────────────────────────────────────────────────────── */

QLabel#wordmark {{ color: {text}; font-size: 15px; font-weight: 600; }}
QLabel#title {{ color: {text}; font-size: 24px; font-weight: 600; }}
QLabel#subtitle, QLabel#muted {{ color: {text_mid}; font-size: 13px; }}
QLabel#h2 {{ color: {text}; font-size: 15px; font-weight: 600; }}
QLabel#body, QLabel#status_text {{ color: {text}; font-size: 13px; }}
QLabel#small {{ color: {text_mid}; font-size: 12px; }}
QLabel#dim {{ color: {text_dim}; font-size: 12px; }}
QLabel#mono {{
    color: {text_mid}; font-size: 12px;
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
}}
QLabel#field_label {{ color: {text_mid}; font-size: 12px; font-weight: 500; }}
QLabel#welcome_title {{ color: {text}; font-size: 30px; font-weight: 600; }}
QLabel#choice_title {{ color: {text}; font-size: 14px; font-weight: 600; background: transparent; }}
QLabel#choice_text {{ color: {text_mid}; font-size: 12px; background: transparent; }}

QFrame#hairline {{ background-color: {hairline}; border: none; min-height: 1px; max-height: 1px; }}

QFrame#note_info, QFrame#note_warn, QFrame#note_error, QFrame#note_ok {{
    background-color: {glass_soft}; border: 1px solid {glass_edge}; border-radius: 10px;
}}

/* ── tabs ───────────────────────────────────────────────────────── */

QPushButton#tab {{
    background: transparent; border: none; border-radius: 9px;
    color: {text_mid}; padding: 0 14px; min-height: 32px; max-height: 32px;
    font-size: 13px; font-weight: 500;
}}
QPushButton#tab:hover {{ color: {text}; background-color: {hover}; }}
QPushButton#tab:checked {{ color: {text}; background-color: {selected}; }}
QFrame#tabbar {{ background-color: {glass_soft}; border: 1px solid {glass_edge}; border-radius: 12px; }}

/* ── inputs ─────────────────────────────────────────────────────── */

QLineEdit, QSpinBox, QTimeEdit, QComboBox {{
    background-color: {input_bg}; color: {text};
    border: 1px solid {input_edge}; border-radius: 10px;
    padding: 0 12px; min-height: 34px; max-height: 34px;
}}
QPlainTextEdit {{
    background-color: {input_bg}; color: {text};
    border: 1px solid {input_edge}; border-radius: 10px; padding: 6px 8px;
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace; font-size: 12px;
}}
QLineEdit:hover, QSpinBox:hover, QTimeEdit:hover, QComboBox:hover, QPlainTextEdit:hover {{
    border-color: {input_edge_hover};
}}
QLineEdit:focus, QSpinBox:focus, QTimeEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{
    border-color: {focus};
}}
QLineEdit:disabled, QSpinBox:disabled, QTimeEdit:disabled, QComboBox:disabled {{ color: {text_dim}; }}

QSpinBox, QTimeEdit {{ padding-right: 26px; }}
QSpinBox::up-button, QTimeEdit::up-button {{
    subcontrol-origin: border; subcontrol-position: top right;
    width: 24px; height: 17px; border: none; background: transparent;
}}
QSpinBox::down-button, QTimeEdit::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right;
    width: 24px; height: 17px; border: none; background: transparent;
}}
QSpinBox::up-arrow, QTimeEdit::up-arrow {{ image: url({up_icon}); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QTimeEdit::down-arrow {{ image: url({down_icon}); width: 10px; height: 10px; }}

QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{
    subcontrol-origin: border; subcontrol-position: center right;
    width: 28px; border: none; background: transparent;
}}
QComboBox::down-arrow {{ image: url({down_icon}); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{
    background-color: {menu_bg}; color: {text}; border: 1px solid {glass_edge};
    border-radius: 10px; padding: 4px; outline: none;
    selection-background-color: {selected}; selection-color: {text};
}}

QCheckBox, QRadioButton {{ spacing: 10px; color: {text}; min-height: 24px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px; border: 1px solid {input_edge_hover}; background-color: {input_bg};
}}
QCheckBox::indicator {{ border-radius: 5px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {text_mid}; }}
QCheckBox::indicator:checked {{ background-color: {on}; border-color: {on}; image: url({check_icon}); }}
QRadioButton::indicator:checked {{ background-color: {on}; border-color: {on}; image: url({dot_icon}); }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {text_dim}; }}

/* ── buttons ────────────────────────────────────────────────────── */

QPushButton {{
    background-color: {btn}; color: {text};
    border: 1px solid {glass_edge}; border-radius: 10px;
    padding: 0 16px; min-height: 34px; max-height: 34px; font-weight: 500;
}}
QPushButton:hover {{ background-color: {btn_hover}; border-color: {input_edge_hover}; }}
QPushButton:pressed {{ background-color: {btn}; }}
QPushButton:disabled {{ color: {text_dim}; background-color: transparent; border-color: {hairline}; }}

QPushButton#primary {{ background-color: {on}; border-color: {on}; color: {on_text}; font-weight: 600; }}
QPushButton#primary:hover {{ background-color: {on_hover}; border-color: {on_hover}; }}
QPushButton#primary:disabled {{ background-color: {btn}; border-color: {hairline}; color: {text_dim}; }}

QPushButton#danger {{ color: {text}; border-color: {input_edge_hover}; }}
QPushButton#danger:hover {{ background-color: {close_hover}; border-color: {text_mid}; }}

QPushButton#flat {{ background: transparent; border: none; color: {text_mid}; padding: 0 10px; }}
QPushButton#flat:hover {{ background-color: {hover}; color: {text}; }}

QPushButton#link {{
    background: transparent; border: none; color: {text}; padding: 0; text-decoration: underline;
    min-height: 0; max-height: 999px; font-weight: 500;
}}

QToolButton#more {{
    background: transparent; border: none; border-radius: 10px;
    min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px;
}}
QToolButton#more:hover {{ background-color: {hover}; }}
QToolButton#more::menu-indicator {{ image: none; width: 0; }}

QPushButton#choice {{
    background-color: {glass_soft}; border: 1px solid {glass_edge}; border-radius: 14px;
    text-align: left; padding: 0; min-height: 0; max-height: 9999px;
}}
QPushButton#choice:hover {{ background-color: {btn_hover}; border-color: {input_edge_hover}; }}
QPushButton#choice:checked {{ background-color: {selected}; border: 1px solid {focus}; }}

/* wizard */
QFrame#rail {{ background-color: {glass_soft}; border: 1px solid {glass_edge}; border-radius: 14px; }}
QLabel#step {{ color: {text_dim}; font-size: 13px; }}
QLabel#step[state="current"] {{ color: {text}; font-weight: 600; }}
QLabel#step[state="done"] {{ color: {text_mid}; }}
QLabel#step_num {{
    min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px;
    border-radius: 11px; border: 1px solid {input_edge_hover}; color: {text_dim};
    font-size: 11px; font-weight: 600; qproperty-alignment: AlignCenter;
}}
QLabel#step_num[state="current"] {{ background-color: {on}; border-color: {on}; color: {on_text}; }}
QLabel#step_num[state="done"] {{ background-color: transparent; border-color: {text_mid}; color: {text}; }}
QFrame#footer {{ background: transparent; border: none; border-top: 1px solid {hairline}; }}

/* ── progress ───────────────────────────────────────────────────── */

QProgressBar {{
    background-color: {track}; border: none; border-radius: 2px;
    max-height: 4px; min-height: 4px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background-color: {on}; border-radius: 2px; }}
QProgressBar#strength_0::chunk, QProgressBar#strength_1::chunk {{ background-color: {text_dim}; }}
QProgressBar#strength_2::chunk {{ background-color: {text_mid}; }}
QProgressBar#strength_3::chunk, QProgressBar#strength_4::chunk {{ background-color: {on}; }}

/* ── lists, trees, tables ───────────────────────────────────────── */

QListWidget, QTreeWidget, QTableWidget {{
    background: transparent; border: none; outline: none; color: {text};
    selection-background-color: {selected}; selection-color: {text};
}}
QListWidget#versions::item {{ border-radius: 10px; padding: 0; margin: 0 0 2px 0; }}
QListWidget#versions::item:hover {{ background-color: {hover}; }}
QListWidget#versions::item:selected {{ background-color: {selected}; }}
QListWidget#plain {{ background-color: {input_bg}; border: 1px solid {input_edge}; border-radius: 10px; padding: 4px; }}
QListWidget#plain::item {{ padding: 6px 8px; border-radius: 8px; }}
QListWidget#plain::item:selected {{ background-color: {selected}; }}
QTreeWidget::item {{ min-height: 30px; border: none; border-radius: 6px; }}
QTreeWidget::item:hover {{ background-color: {hover}; }}
QTreeWidget::item:selected {{ background-color: {selected}; }}
QTreeWidget::indicator {{ width: 15px; height: 15px; border: 1px solid {input_edge_hover}; border-radius: 5px; background-color: {input_bg}; }}
QTreeWidget::indicator:checked {{ background-color: {on}; border-color: {on}; image: url({check_icon}); }}
QTreeWidget::indicator:indeterminate {{ background-color: {on}; border-color: {on}; image: url({dash_icon}); }}
QTreeView::branch {{ background: transparent; }}
QTableWidget::item {{ padding: 0 12px; border: none; border-bottom: 1px solid {hairline}; }}
QHeaderView {{ background-color: transparent; border: none; }}
QHeaderView::section {{
    background-color: transparent; color: {text_dim}; padding: 0 12px; min-height: 34px;
    border: none; border-bottom: 1px solid {hairline}; font-size: 12px; font-weight: 500;
}}

/* ── scrolling, menus ───────────────────────────────────────────── */

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {scrollbar}; border-radius: 3px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {scrollbar}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    width: 0; height: 0; background: none;
}}
QSplitter::handle {{ background-color: {hairline}; }}

QMenu {{
    background-color: {menu_bg}; color: {text};
    border: 1px solid {glass_edge}; border-radius: 12px; padding: 6px;
}}
QMenu::item {{ padding: 8px 24px 8px 10px; border-radius: 8px; }}
QMenu::icon {{ padding-left: 10px; }}
QMenu::item:selected {{ background-color: {hover}; }}
QMenu::item:disabled {{ color: {text_dim}; }}
QMenu::separator {{ height: 1px; background: {hairline}; margin: 6px 4px; }}
"""

# The legacy token names (accent, ok, warn, danger…) are kept so every
# caller still resolves — they all map onto greys and white.
_DARK = {
    "bg": "#030303", "glow_color": "#ffffff", "glow1": 0.075, "glow2": 0.045,
    "window_edge": "rgba(255,255,255,0.10)",
    "glass": "rgba(255,255,255,0.035)", "glass_soft": "rgba(255,255,255,0.03)",
    "glass_edge": "rgba(255,255,255,0.085)", "hairline": "rgba(255,255,255,0.07)",
    "hover": "rgba(255,255,255,0.06)", "selected": "rgba(255,255,255,0.10)",
    "sel_strong": "rgba(255,255,255,0.22)", "close_hover": "rgba(255,255,255,0.14)",
    "btn": "rgba(255,255,255,0.05)", "btn_hover": "rgba(255,255,255,0.09)",
    "input_bg": "rgba(0,0,0,0.35)", "input_edge": "rgba(255,255,255,0.10)",
    "input_edge_hover": "rgba(255,255,255,0.20)", "focus": "rgba(255,255,255,0.65)",
    "menu_bg": "#111112", "track": "rgba(255,255,255,0.10)", "scrollbar": "rgba(255,255,255,0.16)",
    "on": "#f2f2f2", "on_hover": "#ffffff", "on_text": "#000000",
    "text": "#f2f2f2", "text_mid": "#a3a3a3", "text_dim": "#6b6b6b",
    # legacy names
    "accent": "#f2f2f2", "accent_hover": "#ffffff", "accent_soft": "rgba(255,255,255,0.10)",
    "ok": "#f2f2f2", "ok_soft": "rgba(255,255,255,0.04)", "warn": "#a3a3a3",
    "warn_soft": "rgba(255,255,255,0.04)", "danger": "#ffffff", "danger_soft": "rgba(255,255,255,0.04)",
    "surface": "rgba(255,255,255,0.035)", "elevated": "#111112", "border": "rgba(255,255,255,0.07)",
    "border2": "rgba(255,255,255,0.10)", "border3": "rgba(255,255,255,0.20)", "sidebar": "transparent",
}

_LIGHT = {
    "bg": "#f4f4f4", "glow_color": "#ffffff", "glow1": 0.9, "glow2": 0.7,
    "window_edge": "rgba(0,0,0,0.12)",
    "glass": "rgba(255,255,255,0.55)", "glass_soft": "rgba(255,255,255,0.45)",
    "glass_edge": "rgba(0,0,0,0.08)", "hairline": "rgba(0,0,0,0.07)",
    "hover": "rgba(0,0,0,0.05)", "selected": "rgba(0,0,0,0.08)",
    "sel_strong": "rgba(0,0,0,0.18)", "close_hover": "rgba(0,0,0,0.10)",
    "btn": "rgba(255,255,255,0.7)", "btn_hover": "rgba(255,255,255,0.95)",
    "input_bg": "rgba(255,255,255,0.8)", "input_edge": "rgba(0,0,0,0.12)",
    "input_edge_hover": "rgba(0,0,0,0.22)", "focus": "rgba(0,0,0,0.6)",
    "menu_bg": "#fbfbfb", "track": "rgba(0,0,0,0.10)", "scrollbar": "rgba(0,0,0,0.18)",
    "on": "#111111", "on_hover": "#000000", "on_text": "#ffffff",
    "text": "#111111", "text_mid": "#5c5c5c", "text_dim": "#8f8f8f",
    "accent": "#111111", "accent_hover": "#000000", "accent_soft": "rgba(0,0,0,0.08)",
    "ok": "#111111", "ok_soft": "rgba(0,0,0,0.03)", "warn": "#5c5c5c",
    "warn_soft": "rgba(0,0,0,0.03)", "danger": "#000000", "danger_soft": "rgba(0,0,0,0.03)",
    "surface": "rgba(255,255,255,0.55)", "elevated": "#fbfbfb", "border": "rgba(0,0,0,0.07)",
    "border2": "rgba(0,0,0,0.12)", "border3": "rgba(0,0,0,0.22)", "sidebar": "transparent",
}

_current = {"theme": "dark"}


def palette(theme: str | None = None) -> dict:
    return _DARK if (theme or _current["theme"]) == "dark" else _LIGHT


def color(token: str) -> str:
    """A colour usable in QColor / SVG fills: rgba() tokens are converted."""
    v = palette()[token]
    if isinstance(v, str) and v.startswith("rgba("):
        r, g, b, a = [x.strip() for x in v[5:-1].split(",")]
        return "#%02x%02x%02x%02x" % (int(float(a) * 255), int(r), int(g), int(b))
    return v


_ASSETS = Path(__file__).parent / "assets"


def _asset(name: str) -> str:
    return (_ASSETS / name).as_posix()


def get_stylesheet(theme: str) -> str:
    _current["theme"] = theme
    pal = palette(theme)
    dark_marks = theme == "dark"      # white "on" fill needs black marks
    return _BASE.format(check_icon=_asset("check-dark.svg" if dark_marks else "check.svg"),
                        dot_icon=_asset("dot-dark.svg" if dark_marks else "dot.svg"),
                        dash_icon=_asset("dash-dark.svg" if dark_marks else "dash.svg"),
                        up_icon=_asset(f"chev-up-{theme}.svg"),
                        down_icon=_asset(f"chev-down-{theme}.svg"),
                        **{k: v for k, v in pal.items() if isinstance(v, str)})

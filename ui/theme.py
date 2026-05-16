"""
ui/theme.py — Refined Signal × Telegram × WhatsApp dark theme.

Design:
  - Background: deep near-black with blue undertone (Telegram-like)
  - Surfaces: 3 layered grays for depth
  - Accents: Telegram blue (primary), Signal teal (success), iOS status colors
  - Typography: SF Pro Display / Segoe UI Variable / Inter
  - Spacing: 8-point grid
  - Radii: pill (bubbles, primary), 14 (cards), 10 (small)
"""

# ── Surfaces ─────────────────────────────────────────────────────────────────
BG_APP          = "#0E1621"
BG_SIDEBAR      = "#17212B"
BG_CHAT_LIST    = "#17212B"
BG_CHAT         = "#0E1621"
BG_HEADER       = "#17212B"
BG_INPUT        = "#242F3D"
BG_CARD         = "#1F2C38"
BG_HOVER        = "#242F3D"
BG_SELECTED     = "#2B5278"

# ── Bubbles ──────────────────────────────────────────────────────────────────
BG_BUBBLE_IN    = "#1F2C38"
BG_BUBBLE_OUT   = "#2B5278"
TEXT_BUBBLE_IN  = "#FFFFFF"
TEXT_BUBBLE_OUT = "#FFFFFF"

# ── Accents ──────────────────────────────────────────────────────────────────
ACCENT          = "#2AABEE"   # Telegram blue
ACCENT2         = "#3DDC97"   # Signal teal
ACCENT3         = "#F44336"   # danger
ACCENT4         = "#FFA000"   # warning
ACCENT5         = "#9C7CF5"   # crypto
ACCENT6         = "#00B0FF"   # bluetooth

# ── Text ─────────────────────────────────────────────────────────────────────
TEXT_PRI        = "#FFFFFF"
TEXT_SEC        = "#A8B4C0"
TEXT_DIM        = "#6E7B8A"

# ── Borders ──────────────────────────────────────────────────────────────────
BORDER          = "#1F2C38"
BORDER_LIGHT    = "#2B3A47"

# ── Radii ────────────────────────────────────────────────────────────────────
RADIUS_SM       = "6px"
RADIUS_MD       = "10px"
RADIUS_LG       = "14px"
RADIUS_XL       = "20px"
RADIUS_PILL     = "999px"

# ── Fonts ────────────────────────────────────────────────────────────────────
FONT_SYS  = '"SF Pro Display","Segoe UI Variable","Inter","Roboto","Helvetica Neue",sans-serif'
FONT_MONO = '"SF Mono","JetBrains Mono","Cascadia Code","Consolas",monospace'

# ── Sizes ────────────────────────────────────────────────────────────────────
NAV_WIDTH_COLLAPSED = 64
NAV_WIDTH_EXPANDED  = 220
CHAT_LIST_WIDTH     = 320

# ══════════════════════════════════════════════════════════════════════════════
# Full QSS
# ══════════════════════════════════════════════════════════════════════════════
QSS = f"""
* {{
    font-family: {FONT_SYS};
    color: {TEXT_PRI};
    outline: none;
    border: none;
}}
QMainWindow, QDialog, QWidget {{ background: {BG_APP}; }}

QScrollBar:vertical {{ background: transparent; width: 6px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_LIGHT}; border-radius: 3px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: {TEXT_DIM}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}

QScrollBar:horizontal {{ background: transparent; height: 6px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_LIGHT}; border-radius: 3px; min-width: 28px; }}
QScrollBar::handle:horizontal:hover {{ background: {TEXT_DIM}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QPushButton {{
    background: {BG_HOVER};
    color: {TEXT_PRI};
    padding: 9px 18px;
    border-radius: {RADIUS_MD};
    font-size: 13px;
    font-weight: 500;
}}
QPushButton:hover {{ background: {BORDER_LIGHT}; }}
QPushButton:pressed {{ background: {BG_CARD}; }}
QPushButton:disabled {{ background: {BG_CARD}; color: {TEXT_DIM}; }}

QPushButton#btn_primary {{
    background: {ACCENT};
    color: white;
    font-weight: 600;
    padding: 11px 22px;
    border-radius: {RADIUS_PILL};
}}
QPushButton#btn_primary:hover {{ background: #1E96DB; }}
QPushButton#btn_primary:pressed {{ background: #1881C2; }}

QPushButton#btn_success {{
    background: {ACCENT2};
    color: #0E1621;
    font-weight: 700;
    padding: 11px 22px;
    border-radius: {RADIUS_PILL};
}}
QPushButton#btn_success:hover {{ background: #2EC787; }}

QPushButton#btn_danger {{
    background: transparent;
    color: {ACCENT3};
    border: 1px solid {ACCENT3};
    font-weight: 600;
    padding: 9px 20px;
    border-radius: {RADIUS_PILL};
}}
QPushButton#btn_danger:hover {{ background: {ACCENT3}; color: white; }}

QPushButton#btn_icon {{
    background: transparent;
    padding: 0;
    border-radius: 20px;
}}
QPushButton#btn_icon:hover {{ background: {BG_HOVER}; }}
QPushButton#btn_icon:checked {{ background: {ACCENT}; }}

QPushButton#btn_send {{
    background: {ACCENT};
    color: white;
    border-radius: 22px;
    font-size: 16px;
}}
QPushButton#btn_send:hover {{ background: #1E96DB; }}
QPushButton#btn_send:disabled {{ background: {BG_HOVER}; color: {TEXT_DIM}; }}

QPushButton#nav_item {{
    background: transparent;
    border-radius: {RADIUS_MD};
    padding: 10px;
    text-align: left;
    font-size: 14px;
    color: {TEXT_SEC};
}}
QPushButton#nav_item:hover {{ background: {BG_HOVER}; color: {TEXT_PRI}; }}
QPushButton#nav_item:checked {{ background: {ACCENT}; color: white; }}

QLineEdit, QTextEdit, QPlainTextEdit {{
    background: {BG_INPUT};
    color: {TEXT_PRI};
    border: 1px solid transparent;
    border-radius: {RADIUS_MD};
    padding: 10px 14px;
    font-size: 14px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {ACCENT};
    background: {BG_CARD};
}}
QLineEdit:disabled {{ color: {TEXT_DIM}; }}

QComboBox {{
    background: {BG_INPUT};
    color: {TEXT_PRI};
    border-radius: {RADIUS_MD};
    padding: 8px 14px;
    font-size: 13px;
}}
QComboBox:hover {{ background: {BG_CARD}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{
    image: none;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 6px solid {TEXT_SEC};
    margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background: {BG_CARD};
    color: {TEXT_PRI};
    border: 1px solid {BORDER_LIGHT};
    border-radius: {RADIUS_MD};
    padding: 4px;
    selection-background-color: {ACCENT};
}}

QSpinBox {{
    background: {BG_INPUT};
    color: {TEXT_PRI};
    border-radius: {RADIUS_MD};
    padding: 8px 12px;
    font-size: 13px;
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; background: transparent; }}
QSpinBox::up-arrow {{
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid {TEXT_SEC};
}}
QSpinBox::down-arrow {{
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {TEXT_SEC};
}}

QGroupBox {{
    background: {BG_CARD};
    border-radius: {RADIUS_LG};
    margin-top: 18px;
    padding: 18px 20px 16px 20px;
    font-size: 14px;
    font-weight: 600;
    color: {TEXT_PRI};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 8px;
    left: 14px;
    color: {ACCENT};
}}

QListWidget {{
    background: {BG_CARD};
    border-radius: {RADIUS_LG};
    padding: 6px;
    outline: none;
}}
QListWidget::item {{
    padding: 12px 14px;
    border-radius: {RADIUS_MD};
    color: {TEXT_PRI};
    margin: 2px 0;
}}
QListWidget::item:hover {{ background: {BG_HOVER}; }}
QListWidget::item:selected {{ background: {ACCENT}; color: white; }}

QMenu {{
    background: {BG_CARD};
    border: 1px solid {BORDER_LIGHT};
    border-radius: {RADIUS_MD};
    padding: 6px;
}}
QMenu::item {{
    padding: 8px 18px;
    border-radius: 6px;
    color: {TEXT_PRI};
}}
QMenu::item:selected {{ background: {ACCENT}; }}
QMenu::separator {{ height: 1px; background: {BORDER_LIGHT}; margin: 4px 8px; }}

QToolTip {{
    background: {BG_CARD};
    color: {TEXT_PRI};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
}}

QSplitter::handle {{ background: {BORDER}; width: 1px; }}
QFrame {{ background: transparent; }}
QLabel {{ background: transparent; }}
"""

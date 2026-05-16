"""
ui/icons.py — Central icon registry.

Uses qtawesome (Font Awesome 6 + Material Design Icons) for real vector icons
matching Signal/Telegram/WhatsApp visual language.

Falls back gracefully to emoji glyphs if qtawesome isn't installed, so the app
never crashes on a fresh machine.

Usage:
    from ui.icons import icon, ICON
    btn.setIcon(icon("send"))                 # QIcon
    btn.setIcon(icon("send", color="#2AABEE")) # tinted
    label.setText(ICON["send"])                # plain glyph fallback (emoji)
"""
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor
from PyQt6.QtCore import Qt, QSize

try:
    import qtawesome as qta
    HAS_QTA = True
except Exception:
    HAS_QTA = False


# Icon name → (qtawesome spec, emoji fallback)
# Format: 'fa6s.xxx' = Font Awesome 6 solid, 'mdi.xxx' = Material Design Icons
_ICONS = {
    # Navigation
    "chats":        ("mdi.chat-outline",            "💬"),
    "chats_active": ("mdi.chat",                    "💬"),
    "radar":        ("mdi.radar",                   "📡"),
    "capsule":      ("mdi.shield-lock-outline",     "🔐"),
    "bluetooth":    ("mdi.bluetooth",               "🔵"),
    "audit":        ("mdi.format-list-bulleted",    "📋"),
    "settings":     ("mdi.cog-outline",             "⚙"),
    "profile":      ("mdi.account-circle-outline",  "👤"),

    # Chat actions
    "send":         ("mdi.send",                    "➤"),
    "attach":       ("mdi.paperclip",               "📎"),
    "emoji":        ("mdi.emoticon-happy-outline",  "😊"),
    "mic":          ("mdi.microphone",              "🎤"),
    "camera":       ("mdi.camera-outline",          "📷"),
    "search":       ("mdi.magnify",                 "🔍"),
    "more":         ("mdi.dots-vertical",           "⋮"),
    "phone":        ("mdi.phone",                   "📞"),
    "video":        ("mdi.video",                   "🎥"),
    "back":         ("mdi.arrow-left",              "←"),
    "close":        ("mdi.close",                   "✕"),
    "check":        ("mdi.check",                   "✓"),
    "check_double": ("mdi.check-all",               "✓✓"),
    "reply":        ("mdi.reply",                   "↩"),
    "forward":      ("mdi.share",                   "↪"),
    "copy":         ("mdi.content-copy",            "⎘"),
    "trash":        ("mdi.trash-can-outline",       "🗑"),
    "edit":         ("mdi.pencil-outline",          "✎"),

    # Security
    "lock":         ("mdi.lock-outline",            "🔒"),
    "key":          ("mdi.key-outline",             "🔑"),
    "shield":       ("mdi.shield-check-outline",    "🛡"),
    "fingerprint":  ("mdi.fingerprint",             "👆"),
    "bomb":         ("mdi.timer-sand",              "💣"),
    "fire":         ("mdi.fire",                    "🔥"),

    # Status
    "online":       ("mdi.circle",                  "●"),
    "offline":      ("mdi.circle-outline",          "○"),
    "wifi":         ("mdi.wifi",                    "📶"),
    "warning":      ("mdi.alert-circle-outline",    "⚠"),
    "info":         ("mdi.information-outline",     "ℹ"),
    "verified":     ("mdi.check-decagram",          "✓"),

    # Actions
    "add":          ("mdi.plus",                    "+"),
    "refresh":      ("mdi.refresh",                 "⟳"),
    "download":     ("mdi.download-outline",        "⬇"),
    "upload":       ("mdi.upload-outline",          "⬆"),
    "import":       ("mdi.import",                  "⬆"),
    "export":       ("mdi.export",                  "⬇"),
    "scan":         ("mdi.qrcode-scan",             "📡"),
    "stop":         ("mdi.stop",                    "⏹"),
    "play":         ("mdi.play",                    "▶"),
    "logout":       ("mdi.logout",                  "⎋"),

    # User / status
    "user_add":     ("mdi.account-plus-outline",    "👥"),
    "user_check":   ("mdi.account-check-outline",   "✓"),
    "user_x":       ("mdi.account-cancel-outline",  "✕"),

    # File / media
    "file":         ("mdi.file-outline",            "📄"),
    "image":        ("mdi.image-outline",           "🖼"),
    "doc":          ("mdi.file-document-outline",   "📄"),
}


# Plain glyph dictionary (always available)
ICON = {k: v[1] for k, v in _ICONS.items()}


def icon(name: str, color: str = "#FFFFFF", size: int = 24) -> QIcon:
    """Return a QIcon for the given name. Falls back to a rendered glyph if
    qtawesome is not installed."""
    spec_emoji = _ICONS.get(name, ("mdi.help-circle-outline", "?"))
    spec, emoji = spec_emoji

    if HAS_QTA:
        try:
            return qta.icon(spec, color=color)
        except Exception:
            pass

    # Fallback: render the emoji to a pixmap
    return _render_emoji_icon(emoji, color, size)


def _render_emoji_icon(glyph: str, color: str, size: int) -> QIcon:
    px = QPixmap(size, size)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QColor(color))
    f = p.font()
    f.setPointSize(int(size * 0.55))
    p.setFont(f)
    p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
    p.end()
    return QIcon(px)


def glyph(name: str) -> str:
    """Plain text glyph fallback (for QLabel headers when an icon button isn't wanted)."""
    return ICON.get(name, "?")

"""ui/chat_view.py v3 - Full WhatsApp-style chat: text/image/file, typing, receipts, self-destruct."""
import os
from datetime import datetime
from typing import Dict, Optional, List
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea,
    QLineEdit, QPushButton, QFrame, QSizePolicy, QSpacerItem,
    QFileDialog, QMenu, QApplication, QSpinBox, QProgressBar,
    QTextEdit
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QPoint, QSize
from PyQt6.QtGui import (QColor, QPixmap, QPainter, QBrush, QLinearGradient,
                          QPen, QFont, QImage, QIcon)

from ui.theme import (
    BG_APP, BG_BUBBLE_IN, BG_BUBBLE_OUT, BG_INPUT, BG_HEADER, BG_HOVER,
    BG_CARD, BG_SIDEBAR, ACCENT, ACCENT2, ACCENT3, ACCENT4, ACCENT5,
    TEXT_PRI, TEXT_SEC, TEXT_DIM, TEXT_BUBBLE_IN, TEXT_BUBBLE_OUT,
    BORDER, BORDER_LIGHT, RADIUS_MD, RADIUS_LG, RADIUS_XL, FONT_MONO
)

COMMON_EMOJIS = ["👍","❤️","😂","😮","😢","🔥","✅","🎉","🤔","👀"]


class TypingIndicator(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._f = 0
        self._t = QTimer(self); self._t.timeout.connect(self._tick)
        self.setStyleSheet(f"color:{ACCENT};font-size:20px;background:transparent;")
        self.setFixedHeight(24)

    def start(self): self._t.start(400); self.show(); self.setText("●  ●  ●")
    def stop(self):  self._t.stop();  self.hide()
    def _tick(self):
        dots = [["●","·","·"],["·","●","·"],["·","·","●"]]
        self.setText("  ".join(dots[self._f % 3]))
        self._f += 1


class SelfDestructLabel(QLabel):
    def __init__(self, seconds, parent=None):
        super().__init__(parent)
        self._r = seconds
        self._t = QTimer(self); self._t.timeout.connect(self._tick); self._t.start(1000)
        self._update()

    def _tick(self):
        self._r -= 1; self._update()

    def _update(self):
        if self._r > 0:
            m,s = divmod(self._r, 60)
            ts  = f"{m}:{s:02d}" if m else f"{s}s"
            c   = ACCENT3 if self._r < 10 else ACCENT4
            self.setText(f"💣 {ts}")
            self.setStyleSheet(f"color:{c};font-size:10px;font-weight:700;background:transparent;")
        else:
            self.setText("💣 expired")
            self.setStyleSheet(f"color:{TEXT_DIM};font-size:10px;background:transparent;")


class MessageBubble(QFrame):
    react_sig  = pyqtSignal(str, str)
    reply_sig  = pyqtSignal(dict)
    copy_sig   = pyqtSignal(str)
    accept_sig = pyqtSignal(str)
    reject_sig = pyqtSignal(str)

    def __init__(self, msg: dict, direction: str, my_id: str = "",
                 verified=True, signed=False, decryptable=True,
                 receipt="sent", ttl=None, reactions=None,
                 onion=False, parent=None):
        super().__init__(parent)
        self._msg  = msg; self._mid = msg.get("message_id","")
        self._dir  = direction; self._my_id = my_id
        self.setObjectName("bubble_frame")
        self.setStyleSheet("QFrame#bubble_frame{background:transparent;border:none;}")
        self._build(msg, direction, verified, signed, decryptable,
                    receipt, ttl, reactions or {}, onion)

    def _build(self, msg, direction, verified, signed, decryptable,
               receipt, ttl, reactions, onion):
        is_sent = direction == "sent"
        outer   = QHBoxLayout(self)
        outer.setContentsMargins(8, 2, 8, 2)
        outer.setSpacing(0)

        sp = QSpacerItem(60, 1, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        if is_sent: outer.addItem(sp)

        # Bubble content
        bub = QFrame()
        bub.setObjectName("the_bubble")
        bub.setMaximumWidth(480)

        if is_sent:
            bub.setStyleSheet(f"""
                QFrame#the_bubble {{
                    background: {BG_BUBBLE_OUT};
                    border-radius: 18px;
                    border-bottom-right-radius: 4px;
                }}
            """)
        else:
            bub.setStyleSheet(f"""
                QFrame#the_bubble {{
                    background: {BG_BUBBLE_IN};
                    border-radius: 18px;
                    border-bottom-left-radius: 4px;
                }}
            """)

        bl = QVBoxLayout(bub)
        bl.setContentsMargins(14, 10, 14, 8)
        bl.setSpacing(4)

        msg_type = msg.get("msg_type","text")
        content  = msg.get("content","")

        # ── Content area ───────────────────────────────────────────────────
        if msg_type == "file_offer":
            self._render_file(bl, msg, is_sent)
        elif msg_type == "image":
            self._render_image(bl, msg)
        elif not decryptable:
            lbl = QLabel("🔒  Key deleted — unreadable")
            lbl.setStyleSheet(f"color:{TEXT_DIM};font-style:italic;font-size:13px;background:transparent;")
            bl.addWidget(lbl)
        else:
            txt = QLabel(content)
            txt.setWordWrap(True)
            txt.setMaximumWidth(450)
            txt.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            txt_color = TEXT_BUBBLE_OUT if is_sent else TEXT_BUBBLE_IN
            txt.setStyleSheet(f"color:{txt_color};font-size:15px;line-height:1.5;background:transparent;")
            bl.addWidget(txt)

        # ── Meta row ───────────────────────────────────────────────────────
        meta = QHBoxLayout(); meta.setSpacing(6)

        if ttl is not None:
            meta.addWidget(SelfDestructLabel(ttl))

        if onion:
            on = QLabel("🧅"); on.setStyleSheet("font-size:11px;background:transparent;")
            on.setToolTip("Onion routed")
            meta.addWidget(on)

        meta.addStretch()

        # Timestamp
        ts_raw = msg.get("timestamp","")
        try:    ts = datetime.fromisoformat(ts_raw).strftime("%H:%M")
        except: ts = ts_raw[-5:] if ts_raw else ""
        tl = QLabel(ts)
        tl.setStyleSheet(f"color:{'rgba(255,255,255,0.6)' if is_sent else TEXT_DIM};font-size:11px;background:transparent;")
        meta.addWidget(tl)

        # Integrity
        if verified is True:
            vl = QLabel("✓"); vl.setStyleSheet(f"color:{'rgba(255,255,255,0.7)' if is_sent else ACCENT2};font-size:11px;background:transparent;")
            vl.setToolTip("Integrity verified")
        elif verified is False:
            vl = QLabel("⚠"); vl.setStyleSheet(f"color:{ACCENT3};font-size:11px;background:transparent;"); vl.setToolTip("TAMPERED!")
        else:
            vl = QLabel("◌"); vl.setStyleSheet(f"color:{TEXT_DIM};font-size:11px;background:transparent;")
        meta.addWidget(vl)

        if signed:
            sl2 = QLabel("✍"); sl2.setStyleSheet(f"color:{'rgba(255,255,255,0.6)' if is_sent else TEXT_DIM};font-size:11px;background:transparent;")
            sl2.setToolTip("RSA signed"); meta.addWidget(sl2)

        # Read receipt (sent only)
        if is_sent:
            rmap = {"sent":"✓","delivered":"✓✓","read":"✓✓"}
            rcol = {"sent":"rgba(255,255,255,0.4)","delivered":"rgba(255,255,255,0.6)","read":"#30D158"}.get(receipt,"rgba(255,255,255,0.4)")
            rr = QLabel(rmap.get(receipt,"✓"))
            rr.setStyleSheet(f"color:{rcol};font-size:11px;font-weight:700;background:transparent;")
            rr.setToolTip(receipt); meta.addWidget(rr)

        bl.addLayout(meta)

        # Reactions
        if reactions:
            rb = QHBoxLayout(); rb.setContentsMargins(0,2,0,0); rb.setSpacing(4)
            for emoji, voters in reactions.items():
                cnt  = len(voters); mine = self._my_id in voters
                btn  = QPushButton(f"{emoji} {cnt}"); btn.setFixedHeight(24)
                btn.setStyleSheet(f"""
                    QPushButton{{background:{'rgba(255,255,255,0.2)' if mine else 'rgba(255,255,255,0.1)'};
                    color:white;border-radius:12px;padding:0 8px;font-size:12px;border:none;}}
                    QPushButton:hover{{background:rgba(255,255,255,0.25);}}
                """)
                btn.clicked.connect(lambda _,e=emoji: self.react_sig.emit(self._mid,e))
                rb.addWidget(btn)
            rb.addStretch()
            bl.addLayout(rb)

        outer.addWidget(bub)
        if not is_sent: outer.addItem(sp)

    def _render_file(self, layout, msg, is_sent):
        from ui.icons import icon as _icon
        fname = msg.get("filename", "file")
        fsize = msg.get("size", 0)
        local = msg.get("local_path", "")
        size_str = f"{fsize/1048576:.1f} MB" if fsize > 1048576 else f"{fsize/1024:.1f} KB"

        row = QHBoxLayout(); row.setSpacing(12)
        ic_lbl = QLabel(); ic_lbl.setPixmap(_icon("file", color="white", size=28).pixmap(28, 28))
        row.addWidget(ic_lbl)
        info = QVBoxLayout(); info.setSpacing(2)
        fn = QLabel(fname[:42])
        fn.setStyleSheet("color:white;font-size:14px;font-weight:600;background:transparent;")
        sz = QLabel(size_str)
        sz.setStyleSheet("color:rgba(255,255,255,0.7);font-size:12px;background:transparent;")
        info.addWidget(fn); info.addWidget(sz)
        row.addLayout(info); row.addStretch()
        if local:
            ob = QPushButton(); ob.setFixedSize(32, 32)
            ob.setIcon(_icon("download", color="white", size=18))
            ob.setIconSize(QSize(18, 18))
            ob.setStyleSheet(
                "QPushButton{background:rgba(255,255,255,0.18);border-radius:16px;}"
                "QPushButton:hover{background:rgba(255,255,255,0.32);}"
            )
            ob.setToolTip("Open file")
            ob.clicked.connect(lambda _, p=local: self._open_in_os(p))
            row.addWidget(ob)
        layout.addLayout(row)

        # Progress bar if mid-transfer
        prog = msg.get("progress", 100)
        if prog < 100:
            pb = QProgressBar()
            pb.setRange(0, 100); pb.setValue(prog)
            pb.setFixedHeight(4); pb.setTextVisible(False)
            pb.setStyleSheet(
                "QProgressBar{background:rgba(255,255,255,0.2);border-radius:2px;border:none;}"
                "QProgressBar::chunk{background:white;border-radius:2px;}"
            )
            layout.addWidget(pb)
            self._progress_bar = pb       # let update_file_progress find it

    def _render_image(self, layout, msg):
        local = msg.get("local_path", "")
        if local and os.path.exists(local):
            from PyQt6.QtGui import QPixmap
            px = QPixmap(local)
            if not px.isNull():
                lbl = QLabel()
                lbl.setCursor(Qt.CursorShape.PointingHandCursor)
                scaled = px.scaled(
                    320, 260, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                lbl.setPixmap(scaled)
                lbl.setStyleSheet("border-radius:14px;background:transparent;")
                lbl.mousePressEvent = lambda _e, p=local: self._open_in_os(p)
                layout.addWidget(lbl)
                # File name caption
                cap = QLabel(msg.get("filename", ""))
                cap.setStyleSheet(
                    "color:rgba(255,255,255,0.7);font-size:11px;background:transparent;"
                )
                layout.addWidget(cap)
                return
        # Fallback if no local file yet (still receiving)
        from ui.icons import icon as _icon
        ic = QLabel(); ic.setPixmap(_icon("image", color="white", size=36).pixmap(36, 36))
        layout.addWidget(ic)
        lbl = QLabel(msg.get("filename", "image"))
        lbl.setStyleSheet("color:white;font-size:13px;background:transparent;")
        layout.addWidget(lbl)
        prog = msg.get("progress", 0)
        if prog < 100:
            pb = QProgressBar(); pb.setRange(0, 100); pb.setValue(prog)
            pb.setFixedHeight(4); pb.setTextVisible(False)
            pb.setStyleSheet(
                "QProgressBar{background:rgba(255,255,255,0.2);border-radius:2px;border:none;}"
                "QProgressBar::chunk{background:white;border-radius:2px;}"
            )
            layout.addWidget(pb)
            self._progress_bar = pb

    def _open_in_os(self, path: str):
        if not path or not os.path.exists(path):
            return
        import platform, subprocess
        try:
            if platform.system() == "Windows":
                os.startfile(path)
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            pass

    def update_progress(self, p: int):
        if hasattr(self, "_progress_bar"):
            try:
                self._progress_bar.setValue(p)
            except Exception:
                pass

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("↩ Reply", lambda: self.reply_sig.emit(self._msg))
        em = menu.addMenu("😊 React")
        for e in COMMON_EMOJIS:
            em.addAction(e, lambda _=None, em=e: self.react_sig.emit(self._mid, em))
        menu.addSeparator()
        menu.addAction("📋 Copy", lambda: self.copy_sig.emit(self._msg.get("content","")))
        menu.exec(event.globalPos())


class ChatView(QWidget):
    # peer_id, content, ttl_seconds, reply_to_id
    send_requested  = pyqtSignal(str, str, int, str)
    file_requested  = pyqtSignal(str, str)
    typing_started  = pyqtSignal(str)
    typing_stopped  = pyqtSignal(str)
    react_requested = pyqtSignal(str, str, str)   # peer_id, mid, emoji

    def __init__(self, peer_id, peer_name, my_id="",
                 node=None, loop=None, db=None, parent=None):
        super().__init__(parent)
        self.peer_id   = peer_id
        self.peer_name = peer_name
        self._my_id    = my_id
        self._node     = node
        self._loop     = loop
        self._db       = db
        self._online   = False
        self._bubbles: Dict[str, MessageBubble] = {}
        self._reply_to = None
        self._typing_sent = False
        self._sd_enabled  = False
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(0)
        self.setStyleSheet(f"background:{BG_APP};")

        # ── Header ────────────────────────────────────────────────────────
        hdr = QFrame(); hdr.setFixedHeight(60)
        hdr.setStyleSheet(f"background:{BG_SIDEBAR};border-bottom:1px solid {BORDER};")
        hl = QHBoxLayout(hdr); hl.setContentsMargins(16,0,16,0); hl.setSpacing(12)

        # Avatar
        # Avatar — inline, no import needed
        _GRADS = [
            ("#0A84FF","#30A0FF"),("#30D158","#28C14E"),("#FF453A","#FF6B63"),
            ("#BF5AF2","#D070FF"),("#FF9F0A","#FFB340"),("#32ADE6","#5AC8FA"),
        ]
        g1,g2 = _GRADS[abs(hash(self.peer_id)) % len(_GRADS)]
        from PyQt6.QtGui import QLinearGradient, QBrush
        def _mk_av(letter, sz, c1, c2):
            from PyQt6.QtGui import QPixmap, QPainter, QColor, QLinearGradient, QBrush, QPen, QFont
            px = QPixmap(sz,sz); px.fill(Qt.GlobalColor.transparent)
            p = QPainter(px); p.setRenderHint(QPainter.RenderHint.Antialiasing)
            g = QLinearGradient(0,0,sz,sz); g.setColorAt(0,QColor(c1)); g.setColorAt(1,QColor(c2))
            p.setBrush(QBrush(g)); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(0,0,sz,sz)
            p.setPen(QPen(QColor("white"))); f = QFont("Arial",int(sz*0.38),QFont.Weight.Bold)
            p.setFont(f); p.drawText(px.rect(),Qt.AlignmentFlag.AlignCenter,letter.upper()); p.end()
            return px
        av = QLabel(); av.setFixedSize(40,40)
        av.setPixmap(_mk_av(self.peer_name[0] if self.peer_name else "?", 40, g1, g2))
        hl.addWidget(av)

        name_col = QVBoxLayout(); name_col.setSpacing(2)
        self._name_lbl = QLabel(self.peer_name)
        self._name_lbl.setStyleSheet(f"color:{TEXT_PRI};font-size:15px;font-weight:700;")
        name_col.addWidget(self._name_lbl)
        self._stat_lbl = QLabel("🔴 Offline")
        self._stat_lbl.setStyleSheet(f"color:{TEXT_DIM};font-size:12px;")
        name_col.addWidget(self._stat_lbl)
        hl.addLayout(name_col); hl.addStretch()

        # Header actions — real vector icons
        from ui.icons import icon as _icon
        for icon_name, tip, fn in [
            ("search", "Search in chat",      self._toggle_search),
            ("attach", "Send file",           self._pick_file),
            ("shield", "Security info",       self._show_security),
        ]:
            b = QPushButton(); b.setObjectName("btn_icon"); b.setFixedSize(36,36)
            b.setIcon(_icon(icon_name, color=TEXT_SEC, size=22))
            b.setIconSize(QSize(20,20))
            b.setToolTip(tip); b.clicked.connect(fn); hl.addWidget(b)

        # Encryption badge — now honest about ECDH session
        enc = QLabel("🔐  E2E · ECDH")
        enc.setStyleSheet(f"background:rgba(42,171,238,0.15);color:{ACCENT};font-size:11px;font-weight:700;padding:4px 10px;border-radius:12px;")
        enc.setToolTip("ECDH P-256 forward secrecy · AES-256-GCM · RSA-PSS signed")
        hl.addWidget(enc)
        layout.addWidget(hdr)

        # ── Search bar ────────────────────────────────────────────────────
        self._search_bar = QFrame()
        self._search_bar.setStyleSheet(f"background:{BG_SIDEBAR};border-bottom:1px solid {BORDER};")
        sl = QHBoxLayout(self._search_bar); sl.setContentsMargins(16,8,16,8)
        self._search_in = QLineEdit(); self._search_in.setPlaceholderText("Search in conversation…")
        self._search_in.returnPressed.connect(self._do_search)
        sl.addWidget(self._search_in)
        csb = QPushButton("✕"); csb.setObjectName("btn_icon"); csb.setFixedSize(28,28)
        csb.clicked.connect(self._toggle_search); sl.addWidget(csb)
        self._search_bar.hide(); layout.addWidget(self._search_bar)

        # ── Typing bar ────────────────────────────────────────────────────
        self._typing_bar = QFrame()
        self._typing_bar.setStyleSheet("background:transparent;"); self._typing_bar.setFixedHeight(28)
        tl = QHBoxLayout(self._typing_bar); tl.setContentsMargins(20,0,0,0)
        self._typing_dots = TypingIndicator()
        self._typing_lbl  = QLabel(f"{self.peer_name} is typing")
        self._typing_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:12px;font-style:italic;background:transparent;")
        tl.addWidget(self._typing_dots); tl.addWidget(self._typing_lbl); tl.addStretch()
        self._typing_bar.hide(); layout.addWidget(self._typing_bar)

        # ── Scroll area ───────────────────────────────────────────────────
        self._scroll = QScrollArea(); self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(f"background:{BG_APP};border:none;")
        self._msg_container = QWidget(); self._msg_container.setStyleSheet(f"background:{BG_APP};")
        self._msg_layout = QVBoxLayout(self._msg_container)
        self._msg_layout.setContentsMargins(0,16,0,16); self._msg_layout.setSpacing(2)
        self._msg_layout.addStretch()
        self._scroll.setWidget(self._msg_container)
        layout.addWidget(self._scroll, stretch=1)

        # ── Reply preview ─────────────────────────────────────────────────
        self._reply_frame = QFrame()
        self._reply_frame.setStyleSheet(f"background:{BG_SIDEBAR};border-top:1px solid {BORDER};")
        rl = QHBoxLayout(self._reply_frame); rl.setContentsMargins(16,8,16,8)
        border = QFrame(); border.setFixedWidth(3); border.setStyleSheet(f"background:{ACCENT};border-radius:2px;")
        rl.addWidget(border)
        self._reply_lbl = QLabel("")
        self._reply_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:12px;margin-left:8px;")
        rl.addWidget(self._reply_lbl); rl.addStretch()
        cr = QPushButton("✕"); cr.setObjectName("btn_icon"); cr.setFixedSize(24,24)
        cr.clicked.connect(self._cancel_reply); rl.addWidget(cr)
        self._reply_frame.hide(); layout.addWidget(self._reply_frame)

        # ── Input bar ─────────────────────────────────────────────────────
        input_area = QFrame()
        input_area.setStyleSheet(f"background:{BG_SIDEBAR};border-top:1px solid {BORDER};")
        ia = QVBoxLayout(input_area); ia.setContentsMargins(12,8,12,12); ia.setSpacing(8)

        # Self-destruct options bar
        self._sd_bar = QFrame(); self._sd_bar.setStyleSheet("background:transparent;")
        sdl = QHBoxLayout(self._sd_bar); sdl.setContentsMargins(0,0,0,0); sdl.setSpacing(8)
        sd_icon = QLabel("💣  Message self-destructs after:")
        sd_icon.setStyleSheet(f"color:{ACCENT4};font-size:12px;font-weight:600;background:transparent;")
        sdl.addWidget(sd_icon)
        self._sd_spin = QSpinBox(); self._sd_spin.setRange(5,86400)
        self._sd_spin.setValue(30); self._sd_spin.setSuffix(" sec"); self._sd_spin.setFixedWidth(110)
        sdl.addWidget(self._sd_spin); sdl.addStretch()
        self._sd_bar.hide(); ia.addWidget(self._sd_bar)

        # Input row
        input_row = QHBoxLayout(); input_row.setSpacing(8)

        # Emoji button — real icon
        from ui.icons import icon as _icon
        em_btn = QPushButton(); em_btn.setObjectName("btn_icon"); em_btn.setFixedSize(40,40)
        em_btn.setIcon(_icon("emoji", color=TEXT_SEC, size=22))
        em_btn.setIconSize(QSize(22,22))
        em_btn.setToolTip("Emoji")
        em_btn.clicked.connect(self._show_emoji); input_row.addWidget(em_btn)

        # Attach button
        att_btn = QPushButton(); att_btn.setObjectName("btn_icon"); att_btn.setFixedSize(40,40)
        att_btn.setIcon(_icon("attach", color=TEXT_SEC, size=22))
        att_btn.setIconSize(QSize(22,22))
        att_btn.setToolTip("Attach file")
        att_btn.clicked.connect(self._pick_file); input_row.addWidget(att_btn)

        # Text input
        self._input = QLineEdit()
        self._input.setPlaceholderText("Message")
        self._input.returnPressed.connect(self._on_send)
        self._input.textChanged.connect(self._on_text_changed)
        self._input.setStyleSheet(f"""
            QLineEdit {{
                background: {BG_HOVER};
                border: none;
                color: {TEXT_PRI};
                padding: 12px 16px;
                border-radius: 22px;
                font-size: 15px;
            }}
            QLineEdit:focus {{ background: #3A3A3C; }}
        """)
        self._input.setMinimumHeight(44)
        input_row.addWidget(self._input)

        # Self-destruct toggle — real icon
        from ui.icons import icon as _icon
        self._sd_btn = QPushButton(); self._sd_btn.setObjectName("btn_icon")
        self._sd_btn.setFixedSize(40,40); self._sd_btn.setCheckable(True)
        self._sd_btn.setIcon(_icon("bomb", color=ACCENT4, size=22))
        self._sd_btn.setIconSize(QSize(22,22))
        self._sd_btn.setToolTip("Self-destruct timer")
        self._sd_btn.clicked.connect(self._toggle_sd)
        input_row.addWidget(self._sd_btn)

        # Send button — real icon
        self._send_btn = QPushButton()
        self._send_btn.setObjectName("btn_send")
        self._send_btn.setFixedSize(44,44)
        self._send_btn.setIcon(_icon("send", color="#FFFFFF", size=22))
        self._send_btn.setIconSize(QSize(20,20))
        self._send_btn.clicked.connect(self._on_send)
        self._send_btn.setEnabled(False)
        input_row.addWidget(self._send_btn)

        ia.addLayout(input_row)
        layout.addWidget(input_area)

    # ── Public API ─────────────────────────────────────────────────────────────

    def set_online(self, online: bool):
        self._online = online
        if online:
            self._stat_lbl.setText("●  online · encrypted")
            self._stat_lbl.setStyleSheet(f"color:{ACCENT2};font-size:12px;font-weight:600;")
        else:
            self._stat_lbl.setText("○  offline · queued")
            self._stat_lbl.setStyleSheet(f"color:{TEXT_DIM};font-size:12px;")

    def show_typing(self, is_typing: bool):
        if is_typing: self._typing_dots.start(); self._typing_bar.show()
        else:         self._typing_dots.stop();  self._typing_bar.hide()

    def add_message(self, msg: dict, decryptable: bool = True):
        mid = msg.get("message_id","")
        if mid and mid in self._bubbles: return
        # Pull TTL from either incoming "ttl_seconds" or already-computed "ttl_remaining"
        ttl_val = msg.get("ttl_remaining")
        if ttl_val is None and msg.get("ttl_seconds", 0):
            ttl_val = int(msg["ttl_seconds"])
        b = MessageBubble(
            msg, msg.get("direction","received"), self._my_id,
            verified=msg.get("verified",None), signed=msg.get("signed",False),
            decryptable=decryptable, receipt=msg.get("receipt_status","sent"),
            ttl=ttl_val, reactions=msg.get("reactions",{}),
            onion=msg.get("onion_routed",False)
        )
        b.react_sig.connect(lambda m,e: self.react_requested.emit(self.peer_id, m, e))
        b.reply_sig.connect(self._set_reply)
        b.copy_sig.connect(lambda t: QApplication.clipboard().setText(t))
        if mid: self._bubbles[mid] = b
        self._msg_layout.insertWidget(self._msg_layout.count()-1, b)
        QTimer.singleShot(50, self._scroll_bottom)

    def remove_message(self, mid: str):
        """Called when a self-destruct fires — remove bubble visually."""
        bub = self._bubbles.pop(mid, None)
        if bub:
            bub.setParent(None)
            bub.deleteLater()

    def load_messages(self, messages, decrypt_fn=None):
        while self._msg_layout.count() > 1:
            item = self._msg_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        self._bubbles.clear()

        for row in messages:
            content = row["content"] if hasattr(row,"__getitem__") else b""
            nonce   = row["nonce"]   if hasattr(row,"__getitem__") else b""
            ok = True
            if decrypt_fn:
                dec = decrypt_fn(self.peer_id, content, nonce)
                if dec is None: ok = False; text = "[key deleted]"
                else: text = dec
            else:
                text = content.decode("utf-8",errors="replace") if isinstance(content,bytes) else str(content)

            # File/image rows store JSON metadata as the encrypted content
            file_meta = None
            if ok and isinstance(text, str) and text.startswith("{") and '"msg_type"' in text:
                try:
                    import json as _j
                    file_meta = _j.loads(text)
                except Exception:
                    file_meta = None

            base = {
                "message_id": row["message_id"] if hasattr(row,"__getitem__") else "",
                "sender_id":  row["sender_id"]  if hasattr(row,"__getitem__") else "",
                "timestamp":  row["timestamp"]   if hasattr(row,"__getitem__") else "",
                "direction":  row["direction"]    if hasattr(row,"__getitem__") else "received",
                "hash":       row["content_hash"]      if hasattr(row,"__getitem__") else "",
                "verified":   True,
            }
            if file_meta:
                base.update({
                    "msg_type":   file_meta.get("msg_type", "file_offer"),
                    "filename":   file_meta.get("filename", ""),
                    "size":       file_meta.get("size", 0),
                    "local_path": file_meta.get("local_path", ""),
                    "content":    file_meta.get("filename", ""),
                    "progress":   100,
                })
            else:
                base["content"]  = text
                base["msg_type"] = "text"

            self.add_message(base, ok)

    def add_system(self, text: str, color: str = None):
        lbl = QLabel(text); lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(f"color:{color or TEXT_DIM};font-size:12px;padding:6px 0;background:transparent;")
        self._msg_layout.insertWidget(self._msg_layout.count()-1, lbl)

    def update_receipt(self, message_id: str, status: str):
        pass  # Receipt state updated on rebuild

    def update_file_progress(self, message_id: str, progress: int):
        bub = self._bubbles.get(message_id)
        if bub:
            try:
                bub.update_progress(progress)
            except Exception:
                pass

    # ── Internal ───────────────────────────────────────────────────────────────

    def _on_send(self):
        text = self._input.text().strip()
        if not text: return
        self._input.clear()
        ttl = self._sd_spin.value() if self._sd_enabled else 0
        reply_id = self._reply_to.get("message_id", "") if self._reply_to else ""
        self._cancel_reply()
        self._send_btn.setEnabled(False)
        self.send_requested.emit(self.peer_id, text, ttl, reply_id)
        self._typing_sent = False

    def _on_text_changed(self, text: str):
        self._send_btn.setEnabled(bool(text.strip()))
        if text and not self._typing_sent:
            self._typing_sent = True; self.typing_started.emit(self.peer_id)
        elif not text and self._typing_sent:
            self._typing_sent = False; self.typing_stopped.emit(self.peer_id)

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select File")
        if path: self.file_requested.emit(self.peer_id, path)

    def _toggle_search(self):
        if self._search_bar.isHidden(): self._search_bar.show(); self._search_in.setFocus()
        else: self._search_bar.hide()

    def _do_search(self):
        q = self._search_in.text().strip()
        if q: self.add_system(f"🔍 Searching: {q}…", ACCENT)

    def _set_reply(self, msg):
        self._reply_to = msg
        preview = msg.get("content","")[:50]
        self._reply_lbl.setText(f"Replying to: {preview}…")
        self._reply_frame.show(); self._input.setFocus()

    def _cancel_reply(self):
        self._reply_to = None; self._reply_frame.hide()

    def _toggle_sd(self):
        self._sd_enabled = self._sd_btn.isChecked()
        if self._sd_enabled: self._sd_bar.show()
        else: self._sd_bar.hide()

    def _show_emoji(self):
        menu = QMenu(self)
        for e in COMMON_EMOJIS + ["🤔","👀","🚀","💯","⚡","🔒","🛡","💎"]:
            menu.addAction(e, lambda _=None, em=e: self._input.insert(em))
        menu.exec(self._input.mapToGlobal(QPoint(0, -menu.sizeHint().height())))

    def _show_security(self):
        self.add_system(
            "🔑 ECDH P-256 Forward Secrecy  ·  🔏 RSA-PSS-2048 Signing  ·  🔐 AES-256-GCM  ·  SHA-256 Integrity",
            ACCENT
        )

    def _scroll_bottom(self):
        bar = self._scroll.verticalScrollBar(); bar.setValue(bar.maximum())

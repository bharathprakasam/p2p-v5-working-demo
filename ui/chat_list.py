"""
ui/chat_list.py  v3.1 - WhatsApp-style chat list.
ALL BUGS FIXED:
  - Accept/Reject always visible on pending cards
  - _rebuild never deletes widgets still in use
  - connect button wired correctly per-item
  - Pending tab filter fixed
  - Banner shows count of pending requests
"""
from datetime import datetime
from typing import Dict, Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QLineEdit, QMenu, QApplication
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPixmap, QPainter, QBrush, QLinearGradient, QPen, QFont

from ui.theme import (
    BG_APP, BG_SIDEBAR, BG_CHAT_LIST, BG_CARD, BG_HOVER,
    ACCENT, ACCENT2, ACCENT3, ACCENT4,
    TEXT_PRI, TEXT_SEC, TEXT_DIM, BORDER,
)

AVATAR_GRADIENTS = [
    ("#0A84FF","#30A0FF"), ("#30D158","#28C14E"), ("#FF453A","#FF6B63"),
    ("#BF5AF2","#D070FF"), ("#FF9F0A","#FFB340"), ("#32ADE6","#5AC8FA"),
    ("#FF375F","#FF6082"), ("#4CD964","#5AC85A"),
]

def _make_avatar(letter, size, c1, c2):
    px = QPixmap(size, size); px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0,0,size,size); g.setColorAt(0,QColor(c1)); g.setColorAt(1,QColor(c2))
    p.setBrush(QBrush(g)); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(0,0,size,size)
    p.setPen(QPen(QColor("white"))); f = QFont("Arial",int(size*0.38),QFont.Weight.Bold); p.setFont(f)
    p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, letter.upper()); p.end(); return px



# Public alias for backward compatibility
make_avatar_px = _make_avatar
AVATAR_GRADIENTS = AVATAR_GRADIENTS  # already defined above

class PeerListItem(QFrame):
    clicked     = pyqtSignal(str)
    approve_sig = pyqtSignal(str)
    reject_sig  = pyqtSignal(str)
    connect_sig = pyqtSignal(str, str, int)

    def __init__(self, peer, connected=False, is_pending=False, parent=None):
        super().__init__(parent)
        self.peer_id     = peer.get("peer_id","")
        self._peer       = dict(peer)
        self._connected  = connected
        self._is_pending = is_pending
        self._active     = False
        self._typing     = False
        self._unread     = 0
        self._last_msg   = ""
        self._last_ts    = ""
        self._build()

    def _build(self):
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(72)
        self._refresh_style()
        outer = QVBoxLayout(self); outer.setContentsMargins(12,8,12,0); outer.setSpacing(0)

        # Top row
        top = QHBoxLayout(); top.setSpacing(10); top.setContentsMargins(0,0,0,6)

        # Avatar + online dot
        name = self._peer.get("name","?")
        g1,g2 = AVATAR_GRADIENTS[abs(hash(self.peer_id)) % len(AVATAR_GRADIENTS)]
        av_frame = QFrame(); av_frame.setFixedSize(48,48)
        av = QLabel(av_frame); av.setFixedSize(48,48)
        av.setPixmap(_make_avatar(name[0] if name else "?", 48, g1, g2))
        av.setScaledContents(True)
        self._dot = QLabel(av_frame); self._dot.setFixedSize(13,13); self._dot.move(35,35)
        self._dot.setStyleSheet(
            f"background:{'#30D158' if self._connected else '#636366'};"
            f"border-radius:6px;border:2px solid {BG_CHAT_LIST};"
        )
        self._dot.raise_()
        top.addWidget(av_frame)

        # Info column
        info = QVBoxLayout(); info.setSpacing(3)
        nr = QHBoxLayout(); nr.setSpacing(4)
        self._name_lbl = QLabel(name[:22]+("..." if len(name)>22 else ""))
        self._name_lbl.setStyleSheet(f"color:{TEXT_PRI};font-size:15px;font-weight:600;")
        nr.addWidget(self._name_lbl); nr.addStretch()
        self._ts_lbl = QLabel(""); self._ts_lbl.setStyleSheet(f"color:{TEXT_DIM};font-size:11px;")
        nr.addWidget(self._ts_lbl); info.addLayout(nr)

        sr = QHBoxLayout(); sr.setSpacing(4)
        self._sub_lbl = QLabel(self._sub_text())
        self._sub_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;")
        sr.addWidget(self._sub_lbl); sr.addStretch()

        # Unread badge
        self._badge = QLabel(""); self._badge.setFixedSize(20,20)
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge.setStyleSheet(
            f"background:{ACCENT};color:white;border-radius:10px;font-size:11px;font-weight:700;")
        self._badge.hide(); sr.addWidget(self._badge)

        # Connect button for discovered/offline peers
        ip   = self._peer.get("last_ip","")
        port = int(self._peer.get("last_port",47778) or 47778)
        status = self._peer.get("status","discovered")
        if not self._connected and not self._is_pending and ip and status != "blocked":
            cb = QPushButton("+"); cb.setFixedSize(28,28)
            cb.setToolTip(f"Connect to {ip}")
            cb.setStyleSheet(f"""
                QPushButton{{background:rgba(10,132,255,0.15);color:{ACCENT};
                border:1px solid {ACCENT};border-radius:14px;font-size:14px;font-weight:700;}}
                QPushButton:hover{{background:rgba(10,132,255,0.35);}}
            """)
            pid_cap,ip_cap,port_cap = self.peer_id, ip, port
            cb.clicked.connect(lambda _,p=pid_cap,i=ip_cap,po=port_cap:
                               self.connect_sig.emit(p,i,po))
            sr.addWidget(cb)

        info.addLayout(sr)
        top.addLayout(info)
        outer.addLayout(top)

        # Accept / Reject row — ONLY for inbound pending
        if self._is_pending:
            ar = QHBoxLayout(); ar.setContentsMargins(58,2,0,10); ar.setSpacing(8)

            rej = QPushButton("✕  Reject"); rej.setFixedHeight(30)
            rej.setStyleSheet(f"""
                QPushButton{{background:rgba(255,69,58,0.15);color:{ACCENT3};
                border:1px solid {ACCENT3};border-radius:15px;
                font-size:12px;font-weight:700;padding:0 16px;}}
                QPushButton:hover{{background:rgba(255,69,58,0.35);}}
            """)
            pid_r = self.peer_id
            rej.clicked.connect(lambda _,p=pid_r: self.reject_sig.emit(p))

            acc = QPushButton("✓  Accept"); acc.setFixedHeight(30)
            acc.setStyleSheet(f"""
                QPushButton{{background:rgba(48,209,88,0.15);color:{ACCENT2};
                border:1px solid {ACCENT2};border-radius:15px;
                font-size:12px;font-weight:700;padding:0 16px;}}
                QPushButton:hover{{background:rgba(48,209,88,0.35);}}
            """)
            pid_a = self.peer_id
            acc.clicked.connect(lambda _,p=pid_a: self.approve_sig.emit(p))

            ar.addWidget(rej); ar.addWidget(acc); ar.addStretch()
            outer.addLayout(ar)

        # Divider
        div = QFrame(); div.setFixedHeight(1)
        div.setStyleSheet(f"background:{BORDER};"); outer.addWidget(div)

    def _sub_text(self):
        if self._is_pending:   return "● wants to connect — accept or reject"
        if self._typing:       return "typing…"
        if self._last_msg:     return self._last_msg[:42]+("…" if len(self._last_msg)>42 else "")
        if self._connected:    return "online · end-to-end encrypted"
        s = self._peer.get("status","discovered")
        if s == "trusted":     return "offline · messages queued"
        if s == "pending":     return "waiting for connection…"
        ip = self._peer.get("last_ip","")
        return f"Discovered · {ip}" if ip else "Discovered on network"

    def _refresh_style(self):
        bg = "rgba(10,132,255,0.1)" if self._active else "transparent"
        self.setStyleSheet(f"QFrame{{background:{bg};border-radius:10px;}}")

    def set_active(self, a):
        self._active = a; self._refresh_style()

    def set_online(self, online):
        self._connected = online
        self._dot.setStyleSheet(
            f"background:{'#30D158' if online else '#636366'};"
            f"border-radius:6px;border:2px solid {BG_CHAT_LIST};")
        self._sub_lbl.setText(self._sub_text())

    def set_typing(self, typing):
        self._typing = typing; self._sub_lbl.setText(self._sub_text())
        self._sub_lbl.setStyleSheet(
            f"color:{ACCENT};font-size:13px;font-style:italic;" if typing
            else f"color:{TEXT_SEC};font-size:13px;")

    def set_unread(self, count):
        self._unread = count
        if count > 0:
            self._badge.setText(str(count) if count<100 else "99+"); self._badge.show()
        else: self._badge.hide()

    def update_last_msg(self, msg, ts):
        self._last_msg = msg; self._last_ts = ts
        self._sub_lbl.setText(self._sub_text())
        try:
            dt = datetime.fromisoformat(ts); now = datetime.utcnow()
            self._ts_lbl.setText(dt.strftime("%H:%M") if (now-dt).days==0
                                  else dt.strftime("%d/%m"))
        except Exception: pass

    def mousePressEvent(self, event):
        if not self._is_pending: self.clicked.emit(self.peer_id)
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        ip   = self._peer.get("last_ip",""); port = int(self._peer.get("last_port",47778) or 47778)
        status = self._peer.get("status","discovered")
        if not self._connected and ip and status!="blocked":
            p,i,po = self.peer_id,ip,port
            menu.addAction("● Connect", lambda:self.connect_sig.emit(p,i,po))
        fp = self._peer.get("fingerprint","")
        if fp: menu.addAction("🔑  Copy Fingerprint", lambda:QApplication.clipboard().setText(fp))
        if self._is_pending:
            menu.addSeparator()
            p = self.peer_id
            menu.addAction("✓  Accept", lambda:self.approve_sig.emit(p))
            menu.addAction("✕  Reject", lambda:self.reject_sig.emit(p))
        if not menu.isEmpty(): menu.exec(event.globalPos())


# ═══════════════════════════════════════════════════════════════════════════════

class ChatListPanel(QWidget):
    peer_selected     = pyqtSignal(str)
    connect_requested = pyqtSignal(str, str, int)
    approve_requested = pyqtSignal(str)
    reject_requested  = pyqtSignal(str)

    def __init__(self, db, identity, parent=None):
        super().__init__(parent)
        self._db          = db
        self._identity    = identity
        self._items: Dict[str,PeerListItem] = {}
        self._pending: set = set()
        self._active_peer: Optional[str] = None
        self._filter_text = ""
        self._current_tab = "All"
        self._setup_ui()

    def _setup_ui(self):
        self.setStyleSheet(f"background:{BG_CHAT_LIST};border-right:1px solid {BORDER};")
        layout = QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(0)

        from ui.icons import icon as _icon
        from PyQt6.QtCore import QSize

        # Header
        hdr = QFrame(); hdr.setFixedHeight(60)
        hdr.setStyleSheet(f"background:{BG_SIDEBAR};border-bottom:1px solid {BORDER};")
        hl = QHBoxLayout(hdr); hl.setContentsMargins(20,0,12,0); hl.setSpacing(8)
        title = QLabel("Chats")
        title.setStyleSheet(f"color:{TEXT_PRI};font-size:19px;font-weight:700;letter-spacing:0.3px;")
        hl.addWidget(title); hl.addStretch()

        # Search toggle icon
        search_btn = QPushButton(); search_btn.setObjectName("btn_icon")
        search_btn.setFixedSize(36,36)
        search_btn.setIcon(_icon("search", color=TEXT_SEC, size=20))
        search_btn.setIconSize(QSize(20,20))
        search_btn.setToolTip("Search peers")
        hl.addWidget(search_btn)

        # Compose / new chat icon (Telegram)
        compose_btn = QPushButton(); compose_btn.setObjectName("btn_icon")
        compose_btn.setFixedSize(36,36)
        compose_btn.setIcon(_icon("edit", color=ACCENT, size=20))
        compose_btn.setIconSize(QSize(20,20))
        compose_btn.setToolTip("Search nearby peers in the Discover tab")
        hl.addWidget(compose_btn)
        layout.addWidget(hdr)

        # Pending banner
        self._banner = QFrame()
        self._banner.setStyleSheet(
            f"background:rgba(255,160,0,0.15);border-bottom:1px solid rgba(255,160,0,0.4);")
        bl = QHBoxLayout(self._banner); bl.setContentsMargins(16,10,16,10)
        self._banner_lbl = QLabel("")
        self._banner_lbl.setStyleSheet(f"color:{ACCENT4};font-size:12px;font-weight:600;")
        bl.addWidget(self._banner_lbl); self._banner.hide(); layout.addWidget(self._banner)

        # Search (toggleable)
        sf = QFrame(); sf.setStyleSheet(f"background:{BG_CHAT_LIST};")
        sl = QHBoxLayout(sf); sl.setContentsMargins(12,8,12,8); sl.setSpacing(8)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search")
        self._search.textChanged.connect(self._filter)
        sl.addWidget(self._search); layout.addWidget(sf)

        # Filter tabs
        tf = QFrame(); tf.setStyleSheet(f"background:{BG_CHAT_LIST};border-bottom:1px solid {BORDER};")
        tl = QHBoxLayout(tf); tl.setContentsMargins(12,4,12,4); tl.setSpacing(6)
        self._tab_btns = {}
        for label in ["All","Online","Trusted","Pending"]:
            btn = QPushButton(label); btn.setCheckable(True); btn.setFixedHeight(28)
            btn.setStyleSheet(f"""
                QPushButton{{background:transparent;color:{TEXT_SEC};border-radius:14px;
                font-size:12px;font-weight:600;padding:0 12px;border:none;}}
                QPushButton:checked{{background:{ACCENT};color:white;}}
                QPushButton:hover:!checked{{background:{BG_HOVER};color:{TEXT_PRI};}}
            """)
            lbl_cap = label
            btn.clicked.connect(lambda _=None,l=lbl_cap: self._set_tab(l))
            self._tab_btns[label] = btn; tl.addWidget(btn)
        tl.addStretch(); self._tab_btns["All"].setChecked(True); layout.addWidget(tf)

        # Scroll
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(f"background:{BG_CHAT_LIST};border:none;")
        self._list_container = QWidget(); self._list_container.setStyleSheet(f"background:{BG_CHAT_LIST};")
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(8,8,8,8); self._list_layout.setSpacing(2)
        self._list_layout.addStretch()
        scroll.setWidget(self._list_container); layout.addWidget(scroll, stretch=1)

        # Status bar
        self._status_bar = QLabel("🔒  End-to-end encrypted · No servers")
        self._status_bar.setAlignment(Qt.AlignmentFlag.AlignCenter); self._status_bar.setFixedHeight(32)
        self._status_bar.setStyleSheet(
            f"background:{BG_SIDEBAR};color:{TEXT_DIM};font-size:11px;border-top:1px solid {BORDER};")
        layout.addWidget(self._status_bar)

    # ── Public API ──────────────────────────────────────────────────────────

    def refresh_peers(self):
        peers = self._db.get_all_peers()
        for peer in peers:
            pid = peer["peer_id"] if hasattr(peer,"__getitem__") else peer.get("peer_id")
            if not pid or pid in self._pending or pid in self._items: continue
            p = dict(peer) if hasattr(peer,"keys") else peer
            item = PeerListItem(p, False, False)
            self._wire(item); self._items[pid] = item
        self._rebuild()

    def add_pending_request(self, peer_info: dict):
        pid = peer_info.get("peer_id","")
        if not pid: return
        self._pending.add(pid)
        old = self._items.pop(pid, None)
        if old: old.setParent(None); old.deleteLater()
        item = PeerListItem(peer_info, False, True)
        self._wire(item); self._items[pid] = item
        n = len(self._pending)
        self._banner_lbl.setText(
            f"● {n} incoming connection request{'s' if n>1 else ''} — scroll to Accept / Reject")
        self._banner.show(); self._rebuild()

    def set_peer_online(self, peer_id, online):
        if peer_id in self._items: self._items[peer_id].set_online(online)

    def set_active(self, peer_id):
        self._active_peer = peer_id
        for pid,item in self._items.items(): item.set_active(pid==peer_id)

    def set_unread(self, peer_id):
        if peer_id in self._items:
            item = self._items[peer_id]; item.set_unread(item._unread+1)

    def clear_unread(self, peer_id):
        if peer_id in self._items: self._items[peer_id].set_unread(0)

    def set_typing(self, peer_id, typing):
        if peer_id and peer_id in self._items: self._items[peer_id].set_typing(typing)

    def update_last_msg(self, peer_id, msg, ts):
        if peer_id in self._items: self._items[peer_id].update_last_msg(msg, ts)

    # ── Internal ──────────────────────────────────────────────────────────

    def _wire(self, item):
        item.clicked.connect(self.peer_selected)
        item.connect_sig.connect(self.connect_requested)
        item.approve_sig.connect(self._on_approve)
        item.reject_sig.connect(self._on_reject)

    def _on_approve(self, peer_id):
        self._pending.discard(peer_id)
        old = self._items.pop(peer_id, None)
        if old: old.setParent(None); old.deleteLater()
        self.approve_requested.emit(peer_id)
        if not self._pending: self._banner.hide()
        else: self._banner_lbl.setText(f"● {len(self._pending)} incoming request(s)")

    def _on_reject(self, peer_id):
        self._pending.discard(peer_id)
        old = self._items.pop(peer_id, None)
        if old: old.setParent(None); old.deleteLater()
        self.reject_requested.emit(peer_id)
        if not self._pending: self._banner.hide()
        else: self._banner_lbl.setText(f"● {len(self._pending)} incoming request(s)")
        self._rebuild()

    def _filter(self, text):
        self._filter_text = text.lower(); self._rebuild()

    def _set_tab(self, tab):
        self._current_tab = tab
        for l,b in self._tab_btns.items(): b.setChecked(l==tab)
        self._rebuild()

    def _rebuild(self):
        # Detach all items without deleting
        while self._list_layout.count() > 1:
            taken = self._list_layout.takeAt(0)
            w = taken.widget()
            if w: w.hide()

        ft = self._filter_text; shown = 0

        # Pending first
        for pid,item in self._items.items():
            if not item._is_pending: continue
            item.show()
            self._list_layout.insertWidget(self._list_layout.count()-1, item)
            shown += 1

        # Normal peers
        for pid,item in self._items.items():
            if item._is_pending: continue
            status = item._peer.get("status","discovered")
            conn   = item._connected
            if self._current_tab == "Online"  and not conn:           continue
            if self._current_tab == "Trusted" and status != "trusted": continue
            if self._current_tab == "Pending" and pid not in self._pending: continue
            name = item._peer.get("name","")
            if ft and ft not in name.lower() and ft not in pid.lower(): continue
            item.show()
            self._list_layout.insertWidget(self._list_layout.count()-1, item)
            shown += 1

        if shown == 0:
            el = QLabel(
                "No peers found\n\nDevices on your WiFi network\n"
                "appear here automatically\n\nMake sure both devices run\n"
                "the app on the same network")
            el.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.setStyleSheet(f"color:{TEXT_DIM};font-size:13px;padding:40px;")
            self._list_layout.insertWidget(0, el)

        total = len(self._items)
        self._status_bar.setText(
            f"🔒 E2E encrypted  ·  {total} peer{'s' if total!=1 else ''} known")

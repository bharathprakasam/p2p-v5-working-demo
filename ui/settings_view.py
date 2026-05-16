"""ui/settings_view.py - User profile, name, avatar, preferences."""
import os
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QFrame, QScrollArea, QFileDialog, QColorDialog,
    QGroupBox, QSpinBox, QComboBox, QCheckBox
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QBrush, QLinearGradient, QColor, QPen, QFont, QIcon

from ui.theme import (
    BG_APP, BG_SIDEBAR, BG_CARD, BG_HOVER, BG_HEADER,
    ACCENT, ACCENT2, ACCENT3, ACCENT4, ACCENT5,
    TEXT_PRI, TEXT_SEC, TEXT_DIM, BORDER, BORDER_LIGHT,
    RADIUS_MD, RADIUS_LG, FONT_MONO
)

PRESET_COLORS = [
    ("#0A84FF","#30A0FF"), ("#30D158","#28C14E"), ("#FF453A","#FF6B63"),
    ("#BF5AF2","#D070FF"), ("#FF9F0A","#FFB340"), ("#32ADE6","#5AC8FA"),
]


def make_avatar(letter, c1, c2, size=80):
    px = QPixmap(size, size); px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0,0,size,size)
    g.setColorAt(0,QColor(c1)); g.setColorAt(1,QColor(c2))
    p.setBrush(QBrush(g)); p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(0,0,size,size)
    p.setPen(QPen(QColor("white")))
    f = QFont("SF Pro Display", int(size*0.38), QFont.Weight.Bold)
    p.setFont(f)
    p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, letter.upper())
    p.end()
    return px


class SettingsView(QWidget):
    name_changed   = pyqtSignal(str)
    avatar_changed = pyqtSignal(list)

    def __init__(self, identity, db, parent=None):
        super().__init__(parent)
        self._identity = identity
        self._db = db
        self._avatar_colors = list(PRESET_COLORS[0])
        self._custom_photo: QPixmap = None
        self._setup_ui()

    def _setup_ui(self):
        self.setStyleSheet(f"background:{BG_APP};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0); layout.setSpacing(0)

        from ui.icons import icon as _icon

        # Header
        hdr = QFrame(); hdr.setFixedHeight(56)
        hdr.setStyleSheet(f"background:{BG_SIDEBAR};border-bottom:1px solid {BORDER};")
        hl = QHBoxLayout(hdr); hl.setContentsMargins(20,0,20,0); hl.setSpacing(12)
        ic = QLabel(); ic.setPixmap(_icon("settings", color=ACCENT, size=22).pixmap(22,22))
        hl.addWidget(ic)
        t = QLabel("Settings"); t.setStyleSheet(f"color:{TEXT_PRI};font-size:17px;font-weight:700;")
        hl.addWidget(t)
        layout.addWidget(hdr)

        # Scroll content
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"background:{BG_APP};border:none;")
        content = QWidget(); content.setStyleSheet(f"background:{BG_APP};")
        cl = QVBoxLayout(content); cl.setContentsMargins(24,24,24,24); cl.setSpacing(20)

        # ── Profile section ───────────────────────────────────────────────
        profile_grp = QGroupBox("My Profile")
        pg = QVBoxLayout(profile_grp)

        # Avatar row
        av_row = QHBoxLayout(); av_row.setSpacing(20)
        self._avatar_lbl = QLabel()
        self._avatar_lbl.setFixedSize(80,80)
        self._avatar_lbl.setPixmap(make_avatar(
            self._identity.name[0] if self._identity.name else "?",
            *self._avatar_colors
        ))
        av_row.addWidget(self._avatar_lbl)

        av_btns = QVBoxLayout(); av_btns.setSpacing(8)
        change_photo = QPushButton("📷  Choose Photo")
        change_photo.setObjectName("btn_primary")
        change_photo.setFixedHeight(36)
        change_photo.clicked.connect(self._pick_photo)
        av_btns.addWidget(change_photo)

        remove_photo = QPushButton("Remove Photo")
        remove_photo.setObjectName("btn_ghost")
        remove_photo.setFixedHeight(36)
        remove_photo.clicked.connect(self._remove_photo)
        av_btns.addWidget(remove_photo)
        av_btns.addStretch()
        av_row.addLayout(av_btns)
        av_row.addStretch()
        pg.addLayout(av_row)

        # Color presets
        color_label = QLabel("Avatar Color:")
        color_label.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;")
        pg.addWidget(color_label)

        color_row = QHBoxLayout(); color_row.setSpacing(8)
        for c1,c2 in PRESET_COLORS:
            btn = QPushButton()
            btn.setFixedSize(32,32)
            btn.setStyleSheet(f"""
                QPushButton{{
                    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {c1},stop:1 {c2});
                    border-radius:16px;
                    border:2px solid transparent;
                }}
                QPushButton:hover{{border:2px solid white;}}
            """)
            btn.clicked.connect(lambda _,cc1=c1,cc2=c2: self._set_colors(cc1,cc2))
            color_row.addWidget(btn)
        color_row.addStretch()
        pg.addLayout(color_row)

        # Name
        pg.addSpacing(8)
        name_lbl = QLabel("Display Name:")
        name_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;")
        pg.addWidget(name_lbl)
        name_row2 = QHBoxLayout(); name_row2.setSpacing(8)
        self._name_input = QLineEdit(self._identity.name)
        self._name_input.setPlaceholderText("Your display name")
        self._name_input.setFixedHeight(40)
        name_row2.addWidget(self._name_input)
        save_name = QPushButton("Save")
        save_name.setObjectName("btn_primary")
        save_name.setFixedSize(80,40)
        save_name.clicked.connect(self._save_name)
        name_row2.addWidget(save_name)
        pg.addLayout(name_row2)

        cl.addWidget(profile_grp)

        # ── Identity section ───────────────────────────────────────────────
        id_grp = QGroupBox("Cryptographic Identity")
        ig = QVBoxLayout(id_grp)

        for label, value in [
            ("Device ID", self._identity.device_id[:32]+"…"),
            ("Algorithm", "RSA-2048 + AES-256-GCM + ECDH-P256"),
            ("Forward Secrecy", "ECDH per session (ephemeral keys)"),
            ("Message Signing", "RSA-PSS-SHA256"),
        ]:
            row = QHBoxLayout()
            lbl = QLabel(label+":"); lbl.setFixedWidth(140)
            lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;")
            val = QLabel(value)
            val.setStyleSheet(f"color:{TEXT_PRI};font-size:13px;font-family:{FONT_MONO};")
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.addWidget(lbl); row.addWidget(val); row.addStretch()
            ig.addLayout(row)

        # Fingerprint
        fp_lbl = QLabel("Fingerprint:")
        fp_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;")
        ig.addWidget(fp_lbl)
        fp_val = QLabel(self._identity.fingerprint)
        fp_val.setStyleSheet(f"color:{ACCENT};font-size:11px;font-family:{FONT_MONO};letter-spacing:1px;")
        fp_val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        fp_val.setWordWrap(True)
        ig.addWidget(fp_val)

        copy_fp = QPushButton("📋  Copy Fingerprint")
        copy_fp.setObjectName("btn_ghost")
        copy_fp.setFixedHeight(36)
        copy_fp.clicked.connect(lambda: __import__('PyQt6.QtWidgets',fromlist=['QApplication']).QApplication.clipboard().setText(self._identity.fingerprint))
        ig.addWidget(copy_fp)
        cl.addWidget(id_grp)

        # ── Privacy section ────────────────────────────────────────────────
        priv_grp = QGroupBox("Privacy & Data")
        prvl = QVBoxLayout(priv_grp)

        retention_row = QHBoxLayout()
        ret_lbl = QLabel("Message retention:")
        ret_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;"); ret_lbl.setFixedWidth(150)
        self._retention_spin = QSpinBox()
        self._retention_spin.setRange(1,365); self._retention_spin.setValue(30)
        self._retention_spin.setSuffix(" days"); self._retention_spin.setFixedWidth(120)
        retention_row.addWidget(ret_lbl); retention_row.addWidget(self._retention_spin); retention_row.addStretch()
        prvl.addLayout(retention_row)

        purge_btn = QPushButton("🗑  Clear All Messages")
        purge_btn.setObjectName("btn_danger"); purge_btn.setFixedHeight(36)
        purge_btn.clicked.connect(self._purge_messages)
        prvl.addWidget(purge_btn)
        cl.addWidget(priv_grp)

        # ── About section ──────────────────────────────────────────────────
        about_grp = QGroupBox("About")
        al = QVBoxLayout(about_grp)
        for line in [
            "P2P Secure Messenger  ·  Local-First Architecture",
            "No servers · No accounts · No cloud",
            "AES-256-GCM · RSA-2048 · ECDH-P256 Forward Secrecy",
            "Gossip Protocol Sync · Store-and-Forward Relay",
        ]:
            lbl = QLabel(line)
            lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;")
            al.addWidget(lbl)
        cl.addWidget(about_grp)

        # ── Diagnostics ──────────────────────────────────────────────────────
        diag_grp = QGroupBox("Diagnostics")
        dgl = QVBoxLayout(diag_grp); dgl.setSpacing(10)
        info = QLabel(
            "If a peer can see you but you can't see them (or vice-versa), "
            "run network diagnostics. It checks your IPs, UDP port bind, "
            "subnet, firewall rules, and shows recent discovery events."
        )
        info.setWordWrap(True)
        info.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;line-height:1.5;")
        dgl.addWidget(info)
        from PyQt6.QtCore import QSize as _QS
        from ui.icons import icon as _icon2
        diag_btn = QPushButton("  Open Network Diagnostics")
        diag_btn.setObjectName("btn_primary")
        diag_btn.setFixedHeight(44)
        diag_btn.setIcon(_icon2("wifi", color="white", size=18))
        diag_btn.setIconSize(_QS(18, 18))
        diag_btn.clicked.connect(self._open_diagnostics)
        dgl.addWidget(diag_btn)
        cl.addWidget(diag_grp)

        cl.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll, stretch=1)

    def _open_diagnostics(self):
        from ui.network_diag import NetworkDiagnostics
        dlg = NetworkDiagnostics(self._db, self)
        dlg.exec()

    # ── Actions ───────────────────────────────────────────────────────────────

    def _pick_photo(self):
        path, _ = QFileDialog.getOpenFileName(
            self,"Select Profile Photo","",
            "Images (*.png *.jpg *.jpeg *.gif *.bmp)"
        )
        if not path: return
        px = QPixmap(path)
        if px.isNull(): return
        # Crop to square and make circular
        side = min(px.width(), px.height())
        px = px.copy((px.width()-side)//2, (px.height()-side)//2, side, side)
        px = px.scaled(80,80, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)
        # Circular mask
        circular = QPixmap(80,80); circular.fill(Qt.GlobalColor.transparent)
        p = QPainter(circular); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QBrush(px)); p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(0,0,80,80); p.end()
        self._custom_photo = circular
        self._avatar_lbl.setPixmap(circular)
        self.avatar_changed.emit(self._avatar_colors)

    def _remove_photo(self):
        self._custom_photo = None
        self._avatar_lbl.setPixmap(make_avatar(
            self._identity.name[0] if self._identity.name else "?",
            *self._avatar_colors
        ))

    def _set_colors(self, c1: str, c2: str):
        self._avatar_colors = [c1, c2]
        if not self._custom_photo:
            self._avatar_lbl.setPixmap(make_avatar(
                self._identity.name[0] if self._identity.name else "?", c1, c2
            ))
        self.avatar_changed.emit([c1, c2])

    def _save_name(self):
        name = self._name_input.text().strip()
        if not name: return
        # Update identity via the proper API — persists + reflects in UDP announce
        self._identity.set_name(name)
        self.name_changed.emit(name)

    def _purge_messages(self):
        from PyQt6.QtWidgets import QMessageBox
        reply = QMessageBox.question(self,"Clear Messages",
            "Delete ALL stored messages? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self._db.execute("DELETE FROM messages")
            self._db.commit()

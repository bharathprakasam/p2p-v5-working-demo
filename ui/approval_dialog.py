"""ui/approval_dialog.py v3 - Connection approval with fingerprint display."""
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
)
from PyQt6.QtCore import Qt, QTimer
from ui.theme import (
    BG_APP, BG_CARD, BG_SIDEBAR, ACCENT, ACCENT2, ACCENT3, ACCENT4,
    TEXT_PRI, TEXT_SEC, BORDER, FONT_MONO
)


class ApprovalDialog(QDialog):
    def __init__(self, peer_info: dict, parent=None):
        super().__init__(parent)
        self.peer_info = peer_info
        self.accepted_connection = False
        self._countdown = 60
        self._setup_ui()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

    def _setup_ui(self):
        self.setWindowTitle("Connection Request")
        self.setFixedSize(480, 430)
        self.setModal(True)
        self.setStyleSheet(f"background:{BG_APP};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        from ui.icons import icon as _icon
        from PyQt6.QtCore import QSize

        # Title row with shield icon
        title_row = QHBoxLayout(); title_row.setSpacing(10)
        title_row.addStretch()
        ic = QLabel(); ic.setPixmap(_icon("shield", color=ACCENT, size=26).pixmap(26,26))
        title_row.addWidget(ic)
        title = QLabel("Connection request")
        title.setStyleSheet(f"color:{TEXT_PRI};font-size:20px;font-weight:700;letter-spacing:0.2px;")
        title_row.addWidget(title); title_row.addStretch()
        layout.addLayout(title_row)

        # Warning
        warn = QLabel("⚠  Verify the fingerprint out-of-band before accepting")
        warn.setAlignment(Qt.AlignmentFlag.AlignCenter)
        warn.setStyleSheet(
            f"background:rgba(255,160,0,0.15);color:{ACCENT4};"
            f"font-size:13px;font-weight:600;padding:11px 18px;"
            f"border-radius:11px;"
        )
        layout.addWidget(warn)

        # Device info card
        card = QFrame()
        card.setStyleSheet(f"background:{BG_CARD};border-radius:14px;")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 16)
        cl.setSpacing(10)

        name = self.peer_info.get("name", "Unknown")
        pid  = self.peer_info.get("peer_id", "")
        addr = self.peer_info.get("addr", ("?", "?"))
        fp   = self.peer_info.get("fingerprint", "N/A")

        for lbl, val, color in [
            ("Device Name", name, ACCENT),
            ("Device ID",   (pid[:28] + "…") if len(pid) > 28 else pid, TEXT_SEC),
            ("Address",     f"{addr[0]}:{addr[1]}", TEXT_SEC),
        ]:
            row = QHBoxLayout()
            ll = QLabel(lbl + ":")
            ll.setFixedWidth(110)
            ll.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;")
            vl = QLabel(val)
            vl.setStyleSheet(
                f"color:{color};font-size:13px;font-family:{FONT_MONO};"
            )
            vl.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            row.addWidget(ll); row.addWidget(vl); row.addStretch()
            cl.addLayout(row)

        # Fingerprint
        fp_title = QLabel("Fingerprint (verify with peer):")
        fp_title.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;")
        cl.addWidget(fp_title)

        fp_val = QLabel(fp)
        fp_val.setStyleSheet(
            f"color:{ACCENT};font-size:11px;font-family:{FONT_MONO};"
            f"letter-spacing:1px;padding:8px;background:rgba(10,132,255,0.08);"
            f"border-radius:8px;"
        )
        fp_val.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        fp_val.setWordWrap(True)
        cl.addWidget(fp_val)

        layout.addWidget(card)

        # Buttons row
        btn_row = QHBoxLayout(); btn_row.setSpacing(12)

        self._rej_btn = QPushButton("  Reject")
        self._rej_btn.setObjectName("btn_danger")
        self._rej_btn.setFixedHeight(46)
        self._rej_btn.setIcon(_icon("close", color=ACCENT3, size=18))
        self._rej_btn.setIconSize(QSize(18,18))
        self._rej_btn.clicked.connect(self._on_reject)
        btn_row.addWidget(self._rej_btn)

        self._cd_lbl = QLabel(f"Auto-reject in {self._countdown}s")
        self._cd_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._cd_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:12px;font-weight:500;")
        btn_row.addWidget(self._cd_lbl)

        self._acc_btn = QPushButton("  Accept")
        self._acc_btn.setObjectName("btn_success")
        self._acc_btn.setFixedHeight(46)
        self._acc_btn.setIcon(_icon("check", color="#0E1621", size=18))
        self._acc_btn.setIconSize(QSize(18,18))
        self._acc_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(self._acc_btn)

        layout.addLayout(btn_row)

    def _tick(self):
        self._countdown -= 1
        self._cd_lbl.setText(f"Auto-reject in {self._countdown}s")
        if self._countdown <= 0:
            self._on_reject()

    def _on_accept(self):
        self._timer.stop()
        self.accepted_connection = True
        self.accept()

    def _on_reject(self):
        self._timer.stop()
        self.accepted_connection = False
        self.reject()

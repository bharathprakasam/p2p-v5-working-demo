"""
ui/manual_connect_dialog.py — Manually connect to a peer by IP:port.

Used when UDP broadcast discovery fails (firewall, AP isolation, different
subnets). Lets the user type the other PC's IP directly, then drives the
exact same TCP handshake as auto-discovery.

Also shows the user's OWN IPs so they can share with the other peer.
"""
import socket
import platform
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QFrame, QSpinBox, QApplication,
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont

from ui.theme import (
    BG_APP, BG_CARD, BG_SIDEBAR, BG_INPUT, ACCENT, ACCENT2, ACCENT3, ACCENT4,
    TEXT_PRI, TEXT_SEC, TEXT_DIM, BORDER,
)
from ui.icons import icon as _icon


def _local_ips():
    """Return list of non-loopback IPv4 addresses on this machine."""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.append(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        _, _, more = socket.gethostbyname_ex(socket.gethostname())
        for ip in more:
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


class ManualConnectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Connect by IP")
        self.setMinimumWidth(460)
        self.setStyleSheet(f"background:{BG_APP};")
        self._ip = ""
        self._port = 47778

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)

        # Title row
        tr = QHBoxLayout(); tr.setSpacing(10)
        ic = QLabel(); ic.setPixmap(_icon("wifi", color=ACCENT, size=24).pixmap(24, 24))
        tr.addWidget(ic)
        title = QLabel("Connect by IP")
        title.setStyleSheet(f"color:{TEXT_PRI};font-size:18px;font-weight:700;")
        tr.addWidget(title); tr.addStretch()
        layout.addLayout(tr)

        # Description
        desc = QLabel(
            "Auto-discovery uses UDP broadcast and can fail behind firewalls, "
            "VPNs, or guest Wi-Fi. Type the other PC's IP address directly."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;line-height:1.5;")
        layout.addWidget(desc)

        # MY IPs card
        ips = _local_ips()
        my_box = QFrame()
        my_box.setStyleSheet(f"background:{BG_CARD};border-radius:12px;")
        ml = QVBoxLayout(my_box); ml.setContentsMargins(16, 12, 16, 12); ml.setSpacing(6)
        mt = QLabel("YOUR IP ADDRESS — share with peer")
        mt.setStyleSheet(f"color:{TEXT_DIM};font-size:11px;font-weight:700;letter-spacing:0.5px;")
        ml.addWidget(mt)
        if not ips:
            err = QLabel("No active network interface found")
            err.setStyleSheet(f"color:{ACCENT3};font-size:13px;")
            ml.addWidget(err)
        else:
            for ip in ips:
                row = QHBoxLayout(); row.setSpacing(8)
                lbl = QLabel(ip)
                lbl.setStyleSheet(
                    f"color:{ACCENT2};font-size:16px;font-weight:700;"
                    f"font-family:'SF Mono','Consolas',monospace;"
                )
                row.addWidget(lbl); row.addStretch()
                cb = QPushButton("Copy")
                cb.setFixedSize(60, 28)
                cb.setStyleSheet(
                    f"QPushButton{{background:{BG_INPUT};color:{TEXT_SEC};"
                    f"border-radius:8px;font-size:11px;font-weight:600;}}"
                    f"QPushButton:hover{{background:{ACCENT};color:white;}}"
                )
                cb.clicked.connect(lambda _, x=ip: QApplication.clipboard().setText(x))
                row.addWidget(cb)
                ml.addLayout(row)
        layout.addWidget(my_box)

        # Peer IP input
        in_lbl = QLabel("PEER IP ADDRESS")
        in_lbl.setStyleSheet(f"color:{TEXT_DIM};font-size:11px;font-weight:700;letter-spacing:0.5px;")
        layout.addWidget(in_lbl)

        row = QHBoxLayout(); row.setSpacing(8)
        self._ip_input = QLineEdit()
        self._ip_input.setPlaceholderText("e.g. 192.168.1.42")
        self._ip_input.setStyleSheet(
            f"font-family:'SF Mono','Consolas',monospace;font-size:15px;"
        )
        row.addWidget(self._ip_input, stretch=1)

        self._port_input = QSpinBox()
        self._port_input.setRange(1024, 65535)
        self._port_input.setValue(47778)
        self._port_input.setFixedWidth(110)
        row.addWidget(self._port_input)
        layout.addLayout(row)

        # Hint
        hint = QLabel(
            "Port 47778 is the default. Only change if you also changed it in "
            "the other PC."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{TEXT_DIM};font-size:12px;line-height:1.5;")
        layout.addWidget(hint)

        # Buttons
        br = QHBoxLayout(); br.setSpacing(10)
        br.addStretch()
        cancel = QPushButton("Cancel"); cancel.setFixedHeight(40)
        cancel.clicked.connect(self.reject)
        br.addWidget(cancel)
        connect = QPushButton("  Connect")
        connect.setObjectName("btn_primary"); connect.setFixedHeight(40)
        connect.setIcon(_icon("send", color="white", size=16))
        connect.setIconSize(QSize(16, 16))
        connect.clicked.connect(self._on_connect)
        br.addWidget(connect)
        layout.addLayout(br)

        self._ip_input.setFocus()

    def _on_connect(self):
        ip = self._ip_input.text().strip()
        if not ip:
            return
        # Basic validation
        try:
            socket.inet_aton(ip)
        except Exception:
            self._ip_input.setStyleSheet(
                f"border: 1px solid {ACCENT3}; "
                f"font-family:'SF Mono','Consolas',monospace;font-size:15px;"
            )
            return
        self._ip = ip
        self._port = self._port_input.value()
        self.accept()

    def get_values(self):
        return self._ip, self._port

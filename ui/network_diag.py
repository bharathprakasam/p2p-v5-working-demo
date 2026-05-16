"""
ui/network_diag.py — Network Diagnostics dialog.

Shows the user every interface, every broadcast address, whether the UDP
listener bound successfully, and gives copy-paste firewall commands per OS.

Triggered from Settings → Network Diagnostics.
"""
import json
import socket
import platform
import subprocess
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTextEdit, QFrame,
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont

from ui.theme import (
    BG_APP, BG_CARD, BG_SIDEBAR, ACCENT, ACCENT2, ACCENT3, ACCENT4,
    TEXT_PRI, TEXT_SEC, TEXT_DIM, BORDER,
)
from ui.icons import icon as _icon


def _get_local_ips():
    """Return list of (interface_hint, ip_address) tuples."""
    ips = []
    try:
        hostname = socket.gethostname()
        _, _, addrs = socket.gethostbyname_ex(hostname)
        for ip in addrs:
            if not ip.startswith("127."):
                ips.append(("auto", ip))
    except Exception:
        pass

    # Fallback: connect to a public address to find primary route
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        primary = s.getsockname()[0]
        s.close()
        if not any(p[1] == primary for p in ips):
            ips.insert(0, ("primary", primary))
    except Exception:
        pass
    return ips


def _check_port_listen(port: int) -> bool:
    """True if we can bind UDP port 47777."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", port))
        s.close()
        return True
    except Exception:
        return False


def _firewall_hint(os_name: str) -> str:
    if os_name == "Windows":
        return (
            "WINDOWS FIREWALL — most common cause of one-way discovery.\n\n"
            "Open PowerShell as Administrator and run:\n\n"
            "    New-NetFirewallRule -DisplayName 'PhantomLink UDP 47777' "
            "-Direction Inbound -Protocol UDP -LocalPort 47777 -Action Allow\n\n"
            "    New-NetFirewallRule -DisplayName 'PhantomLink TCP 47778' "
            "-Direction Inbound -Protocol TCP -LocalPort 47778 -Action Allow\n\n"
            "Also verify your active Wi-Fi network is set to PRIVATE, not Public:\n"
            "  Settings → Network & internet → Wi-Fi → click your network "
            "→ Network profile type → Private network"
        )
    if os_name == "Linux":
        return (
            "LINUX FIREWALL\n\n"
            "If using ufw:\n"
            "    sudo ufw allow 47777/udp\n"
            "    sudo ufw allow 47778/tcp\n\n"
            "If using firewalld:\n"
            "    sudo firewall-cmd --add-port=47777/udp --permanent\n"
            "    sudo firewall-cmd --add-port=47778/tcp --permanent\n"
            "    sudo firewall-cmd --reload"
        )
    if os_name == "Darwin":
        return (
            "macOS FIREWALL\n\n"
            "System Settings → Network → Firewall.\n"
            "If ON: click Options, add Python to the allow list, or click\n"
            "'Allow incoming connections' when the OS prompts on first run."
        )
    return "Unknown OS — disable host firewall or open ports 47777/udp + 47778/tcp."


class NetworkDiagnostics(QDialog):
    def __init__(self, db=None, parent=None):
        super().__init__(parent)
        self._db = db
        self.setWindowTitle("Network Diagnostics")
        self.setMinimumSize(640, 580)
        self.setStyleSheet(f"background:{BG_APP};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header
        hr = QHBoxLayout(); hr.setSpacing(10)
        ic = QLabel(); ic.setPixmap(_icon("wifi", color=ACCENT, size=24).pixmap(24, 24))
        hr.addWidget(ic)
        t = QLabel("Network Diagnostics")
        t.setStyleSheet(f"color:{TEXT_PRI};font-size:18px;font-weight:700;")
        hr.addWidget(t); hr.addStretch()
        cb = QPushButton(); cb.setObjectName("btn_icon"); cb.setFixedSize(32, 32)
        cb.setIcon(_icon("close", color=TEXT_SEC, size=18))
        cb.setIconSize(QSize(18, 18)); cb.clicked.connect(self.reject)
        hr.addWidget(cb)
        layout.addLayout(hr)

        # Report area
        self._report = QTextEdit(); self._report.setReadOnly(True)
        self._report.setStyleSheet(
            f"background:{BG_CARD};color:{TEXT_PRI};border-radius:12px;"
            f"padding:14px;font-size:12px;line-height:1.55;"
        )
        f = QFont("SF Mono", 11)
        self._report.setFont(f)
        layout.addWidget(self._report, stretch=1)

        # Actions
        ar = QHBoxLayout(); ar.setSpacing(10)
        rb = QPushButton("  Rerun checks")
        rb.setObjectName("btn_primary"); rb.setFixedHeight(40)
        rb.setIcon(_icon("refresh", color="white", size=16))
        rb.setIconSize(QSize(16, 16)); rb.clicked.connect(self._refresh)
        ar.addWidget(rb)
        cl = QPushButton("Copy report")
        cl.setFixedHeight(40); cl.clicked.connect(self._copy)
        ar.addWidget(cl); ar.addStretch()
        layout.addLayout(ar)

        self._refresh()

    def _refresh(self):
        os_name = platform.system()
        lines = []
        lines.append(f"=== PhantomLink Network Diagnostics ===\n")
        lines.append(f"OS:           {os_name} {platform.release()}")
        lines.append(f"Hostname:     {socket.gethostname()}\n")

        # IPs
        ips = _get_local_ips()
        lines.append("─── Local IP addresses ─────────────────────────────────")
        if not ips:
            lines.append("  ✗ No usable IPs found — check Wi-Fi / Ethernet")
        for tag, ip in ips:
            parts = ip.split(".")
            bcast = (
                f"{parts[0]}.{parts[1]}.{parts[2]}.255"
                if len(parts) == 4 else "?"
            )
            lines.append(f"  • {ip:<16}  [{tag}]  → broadcast: {bcast}")
        lines.append("")

        # Port bind check
        lines.append("─── Port bind test (UDP 47777) ─────────────────────────")
        if _check_port_listen(47777):
            lines.append("  ✓ Can bind UDP 47777 — listener should work")
        else:
            lines.append(
                "  ✗ Cannot bind UDP 47777 — another instance running, OR\n"
                "    the listener crashed early. Check the terminal."
            )
        lines.append("")

        # Same subnet check
        lines.append("─── Same-subnet check ──────────────────────────────────")
        if len(ips) >= 1:
            ip = ips[0][1]
            sub = ".".join(ip.split(".")[:3])
            lines.append(
                f"  Your subnet appears to be {sub}.0/24.\n"
                f"  IMPORTANT: the other device must be on the SAME subnet.\n"
                f"  • Verify by checking the other PC's IP starts with {sub}.\n"
                f"  • If one device is on Wi-Fi and the other on Ethernet, the\n"
                f"    router needs to bridge them (most home routers do this\n"
                f"    automatically, corporate networks often don't)."
            )
        lines.append("")

        # Firewall hint
        lines.append("─── Firewall ───────────────────────────────────────────")
        lines.append(_firewall_hint(os_name))
        lines.append("")

        # Recent audit events
        if self._db is not None:
            lines.append("─── Recent network events (from audit log) ─────────────")
            try:
                events = self._db.fetchall(
                    "SELECT timestamp, event_type, peer_id, details "
                    "FROM audit_log WHERE event_type LIKE 'discovery%' "
                    "OR event_type LIKE 'peer_%' OR event_type LIKE 'connection_%' "
                    "ORDER BY timestamp DESC LIMIT 12"
                )
                if not events:
                    lines.append("  (no events yet — start the app a few seconds to populate)")
                for e in events:
                    ts = e["timestamp"][:19].replace("T", " ")
                    lines.append(
                        f"  {ts}  {e['event_type']:<28} "
                        f"{(e['peer_id'] or '')[:8]:<10} {e['details'] or ''}"
                    )
            except Exception as e:
                lines.append(f"  (could not read audit log: {e})")

        self._report.setPlainText("\n".join(lines))

    def _copy(self):
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(self._report.toPlainText())

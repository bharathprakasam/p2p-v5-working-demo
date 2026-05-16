"""
ui/bluetooth_view.py — BT discovery + connect, hooked into node's BluetoothManager.
"""
import asyncio
import json
import threading
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QFrame, QTextEdit,
)
from PyQt6.QtCore import Qt, QMetaObject, Q_ARG, pyqtSlot, QSize

from ui.theme import (
    BG_APP, BG_SIDEBAR, BG_CARD, ACCENT, ACCENT2, ACCENT3, ACCENT4, ACCENT6,
    TEXT_PRI, TEXT_SEC, TEXT_DIM, BORDER,
)
from ui.icons import icon as _icon


class BluetoothView(QWidget):
    def __init__(self, loop=None, node=None, parent=None):
        super().__init__(parent)
        self._loop = loop
        self._node = node
        self._scanning = False
        self.setStyleSheet(f"background:{BG_APP};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Header ───────────────────────────────────────────────────────────
        hdr = QFrame(); hdr.setFixedHeight(56)
        hdr.setStyleSheet(f"background:{BG_SIDEBAR};border-bottom:1px solid {BORDER};")
        hl = QHBoxLayout(hdr); hl.setContentsMargins(20, 0, 20, 0); hl.setSpacing(12)
        icon_lbl = QLabel(); icon_lbl.setPixmap(_icon("bluetooth", color=ACCENT6, size=22).pixmap(22,22))
        hl.addWidget(icon_lbl)
        t = QLabel("Bluetooth")
        t.setStyleSheet(f"color:{TEXT_PRI};font-size:17px;font-weight:700;")
        hl.addWidget(t); hl.addStretch()
        self._stat = QLabel("● Checking…")
        self._stat.setStyleSheet(
            f"background:rgba(255,160,0,0.15);color:{ACCENT4};"
            f"font-size:11px;font-weight:700;padding:5px 12px;border-radius:11px;"
        )
        hl.addWidget(self._stat)
        layout.addWidget(hdr)

        # ── Content ──────────────────────────────────────────────────────────
        content = QFrame(); content.setStyleSheet(f"background:{BG_APP};")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(28, 24, 28, 24); cl.setSpacing(18)

        # Info cards
        info_row = QHBoxLayout(); info_row.setSpacing(12)
        for icon_name, lbl, val in [
            ("radar",     "BLE Scan",   "Ready"),
            ("bluetooth", "RFCOMM",     "Win / Linux"),
            ("wifi",      "BLE Range",  "~ 30 m"),
        ]:
            card = QFrame()
            card.setStyleSheet(f"background:{BG_CARD};border-radius:14px;")
            cl2 = QVBoxLayout(card)
            cl2.setContentsMargins(18, 14, 18, 14); cl2.setSpacing(6)
            row = QHBoxLayout(); row.setSpacing(8)
            ic = QLabel(); ic.setPixmap(_icon(icon_name, color=ACCENT6, size=18).pixmap(18,18))
            row.addWidget(ic)
            il = QLabel(lbl)
            il.setStyleSheet(f"color:{TEXT_SEC};font-size:12px;font-weight:600;")
            row.addWidget(il); row.addStretch()
            cl2.addLayout(row)
            vl = QLabel(val)
            vl.setStyleSheet(f"color:{TEXT_PRI};font-size:14px;font-weight:700;")
            cl2.addWidget(vl)
            info_row.addWidget(card)
        cl.addLayout(info_row)

        # Scan buttons
        scan_row = QHBoxLayout(); scan_row.setSpacing(10)
        self._scan_btn = QPushButton("  Start BLE Scan")
        self._scan_btn.setObjectName("btn_primary")
        self._scan_btn.setFixedHeight(44)
        self._scan_btn.setIcon(_icon("scan", color="#FFFFFF", size=18))
        self._scan_btn.setIconSize(QSize(18, 18))
        self._scan_btn.clicked.connect(self._toggle_scan)
        scan_row.addWidget(self._scan_btn)

        classic_btn = QPushButton("  Classic BT Scan")
        classic_btn.setFixedHeight(44)
        classic_btn.setIcon(_icon("search", color=TEXT_SEC, size=18))
        classic_btn.setIconSize(QSize(18, 18))
        classic_btn.clicked.connect(self._scan_classic)
        scan_row.addWidget(classic_btn)
        scan_row.addStretch()
        cl.addLayout(scan_row)

        # Device list
        list_lbl = QLabel("Discovered devices")
        list_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;font-weight:600;letter-spacing:0.5px;")
        cl.addWidget(list_lbl)

        self._device_list = QListWidget()
        self._device_list.setMinimumHeight(200)
        cl.addWidget(self._device_list)

        conn_btn = QPushButton("  Connect to selected device")
        conn_btn.setObjectName("btn_primary")
        conn_btn.setFixedHeight(44)
        conn_btn.setIcon(_icon("bluetooth", color="#FFFFFF", size=18))
        conn_btn.setIconSize(QSize(18, 18))
        conn_btn.clicked.connect(self._connect_selected)
        cl.addWidget(conn_btn)

        # Log
        log_lbl = QLabel("Activity")
        log_lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;font-weight:600;letter-spacing:0.5px;")
        cl.addWidget(log_lbl)

        self._log = QTextEdit(); self._log.setReadOnly(True); self._log.setMaximumHeight(140)
        self._log.setStyleSheet(
            f"background:{BG_CARD};border-radius:12px;color:{TEXT_SEC};"
            f"font-size:12px;border:none;padding:10px;font-family:monospace;"
        )
        cl.addWidget(self._log)

        note = QLabel(
            "Both devices must run this app. macOS supports BLE scan only (no RFCOMM). "
            "Windows / Linux support BLE + RFCOMM. Set Bluetooth device name to "
            "PL:<device_id_first_8> to be discoverable."
        )
        note.setWordWrap(True)
        note.setStyleSheet(
            f"color:{TEXT_DIM};font-size:12px;background:{BG_CARD};"
            f"border-radius:12px;padding:14px 16px;line-height:1.6;"
        )
        cl.addWidget(note)
        cl.addStretch()
        layout.addWidget(content, stretch=1)
        self._check_bt()

    # ── Capability check ────────────────────────────────────────────────────
    def _check_bt(self):
        try:
            from networking.bluetooth_transport import BluetoothManager
            avail, reason = BluetoothManager.check_bluetooth_available()
            if avail:
                self._stat.setText("● Available")
                self._stat.setStyleSheet(
                    f"background:rgba(61,220,151,0.15);color:{ACCENT2};"
                    f"font-size:11px;font-weight:700;padding:5px 12px;border-radius:11px;"
                )
            else:
                self._stat.setText("● Unavailable")
                self._stat.setStyleSheet(
                    f"background:rgba(244,67,54,0.15);color:{ACCENT3};"
                    f"font-size:11px;font-weight:700;padding:5px 12px;border-radius:11px;"
                )
            self._log_msg(f"Status: {reason}")
        except Exception as e:
            self._log_msg(f"Check error: {e}")

    # ── BLE scan ─────────────────────────────────────────────────────────────
    def _toggle_scan(self):
        if self._scanning:
            self._scanning = False
            self._scan_btn.setText("  Start BLE Scan")
            return
        self._scanning = True
        self._scan_btn.setText("  Stop Scan")
        self._log_msg("BLE scan started — looking for PL:* devices…")
        if self._loop:
            asyncio.run_coroutine_threadsafe(self._run_ble(), self._loop)

    async def _run_ble(self):
        try:
            from bleak import BleakScanner
            devices = await BleakScanner.discover(timeout=8.0)
            pl = [d for d in devices if d.name and d.name.startswith("PL:")]
            data = json.dumps([
                {"address": d.address, "name": d.name or "Unknown",
                 "rssi": getattr(d, "rssi", -99)}
                for d in pl
            ])
            QMetaObject.invokeMethod(
                self, "_on_ble_results",
                Qt.ConnectionType.QueuedConnection, Q_ARG(str, data),
            )
        except Exception as e:
            QMetaObject.invokeMethod(
                self, "_on_ble_results",
                Qt.ConnectionType.QueuedConnection,
                Q_ARG(str, f"ERROR:{e}"),
            )

    @pyqtSlot(str)
    def _on_ble_results(self, data: str):
        self._scanning = False
        self._scan_btn.setText("  Start BLE Scan")
        if data.startswith("ERROR:"):
            self._log_msg(data)
            return
        devices = json.loads(data)
        self._device_list.clear()
        for d in devices:
            item = QListWidgetItem(
                f"  {d.get('name','Unknown')}   ·   {d.get('address','')}   ·   "
                f"{d.get('rssi','?')} dBm"
            )
            item.setIcon(_icon("bluetooth", color=ACCENT6, size=18))
            item.setData(Qt.ItemDataRole.UserRole, d.get("address",""))
            self._device_list.addItem(item)
        self._log_msg(f"Found {len(devices)} PhantomLink device(s)")
        if not devices:
            self._log_msg("Tip: confirm both devices are running the app.")

    # ── Classic BT ──────────────────────────────────────────────────────────
    def _scan_classic(self):
        self._log_msg("Classic BT scan (8s)…")
        def _scan():
            try:
                from networking.bluetooth_transport import BluetoothManager
                devs = BluetoothManager.get_paired_devices()
                QMetaObject.invokeMethod(
                    self, "_on_ble_results",
                    Qt.ConnectionType.QueuedConnection,
                    Q_ARG(str, json.dumps(devs)),
                )
            except Exception as ex:
                self._log_msg(f"Classic scan error: {ex}")
        threading.Thread(target=_scan, daemon=True).start()

    # ── Connect via node's BluetoothManager ─────────────────────────────────
    def _connect_selected(self):
        item = self._device_list.currentItem()
        if not item:
            self._log_msg("Select a device first.")
            return
        addr = item.data(Qt.ItemDataRole.UserRole)
        if not addr:
            self._log_msg("Selected entry has no address.")
            return
        if not self._node or not self._loop:
            self._log_msg("Node not available.")
            return
        bt = self._node.get_bluetooth_manager()
        if not bt:
            self._log_msg("Bluetooth manager not running. Install PyBluez + bleak.")
            return
        self._log_msg(f"Connecting via RFCOMM to {addr}…")
        # Drive the full ECDH handshake on the asyncio loop
        future = asyncio.run_coroutine_threadsafe(
            self._node.connect_to_bt_peer(addr), self._loop
        )
        def _on_done(fut):
            try:
                fut.result()
                QMetaObject.invokeMethod(
                    self, "_log_async",
                    Qt.ConnectionType.QueuedConnection,
                    Q_ARG(str, "Handshake sent — waiting for peer to approve…"),
                )
            except Exception as e:
                QMetaObject.invokeMethod(
                    self, "_log_async",
                    Qt.ConnectionType.QueuedConnection,
                    Q_ARG(str, f"Connect error: {e}"),
                )
        future.add_done_callback(_on_done)

    @pyqtSlot(str)
    def _log_async(self, text: str):
        self._log_msg(text)

    def _log_msg(self, text: str):
        from datetime import datetime
        ts = datetime.now().strftime("%H:%M:%S")
        self._log.append(f"[{ts}]  {text}")

    def add_peer_found(self, info: dict):
        """Called externally when a BT peer is discovered passively."""
        addr = info.get("ble_address", info.get("bt_address", "?"))
        name = info.get("name", "Unknown")
        rssi = info.get("rssi", "?")
        item = QListWidgetItem(f"  {name}   ·   {addr}   ·   {rssi} dBm")
        item.setIcon(_icon("bluetooth", color=ACCENT6, size=18))
        item.setData(Qt.ItemDataRole.UserRole, addr)
        self._device_list.addItem(item)
        self._log_msg(f"Discovered: {name} @ {addr}")

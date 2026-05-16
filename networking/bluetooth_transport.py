"""
networking/bluetooth_transport.py — Bluetooth transport.

Two sub-systems:

  1. BLE Discovery (bleak)
     Devices advertise their name as "PL:<peer_id_hint>" so others can scan and
     identify them. Works on Win / Linux / macOS (scan everywhere; advertising
     name is set via OS settings on Win / macOS, programmatically on Linux).

  2. RFCOMM Data Channel (PyBluez)
     Same length-prefixed JSON wire protocol as TCP. Same ECDH P-256 handshake.
     Same AES-256-GCM session encryption. Win + Linux only — macOS does not
     ship a PyBluez backend.

Architecture:
  - BluetoothManager.start() launches a background RFCOMM server thread AND
    starts a BLE scan task on the asyncio loop.
  - When a peer connects (incoming or outgoing), a BTPeerConnection object is
    created — same API as TCP's PeerConnection, so node.py can use it
    interchangeably.
  - All handshakes mirror the TCP path: connection_request → user-approve
    dialog → connection_response (with ECDH pubkey) → AES-GCM encrypted chat.

Install requirements per OS:
  Windows:   pip install bleak PyBluez
  Linux:     pip install bleak PyBluez
             sudo apt install bluez libbluetooth-dev python3-dev
             sudo usermod -a -G bluetooth $USER  (re-login)
             sudo systemctl start bluetooth
  macOS:     pip install bleak    (RFCOMM data channel not supported)
"""
import asyncio
import base64
import json
import logging
import platform
import struct
import threading
from typing import Callable, Dict, List, Optional

logger = logging.getLogger("phantomlink.bluetooth")

# ── Constants ─────────────────────────────────────────────────────────────────
PHANTOMLINK_RFCOMM_UUID = "12345678-1234-5678-1234-56789abcdef1"
RFCOMM_CHANNEL          = 4         # 1-30; channel 4 chosen arbitrarily
HANDSHAKE_TIMEOUT       = 30        # seconds
RECV_TIMEOUT            = 90        # seconds (long because BT is slow)
OS                      = platform.system()


# ══════════════════════════════════════════════════════════════════════════════
# Pluggable peer connection — same shape as TCP's PeerConnection
# ══════════════════════════════════════════════════════════════════════════════
class BTPeerConnection:
    """
    Async-friendly wrapper around a blocking PyBluez RFCOMM socket.

    Exposes the same .send(dict), .recv() and .close() as networking.node's
    PeerConnection so that P2PNode can treat BT peers identically to TCP peers.

    Internally bridges blocking BT I/O to asyncio via run_in_executor.
    """

    transport = "bluetooth"

    def __init__(self, peer_id: str, sock, loop: asyncio.AbstractEventLoop):
        self.peer_id = peer_id
        self._sock = sock
        self._loop = loop
        self.address = self._safe_addr()
        # ECDH session — set up by P2PNode during handshake
        from networking.node import ECDHSession
        self.session = ECDHSession()

    def _safe_addr(self):
        try:
            return self._sock.getpeername()
        except Exception:
            return ("bluetooth", 0)

    async def send(self, data: dict):
        payload = json.dumps(data).encode("utf-8")
        msg = struct.pack(">I", len(payload)) + payload
        await self._loop.run_in_executor(None, self._sock.send, msg)

    async def recv(self) -> Optional[dict]:
        header = await self._loop.run_in_executor(None, self._recv_exact, 4)
        if header is None:
            raise asyncio.IncompleteReadError(b"", 4)
        length = struct.unpack(">I", header)[0]
        if length <= 0 or length > 10 * 1024 * 1024:
            raise ValueError(f"BT frame too large: {length}")
        body = await self._loop.run_in_executor(
            None, self._recv_exact, length
        )
        if body is None:
            raise asyncio.IncompleteReadError(b"", length)
        return json.loads(body.decode("utf-8"))

    def _recv_exact(self, n: int) -> Optional[bytes]:
        buf = b""
        while len(buf) < n:
            try:
                chunk = self._sock.recv(n - len(buf))
            except Exception:
                return None
            if not chunk:
                return None
            buf += chunk
        return buf

    def close(self):
        try:
            self._sock.close()
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════════
# BLE Discovery
# ══════════════════════════════════════════════════════════════════════════════
class BLEDiscovery:
    """Scan for nearby devices whose BT name starts with PL:"""

    def __init__(self, identity, on_peer_found: Callable):
        self._identity = identity
        self._on_peer_found = on_peer_found
        self._running = False

    async def start_scanning(self):
        try:
            from bleak import BleakScanner
        except ImportError:
            logger.info("bleak not installed — BLE discovery disabled")
            return

        self._running = True
        logger.info("BLE: starting periodic scan")

        seen: set = set()
        while self._running:
            try:
                # Filter at app layer (UUID filtering is unreliable across OSes)
                devices = await BleakScanner.discover(timeout=6.0)
                for d in devices:
                    name = d.name or ""
                    if not name.startswith("PL:"):
                        continue
                    if d.address in seen:
                        continue
                    seen.add(d.address)
                    logger.info(f"BLE: found PhantomLink peer {name} @ {d.address}")
                    self._on_peer_found({
                        "ble_address":   d.address,
                        "name":          name,
                        "peer_id_hint":  name[3:],
                        "rssi":          getattr(d, "rssi", -99),
                        "transport":     "bluetooth_ble",
                    })
            except Exception as e:
                logger.debug(f"BLE scan loop: {e}")
            await asyncio.sleep(15)

    def stop(self):
        self._running = False

    def announce_hint(self):
        """Print instructions for setting device's BT name on Win / macOS,
        or run the bluetoothctl command on Linux."""
        hint_name = f"PL:{self._identity.device_id[:8]}"
        if OS == "Linux":
            logger.info(
                f"BLE: to be discoverable, set your BT name once:\n"
                f"  bluetoothctl system-alias '{hint_name}'\n"
                f"  bluetoothctl power on\n"
                f"  bluetoothctl discoverable on\n"
                f"  bluetoothctl pairable on"
            )
        else:
            logger.info(
                f"BLE: open OS Bluetooth settings and set device name to: {hint_name}"
            )


# ══════════════════════════════════════════════════════════════════════════════
# Server (incoming RFCOMM connections)
# ══════════════════════════════════════════════════════════════════════════════
class RFCOMMServer:
    """Accepts incoming RFCOMM connections on a background thread and pushes
    each new socket onto the asyncio loop as a BTPeerConnection."""

    def __init__(
        self,
        identity,
        loop: asyncio.AbstractEventLoop,
        on_incoming: Callable,
    ):
        self._identity = identity
        self._loop = loop
        self._on_incoming = on_incoming
        self._sock = None
        self._running = False

    def start(self):
        if OS == "Darwin":
            logger.info("RFCOMM server: macOS not supported via PyBluez")
            return
        t = threading.Thread(target=self._serve, daemon=True, name="bt-server")
        t.start()

    def _serve(self):
        try:
            import bluetooth  # PyBluez
        except ImportError:
            logger.info("PyBluez not installed — RFCOMM server disabled")
            return

        try:
            self._sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
            self._sock.bind(("", RFCOMM_CHANNEL))
            self._sock.listen(5)
            bluetooth.advertise_service(
                self._sock,
                "PhantomLink",
                service_id=PHANTOMLINK_RFCOMM_UUID,
                service_classes=[
                    PHANTOMLINK_RFCOMM_UUID,
                    bluetooth.SERIAL_PORT_CLASS,
                ],
                profiles=[bluetooth.SERIAL_PORT_PROFILE],
            )
            self._running = True
            logger.info(f"RFCOMM listening on channel {RFCOMM_CHANNEL}")
        except Exception as e:
            logger.error(f"RFCOMM server bind failed: {e}")
            return

        while self._running:
            try:
                client_sock, addr = self._sock.accept()
                logger.info(f"RFCOMM accept from {addr}")
                # Hand off to asyncio loop
                asyncio.run_coroutine_threadsafe(
                    self._on_incoming(client_sock, addr), self._loop
                )
            except Exception as e:
                if self._running:
                    logger.debug(f"RFCOMM accept error: {e}")
                break

    def stop(self):
        self._running = False
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass


# ══════════════════════════════════════════════════════════════════════════════
# Client (outgoing RFCOMM connections)
# ══════════════════════════════════════════════════════════════════════════════
class RFCOMMClient:
    """Outgoing RFCOMM connection helper. Synchronous — call from a worker
    thread; the returned socket is then wrapped in a BTPeerConnection on the
    asyncio loop."""

    @staticmethod
    def connect(bt_address: str) -> Optional[object]:
        if OS == "Darwin":
            logger.info("RFCOMM client: macOS not supported")
            return None
        try:
            import bluetooth
        except ImportError:
            logger.info("PyBluez not installed — RFCOMM client disabled")
            return None
        try:
            services = bluetooth.find_service(
                uuid=PHANTOMLINK_RFCOMM_UUID, address=bt_address
            )
            channel = services[0]["port"] if services else RFCOMM_CHANNEL
            sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
            sock.connect((bt_address, channel))
            logger.info(f"RFCOMM connected to {bt_address} ch={channel}")
            return sock
        except Exception as e:
            logger.error(f"RFCOMM connect to {bt_address} failed: {e}")
            return None


# ══════════════════════════════════════════════════════════════════════════════
# BluetoothManager — glue for P2PNode
# ══════════════════════════════════════════════════════════════════════════════
class BluetoothManager:
    """Single entry point. The owning P2PNode wires the callback hooks:

        node.bt = BluetoothManager(identity, db)
        node.bt.on_incoming_connection = node._handle_incoming_bt
        node.bt.on_peer_found          = node._handle_bt_discovery
        await node.bt.start()
    """

    def __init__(self, identity, db):
        self._identity = identity
        self._db = db
        self._loop = None

        # Wired by node.py
        self.on_peer_found:         Optional[Callable] = None
        self.on_incoming_connection: Optional[Callable] = None

        self._ble = BLEDiscovery(identity, self._fire_peer_found)
        self._server: Optional[RFCOMMServer] = None

    async def start(self):
        self._loop = asyncio.get_running_loop()
        logger.info(f"Bluetooth manager starting on {OS}")
        self._ble.announce_hint()

        # Start BLE scan
        asyncio.create_task(self._ble.start_scanning())

        # Start RFCOMM server (only if pybluez present and not macOS)
        if OS != "Darwin":
            self._server = RFCOMMServer(
                self._identity, self._loop, self._fire_incoming
            )
            self._server.start()

    async def stop(self):
        self._ble.stop()
        if self._server:
            self._server.stop()

    # ── Outgoing connect ─────────────────────────────────────────────────────
    async def connect_to_peer(self, bt_address: str) -> Optional[BTPeerConnection]:
        """Open an RFCOMM socket to bt_address. Returns wrapped connection
        with no handshake done yet — caller (node.py) drives the handshake."""
        loop = asyncio.get_running_loop()
        sock = await loop.run_in_executor(None, RFCOMMClient.connect, bt_address)
        if sock is None:
            return None
        return BTPeerConnection(peer_id="__pending__", sock=sock, loop=loop)

    # ── Internal callbacks ───────────────────────────────────────────────────
    def _fire_peer_found(self, info: dict):
        if self.on_peer_found:
            self.on_peer_found(info)

    async def _fire_incoming(self, sock, addr):
        """Called from the RFCOMM accept thread via run_coroutine_threadsafe."""
        if self.on_incoming_connection:
            conn = BTPeerConnection("__pending__", sock, self._loop)
            try:
                await self.on_incoming_connection(conn, addr)
            except Exception as e:
                logger.warning(f"BT incoming handler error: {e}")

    # ── Static helpers used by UI ────────────────────────────────────────────
    @staticmethod
    def get_paired_devices() -> List[Dict]:
        if OS == "Darwin":
            return []
        try:
            import bluetooth
            nearby = bluetooth.discover_devices(
                duration=8, lookup_names=True, flush_cache=True
            )
            return [
                {"address": a, "name": n or "Unknown", "rssi": -1}
                for a, n in nearby
            ]
        except Exception as e:
            logger.debug(f"Classic BT scan failed: {e}")
            return []

    @staticmethod
    def check_bluetooth_available() -> tuple:
        try:
            import bleak  # noqa
            ble_ok = True
        except ImportError:
            ble_ok = False
        try:
            import bluetooth  # noqa
            rfcomm_ok = True
        except ImportError:
            rfcomm_ok = False
        if OS == "Darwin" and ble_ok:
            return True, "BLE only on macOS (RFCOMM unsupported)"
        if not ble_ok and not rfcomm_ok:
            return False, "Install: pip install bleak PyBluez"
        if not ble_ok:
            return True, "RFCOMM ready · install bleak for BLE scan"
        if not rfcomm_ok:
            return True, "BLE ready · install PyBluez for messaging"
        return True, "Full Bluetooth support (BLE + RFCOMM)"

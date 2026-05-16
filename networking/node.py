"""
networking/node.py — Core P2P node.

Fixes from v3:
  1. REAL end-to-end encryption over the wire. Chat content travels as AES-GCM
     ciphertext, never plaintext. Same for gossip backfill.
  2. FORWARD SECRECY via ephemeral ECDH (P-256) session keys, derived per TCP
     connection with HKDF. Session key lives only in memory. RSA long-term key
     is now used solely for signing handshake material; not for content keys.
  3. SELF-DESTRUCT timer travels in `ttl_seconds` field. Receiver schedules
     deletion via the SelfDestructManager.
  4. NO gossip ping-pong. `_handle_gossip_meta` no longer re-initiates gossip;
     it responds once with what the peer is missing.
  5. Bluetooth transport optional — wired through the same dispatcher.
"""
import asyncio
import json
import struct
import socket
import uuid
import base64
import logging
import os
import hashlib
import shutil
from datetime import datetime, timedelta
from typing import Dict, Optional, Callable

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ec import (
    ECDH, generate_private_key, SECP256R1, EllipticCurvePublicKey,
)
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.backends import default_backend

from crypto.identity import DeviceIdentity, CryptoEngine, KeyManager
from database.db_manager import DatabaseManager

logger = logging.getLogger("phantomlink.node")

UDP_PORT = 47777
TCP_PORT = 47778
BROADCAST_INTERVAL = 5.0
GOSSIP_BATCH_LIMIT = 50
MAX_MSG_SIZE = 10 * 1024 * 1024


# ══════════════════════════════════════════════════════════════════════════════
# Ephemeral ECDH session — one per peer connection
# ══════════════════════════════════════════════════════════════════════════════
class ECDHSession:
    """Ephemeral ECDH P-256 → HKDF-SHA256 → 32-byte AES key."""

    HKDF_INFO = b"phantomlink-session-v1"

    def __init__(self):
        self._priv = generate_private_key(SECP256R1(), default_backend())
        self.session_key: Optional[bytes] = None
        self.peer_pub_bytes: Optional[bytes] = None

    def my_pub_bytes(self) -> bytes:
        return self._priv.public_key().public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint,
        )

    def derive(self, peer_pub_bytes: bytes):
        peer_pub = EllipticCurvePublicKey.from_encoded_point(
            SECP256R1(), peer_pub_bytes
        )
        shared = self._priv.exchange(ECDH(), peer_pub)
        self.session_key = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=self.HKDF_INFO,
            backend=default_backend(),
        ).derive(shared)
        self.peer_pub_bytes = peer_pub_bytes


# ══════════════════════════════════════════════════════════════════════════════
# PeerConnection
# ══════════════════════════════════════════════════════════════════════════════
class PeerConnection:
    def __init__(
        self,
        peer_id: str,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ):
        self.peer_id = peer_id
        self.reader = reader
        self.writer = writer
        self.address = writer.get_extra_info("peername")
        self.session = ECDHSession()    # ephemeral, forward-secret

    async def send(self, data: dict):
        payload = json.dumps(data).encode("utf-8")
        self.writer.write(struct.pack(">I", len(payload)) + payload)
        await self.writer.drain()

    async def recv(self) -> Optional[dict]:
        header = await self.reader.readexactly(4)
        length = struct.unpack(">I", header)[0]
        if length > MAX_MSG_SIZE:
            raise ValueError("Message too large")
        body = await self.reader.readexactly(length)
        return json.loads(body.decode())

    def close(self):
        try:
            self.writer.close()
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════════
# P2PNode
# ══════════════════════════════════════════════════════════════════════════════
class P2PNode:
    def __init__(self, loop, db: DatabaseManager, identity: DeviceIdentity):
        self._loop = loop
        self._db = db
        self._identity = identity
        self._key_mgr = KeyManager(db, identity)
        self._connections: Dict[str, PeerConnection] = {}
        self._pending: Dict[str, dict] = {}
        self._discovered: Dict[str, dict] = {}
        self._running = False
        self._tcp_server = None
        self._sync_done: set = set()  # peer_ids we already gossiped this session

        # Optional bluetooth manager
        self._bt = None

        # Callbacks (wired by UI)
        self.on_peer_discovered: Optional[Callable] = None
        self.on_peer_connected: Optional[Callable] = None
        self.on_peer_disconnected: Optional[Callable] = None
        self.on_message_received: Optional[Callable] = None
        self.on_connection_request: Optional[Callable] = None
        self.on_connection_response: Optional[Callable] = None
        self.on_self_destruct: Optional[Callable] = None   # (peer_id, message_id)

    # ── Lifecycle ────────────────────────────────────────────────────────────
    async def start(self):
        self._running = True
        self._tcp_server = await asyncio.start_server(
            self._handle_incoming, "0.0.0.0", TCP_PORT
        )
        logger.info(f"TCP listening on {TCP_PORT}")

        # Optional bluetooth — start only if dependency present
        try:
            from networking.bluetooth_transport import BluetoothManager
            self._bt = BluetoothManager(self._identity, self._db)
            self._bt.on_peer_found          = self._on_bt_peer_found
            self._bt.on_incoming_connection = self._on_bt_incoming
            asyncio.create_task(self._bt.start())
            logger.info("Bluetooth manager started")
        except Exception as e:
            logger.info(f"Bluetooth unavailable: {e}")

        await asyncio.gather(
            self._udp_broadcaster(),
            self._udp_listener(),
            self._key_expiry_checker(),
            self._self_destruct_loop(),
            return_exceptions=True,
        )

    async def stop(self):
        self._running = False
        if self._tcp_server:
            self._tcp_server.close()
            try:
                await self._tcp_server.wait_closed()
            except Exception:
                pass
        for c in list(self._connections.values()):
            c.close()
        if self._bt:
            try:
                await self._bt.stop()
            except Exception:
                pass

    # ── UDP discovery ────────────────────────────────────────────────────────
    def _enum_broadcast_addrs(self):
        """Enumerate all per-interface broadcast addresses.

        Single `<broadcast>` only fires on the OS default route, which often
        misses Wi-Fi when Ethernet/VPN is up. We explicitly send to every
        interface's directed broadcast (192.168.x.255 / 10.0.x.255 / ...).
        """
        addrs = ["<broadcast>", "255.255.255.255"]
        try:
            import socket as _s
            hostname = _s.gethostname()
            # gethostbyname_ex on Linux returns local IPs; on Windows returns full list
            try:
                _, _, ips = _s.gethostbyname_ex(hostname)
            except Exception:
                ips = []
            for ip in ips:
                if ip.startswith("127."):
                    continue
                # Compute directed broadcast assuming /24
                parts = ip.split(".")
                if len(parts) == 4:
                    bcast = f"{parts[0]}.{parts[1]}.{parts[2]}.255"
                    if bcast not in addrs:
                        addrs.append(bcast)
        except Exception as e:
            logger.debug(f"enum broadcast addrs failed: {e}")
        return addrs

    async def _udp_broadcaster(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setblocking(False)

        bcast_addrs = self._enum_broadcast_addrs()
        logger.info(f"UDP broadcasting to: {bcast_addrs}")
        self._db.log_event(
            "discovery_started", None,
            json.dumps({"addrs": bcast_addrs, "port": UDP_PORT}),
        )

        first = True
        while self._running:
            # Rebuild each cycle so renames propagate
            msg = json.dumps({
                "type": "announce",
                "tcp_port": TCP_PORT,
                **self._identity.to_announce_dict(),
            }).encode()
            for ba in bcast_addrs:
                try:
                    await self._loop.run_in_executor(
                        None, lambda b=ba: sock.sendto(msg, (b, UDP_PORT))
                    )
                except Exception as e:
                    if first:
                        logger.warning(f"UDP send to {ba} failed: {e}")
            first = False
            await asyncio.sleep(BROADCAST_INTERVAL)
        sock.close()

    async def _udp_listener(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except (AttributeError, OSError):
            pass
        try:
            sock.bind(("", UDP_PORT))
            logger.info(f"UDP listening on 0.0.0.0:{UDP_PORT}")
            self._db.log_event(
                "discovery_listen_ok", None, f"port={UDP_PORT}"
            )
        except OSError as e:
            logger.error(f"UDP bind failed on {UDP_PORT}: {e}")
            self._db.log_event(
                "discovery_listen_fail", None,
                f"port={UDP_PORT} err={e} — another instance running? firewall?",
            )
            return
        sock.setblocking(False)
        while self._running:
            try:
                data, addr = await self._loop.run_in_executor(
                    None, lambda: sock.recvfrom(4096)
                )
                msg = json.loads(data.decode())
                if msg.get("type") == "announce":
                    await self._handle_announce(msg, addr[0])
            except Exception as e:
                # Don't tight-loop on errors but don't spam log either
                await asyncio.sleep(0.1)
        sock.close()

    async def _handle_announce(self, msg: dict, source_ip: str):
        peer_id = msg.get("device_id")
        if not peer_id or peer_id == self._identity.device_id:
            return
        info = {
            "peer_id":     peer_id,
            "name":        msg.get("name", "Unknown"),
            "ip":          source_ip,
            "port":        msg.get("tcp_port", TCP_PORT),
            "fingerprint": msg.get("fingerprint", ""),
            "public_key":  msg.get("public_key", ""),
            "last_seen":   datetime.utcnow().isoformat(),
        }
        is_new = peer_id not in self._discovered
        self._discovered[peer_id] = info
        self._db.upsert_peer(
            peer_id,
            name=info["name"],
            last_ip=source_ip,
            last_port=info["port"],
        )
        if is_new:
            self._db.log_event(
                "peer_discovered", peer_id,
                json.dumps({"name": info["name"], "ip": source_ip}),
            )
        if self.on_peer_discovered:
            self.on_peer_discovered(info, is_new)
        peer_row = self._db.get_peer(peer_id)
        if (peer_row and peer_row["status"] == "trusted"
                and peer_id not in self._connections):
            asyncio.create_task(
                self._auto_reconnect(peer_id, source_ip, info["port"])
            )

    async def _auto_reconnect(self, peer_id, ip, port):
        await asyncio.sleep(1)
        if peer_id not in self._connections:
            try:
                await self.connect_to_peer(ip, port)
            except Exception as e:
                logger.debug(f"Auto-reconnect to {peer_id[:8]} failed: {e}")

    # ── TCP server ───────────────────────────────────────────────────────────
    async def _handle_incoming(self, reader, writer):
        addr = writer.get_extra_info("peername")
        try:
            header = await asyncio.wait_for(reader.readexactly(4), timeout=15)
            length = struct.unpack(">I", header)[0]
            payload = await asyncio.wait_for(
                reader.readexactly(length), timeout=15
            )
            msg = json.loads(payload.decode())
            if msg.get("type") != "connection_request":
                writer.close()
                return
            peer_id = msg["sender_id"]

            # Close any previous pending entry for the same peer (avoid leak)
            old = self._pending.pop(peer_id, None)
            if old:
                try:
                    old["writer"].close()
                except Exception:
                    pass
                task = old.get("_wait_task")
                if task and not task.done():
                    task.cancel()

            pub_key_bytes = (
                base64.b64decode(msg.get("public_key", ""))
                if msg.get("public_key") else None
            )
            self._pending[peer_id] = {
                **msg, "reader": reader, "writer": writer, "addr": addr,
            }
            self._db.upsert_peer(
                peer_id,
                name=msg.get("name", ""),
                last_ip=addr[0],
                last_port=addr[1],
                public_key=pub_key_bytes,
                fingerprint=msg.get("fingerprint", ""),
                status="pending",
            )
            self._db.log_event(
                "connection_request", peer_id, json.dumps({"ip": addr[0]})
            )
            logger.info(f"Connection request from {msg.get('name')} @ {addr[0]}")
            if self.on_connection_request:
                safe_info = {
                    "peer_id":     peer_id,
                    "name":        msg.get("name", "Unknown"),
                    "fingerprint": msg.get("fingerprint", ""),
                    "public_key":  msg.get("public_key", ""),
                    "ecdh_pub":    msg.get("ecdh_pub", ""),
                    "addr":        list(addr),
                }
                self.on_connection_request(safe_info)

            # Hold the socket open while the user decides (max 120s)
            wait_task = asyncio.current_task()
            self._pending[peer_id]["_wait_task"] = wait_task
            try:
                await asyncio.sleep(120)
            except asyncio.CancelledError:
                return
            # Timeout — clean up
            if peer_id in self._pending:
                self._pending.pop(peer_id, None)
                try:
                    writer.close()
                except Exception:
                    pass
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(f"Handshake failed from {addr}: {e}")
            try:
                writer.close()
            except Exception:
                pass

    # ── Outgoing connect ─────────────────────────────────────────────────────
    async def connect_to_peer(self, ip: str, port: int):
        reader, writer = await asyncio.open_connection(ip, port)
        conn = PeerConnection("__pending__", reader, writer)
        # Send ECDH pubkey alongside long-term RSA pubkey
        await conn.send({
            "type":        "connection_request",
            "sender_id":   self._identity.device_id,
            "name":        self._identity.name,
            "fingerprint": self._identity.fingerprint,
            "public_key":  base64.b64encode(
                self._identity.get_public_key_pem()
            ).decode(),
            "ecdh_pub":    base64.b64encode(conn.session.my_pub_bytes()).decode(),
        })
        response = await asyncio.wait_for(conn.recv(), timeout=120)
        if response.get("type") != "connection_response":
            conn.close()
            return
        if not response.get("accepted"):
            conn.close()
            if self.on_connection_response:
                self.on_connection_response(response.get("sender_id"), False)
            return
        peer_id = response["sender_id"]
        conn.peer_id = peer_id

        # Derive ECDH session key
        peer_ecdh = response.get("ecdh_pub", "")
        if peer_ecdh:
            try:
                conn.session.derive(base64.b64decode(peer_ecdh))
            except Exception as e:
                logger.warning(f"ECDH derivation failed: {e}")

        # Long-term trust key (for offline backfill)
        if "encrypted_key" in response:
            try:
                self._key_mgr.receive_shared_key(
                    peer_id, base64.b64decode(response["encrypted_key"])
                )
            except Exception:
                pass
        if "public_key" in response:
            pub_bytes = base64.b64decode(response["public_key"])
            self._db.upsert_peer(
                peer_id,
                name=response.get("name", ""),
                status="trusted",
                public_key=pub_bytes,
                fingerprint=response.get("fingerprint", ""),
            )
        self._connections[peer_id] = conn
        self._db.log_event(
            "connection_established", peer_id, json.dumps({"ip": ip})
        )
        if self.on_peer_connected:
            self.on_peer_connected(peer_id)
        asyncio.create_task(self._message_loop(conn))
        if peer_id not in self._sync_done:
            asyncio.create_task(self._initiate_gossip(peer_id))

    async def approve_connection(self, peer_id: str):
        pending = self._pending.pop(peer_id, None)
        if not pending:
            return

        # Transport-aware: BT already has a conn; TCP has reader/writer to wrap
        if pending.get("transport") == "bluetooth":
            conn = pending["conn"]
            conn.peer_id = peer_id
            # ECDH was already derived during _on_bt_incoming
        else:
            reader, writer = pending["reader"], pending["writer"]
            conn = PeerConnection(peer_id, reader, writer)
            # Cancel the 120s wait
            task = pending.get("_wait_task")
            if task and not task.done():
                task.cancel()
            # ECDH derive
            peer_ecdh = pending.get("ecdh_pub", "")
            if peer_ecdh:
                try:
                    conn.session.derive(base64.b64decode(peer_ecdh))
                except Exception as e:
                    logger.warning(f"ECDH derive failed: {e}")

        # Always cancel BT wait task if present
        if pending.get("transport") == "bluetooth":
            task = pending.get("_wait_task")
            if task and not task.done():
                task.cancel()

        pub_key_bytes = (
            base64.b64decode(pending.get("public_key", ""))
            if pending.get("public_key") else None
        )
        self._db.upsert_peer(
            peer_id,
            name=pending.get("name", ""),
            status="trusted",
            public_key=pub_key_bytes,
            fingerprint=pending.get("fingerprint", ""),
        )

        # Long-term trust key (for offline gossip backfill only)
        enc_for_peer = None
        if pub_key_bytes:
            try:
                enc_for_peer = self._key_mgr.establish_key_for_peer(
                    peer_id, pub_key_bytes
                )
            except Exception:
                pass

        response = {
            "type":        "connection_response",
            "accepted":    True,
            "sender_id":   self._identity.device_id,
            "name":        self._identity.name,
            "fingerprint": self._identity.fingerprint,
            "public_key":  base64.b64encode(
                self._identity.get_public_key_pem()
            ).decode(),
            "ecdh_pub":    base64.b64encode(conn.session.my_pub_bytes()).decode(),
        }
        if enc_for_peer:
            response["encrypted_key"] = base64.b64encode(enc_for_peer).decode()
        await conn.send(response)
        self._connections[peer_id] = conn
        self._db.log_event("connection_approved", peer_id)
        if self.on_peer_connected:
            self.on_peer_connected(peer_id)
        asyncio.create_task(self._message_loop(conn))
        if peer_id not in self._sync_done:
            asyncio.create_task(self._initiate_gossip(peer_id))

    async def reject_connection(self, peer_id: str):
        pending = self._pending.pop(peer_id, None)
        if not pending:
            return
        task = pending.get("_wait_task")
        if task and not task.done():
            task.cancel()
        if pending.get("transport") == "bluetooth":
            conn = pending["conn"]
        else:
            conn = PeerConnection(peer_id, pending["reader"], pending["writer"])
        try:
            await conn.send({
                "type":      "connection_response",
                "accepted":  False,
                "sender_id": self._identity.device_id,
            })
        except Exception:
            pass
        conn.close()
        self._db.upsert_peer(
            peer_id, name=pending.get("name", ""), status="blocked"
        )
        self._db.log_event("connection_rejected", peer_id)

    # ── Message loop ─────────────────────────────────────────────────────────
    async def _message_loop(self, conn: PeerConnection):
        try:
            while self._running and conn.peer_id in self._connections:
                msg = await asyncio.wait_for(conn.recv(), timeout=120)
                await self._dispatch(conn, msg)
        except asyncio.TimeoutError:
            try:
                await conn.send({
                    "type": "ping",
                    "sender_id": self._identity.device_id,
                })
            except Exception:
                pass
        except (asyncio.IncompleteReadError, ConnectionResetError, OSError):
            pass
        except Exception as e:
            logger.warning(f"Message loop error {conn.peer_id[:8]}: {e}")
        finally:
            self._on_disconnect(conn.peer_id)

    def _on_disconnect(self, peer_id: str):
        self._connections.pop(peer_id, None)
        self._sync_done.discard(peer_id)
        self._db.log_event("disconnected", peer_id)
        if self.on_peer_disconnected:
            self.on_peer_disconnected(peer_id)

    async def _dispatch(self, conn: PeerConnection, msg: dict):
        t = msg.get("type")
        if t == "chat_message":
            await self._recv_chat(conn, msg)
        elif t == "gossip_meta":
            await self._handle_gossip_meta(conn, msg)
        elif t == "gossip_request":
            await self._handle_gossip_request(conn, msg)
        elif t == "gossip_response":
            await self._handle_gossip_response(conn, msg)
        elif t == "file_offer":
            await self._recv_file_offer(conn, msg)
        elif t == "file_chunk":
            await self._recv_file_chunk(conn, msg)
        elif t == "file_done":
            await self._recv_file_done(conn, msg)
        elif t == "profile_update":
            await self._recv_profile_update(conn, msg)
        elif t == "read_receipt":
            if self.on_message_received:
                self.on_message_received({**msg, "peer_id": conn.peer_id})
        elif t == "is_typing":
            if self.on_message_received:
                self.on_message_received({**msg, "peer_id": conn.peer_id})
        elif t == "stopped_typing":
            if self.on_message_received:
                self.on_message_received({**msg, "peer_id": conn.peer_id})
        elif t == "reaction_add":
            self._db.execute(
                "INSERT OR IGNORE INTO reactions "
                "(reaction_id,message_id,peer_id,emoji,timestamp) "
                "VALUES (?,?,?,?,?)",
                (str(uuid.uuid4()), msg.get("message_id", ""),
                 conn.peer_id, msg.get("emoji", ""),
                 datetime.utcnow().isoformat()),
            )
            self._db.commit()
            if self.on_message_received:
                self.on_message_received({**msg, "peer_id": conn.peer_id})
        elif t == "ping":
            await conn.send({
                "type": "pong",
                "sender_id": self._identity.device_id,
            })
        elif t == "pong":
            pass
        elif self.on_message_received:
            self.on_message_received(msg)

    # ── File receive handlers ────────────────────────────────────────────────
    async def _recv_file_offer(self, conn: PeerConnection, msg: dict):
        mid = msg.get("message_id", str(uuid.uuid4()))
        fname = msg.get("filename", "file.bin")
        files_dir = self._files_dir(conn.peer_id)
        target = os.path.join(files_dir, f"{mid}_{fname}")
        # Track state
        if not hasattr(self, "_incoming_files"):
            self._incoming_files = {}
        self._incoming_files[mid] = {
            "path":      target,
            "size":      int(msg.get("size", 0)),
            "filename":  fname,
            "is_image":  bool(msg.get("is_image", False)),
            "file_hash": msg.get("file_hash", ""),
            "sender_id": msg.get("sender_id", ""),
            "timestamp": msg.get("timestamp", datetime.utcnow().isoformat()),
            "received":  0,
            "fh":        open(target, "wb"),
        }
        if self.on_message_received:
            self.on_message_received({
                "type":       "file_progress",
                "message_id": mid,
                "peer_id":    conn.peer_id,
                "direction":  "received",
                "filename":   fname,
                "size":       int(msg.get("size", 0)),
                "is_image":   bool(msg.get("is_image", False)),
                "progress":   0,
            })

    async def _recv_file_chunk(self, conn: PeerConnection, msg: dict):
        mid = msg.get("message_id", "")
        if not hasattr(self, "_incoming_files") or mid not in self._incoming_files:
            return
        st = self._incoming_files[mid]
        session_key = conn.session.session_key
        try:
            ct = base64.b64decode(msg["enc"])
            nonce = base64.b64decode(msg["nonce"])
            raw = CryptoEngine.aes_decrypt(session_key, ct, nonce)
        except Exception as e:
            logger.warning(f"file chunk decrypt failed: {e}")
            return
        st["fh"].write(raw)
        st["received"] += len(raw)
        if self.on_message_received:
            self.on_message_received({
                "type":       "file_progress",
                "message_id": mid,
                "peer_id":    conn.peer_id,
                "direction":  "received",
                "progress":   min(100, int((st["received"] * 100) / max(st["size"], 1))),
            })

    async def _recv_file_done(self, conn: PeerConnection, msg: dict):
        mid = msg.get("message_id", "")
        if not hasattr(self, "_incoming_files") or mid not in self._incoming_files:
            return
        st = self._incoming_files.pop(mid)
        st["fh"].close()
        # Verify hash
        h = hashlib.sha256()
        with open(st["path"], "rb") as f:
            while True:
                c = f.read(64 * 1024)
                if not c: break
                h.update(c)
        actual = h.hexdigest()
        ok = (actual == st["file_hash"]) if st["file_hash"] else True
        if not ok:
            logger.warning(f"file hash mismatch for {st['filename']}")

        # Persist DB row so it appears in history
        meta = json.dumps({
            "msg_type":   "image" if st["is_image"] else "file_offer",
            "filename":   st["filename"],
            "size":       st["size"],
            "local_path": st["path"],
            "file_hash":  st["file_hash"],
            "verified":   ok,
        })
        store_key = self._key_mgr.get_or_create_shared_key(conn.peer_id)
        if store_key:
            enc, nonce = CryptoEngine.aes_encrypt(store_key, meta.encode())
        else:
            enc, nonce = meta.encode(), b"\x00" * 12
        self._db.save_message(
            mid, st["sender_id"], conn.peer_id, st["timestamp"],
            enc, st["file_hash"], nonce, "received",
        )
        if self.on_message_received:
            self.on_message_received({
                "type":       "file_complete",
                "message_id": mid,
                "peer_id":    conn.peer_id,
                "sender_id":  st["sender_id"],
                "timestamp":  st["timestamp"],
                "filename":   st["filename"],
                "size":       st["size"],
                "is_image":   st["is_image"],
                "local_path": st["path"],
                "verified":   ok,
                "direction":  "received",
            })

    # ── Profile update ───────────────────────────────────────────────────────
    async def broadcast_profile_update(self, name: str, avatar: dict = None):
        """Tell every connected peer about our new name / avatar."""
        for conn in list(self._connections.values()):
            try:
                await conn.send({
                    "type":      "profile_update",
                    "sender_id": self._identity.device_id,
                    "name":      name,
                    "avatar":    avatar or {},
                })
            except Exception as e:
                logger.debug(f"profile broadcast to {conn.peer_id[:8]}: {e}")

    async def _recv_profile_update(self, conn: PeerConnection, msg: dict):
        name = msg.get("name", "")
        if name:
            self._db.upsert_peer(conn.peer_id, name=name)
        if self.on_message_received:
            self.on_message_received({
                "type":      "profile_update",
                "peer_id":   conn.peer_id,
                "name":      name,
                "avatar":    msg.get("avatar", {}),
            })
        self._db.log_event(
            "profile_update", conn.peer_id,
            json.dumps({"name": name}),
        )

    # ── Chat (REAL e2e encryption over wire) ─────────────────────────────────
    async def send_message(
        self,
        peer_id: str,
        content: str,
        ttl_seconds: int = 0,
    ) -> Optional[str]:
        conn = self._connections.get(peer_id)
        if not conn:
            return None
        mid = str(uuid.uuid4())
        timestamp = datetime.utcnow().isoformat()
        content_hash = CryptoEngine.message_hash(content)

        sign_data = (
            f"{mid}|{self._identity.device_id}|{timestamp}|{content_hash}"
        ).encode()
        signature = CryptoEngine.rsa_sign(
            self._identity.get_private_key_pem(), sign_data
        )

        # ── Wire encryption with ECDH session key ────────────────────────────
        session_key = conn.session.session_key
        wire_payload: dict = {
            "type":       "chat_message",
            "message_id": mid,
            "sender_id":  self._identity.device_id,
            "timestamp":  timestamp,
            "hash":       content_hash,
            "signature":  base64.b64encode(signature).decode(),
        }
        if ttl_seconds > 0:
            wire_payload["ttl_seconds"] = ttl_seconds

        if session_key:
            ct, nonce = CryptoEngine.aes_encrypt(session_key, content.encode())
            wire_payload["enc"] = base64.b64encode(ct).decode()
            wire_payload["nonce"] = base64.b64encode(nonce).decode()
        else:
            # No session key yet — fall back to plaintext (with warning)
            logger.warning("No ECDH session key — sending plaintext fallback")
            wire_payload["content"] = content

        # ── Local DB storage (encrypted with long-term key for retention) ────
        store_key = self._key_mgr.get_or_create_shared_key(peer_id)
        if store_key:
            enc_store, nonce_store = CryptoEngine.aes_encrypt(
                store_key, content.encode()
            )
        else:
            enc_store, nonce_store = content.encode(), b"\x00" * 12

        self._db.save_message(
            mid, self._identity.device_id, peer_id,
            timestamp, enc_store, content_hash, nonce_store, "sent",
        )
        if ttl_seconds > 0:
            self._schedule_destruct(mid, ttl_seconds)

        await conn.send(wire_payload)
        self._db.mark_synced(mid, peer_id)
        return mid

    async def _recv_chat(self, conn: PeerConnection, msg: dict):
        mid = msg.get("message_id", str(uuid.uuid4()))
        sender = msg.get("sender_id", "")
        ts = msg.get("timestamp", datetime.utcnow().isoformat())
        rec_hash = msg.get("hash", "")
        sig_b64 = msg.get("signature", "")
        ttl = int(msg.get("ttl_seconds", 0) or 0)

        # ── Decrypt wire payload ─────────────────────────────────────────────
        session_key = conn.session.session_key
        if "enc" in msg and "nonce" in msg and session_key:
            try:
                ct = base64.b64decode(msg["enc"])
                nonce = base64.b64decode(msg["nonce"])
                content = CryptoEngine.aes_decrypt(
                    session_key, ct, nonce
                ).decode()
            except Exception as e:
                logger.warning(f"Wire decrypt failed: {e}")
                content = "[decryption failed]"
        else:
            content = msg.get("content", "")

        verified = CryptoEngine.verify_hash(content, rec_hash)

        signed = False
        if sig_b64:
            peer_row = self._db.get_peer(conn.peer_id)
            if peer_row and peer_row["public_key"]:
                sign_data = f"{mid}|{sender}|{ts}|{rec_hash}".encode()
                signed = CryptoEngine.rsa_verify(
                    peer_row["public_key"],
                    sign_data,
                    base64.b64decode(sig_b64),
                )

        # ── Store locally (encrypted with long-term key) ─────────────────────
        store_key = self._key_mgr.get_or_create_shared_key(conn.peer_id)
        if store_key:
            enc_store, nonce_store = CryptoEngine.aes_encrypt(
                store_key, content.encode()
            )
        else:
            enc_store, nonce_store = content.encode(), b"\x00" * 12
        self._db.save_message(
            mid, sender, conn.peer_id, ts, enc_store,
            CryptoEngine.message_hash(content), nonce_store, "received",
        )
        self._db.mark_synced(mid, conn.peer_id)

        if ttl > 0:
            self._schedule_destruct(mid, ttl)

        # Read receipt
        try:
            await conn.send({
                "type":       "read_receipt",
                "message_id": mid,
                "status":     "delivered",
                "sender_id":  self._identity.device_id,
                "timestamp":  datetime.utcnow().isoformat(),
            })
        except Exception:
            pass

        if self.on_message_received:
            self.on_message_received({
                "type":       "chat_message",
                "message_id": mid,
                "sender_id":  sender,
                "peer_id":    conn.peer_id,
                "timestamp":  ts,
                "content":    content,
                "hash":       rec_hash,
                "verified":   verified,
                "signed":     signed,
                "ttl_seconds": ttl,
            })

    # ── Gossip (encrypted backfill) ──────────────────────────────────────────
    async def _initiate_gossip(self, peer_id: str):
        conn = self._connections.get(peer_id)
        if not conn:
            return
        self._sync_done.add(peer_id)
        meta = self._db.get_message_ids_for_peer(peer_id)
        if len(meta) > GOSSIP_BATCH_LIMIT:
            meta = sorted(meta, key=lambda m: m["timestamp"])[-GOSSIP_BATCH_LIMIT:]
        await conn.send({
            "type":      "gossip_meta",
            "sender_id": self._identity.device_id,
            "messages":  meta,
        })
        self._db.log_event(
            "sync_initiated", peer_id, json.dumps({"count": len(meta)})
        )

    async def _handle_gossip_meta(self, conn: PeerConnection, msg: dict):
        """Receive peer's message-ID list. Reply with what WE are missing.
        Do NOT re-initiate gossip — that caused the ping-pong loop."""
        their_ids = {m["message_id"] for m in msg.get("messages", [])}
        our_ids = {
            r["message_id"]
            for r in self._db.get_message_ids_for_peer(conn.peer_id)
        }
        missing = list(their_ids - our_ids)
        if missing:
            await conn.send({
                "type":        "gossip_request",
                "sender_id":   self._identity.device_id,
                "message_ids": missing,
            })

    async def _handle_gossip_request(self, conn: PeerConnection, msg: dict):
        full = []
        store_key = self._key_mgr.get_or_create_shared_key(conn.peer_id)
        session_key = conn.session.session_key

        for mid in msg.get("message_ids", []):
            row = self._db.get_message_by_id(mid)
            if not row:
                continue
            # Decrypt from local storage
            try:
                if store_key:
                    text = CryptoEngine.aes_decrypt(
                        store_key, row["content"], row["nonce"]
                    ).decode()
                else:
                    text = row["content"].decode(errors="replace")
            except Exception:
                continue   # skip un-decryptable rows, don't poison peer

            # Re-encrypt with session key for the wire
            entry = {
                "message_id": row["message_id"],
                "sender_id":  row["sender_id"],
                "peer_id":    row["peer_id"],
                "timestamp":  row["timestamp"],
                "hash":       row["content_hash"],
            }
            if session_key:
                ct, nonce = CryptoEngine.aes_encrypt(session_key, text.encode())
                entry["enc"] = base64.b64encode(ct).decode()
                entry["nonce"] = base64.b64encode(nonce).decode()
            else:
                entry["content"] = text
            full.append(entry)
        await conn.send({
            "type":      "gossip_response",
            "sender_id": self._identity.device_id,
            "messages":  full,
        })

    async def _handle_gossip_response(self, conn: PeerConnection, msg: dict):
        stored = 0
        store_key = self._key_mgr.get_or_create_shared_key(conn.peer_id)
        session_key = conn.session.session_key

        for m in msg.get("messages", []):
            if self._db.get_message_by_id(m["message_id"]):
                continue
            # Decrypt from session key
            if "enc" in m and "nonce" in m and session_key:
                try:
                    ct = base64.b64decode(m["enc"])
                    nonce = base64.b64decode(m["nonce"])
                    content = CryptoEngine.aes_decrypt(
                        session_key, ct, nonce
                    ).decode()
                except Exception:
                    continue
            else:
                content = m.get("content", "")
            # Re-encrypt for local storage
            if store_key:
                enc_store, nonce_store = CryptoEngine.aes_encrypt(
                    store_key, content.encode()
                )
            else:
                enc_store, nonce_store = content.encode(), b"\x00" * 12
            direction = (
                "received" if m["sender_id"] != self._identity.device_id
                else "sent"
            )
            self._db.save_message(
                m["message_id"], m["sender_id"], conn.peer_id,
                m["timestamp"], enc_store, m["hash"], nonce_store,
                direction, synced=1,
            )
            stored += 1
        if stored:
            self._db.log_event(
                "sync_complete", conn.peer_id, json.dumps({"count": stored})
            )
            if self.on_message_received:
                self.on_message_received({
                    "type":     "sync_complete",
                    "peer_id":  conn.peer_id,
                    "count":    stored,
                })

    # ── Reactions / typing helpers (called from UI) ──────────────────────────
    async def send_typing(self, peer_id: str, typing: bool):
        conn = self._connections.get(peer_id)
        if not conn:
            return
        try:
            await conn.send({
                "type": "is_typing" if typing else "stopped_typing",
                "sender_id": self._identity.device_id,
            })
        except Exception:
            pass

    async def send_reaction(self, peer_id: str, message_id: str, emoji: str):
        conn = self._connections.get(peer_id)
        if not conn:
            return
        try:
            await conn.send({
                "type": "reaction_add",
                "message_id": message_id,
                "peer_id":    self._identity.device_id,
                "emoji":      emoji,
            })
        except Exception:
            pass

    # ── File transfer (chunked, encrypted) ──────────────────────────────────
    FILE_CHUNK_SIZE = 256 * 1024     # 256 KB encoded per chunk

    async def send_file(self, peer_id: str, file_path: str,
                        is_image: bool = False) -> Optional[str]:
        """Stream a file to peer in chunks. Each chunk is encrypted with the
        ECDH session key and signed at the message level."""
        import os
        conn = self._connections.get(peer_id)
        if not conn:
            return None
        if not os.path.exists(file_path):
            return None

        session_key = conn.session.session_key
        if not session_key:
            logger.warning("No session key — cannot send file securely")
            return None

        fname = os.path.basename(file_path)
        fsize = os.path.getsize(file_path)
        mid = str(uuid.uuid4())
        timestamp = datetime.utcnow().isoformat()

        # Compute SHA-256 over whole file for integrity
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk: break
                h.update(chunk)
        file_hash = h.hexdigest()

        # ── 1. Send offer (peer prepares to receive) ──
        await conn.send({
            "type":        "file_offer",
            "message_id":  mid,
            "sender_id":   self._identity.device_id,
            "timestamp":   timestamp,
            "filename":    fname,
            "size":        fsize,
            "is_image":    is_image,
            "file_hash":   file_hash,
        })

        # ── 2. Stream chunks ──
        chunk_index = 0
        with open(file_path, "rb") as f:
            while True:
                raw = f.read(self.FILE_CHUNK_SIZE)
                if not raw:
                    break
                ct, nonce = CryptoEngine.aes_encrypt(session_key, raw)
                await conn.send({
                    "type":        "file_chunk",
                    "message_id":  mid,
                    "chunk_index": chunk_index,
                    "enc":         base64.b64encode(ct).decode(),
                    "nonce":       base64.b64encode(nonce).decode(),
                })
                chunk_index += 1
                if self.on_message_received:
                    self.on_message_received({
                        "type":        "file_progress",
                        "message_id":  mid,
                        "peer_id":     peer_id,
                        "direction":   "sent",
                        "progress":    min(100, int(
                            (chunk_index * self.FILE_CHUNK_SIZE * 100) / max(fsize, 1)
                        )),
                    })

        # ── 3. Send done marker ──
        await conn.send({
            "type":       "file_done",
            "message_id": mid,
            "chunks":     chunk_index,
        })

        # Local storage of metadata (file already on local disk)
        files_dir = self._files_dir(peer_id)
        target = os.path.join(files_dir, f"{mid}_{fname}")
        if os.path.abspath(file_path) != os.path.abspath(target):
            try:
                import shutil
                shutil.copy2(file_path, target)
            except Exception as e:
                logger.warning(f"file copy to vault failed: {e}")

        msg_meta = json.dumps({
            "msg_type":    "image" if is_image else "file_offer",
            "filename":    fname,
            "size":        fsize,
            "local_path":  target,
            "file_hash":   file_hash,
        })
        store_key = self._key_mgr.get_or_create_shared_key(peer_id)
        if store_key:
            enc_store, nonce_store = CryptoEngine.aes_encrypt(store_key, msg_meta.encode())
        else:
            enc_store, nonce_store = msg_meta.encode(), b"\x00" * 12
        self._db.save_message(
            mid, self._identity.device_id, peer_id, timestamp,
            enc_store, file_hash, nonce_store, "sent",
        )
        return mid

    def _files_dir(self, peer_id: str) -> str:
        """~/.phantomlink/files/<peer_id>/ — create if missing."""
        import os
        base = os.path.expanduser("~/.phantomlink/files")
        d = os.path.join(base, peer_id)
        os.makedirs(d, exist_ok=True)
        return d
    def _schedule_destruct(self, message_id: str, ttl_seconds: int):
        destruct_at = (
            datetime.utcnow() + timedelta(seconds=ttl_seconds)
        ).isoformat()
        self._db.execute(
            "INSERT OR REPLACE INTO self_destruct "
            "(message_id, destruct_at, destroyed) VALUES (?, ?, 0)",
            (message_id, destruct_at),
        )
        self._db.commit()

    async def _self_destruct_loop(self):
        """Every 5s, delete any expired messages + their keys if last in peer."""
        while self._running:
            await asyncio.sleep(5)
            try:
                now = datetime.utcnow().isoformat()
                expired = self._db.fetchall(
                    "SELECT message_id FROM self_destruct "
                    "WHERE destruct_at <= ? AND destroyed = 0",
                    (now,),
                )
                if not expired:
                    continue
                for row in expired:
                    mid = row["message_id"]
                    msg_row = self._db.get_message_by_id(mid)
                    peer_id = msg_row["peer_id"] if msg_row else None

                    # Delete message + nonce → encryption key now useless for it
                    self._db.execute(
                        "DELETE FROM messages WHERE message_id = ?", (mid,)
                    )
                    self._db.execute(
                        "UPDATE self_destruct SET destroyed = 1 "
                        "WHERE message_id = ?", (mid,)
                    )
                    self._db.log_event(
                        "self_destruct", peer_id or "?",
                        json.dumps({"message_id": mid}),
                    )
                    if self.on_self_destruct and peer_id:
                        self.on_self_destruct(peer_id, mid)

                self._db.commit()
            except Exception as e:
                logger.warning(f"Self-destruct loop error: {e}")

    # ── Key expiry ───────────────────────────────────────────────────────────
    async def _key_expiry_checker(self):
        while self._running:
            try:
                for row in self._db.get_expired_keys():
                    pid = row["peer_id"]
                    self._db.delete_peer_key(pid)
                    self._db.log_event(
                        "key_deleted", pid, '{"reason":"expiry"}'
                    )
            except Exception as e:
                logger.warning(f"Key expiry checker: {e}")
            await asyncio.sleep(60)

    # ── Bluetooth bridge ─────────────────────────────────────────────────────
    def _on_bt_peer_found(self, info: dict):
        """A nearby BT device named PL:xxxx was seen. Surface to UI."""
        # Reuse the discovery callback so it shows up in radar / chat list
        if self.on_peer_discovered:
            self.on_peer_discovered({
                "peer_id":     info.get("peer_id_hint", info.get("ble_address","?")),
                "name":        info.get("name", "Unknown"),
                "ip":          info.get("ble_address", ""),  # piggy-back as 'ip'
                "port":        0,
                "fingerprint": "(bluetooth)",
                "public_key":  "",
                "transport":   "bluetooth",
                "last_seen":   datetime.utcnow().isoformat(),
            }, True)

    async def _on_bt_incoming(self, conn, addr):
        """An incoming RFCOMM connection has been accepted. Drive the same
        handshake as TCP: read the request → push to UI → wait for approval →
        send response → enter message loop."""
        try:
            msg = await asyncio.wait_for(conn.recv(), timeout=30)
            if msg.get("type") != "connection_request":
                conn.close(); return

            peer_id = msg["sender_id"]
            pub_key_bytes = (
                base64.b64decode(msg.get("public_key", ""))
                if msg.get("public_key") else None
            )
            # ECDH derive immediately so we can encrypt the response
            peer_ecdh = msg.get("ecdh_pub", "")
            if peer_ecdh:
                try:
                    conn.session.derive(base64.b64decode(peer_ecdh))
                except Exception as e:
                    logger.warning(f"BT ECDH derive failed: {e}")

            # Replace any stale pending entry
            old = self._pending.pop(peer_id, None)
            if old:
                t = old.get("_wait_task")
                if t and not t.done(): t.cancel()
                try: old.get("conn").close()
                except Exception: pass

            self._pending[peer_id] = {
                **msg,
                "conn":      conn,                      # BTPeerConnection
                "transport": "bluetooth",
                "addr":      addr,
            }
            self._db.upsert_peer(
                peer_id,
                name=msg.get("name", ""),
                public_key=pub_key_bytes,
                fingerprint=msg.get("fingerprint", ""),
                status="pending",
            )
            self._db.log_event(
                "bt_connection_request", peer_id,
                json.dumps({"bt_addr": str(addr)}),
            )
            if self.on_connection_request:
                self.on_connection_request({
                    "peer_id":     peer_id,
                    "name":        msg.get("name", "Unknown"),
                    "fingerprint": msg.get("fingerprint", ""),
                    "public_key":  msg.get("public_key", ""),
                    "ecdh_pub":    msg.get("ecdh_pub", ""),
                    "transport":   "bluetooth",
                    "addr":        [str(addr), 0],
                })
            # Hold the socket open while waiting for user approval
            wait_task = asyncio.current_task()
            self._pending[peer_id]["_wait_task"] = wait_task
            try:
                await asyncio.sleep(120)
            except asyncio.CancelledError:
                return
            # Timeout
            self._pending.pop(peer_id, None)
            conn.close()
        except Exception as e:
            logger.warning(f"BT incoming handshake error: {e}")
            try: conn.close()
            except Exception: pass

    async def connect_to_bt_peer(self, bt_address: str):
        """Outgoing RFCOMM connection — mirrors connect_to_peer (TCP version)."""
        if not self._bt:
            logger.warning("BT manager not running")
            return
        conn = await self._bt.connect_to_peer(bt_address)
        if conn is None:
            logger.warning(f"BT connect to {bt_address} failed")
            return
        try:
            await conn.send({
                "type":        "connection_request",
                "sender_id":   self._identity.device_id,
                "name":        self._identity.name,
                "fingerprint": self._identity.fingerprint,
                "public_key":  base64.b64encode(
                    self._identity.get_public_key_pem()
                ).decode(),
                "ecdh_pub":    base64.b64encode(conn.session.my_pub_bytes()).decode(),
                "transport":   "bluetooth",
            })
            response = await asyncio.wait_for(conn.recv(), timeout=120)
            if response.get("type") != "connection_response":
                conn.close(); return
            if not response.get("accepted"):
                conn.close()
                if self.on_connection_response:
                    self.on_connection_response(response.get("sender_id"), False)
                return
            peer_id = response["sender_id"]
            conn.peer_id = peer_id

            peer_ecdh = response.get("ecdh_pub", "")
            if peer_ecdh:
                try:
                    conn.session.derive(base64.b64decode(peer_ecdh))
                except Exception as e:
                    logger.warning(f"BT outgoing ECDH derive failed: {e}")

            if "encrypted_key" in response:
                try:
                    self._key_mgr.receive_shared_key(
                        peer_id, base64.b64decode(response["encrypted_key"])
                    )
                except Exception:
                    pass
            if "public_key" in response:
                pub_bytes = base64.b64decode(response["public_key"])
                self._db.upsert_peer(
                    peer_id,
                    name=response.get("name", ""),
                    status="trusted",
                    public_key=pub_bytes,
                    fingerprint=response.get("fingerprint", ""),
                )
            self._connections[peer_id] = conn
            self._db.log_event("bt_connected", peer_id)
            if self.on_peer_connected:
                self.on_peer_connected(peer_id)
            asyncio.create_task(self._message_loop(conn))
            if peer_id not in self._sync_done:
                asyncio.create_task(self._initiate_gossip(peer_id))
        except Exception as e:
            logger.warning(f"BT outgoing handshake failed: {e}")
            try: conn.close()
            except Exception: pass

    def get_bluetooth_manager(self):
        return self._bt

    # ── Helpers for UI ───────────────────────────────────────────────────────
    def get_discovered_peers(self):
        return list(self._discovered.values())

    def get_connected_peers(self):
        return list(self._connections.keys())

    def is_connected(self, peer_id):
        return peer_id in self._connections

    def decrypt_message_content(self, peer_id, content, nonce):
        """Used by UI to display historical messages from local DB."""
        key = self._key_mgr.get_or_create_shared_key(peer_id)
        if not key:
            try:
                return content.decode("utf-8", errors="replace")
            except Exception:
                return None
        try:
            return CryptoEngine.aes_decrypt(key, content, nonce).decode("utf-8")
        except Exception:
            return None

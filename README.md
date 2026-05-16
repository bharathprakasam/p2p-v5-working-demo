# PhantomLink

A decentralized, encrypted P2P desktop messenger. LAN-discovered peers chat directly with no server, no cloud, no account. Forward-secret encryption, signed messages, optional Bluetooth transport, encrypted backups, WhatsApp-style self-destructing messages.

---

## Features

| Feature | Status |
|---|---|
| LAN peer discovery (UDP broadcast) | ✅ |
| Direct TCP messaging | ✅ |
| **End-to-end encryption over the wire** (AES-256-GCM) | ✅ |
| **Forward secrecy via ephemeral ECDH P-256 + HKDF-SHA256** | ✅ |
| RSA-PSS message signing + verification | ✅ |
| **Self-destructing messages** (WhatsApp-style timer, message + key both deleted) | ✅ |
| Gossip-protocol offline sync / backfill | ✅ |
| Encrypted DB at rest (AES-GCM) | ✅ |
| Capsule export / import (encrypted backup) | ✅ |
| Right-to-Forget — schedule key deletion | ✅ |
| Bluetooth Low-Energy peer discovery | ✅ (cross-platform via bleak) |
| Bluetooth RFCOMM messaging — same ECDH+AES as TCP | ✅ (Win / Linux via PyBluez; macOS limited to BLE scan) |
| Connection-approval dialog with fingerprint verification | ✅ |
| **File transfer (chunked, encrypted, integrity-verified)** | ✅ |
| **Image preview inline + open in OS** | ✅ |
| **Files vault per peer at ~/.phantomlink/files/** | ✅ |
| **Profile updates broadcast to all connected peers** | ✅ |
| **Persistent long-term keys (no message loss on reconnect)** | ✅ |
| Read receipts, typing indicators, message reactions, replies | ✅ |
| System tray + notifications | ✅ |
| Audit log of every connect / approve / sync / key-delete / destruct | ✅ |

---

## Cryptography

| Layer | Algorithm |
|---|---|
| Long-term identity key | RSA-2048 (sign / verify only) |
| **Session key derivation** | Ephemeral ECDH P-256 → HKDF-SHA256 (32 B) |
| Wire encryption | AES-256-GCM, 12-byte nonce |
| Message signing | RSA-PSS (sender's long-term key) |
| Local DB encryption | AES-256-GCM with per-peer key (RSA-wrapped) |
| Capsule export | PBKDF2-HMAC-SHA256 (200 k iterations) → AES-256-GCM |
| Integrity | SHA-256 hash per message |

A fresh ECDH session key is derived **per TCP connection**, so killing the process deletes every session secret — past traffic cannot be decrypted from a long-term key leak.

---

## Install

```bash
pip install -r requirements.txt
```

Optional extras:
- **Real vector icons** (Material Design + Font Awesome): `pip install qtawesome` — already in `requirements.txt`. If missing, app falls back to emoji.
- **Bluetooth Low-Energy scan**: `pip install bleak`
- **Bluetooth RFCOMM messaging**: `pip install PyBluez` (Windows / Linux only)

## Run

```bash
python main.py
```

The first launch creates `~/.phantomlink/phantomlink.db` and generates a fresh RSA-2048 identity. Open the Settings tab to set your display name; Discovery tab to find nearby peers.

## Bluetooth setup

PhantomLink supports Bluetooth as a fully encrypted second transport. Same ECDH P-256 → AES-256-GCM session encryption as TCP, just over an RFCOMM data channel instead of TCP. Useful when there's no Wi-Fi.

### Windows

```powershell
pip install bleak PyBluez
```

Enable Bluetooth in Settings. Pair the two devices once via Settings → Bluetooth & devices → Add device.

Open OS Bluetooth settings and rename your computer to `PL:` followed by the first 8 hex of your device ID (PhantomLink prints this in the Bluetooth tab on launch). Other peers find you by this name.

### Linux

```bash
sudo apt install bluez libbluetooth-dev python3-dev
pip install bleak PyBluez
sudo usermod -a -G bluetooth $USER   # re-login after this
sudo systemctl start bluetooth
```

Set your discoverable name once:

```bash
bluetoothctl power on
bluetoothctl discoverable on
bluetoothctl pairable on
bluetoothctl system-alias 'PL:<first-8-of-your-device-id>'
```

### macOS

```bash
pip install bleak
```

BLE scanning works. RFCOMM messaging does **not** — Apple does not ship a usable PyBluez backend. macOS users can discover peers but must use Wi-Fi to actually chat.

### Pairing flow

1. Both devices launch PhantomLink with Bluetooth + the libraries above installed.
2. On the **Bluetooth** tab: click *Start BLE Scan*. After a few seconds the other device appears with its `PL:` name.
3. Select the device → *Connect to selected device*. The handshake travels over RFCOMM:
   - Public RSA key + ephemeral ECDH P-256 pubkey are exchanged.
   - The other peer's PhantomLink shows the approval dialog with the sender's fingerprint.
   - On accept, both sides derive a 32-byte AES session key via HKDF-SHA256.
4. From then on, sending and receiving chat messages over Bluetooth works exactly like over Wi-Fi. The same self-destruct timer, the same gossip backfill on reconnect, the same audit log.

---

## Architecture

```
┌─ ui/ ────────────── PyQt6 UI (theme, icons, chat, radar, capsule, settings, audit) ──┐
│                                                                                       │
├─ networking/                                                                          │
│   ├─ node.py ───── P2PNode (UDP discovery, TCP server, ECDH handshake, gossip,        │
│   │                self-destruct loop, bluetooth bridge)                              │
│   └─ bluetooth_transport.py ─── BluetoothManager (BLE scan + RFCOMM)                  │
│                                                                                       │
├─ crypto/                                                                              │
│   ├─ identity.py ─ Long-term RSA key, AES helpers, KeyManager                         │
│   └─ capsule.py ── Encrypted backup export / import                                   │
│                                                                                       │
└─ database/                                                                            │
    └─ db_manager.py ── SQLite store: identity, peers, messages, events, self_destruct  │
```

### Connection lifecycle

1. **A** discovers **B** via UDP broadcast on port 47777.
2. **A** opens TCP on port 47778 to **B**; sends RSA pubkey + ECDH pubkey + fingerprint.
3. **B** shows approval dialog with fingerprint. User accepts.
4. Both sides derive a 32-byte AES key via ECDH + HKDF. RSA wraps a long-term key for offline gossip backfill only.
5. Chat begins. Every payload encrypted with the session key.
6. On disconnect, the session key is dropped — forward secrecy guaranteed.

### Self-destruct lifecycle

1. Sender enables 💣 in the chat input + sets seconds.
2. Sender stores the destruct timer in `self_destruct` table on their side; sends `ttl_seconds` in the encrypted message.
3. Receiver writes the same destruct row.
4. Both sides run a 5-second background reaper. On expiry the row is deleted from `messages` — the ciphertext is gone; the AES nonce is gone; even if the key persists, the message cannot be reconstructed.

---

## File layout

```
p2p-version4/
├─ main.py                       (asyncio + Qt bootstrap)
├─ requirements.txt
├─ crypto/
│   ├─ capsule.py
│   └─ identity.py
├─ database/
│   └─ db_manager.py
├─ networking/
│   ├─ node.py
│   ├─ bluetooth_transport.py
│   └─ transport_base.py
└─ ui/
    ├─ theme.py                  (Signal × Telegram × WhatsApp dark theme)
    ├─ icons.py                  (qtawesome icon registry w/ emoji fallback)
    ├─ main_window.py
    ├─ chat_view.py
    ├─ chat_list.py
    ├─ radar_view.py
    ├─ capsule_view.py
    ├─ bluetooth_view.py
    ├─ audit_view.py
    ├─ settings_view.py
    ├─ approval_dialog.py
    └─ messaging_features.py
```

---

## Known limits

- macOS Bluetooth RFCOMM is not supported by the underlying `bleak` library — BLE scan works but data-channel messaging needs Windows or Linux + PyBluez.
- File transfer is in-memory base64 — files > ~7 MB will be silently truncated. (Streamed transfer is on the roadmap.)
- Group chats use the same `groups` schema but no UI yet — single-peer chats only at the moment.

---

## License

For academic / final-year-project use. No warranty.

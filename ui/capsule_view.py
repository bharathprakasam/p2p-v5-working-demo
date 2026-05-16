"""ui/capsule_view.py — Encrypted backup export / import + Right-to-Forget."""
import os
from datetime import datetime, timedelta
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QFrame, QFileDialog, QMessageBox, QGroupBox,
    QSpinBox, QComboBox, QScrollArea,
)
from PyQt6.QtCore import Qt, QSize

from ui.theme import (
    BG_APP, BG_SIDEBAR, BG_CARD, BG_INPUT, ACCENT, ACCENT2, ACCENT3, ACCENT4, ACCENT5,
    TEXT_PRI, TEXT_SEC, TEXT_DIM, BORDER,
)
from ui.icons import icon as _icon


def _stat_card(icon_name: str, label: str, value: str, color: str) -> QFrame:
    card = QFrame()
    card.setStyleSheet(f"background:{BG_CARD};border-radius:14px;")
    cl = QVBoxLayout(card); cl.setContentsMargins(20, 16, 20, 16); cl.setSpacing(8)
    row = QHBoxLayout(); row.setSpacing(8)
    ic = QLabel(); ic.setPixmap(_icon(icon_name, color=color, size=18).pixmap(18, 18))
    row.addWidget(ic)
    il = QLabel(label)
    il.setStyleSheet(f"color:{TEXT_SEC};font-size:12px;font-weight:600;letter-spacing:0.3px;")
    row.addWidget(il); row.addStretch()
    cl.addLayout(row)
    vl = QLabel(value)
    vl.setStyleSheet(f"color:{color};font-size:18px;font-weight:700;")
    cl.addWidget(vl)
    return card


class CapsuleView(QWidget):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self.setStyleSheet(f"background:{BG_APP};")
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(0)

        # ── Header ───────────────────────────────────────────────────────────
        hdr = QFrame(); hdr.setFixedHeight(56)
        hdr.setStyleSheet(f"background:{BG_SIDEBAR};border-bottom:1px solid {BORDER};")
        hl = QHBoxLayout(hdr); hl.setContentsMargins(20, 0, 20, 0); hl.setSpacing(12)
        ic = QLabel(); ic.setPixmap(_icon("capsule", color=ACCENT5, size=22).pixmap(22, 22))
        hl.addWidget(ic)
        t = QLabel("Capsule Manager")
        t.setStyleSheet(f"color:{TEXT_PRI};font-size:17px;font-weight:700;")
        hl.addWidget(t); hl.addStretch()
        layout.addWidget(hdr)

        # ── Scroll content ───────────────────────────────────────────────────
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"background:{BG_APP};border:none;")
        content = QWidget(); content.setStyleSheet(f"background:{BG_APP};")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(28, 24, 28, 24); cl.setSpacing(20)

        # Stats
        msgs = self._db.fetchone("SELECT COUNT(*) as c FROM messages")
        peers = self._db.fetchone("SELECT COUNT(*) as c FROM peers")
        mc = msgs["c"] if msgs else 0
        pc = peers["c"] if peers else 0

        stats_row = QHBoxLayout(); stats_row.setSpacing(12)
        stats_row.addWidget(_stat_card("chats",   "Messages",   str(mc),         ACCENT))
        stats_row.addWidget(_stat_card("user_check", "Peers",   str(pc),         ACCENT2))
        stats_row.addWidget(_stat_card("lock",    "Encryption", "AES-256-GCM",   ACCENT5))
        stats_row.addWidget(_stat_card("key",     "KDF",        "PBKDF2 · 200k", ACCENT4))
        cl.addLayout(stats_row)

        # ── Export ───────────────────────────────────────────────────────────
        exp_grp = QGroupBox("Export Capsule")
        eg = QVBoxLayout(exp_grp); eg.setSpacing(12)
        eg.addWidget(self._desc(
            "Create an encrypted backup (.plcap) of every message, peer record and "
            "key wrapper in your database. The file is unlocked only by the passphrase."
        ))
        pw_row = QHBoxLayout(); pw_row.setSpacing(8)
        self._exp_pw = QLineEdit(); self._exp_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self._exp_pw.setPlaceholderText("Passphrase (min 12 chars)")
        self._exp_pw2 = QLineEdit(); self._exp_pw2.setEchoMode(QLineEdit.EchoMode.Password)
        self._exp_pw2.setPlaceholderText("Confirm passphrase")
        pw_row.addWidget(self._exp_pw); pw_row.addWidget(self._exp_pw2)
        eg.addLayout(pw_row)
        exp_btn = QPushButton("  Export Capsule")
        exp_btn.setObjectName("btn_primary"); exp_btn.setFixedHeight(44)
        exp_btn.setIcon(_icon("export", color="#FFFFFF", size=18))
        exp_btn.setIconSize(QSize(18, 18))
        exp_btn.clicked.connect(self._do_export)
        eg.addWidget(exp_btn)
        self._exp_status = QLabel("")
        self._exp_status.setStyleSheet(f"color:{ACCENT2};font-size:12px;")
        eg.addWidget(self._exp_status)
        cl.addWidget(exp_grp)

        # ── Import ───────────────────────────────────────────────────────────
        imp_grp = QGroupBox("Import Capsule")
        ig = QVBoxLayout(imp_grp); ig.setSpacing(12)
        ig.addWidget(self._desc(
            "Restore from a .plcap file. Existing data is kept; duplicates are skipped."
        ))
        fr = QHBoxLayout(); fr.setSpacing(8)
        self._imp_path = QLineEdit(); self._imp_path.setReadOnly(True)
        self._imp_path.setPlaceholderText("Select a .plcap file…")
        br = QPushButton("Browse"); br.setFixedWidth(110); br.setFixedHeight(42)
        br.clicked.connect(self._browse)
        fr.addWidget(self._imp_path); fr.addWidget(br)
        ig.addLayout(fr)
        ipr = QHBoxLayout(); ipr.setSpacing(8)
        self._imp_pw = QLineEdit(); self._imp_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self._imp_pw.setPlaceholderText("Capsule passphrase")
        ipr.addWidget(self._imp_pw)
        ig.addLayout(ipr)
        imp_btn = QPushButton("  Import Capsule")
        imp_btn.setFixedHeight(44)
        imp_btn.setIcon(_icon("import", color=TEXT_PRI, size=18))
        imp_btn.setIconSize(QSize(18, 18))
        imp_btn.clicked.connect(self._do_import)
        ig.addWidget(imp_btn)
        self._imp_status = QLabel("")
        self._imp_status.setStyleSheet(f"color:{ACCENT2};font-size:12px;")
        ig.addWidget(self._imp_status)
        cl.addWidget(imp_grp)

        # ── Files vault ──────────────────────────────────────────────────────
        files_grp = QGroupBox("Files & Images Vault")
        fl = QVBoxLayout(files_grp); fl.setSpacing(12)
        fl.addWidget(self._desc(
            "Every file or image you send or receive is stored on disk inside "
            "your personal vault. The folder is organized per peer. You can "
            "open it any time to access raw files."
        ))
        import os as _os
        vault_base = _os.path.expanduser("~/.phantomlink/files")
        # Count files in vault
        total = 0
        try:
            for r, _d, fs in _os.walk(vault_base):
                total += len(fs)
        except Exception:
            pass
        vault_row = QHBoxLayout(); vault_row.setSpacing(10)
        path_lbl = QLabel(vault_base)
        path_lbl.setStyleSheet(
            f"color:{TEXT_SEC};font-size:12px;"
            f"font-family:'SF Mono','Consolas',monospace;"
            f"background:{BG_INPUT};border-radius:8px;padding:8px 12px;"
        )
        path_lbl.setWordWrap(True)
        vault_row.addWidget(path_lbl, stretch=1)
        count_lbl = QLabel(f"{total} file(s)")
        count_lbl.setStyleSheet(
            f"color:{ACCENT2};font-size:13px;font-weight:700;"
            f"background:rgba(61,220,151,0.15);border-radius:8px;padding:8px 14px;"
        )
        vault_row.addWidget(count_lbl)
        fl.addLayout(vault_row)
        open_btn = QPushButton("  Open vault folder")
        open_btn.setObjectName("btn_primary"); open_btn.setFixedHeight(40)
        open_btn.setIcon(_icon("download", color="white", size=16))
        open_btn.setIconSize(QSize(16, 16))
        open_btn.clicked.connect(self._open_vault)
        fl.addWidget(open_btn)
        cl.addWidget(files_grp)

        # ── Right to Forget ──────────────────────────────────────────────────
        rtf_grp = QGroupBox("Right to Forget — scheduled key destruction")
        rtfl = QVBoxLayout(rtf_grp); rtfl.setSpacing(12)
        rtfl.addWidget(self._desc(
            "Schedule deletion of a peer's encryption key. After the timer expires, "
            "stored messages with that peer become permanently unreadable."
        ))
        pr = QHBoxLayout(); pr.setSpacing(8)
        pr.addWidget(QLabel("Peer ID"))
        self._rtf_peer = QLineEdit(); self._rtf_peer.setPlaceholderText("UUID of peer")
        pr.addWidget(self._rtf_peer); rtfl.addLayout(pr)
        tr = QHBoxLayout(); tr.setSpacing(8)
        tr.addWidget(QLabel("Forget in"))
        self._rtf_amt = QSpinBox(); self._rtf_amt.setRange(1, 365)
        self._rtf_amt.setValue(24); self._rtf_amt.setFixedWidth(90)
        self._rtf_unit = QComboBox(); self._rtf_unit.addItems(["hours", "days"])
        self._rtf_unit.setFixedWidth(110)
        sb = QPushButton("  Schedule deletion")
        sb.setObjectName("btn_danger"); sb.setFixedHeight(40)
        sb.setIcon(_icon("trash", color=ACCENT3, size=18))
        sb.setIconSize(QSize(18, 18))
        sb.clicked.connect(self._schedule)
        tr.addWidget(self._rtf_amt); tr.addWidget(self._rtf_unit); tr.addStretch(); tr.addWidget(sb)
        rtfl.addLayout(tr)
        self._rtf_status = QLabel("")
        self._rtf_status.setStyleSheet(f"color:{ACCENT4};font-size:12px;")
        rtfl.addWidget(self._rtf_status)
        cl.addWidget(rtf_grp)
        cl.addStretch()
        scroll.setWidget(content); layout.addWidget(scroll, stretch=1)

    def _desc(self, text: str) -> QLabel:
        lbl = QLabel(text); lbl.setWordWrap(True)
        lbl.setStyleSheet(f"color:{TEXT_SEC};font-size:13px;line-height:1.5;")
        return lbl

    # ── Actions ──────────────────────────────────────────────────────────────
    def _do_export(self):
        pw = self._exp_pw.text(); pw2 = self._exp_pw2.text()
        if len(pw) < 12:
            self._set_status(self._exp_status, "✗ Passphrase too short (min 12)", ACCENT3)
            return
        if pw != pw2:
            self._set_status(self._exp_status, "✗ Passphrases don't match", ACCENT3)
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Capsule",
            f"capsule_{datetime.now():%Y%m%d_%H%M%S}.plcap",
            "PhantomLink Capsule (*.plcap)",
        )
        if not path:
            return
        try:
            from crypto.capsule import export_capsule
            meta = export_capsule(self._db, pw, path)
            self._set_status(
                self._exp_status,
                f"✓ Exported {meta['msg_count']} messages, {meta['peer_count']} peers → "
                f"{os.path.basename(path)}",
                ACCENT2,
            )
            self._exp_pw.clear(); self._exp_pw2.clear()
        except Exception as e:
            self._set_status(self._exp_status, f"✗ {e}", ACCENT3)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Capsule", "", "PhantomLink Capsule (*.plcap)"
        )
        if path:
            self._imp_path.setText(path)

    def _do_import(self):
        path = self._imp_path.text(); pw = self._imp_pw.text()
        if not path or not os.path.exists(path):
            self._set_status(self._imp_status, "✗ Select a valid file", ACCENT3)
            return
        if not pw:
            self._set_status(self._imp_status, "✗ Enter passphrase", ACCENT3)
            return
        confirm = QMessageBox.question(
            self, "Confirm import",
            "Merge capsule into current database?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        try:
            from crypto.capsule import import_capsule
            meta = import_capsule(self._db, pw, path)
            self._set_status(
                self._imp_status,
                f"✓ Imported {meta.get('msg_count', '?')} messages "
                f"(exported {meta.get('exported_at', '?')})",
                ACCENT2,
            )
            self._imp_pw.clear()
        except ValueError as e:
            self._set_status(self._imp_status, f"✗ {e}", ACCENT3)
        except Exception as e:
            self._set_status(self._imp_status, f"✗ {e}", ACCENT3)

    def _schedule(self):
        peer_id = self._rtf_peer.text().strip()
        if not peer_id:
            self._set_status(self._rtf_status, "✗ Enter peer ID", ACCENT3)
            return
        amt = self._rtf_amt.value(); unit = self._rtf_unit.currentText()
        delta = timedelta(hours=amt) if unit == "hours" else timedelta(days=amt)
        exp = (datetime.utcnow() + delta).isoformat()
        self._db.set_key_expiry(peer_id, exp)
        self._set_status(
            self._rtf_status,
            f"✓ Key for {peer_id[:16]}… will be deleted in {amt} {unit}",
            ACCENT2,
        )

    def _set_status(self, lbl: QLabel, text: str, color: str):
        lbl.setStyleSheet(f"color:{color};font-size:12px;font-weight:600;")
        lbl.setText(text)

    def _open_vault(self):
        """Open the files vault folder in the OS file manager."""
        import platform, subprocess
        vault = os.path.expanduser("~/.phantomlink/files")
        os.makedirs(vault, exist_ok=True)
        try:
            if platform.system() == "Windows":
                os.startfile(vault)
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", vault])
            else:
                subprocess.Popen(["xdg-open", vault])
        except Exception as e:
            QMessageBox.warning(self, "Open vault", f"Could not open folder:\n{e}")

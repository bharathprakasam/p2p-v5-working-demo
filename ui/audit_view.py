"""ui/audit_view.py v3"""
from datetime import datetime
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QFrame,
    QTableWidget, QTableWidgetItem, QHeaderView, QPushButton, QHBoxLayout)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QFont
from ui.theme import (BG_APP, BG_SIDEBAR, BG_CARD, ACCENT, ACCENT2, ACCENT3,
                       ACCENT4, TEXT_PRI, TEXT_SEC, TEXT_DIM, BORDER)

EVTCOL = {
    "peer_discovered":      ACCENT,
    "discovery_started":    TEXT_DIM,
    "discovery_listen_ok":  ACCENT2,
    "discovery_listen_fail":ACCENT3,
    "connection_request":   ACCENT4,
    "connection_approved":  ACCENT2,
    "connection_rejected":  ACCENT3,
    "connection_established":ACCENT2,
    "disconnected":         ACCENT3,
    "sync_initiated":       ACCENT,
    "sync_complete":        ACCENT,
    "key_deleted":          ACCENT3,
    "self_destruct":        ACCENT4,
    "bt_connection_request":ACCENT4,
    "bt_connected":         ACCENT2,
}


class AuditView(QWidget):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self.setStyleSheet(f"background:{BG_APP};")
        layout = QVBoxLayout(self); layout.setContentsMargins(0,0,0,0)

        from ui.icons import icon as _icon
        from PyQt6.QtCore import QSize

        hdr_row = QFrame(); hdr_row.setFixedHeight(56)
        hdr_row.setStyleSheet(f"background:{BG_SIDEBAR};border-bottom:1px solid {BORDER};")
        hl = QHBoxLayout(hdr_row); hl.setContentsMargins(20,0,12,0); hl.setSpacing(12)
        ic = QLabel(); ic.setPixmap(_icon("audit", color=ACCENT, size=22).pixmap(22,22))
        hl.addWidget(ic)
        t = QLabel("Audit Log")
        t.setStyleSheet(f"color:{TEXT_PRI};font-size:17px;font-weight:700;")
        hl.addWidget(t); hl.addStretch()
        rb = QPushButton(); rb.setObjectName("btn_icon"); rb.setFixedSize(36,36)
        rb.setIcon(_icon("refresh", color=TEXT_SEC, size=20)); rb.setIconSize(QSize(20,20))
        rb.setToolTip("Refresh"); rb.clicked.connect(self.refresh); hl.addWidget(rb)
        layout.addWidget(hdr_row)

        self._table = QTableWidget()
        self._table.setColumnCount(4)
        self._table.setHorizontalHeaderLabels(["Timestamp","Event","Peer","Details"])
        self._table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setAlternatingRowColors(True)
        self._table.setStyleSheet(f"""
            QTableWidget{{background:{BG_CARD};border:none;color:{TEXT_PRI};font-size:13px;}}
            QTableWidget::item{{padding:10px 12px;}}
            QTableWidget::item:alternate{{background:rgba(255,255,255,0.03);}}
            QHeaderView::section{{background:{BG_SIDEBAR};color:{TEXT_SEC};padding:10px;
                border:none;border-bottom:1px solid {BORDER};font-size:11px;font-weight:700;}}
        """)
        layout.addWidget(self._table, stretch=1)

        self._timer = QTimer(self); self._timer.timeout.connect(self.refresh); self._timer.start(5000)
        self.refresh()

    def refresh(self):
        rows = self._db.get_audit_log(300)
        self._table.setRowCount(len(rows))
        f = QFont("SF Mono", 11)
        for i, row in enumerate(rows):
            ts  = row["timestamp"][:19].replace("T"," ")
            evt = row["event_type"]; pid = row["peer_id"] or ""; det = row["details"] or ""
            col = QColor(EVTCOL.get(evt, TEXT_SEC))
            for j, text in enumerate([ts, evt, pid[:24], det[:80]]):
                item = QTableWidgetItem(text); item.setFont(f)
                item.setForeground(col if j==1 else QColor(TEXT_SEC if j!=0 else TEXT_PRI))
                self._table.setItem(i, j, item)
        self._table.scrollToBottom()

    def add_event(self, event_type, peer_id="", details=""):
        ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        row = self._table.rowCount(); self._table.insertRow(row)
        f = QFont("SF Mono", 11); col = QColor(EVTCOL.get(event_type, TEXT_SEC))
        for j, text in enumerate([ts, event_type, peer_id[:24], details[:80]]):
            item = QTableWidgetItem(text); item.setFont(f)
            item.setForeground(col if j==1 else QColor(TEXT_SEC))
            self._table.setItem(row, j, item)
        self._table.scrollToBottom()
        # Also write to DB
        try:
            self._db.log_event(event_type, peer_id or None, details or None)
        except Exception: pass

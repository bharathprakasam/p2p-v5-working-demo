"""ui/radar_view.py v3 - Standalone radar with clean light background."""
import math, random, time
from typing import Dict
from PyQt6.QtWidgets import QWidget, QSizePolicy, QVBoxLayout, QLabel, QHBoxLayout, QPushButton, QFrame
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import (QPainter, QColor, QPen, QBrush, QRadialGradient,
                          QFont, QConicalGradient, QLinearGradient)
from ui.theme import (BG_APP, BG_SIDEBAR, ACCENT, ACCENT2, ACCENT3, ACCENT4,
                       TEXT_PRI, TEXT_SEC, TEXT_DIM, BORDER)


class PeerNode:
    def __init__(self, pid, name, status):
        self.peer_id = pid; self.name = name; self.status = status
        self.angle   = random.uniform(0, 2*math.pi)
        self.radius  = random.uniform(0.22, 0.42)
        self.drift   = random.uniform(-0.0015, 0.0015)
        self.phase   = random.uniform(0, 2*math.pi)
        self.ripple  = 0.0; self.ripple_active = True

    def update(self):
        self.angle += self.drift; self.phase += 0.04
        if self.ripple_active:
            self.ripple += 0.025
            if self.ripple >= 1.0: self.ripple = 0.0; self.ripple_active = False

    def pos(self, cx, cy, max_r):
        r = self.radius * max_r
        return QPointF(cx + r*math.cos(self.angle), cy + r*math.sin(self.angle))

    def color(self):
        return QColor({"trusted":ACCENT2,"online":ACCENT2,"pending":ACCENT4,
                       "blocked":ACCENT3,"discovered":ACCENT}.get(self.status,"#636366"))


class RadarView(QWidget):
    peer_selected = pyqtSignal(str)
    manual_connect_requested = pyqtSignal(str, int)   # ip, port

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(400,400)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet(f"background:{BG_APP};")
        self._nodes: Dict[str,PeerNode] = {}
        self._connected: set = set()
        self._sweep = 0.0
        self._t = QTimer(self); self._t.timeout.connect(self._tick); self._t.start(16)

        # Header
        from ui.icons import icon as _icon
        from PyQt6.QtCore import QSize
        layout = QVBoxLayout(self); layout.setContentsMargins(0,0,0,0)
        hdr_w = QFrame(); hdr_w.setFixedHeight(56)
        hdr_w.setStyleSheet(f"background:{BG_SIDEBAR};border-bottom:1px solid {BORDER};")
        from PyQt6.QtWidgets import QHBoxLayout as _Hb
        hl = _Hb(hdr_w); hl.setContentsMargins(20,0,20,0); hl.setSpacing(12)
        ic = QLabel(); ic.setPixmap(_icon("radar", color=ACCENT, size=22).pixmap(22,22))
        hl.addWidget(ic)
        t = QLabel("Discover nearby peers")
        t.setStyleSheet(f"color:{TEXT_PRI};font-size:17px;font-weight:700;")
        hl.addWidget(t); hl.addStretch()

        # Manual connect button — fallback when auto-discovery fails
        mc_btn = QPushButton("  Connect by IP")
        mc_btn.setObjectName("btn_primary")
        mc_btn.setFixedHeight(36)
        mc_btn.setIcon(_icon("add", color="white", size=16))
        mc_btn.setIconSize(QSize(16,16))
        mc_btn.clicked.connect(self._open_manual_connect)
        hl.addWidget(mc_btn)

        layout.addWidget(hdr_w, alignment=Qt.AlignmentFlag.AlignTop)

    def _open_manual_connect(self):
        from ui.manual_connect_dialog import ManualConnectDialog
        dlg = ManualConnectDialog(self)
        if dlg.exec():
            ip, port = dlg.get_values()
            self.manual_connect_requested.emit(ip, port)

    def add_peer(self, pid, name, status="discovered"):
        if pid not in self._nodes: self._nodes[pid] = PeerNode(pid, name, status)
        else: self._nodes[pid].status = status; self._nodes[pid].name = name

    def update_status(self, pid, status):
        if pid in self._nodes:
            self._nodes[pid].status = status
            self._nodes[pid].ripple_active = True; self._nodes[pid].ripple = 0.0

    def set_connected(self, pids):
        self._connected = set(pids)

    def _tick(self):
        self._sweep = (self._sweep + 1.0) % 360
        for n in self._nodes.values(): n.update()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h = self.width(), self.height()
        # Draw only below header (50px)
        p.fillRect(0,56,w,h-56, QColor(BG_APP))
        cx,cy = w/2, (h+56)/2; max_r = min(w,h-56)/2 - 20
        self._draw_grid(p,cx,cy,max_r)
        self._draw_sweep(p,cx,cy,max_r)
        self._draw_connections(p,cx,cy,max_r)
        self._draw_nodes(p,cx,cy,max_r)
        self._draw_self(p,cx,cy)

    def _draw_grid(self, p, cx, cy, max_r):
        for frac in [0.33, 0.66, 1.0]:
            r = frac * max_r
            pen = QPen(QColor(60,60,70,80), 1, Qt.PenStyle.DotLine)
            p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx,cy), r, r)
        p.setPen(QPen(QColor(60,60,70,60), 1, Qt.PenStyle.DotLine))
        p.drawLine(int(cx-max_r),int(cy),int(cx+max_r),int(cy))
        p.drawLine(int(cx),int(cy-max_r),int(cx),int(cy+max_r))

    def _draw_sweep(self, p, cx, cy, max_r):
        grad = QConicalGradient(cx, cy, -self._sweep)
        grad.setColorAt(0.0, QColor(10,132,255,70))
        grad.setColorAt(0.12, QColor(10,132,255,0))
        grad.setColorAt(1.0, QColor(10,132,255,0))
        p.setBrush(QBrush(grad)); p.setPen(Qt.PenStyle.NoPen)
        rect = QRectF(cx-max_r,cy-max_r,max_r*2,max_r*2)
        p.drawPie(rect, int(-self._sweep*16), int(-55*16))
        sr = math.radians(self._sweep)
        ex,ey = cx+max_r*math.cos(sr), cy+max_r*math.sin(sr)
        p.setPen(QPen(QColor(10,132,255,180), 1.5))
        p.drawLine(int(cx),int(cy),int(ex),int(ey))

    def _draw_connections(self, p, cx, cy, max_r):
        for pid, node in self._nodes.items():
            if pid not in self._connected: continue
            pos = node.pos(cx,cy,max_r)
            pulse = abs(math.sin(node.phase)) * 0.6 + 0.4
            p.setPen(QPen(QColor(10,132,255,int(pulse*120)), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(cx,cy), pos)
            t = (math.sin(node.phase)+1)/2
            dot = QPointF(cx+(pos.x()-cx)*t, cy+(pos.y()-cy)*t)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(QColor(10,132,255,200)))
            p.drawEllipse(dot, 3, 3)

    def _draw_nodes(self, p, cx, cy, max_r):
        p.setFont(QFont("SF Pro Display", 10))
        for pid, node in self._nodes.items():
            pos = node.pos(cx,cy,max_r); color = node.color(); r = 8
            pulse = abs(math.sin(node.phase)) * 0.4 + 0.6
            if node.ripple > 0:
                rr = r + node.ripple*28; al = int((1-node.ripple)*120)
                p.setPen(QPen(QColor(color.red(),color.green(),color.blue(),al),1.5))
                p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(pos,rr,rr)
            grad = QRadialGradient(pos, r*2.5)
            grad.setColorAt(0, QColor(color.red(),color.green(),color.blue(),int(80*pulse)))
            grad.setColorAt(1, QColor(0,0,0,0))
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(grad)); p.drawEllipse(pos,r*2.5,r*2.5)
            p.setBrush(QBrush(color)); p.setPen(QPen(color.lighter(160),1.5)); p.drawEllipse(pos,r,r)
            p.setPen(QPen(QColor(TEXT_PRI)))
            name = node.name[:14]+("…" if len(node.name)>14 else "")
            p.drawText(QPointF(pos.x()+r+6, pos.y()+4), name)

    def _draw_self(self, p, cx, cy):
        pulse = abs(math.sin(time.time()*2))*0.5+0.5
        for rr,al in [(26,15),(16,40),(9,100)]:
            g = QRadialGradient(QPointF(cx,cy),rr)
            g.setColorAt(0, QColor(10,132,255,int(al*pulse))); g.setColorAt(1, QColor(0,0,0,0))
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(g)); p.drawEllipse(QPointF(cx,cy),rr,rr)
        p.setBrush(QBrush(QColor(ACCENT))); p.setPen(QPen(QColor("white"),2))
        p.drawEllipse(QPointF(cx,cy),9,9)
        p.setFont(QFont("SF Pro Display",9,QFont.Weight.Bold))
        p.setPen(QPen(QColor(ACCENT))); p.drawText(QPointF(cx-12,cy+24),"YOU")

    def mousePressEvent(self, event):
        w,h=self.width(),self.height(); cx,cy=(w/2,(h+56)/2); max_r=min(w,h-56)/2-20
        click=event.position()
        for pid, node in self._nodes.items():
            pos = node.pos(cx,cy,max_r)
            if math.hypot(click.x()-pos.x(),click.y()-pos.y()) < 18:
                self.peer_selected.emit(pid); return
        super().mousePressEvent(event)

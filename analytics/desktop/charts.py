"""Native Qt charts. Coordinates, labels and key count belong to the profile."""
from datetime import date, timedelta
from math import atan2, cos, sin
from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import (QColor, QPainter, QPen, QFont, QPainterPath, QPolygonF,
                           QPixmap, QIcon, QLinearGradient)
from PySide6.QtWidgets import QWidget, QToolTip

MINT, LILAC, WHITE, DIM = "#55dfbe", "#aea1fa", "#eff4fc", "#99a7be"
CENTER = Qt.AlignCenter
LEFT, RIGHT = Qt.AlignLeft | Qt.AlignVCenter, Qt.AlignRight | Qt.AlignVCenter


def text(p, box, value, size=12, color=WHITE, align=CENTER, bold=False):
    font = QFont("Yu Gothic UI")
    font.setPixelSize(size)
    font.setWeight(QFont.DemiBold if bold else QFont.Normal)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(box, align, value)


def rect(p, box, fill, radius=6, edge=None):
    p.setPen(QPen(QColor(edge), 1.4) if edge else Qt.NoPen)
    p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    p.drawRoundedRect(box, radius, radius)


def icon(size=64):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 64, size / 64)
    rect(p, QRectF(1, 1, 62, 62), "#163a39", 15, MINT)
    for x, h in [(12, 17), (27, 36), (42, 25)]:
        rect(p, QRectF(x, 49 - h, 10, h), MINT, 4)
    p.end()
    return QIcon(pix)


class Board(QWidget):
    chosen = Signal(int)

    def __init__(self, profile):
        super().__init__()
        self.profile = profile
        self.cols = max(k.x for k in profile.keys) + 1
        self.rows = max(k.y for k in profile.keys) + 1
        self.values = [0] * profile.size
        self.hover = self.selected = -1
        self.edges = []
        self.boxes = []
        self.setMouseTracking(True)
        self.setMinimumHeight(208)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("キー別打鍵分布")

    def render_values(self, values, selected=-1, edges=()):
        self.values, self.selected, self.edges = values, selected, edges
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        height = min(self.height() / self.rows, self.width() / self.cols)
        width = min(self.width() / self.cols, height * 1.33)
        ox, oy = (self.width() - width*self.cols)/2, (self.height() - height*self.rows)/2
        self.boxes = []
        highest = max(self.values) or 1
        for i, key in enumerate(self.profile.keys):
            box = QRectF(ox + width*key.x + 3, oy + height*key.y + 3, width-6, height-7)
            self.boxes.append(box)
            count = self.values[i]
            ratio = (count / highest)**0.6
            base = QColor("#252f41")
            fill = QColor.fromRgbF(*(a + (b-a)*ratio for a, b in zip(base.getRgbF()[:3],
                                                                     QColor(MINT).getRgbF()[:3])))
            rect(p, box.translated(0, 2), "#0b111c", 8)
            rect(p, box, fill, 8, WHITE if i == self.hover else LILAC if i == self.selected else None)
            color = "#092223" if ratio > .46 else WHITE
            digits = f"{count:,}" if count < 100000 else f"{count/1000:.0f}k"
            size = min(16, int(box.height()*.34), int(box.width()*1.18/len(key.label)))
            if height >= 40:
                text(p, box.adjusted(0, 2, 0, -box.height()*.36), key.label, size, color, bold=True)
                text(p, box.adjusted(0, box.height()*.48, 0, -1), digits, 11, color if count else DIM)
            else:
                text(p, box, key.label, size, color, bold=True)
        for rank, (a, b, count) in reversed(list(enumerate(self.edges))):
            pos, end = self.boxes[a].center(), self.boxes[b].center()
            offset = end - pos
            control = (pos + end) * .5 + QPointF(-offset.y() * .2, offset.x() * .2)
            control.setY(max(5, min(self.height()-5, control.y())))
            path = QPainterPath(pos)
            if a == b:
                path.addEllipse(pos, 15, 15)
            else:
                path.quadTo(control, end)
            line = QColor("#ffce81" if rank == 0 else "#c8b3ff")
            p.setPen(QPen(line, 1 + 3*count/self.edges[0][2], Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            if a != b:
                tip = path.pointAtPercent(.73)
                d = tip - path.pointAtPercent(.71)
                angle = atan2(d.y(), d.x())
                p.setBrush(line)
                p.setPen(Qt.NoPen)
                p.drawPolygon(QPolygonF([tip] + [tip - QPointF(cos(angle+x), sin(angle+x))*12
                                                  for x in (-.52, .52)]))
        p.end()

    def mouseMoveEvent(self, event):
        index = next((i for i, box in enumerate(self.boxes) if box.contains(event.position())), -1)
        if index != self.hover:
            self.hover = index
            if index >= 0:
                key = self.profile.keys[index]
                QToolTip.showText(event.globalPosition().toPoint(),
                                  f"{key.coord}   {key.label}    {self.values[index]:,} 回", self)
            else:
                QToolTip.hideText()
            self.update()

    def leaveEvent(self, event):
        self.hover = -1
        self.update()

    def mousePressEvent(self, event):
        for i, box in enumerate(self.boxes):
            if box.contains(event.position()):
                self.chosen.emit(i)
                return


class Bars(QWidget):
    def __init__(self, rows=5, color=MINT):
        super().__init__()
        self.color, self.data = color, []
        self.setMinimumHeight(rows*25)

    def draw(self, rows):
        self.data = list(rows)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        peak = max((v for _, v in self.data), default=0)
        if not self.data:
            text(p, QRectF(self.rect()), "記録が増えるとここに表示されます", 13, DIM)
        else:
            h = min(40, self.height()/len(self.data))
            start = min(self.width()*.42, max(52, max(len(k) for k, _ in self.data)*9 + 12))
            w = self.width()-start-74
            for i, (label, value) in enumerate(self.data):
                y = i*h
                text(p, QRectF(0,y,start-2,h), label, 12, WHITE, LEFT, True)
                rect(p, QRectF(start,y+h/2-4,w,8), "#293345", 4)
                if value:
                    rect(p, QRectF(start,y+h/2-4,max(4,w*value/peak),8), self.color, 4)
                text(p, QRectF(start+w,y,74,h), f"{value:,}", 12, WHITE, RIGHT)
        p.end()


class Trend(QWidget):
    def __init__(self):
        super().__init__()
        self.data = {}
        self.setMinimumHeight(125)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        days = [date.today()-timedelta(days=i) for i in reversed(range(7))]
        peak = max(self.data.get(day, 0) for day in days) or 1
        w, h = self.width()/7, self.height()-46
        for i, day in enumerate(days):
            value = self.data.get(day, 0)
            height = max(3, h*value/peak)
            x, y = w*i, h-height+21
            color = MINT if i == 6 else LILAC
            grad = QLinearGradient(0,y,0,y+height)
            grad.setColorAt(0, QColor(color))
            grad.setColorAt(1, QColor("#318f87" if i == 6 else "#6358ab"))
            rect(p, QRectF(x+w*.23,y,w*.54,height), grad if value else "#394457", 4)
            text(p, QRectF(x,y-20,w,19), f"{value:,}", 11, WHITE if value else DIM)
            text(p, QRectF(x,h+24,w,21), "今日" if i == 6 else f"{day.month}/{day.day}", 11, color if i==6 else DIM)
        p.end()

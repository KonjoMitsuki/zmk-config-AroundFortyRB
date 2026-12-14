"""Native Qt charts. Coordinates, labels and key count belong to the profile."""
from datetime import date, timedelta
from math import atan2, cos, sin
from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import (QColor, QPainter, QPen, QFont, QPainterPath, QPolygonF,
                           QLinearGradient)
from PySide6.QtWidgets import QWidget, QToolTip
from appearance import ACCENT, DIM, HEAT, INK

CENTER = Qt.AlignCenter
LEFT, RIGHT = Qt.AlignLeft | Qt.AlignVCenter, Qt.AlignRight | Qt.AlignVCenter


def text(p, box, value, size=12, color=INK, align=CENTER, bold=False, backing=None):
    font = QFont("Segoe UI" if value.isascii() else "Yu Gothic UI")
    font.setPixelSize(size)
    font.setWeight(QFont.DemiBold if bold else QFont.Normal)
    p.setFont(font)
    while size > 10 and p.fontMetrics().horizontalAdvance(value) > box.width():
        size -= 1
        font.setPixelSize(size)
        p.setFont(font)
    if p.fontMetrics().horizontalAdvance(value) > box.width():
        width = max(0, int(box.width()))
        font.setStretch(max(78, int(100*width / p.fontMetrics().horizontalAdvance(value))))
        p.setFont(font)
        value = p.fontMetrics().elidedText(value, Qt.ElideMiddle, width)
    if backing:
        bounds = p.boundingRect(box, align, value)
        rect(p, bounds.adjusted(-1, 0, 1, 0), backing, 3)
    p.setPen(QColor(color))
    p.drawText(box, align, value)


def rect(p, box, fill, radius=6, edge=None):
    p.setPen(QPen(QColor(edge), 1) if edge else Qt.NoPen)
    p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    p.drawRoundedRect(box, radius, radius)


def heat(count, peak):
    level = (count / peak)**.55 * (len(HEAT)-1)
    i = min(int(level), len(HEAT)-2)
    start, end = QColor(HEAT[i]), QColor(HEAT[i+1])
    return QColor.fromRgbF(*(a + (b-a)*(level-i)
                             for a,b in zip(start.getRgbF()[:3], end.getRgbF()[:3])))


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
        height = min(self.height() / self.rows, self.width() / self.cols, 94)
        width = min(self.width() / self.cols, height * 1.32)
        ox, oy = (self.width() - width*self.cols)/2, (self.height() - height*self.rows)/2
        self.boxes = []
        highest = max(self.values) or 1
        colors = []
        for i, key in enumerate(self.profile.keys):
            box = QRectF(ox + width*key.x + 3, oy + height*key.y + 3, width-6, height-8)
            self.boxes.append(box)
            fill = heat(self.values[i], highest)
            if self.edges:
                fill = QColor("#292f3c" if self.values[i] else HEAT[0])
            colors.append(fill)
            rim = fill.darker(143)
            rect(p, box.translated(0, 3), rim, 6)
            grad = QLinearGradient(box.topLeft(), box.bottomLeft())
            grad.setColorAt(0, fill.lighter(104))
            grad.setColorAt(1, fill)
            rect(p, box, grad, 6, fill.lighter(112))
            if i in (self.hover, self.selected):
                rect(p, box.adjusted(-1, -1, 1, 2), Qt.NoBrush, 9, INK)
        self._connections(p)
        for i, (key, box) in enumerate(zip(self.profile.keys, self.boxes)):
            count = self.values[i]
            bright = colors[i].lightnessF() > .63
            color = "#171431" if bright else INK
            digits = f"{count:,}" if count < 100000 else f"{count/1000:.0f}k"
            size = max(10, min(17 if len(key.label) <= 2 else 14, int(box.height()*.38)))
            face = box.adjusted(2, 0, -2, 0)
            if height >= 43 and not self.edges:
                text(p, face.adjusted(0, 1, 0, -box.height()*.38), key.label, size, color, bold=True)
                text(p, box.adjusted(0, box.height()*.47, 0, -1), digits, 12,
                     "#28214c" if bright else "#d1d5ec" if count else DIM)
            else:
                text(p, face, key.label, size, color, bold=True,
                     backing=colors[i] if self.edges else None)
        p.end()

    def _connections(self, p):
        for rank, (a, b, count) in reversed(list(enumerate(self.edges))):
            first, last = self.boxes[a], self.boxes[b]
            pos, end = first.center(), last.center()
            line = QColor("#ffb476" if rank == 0 else ACCENT)
            if a == b:
                path = QPainterPath()
                path.addEllipse(first.adjusted(4, 4, -4, -4))
            else:
                # Short hops need a longer shaft to keep the arrowhead visible.
                delta = end - pos
                normal = QPointF(delta.y(), -delta.x())
                distance = max(abs(delta.x()), abs(delta.y()))
                if not distance:
                    continue
                normal /= distance
                near = distance < max(first.width(), first.height())*1.5
                bend = first.height()*.65 if near else min(85, first.height()*.9 + abs(delta.x())*.15)
                control = (pos + end)*.5 + normal * bend
                control.setY(max(0, min(self.height(), control.y())))

                def anchor(center):
                    d = control - center
                    scale = max(abs(d.x()) / first.width(), abs(d.y()) / first.height())
                    return center + d * ((.26 if near else .43) / scale)

                start, tip = anchor(pos), anchor(end)
                path = QPainterPath(start)
                path.quadTo(control, tip)
            p.setPen(QPen(line, 1.5 + 2.5*count/self.edges[0][2], Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            if a != b:
                angle = atan2(tip.y()-control.y(), tip.x()-control.x())
                p.setBrush(line)
                p.setPen(Qt.NoPen)
                p.drawPolygon(QPolygonF([tip] + [tip - QPointF(cos(angle+x), sin(angle+x))*10
                                                  for x in (-.52, .52)]))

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
    def __init__(self, rows=5, color=ACCENT, *, keys=False, highlight=False):
        super().__init__()
        self.color, self.data = color, []
        self.keys, self.highlight = keys, highlight
        self.setMinimumHeight(rows*26)

    def draw(self, rows):
        self.data = list(rows)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        peak = max((v for _, v in self.data), default=0)
        if not self.data:
            text(p, QRectF(self.rect()), "この範囲に記録はありません", 13, DIM)
        else:
            h = self.height()/len(self.data)
            start = min(self.width()*.42, max(72, max(len(k) for k, _ in self.data)*9 + 16))
            w = self.width()-start-76
            for i, (name, value) in enumerate(self.data):
                y = i*h
                if self.keys:
                    text(p, QRectF(0,y,16,h), str(i+1), 12, DIM, LEFT)
                    key = QRectF(19, y+h/2-10, start-28, 20)
                    rect(p, key.translated(0, 1), "#11151c", 5)
                    rect(p, key, "#2b313e", 5, "#41495a")
                    text(p, key, name, 11 if len(name)>3 else 13, INK, bold=True)
                else:
                    text(p, QRectF(0,y,start-2,h), name, 13, INK, LEFT, True)
                rect(p, QRectF(start,y+h/2-4,w,8), "#303642", 4)
                if value:
                    color = "#ffb476" if self.highlight and not i else self.color
                    rect(p, QRectF(start,y+h/2-4,max(4,w*value/peak),8), color, 4)
                text(p, QRectF(start+w,y,76,h), f"{value:,}", 13, INK, RIGHT, True)
        p.end()


class Trend(QWidget):
    def __init__(self):
        super().__init__()
        self.data = {}
        self.days = 7
        self.setMinimumHeight(130)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        days = [date.today()-timedelta(days=i) for i in reversed(range(self.days))]
        values = [self.data.get(day, 0) for day in days]
        peak = max(values) or 1
        baseline = self.height()-28
        step = self.width()/len(days)
        points = [QPointF(step*(i+.5), baseline-(baseline-26)*n/peak)
                  for i, n in enumerate(values)]
        p.setPen(QPen(QColor("#353b47"), 1, Qt.DashLine))
        for i in range(4):
            y = int(baseline-i*(baseline-26)/3)
            p.drawLine(0,y,self.width(),y)
        if len(points) > 1:
            path = QPainterPath(points[0])
            for a, b in zip(points, points[1:]):
                mid = (a.x()+b.x())/2
                path.cubicTo(mid, a.y(), mid, b.y(), b.x(), b.y())
            fill = QPainterPath(path)
            fill.lineTo(points[-1].x(), baseline)
            fill.lineTo(points[0].x(), baseline)
            grad = QLinearGradient(0, 24, 0, baseline)
            grad.setColorAt(0, QColor("#45987bff"))
            grad.setColorAt(1, QColor("#04987bff"))
            p.fillPath(fill, grad)
            p.setPen(QPen(QColor(ACCENT), 2.5))
            p.drawPath(path)
        for i, (day, n, point) in enumerate(zip(days, values, points)):
            today = day == days[-1]
            if today:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#463e69"))
                p.drawEllipse(point, 8, 8)
            p.setPen(QPen(QColor(ACCENT), 2))
            p.setBrush(QColor(ACCENT if today else "#1d212a"))
            p.drawEllipse(point, 4, 4)
            text(p, QRectF(i*step, point.y()-26, step, 18), f"{n:,}", 12, ACCENT if today else INK, bold=True)
            text(p, QRectF(i*step, baseline+7, step, 20), "今日" if today else f"{day.month}/{day.day}",
                 12, ACCENT if today else DIM, bold=today)
        p.end()

"""Shared palette and resolution-independent artwork for the native client."""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

INK, DIM, ACCENT, CYAN = "#e8ebf3", "#a1abbc", "#a295ff", "#64cecf"
HEAT = ("#252b35", "#34394d", "#464b76", "#605ca6", "#8b7aed", "#c0afff")

STYLE = """
QWidget { color:#e8ebf3; font:14px "Yu Gothic UI"; }
QMainWindow, QWidget#page, QScrollArea { background:#16191f; border:none; }
QFrame#rail { background:#1b1f26; border-right:1px solid #2a303a; }
QFrame#header { background:#20252e; border-bottom:1px solid #303640; }
QFrame#footer { background:#1d222a; border-top:1px solid #2d333d; }
QFrame#panel { background:#1d212a; border:1px solid #2c323d; border-radius:9px; }
QFrame#divider { background:#343a46; }
QLabel { background:transparent; }
QLabel#title { font-size:19px; font-weight:700; }
QLabel#heading { font-size:15px; font-weight:700; }
QLabel#brand { font:600 20px "Segoe UI"; }
QLabel#model { font:600 16px "Segoe UI"; }
QLabel#muted { color:#a1abbc; font-size:12px; }
QLabel#small { color:#bbc3d3; font-weight:600; font-size:13px; }
QLabel#value, QLabel#total { font:600 26px "Segoe UI"; }
QLabel#total { color:#b7aaff; }
QLabel#live { color:#81e0c0; font-size:13px; font-weight:600; }
QLabel#warning { color:#ffcd91; background:#3a2e24; padding:8px; border-radius:6px; font-size:13px; }
QPushButton,QComboBox { border:1px solid #3a4250; border-radius:6px; background:#252b35;
                        padding:6px 11px; font-size:13px; font-weight:600; color:#e0e5ef; }
QPushButton:hover,QComboBox:hover { background:#303643; border-color:#606981; }
QPushButton:pressed { background:#3b4356; }
QPushButton#nav { text-align:left; border:1px solid transparent; background:transparent;
                   padding:10px 10px; font-size:14px; color:#bbc4d3; }
QPushButton#nav:hover { background:#272c36; }
QPushButton#nav:checked { background:#33304b; color:#c7bcff; }
QPushButton#primary { background:#a295ff; border-color:#a295ff; color:#181627; padding:9px 20px; }
QPushButton#primary:hover { background:#b6abff; }
QPushButton:disabled, QPushButton#primary:disabled { color:#858fa3; background:#222731; border-color:#303744; }
QFrame#range { background:#21262f; border-radius:7px; }
QPushButton#period { color:#aeb7c8; border:1px solid transparent; background:transparent;
                       border-radius:5px; padding:4px 11px; }
QPushButton#period:hover { color:white; }
QPushButton#period:checked { background:#3d395e; color:#d6cfff; }
QPushButton:focus, QPushButton#period:focus, QPushButton#nav:focus,
QPushButton#primary:focus, QComboBox:focus { border-color:#a699ff; }
QListWidget { background:transparent; border:none; outline:0; font-size:14px; }
QListWidget::item { padding:7px 10px; margin-bottom:3px; border-radius:5px; color:#c0cada; }
QListWidget::item:hover { background:#272c36; }
QListWidget::item:selected { color:#151322; background:#a295ff; }
QComboBox { padding-right:21px; }
QComboBox::drop-down { border:0px; width:20px; }
QComboBox QAbstractItemView, QMenu { color:#e8ebf3; background:#252b35; border:1px solid #3b4250;
    padding:4px; selection-background-color:#433b68; selection-color:white; }
QMenu::item { padding:6px 16px; }
QMenu::item:selected { background:#433b68; }
QCheckBox { spacing:8px; }
QToolTip { color:white; background:#323949; padding:6px; border:0; }
QScrollBar:vertical { width:8px; background:#1b1f26; }
QScrollBar::handle:vertical { background:#454e60; border-radius:4px; min-height:22px; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
"""


def icon(size=64):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 64, size / 64)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#7965eb"))
    p.drawRoundedRect(QRectF(0, 0, 64, 64), 12, 12)
    for x, y, w, color in [(11, 15, 12, "white"), (26, 15, 12, "white"),
                            (41, 15, 12, "#90ffe4"), (11, 33, 12, "white"),
                            (26, 33, 27, "white")]:
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(x, y, w, 15), 3.5, 3.5)
    p.end()
    return QIcon(pix)


def symbol(name, color=ACCENT):
    pix = QPixmap(72, 72)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(3, 3)
    p.setPen(QPen(QColor(color), 1.85, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def path(*points):
        p.drawPolyline(QPolygonF([QPointF(*point) for point in points]))

    def box(x, y, w, h):
        p.drawRoundedRect(QRectF(x, y, w, h), 1.7, 1.7)

    if name == "grid":
        for x in (3, 14):
            for y in (3, 14):
                box(x, y, 7, 7)
    elif name == "clock":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        path((12, 7), (12, 12), (16, 14))
    elif name == "flow":
        path((3, 7), (20, 7), (16, 3))
        path((21, 17), (4, 17), (8, 21))
    elif name == "settings":
        for x, y in ((6, 8), (12, 16), (18, 10)):
            p.drawLine(x, 3, x, y-2)
            p.drawLine(x, y+2, x, 21)
            p.drawEllipse(QPointF(x, y), 2, 2)
    elif name == "exit":
        path((10, 3), (4, 3), (4, 21), (10, 21))
        path((16, 7), (21, 12), (16, 17))
        p.drawLine(10, 12, 21, 12)
    elif name == "folder":
        path((2, 19), (2, 5), (9, 5), (11, 8), (22, 8), (22, 19), (2, 19))
    elif name == "pause":
        p.fillRect(6, 4, 4, 16, QColor(color))
        p.fillRect(14, 4, 4, 16, QColor(color))
    elif name == "play":
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(6, 4), QPointF(19, 12), QPointF(6, 20)]))
    elif name == "keyboard":
        box(1.5, 5, 21, 14)
        for y in (9, 12):
            for x in range(6, 19, 4):
                p.drawPoint(x, y)
        p.drawLine(8, 15, 16, 15)
    elif name == "trend":
        path((2, 18), (9, 10), (13, 14), (21, 5))
        path((15, 5), (21, 5), (21, 11))
    elif name == "bars":
        for x, y in ((5, 14), (12, 5), (19, 10)):
            box(x-1.5, y, 3, 21-y)
    elif name == "pulse":
        path((2, 12), (6, 12), (10, 4), (14, 20), (18, 12), (22, 12))
    elif name == "rank":
        for y, length in ((5, 15), (12, 11), (19, 7)):
            p.drawPoint(3, y)
            p.drawLine(6, y, 6+length, y)
    elif name == "balance":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        path((12, 3), (12, 12), (20, 15))
    elif name == "star":
        path((12, 2), (15, 8), (22, 9), (17, 14), (18, 21), (12, 18),
             (6, 21), (7, 14), (2, 9), (9, 8), (12, 2))
    p.end()
    return QIcon(pix)

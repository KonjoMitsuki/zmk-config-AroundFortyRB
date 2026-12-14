"""Qt Widgets dashboard. Views consume only aggregate counts."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)
from PySide6.QtGui import QPainter, QPen, QColor
from charts import Board, Bars, Trend, MINT, LILAC
from read_poc import HOLD_BINS, INTERVAL_BINS, PAIR_BINS

STYLE = """
QWidget { color:#edf2f9; font:14px "Yu Gothic UI"; }
QMainWindow, QWidget#page { background:#0e131d; }
QFrame#rail { background:#131b28; border-right:1px solid #273142; }
QFrame#panel { background:#182130; border:1px solid #283445; border-radius:14px; }
QLabel { background:transparent; }
QLabel#title { font-size:26px; font-weight:700; }
QLabel#heading { font-size:16px; font-weight:700; }
QLabel#brand { font:600 20px "Segoe UI"; }
QLabel#muted { color:#9daec4; font-size:12px; }
QLabel#small { color:#a4b4c9; font-weight:600; font-size:13px; }
QLabel#value { font:600 27px "Segoe UI"; }
QLabel#live { color:#65e4c5; font-weight:600; font-size:13px; }
QLabel#warning { color:#ffca8c; font-size:13px; }
QPushButton,QComboBox { border:1px solid #344254; border-radius:8px; background:#202b3c;
                        padding:7px 13px; font-size:13px; font-weight:600; }
QPushButton:hover,QComboBox:hover { background:#2c394e; border-color:#556680; }
QPushButton:disabled { color:#8090a7; }
QPushButton#nav { text-align:left; border:0; background:transparent; padding:12px 14px;
                   font-size:14px; color:#aebed3; }
QPushButton#nav:hover { background:#1f2938; }
QPushButton#nav:checked { background:#193c3e; color:#71ebcd; }
QPushButton#primary { background:#59ddbe; border:0; color:#0a2924; padding:9px 18px; }
QPushButton#primary:hover { background:#8ef4d9; }
QComboBox { padding-right:21px; }
QComboBox::drop-down { border:0px; width:20px; }
QComboBox QAbstractItemView, QMenu { color:#edf2f9; background:#1e2839; selection-background-color:#30555a; }
QCheckBox { spacing:8px; }
QToolTip { color:white; background:#29394c; padding:6px; border:0; }
QScrollArea { border:none; background:#0e131d; }
QScrollBar:vertical { width:10px; background:#111823; }
QScrollBar::handle:vertical { background:#394860; border-radius:5px; min-height:26px; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
"""


def label(value, style="muted", wrap=False):
    item = QLabel(value)
    item.setTextFormat(Qt.PlainText)
    item.setObjectName(style)
    item.setWordWrap(wrap)
    return item


def button(value, callback, style=""):
    item = QPushButton(value)
    item.setObjectName(style)
    item.clicked.connect(callback)
    item.setCursor(Qt.PointingHandCursor)
    return item


class Selector(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#b6c3d6"), 1.5))
        x, y = self.width()-16, self.height()//2
        p.drawLine(x-4,y-2,x,y+2)
        p.drawLine(x,y+2,x+4,y-2)
        p.end()


def combo(options):
    item = Selector()
    for title, value in options:
        item.addItem(title, value)
    return item


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(10)
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def panel(title=None, *controls):
    frame = QFrame()
    frame.setObjectName("panel")
    frame.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(10)
    if title:
        layout.addLayout(row(label(title, "heading"), None, *controls))
    return frame, layout


def page():
    widget = QWidget()
    widget.setObjectName("page")
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(15)
    return widget, layout


def top(values, names, limit=5):
    return [(names[i], values[i]) for i in sorted(range(len(values)), key=values.__getitem__, reverse=True)
            if values[i]][:limit]


def bins(bounds, values, end=None):
    lows = [0, *bounds]
    highs = [*bounds, end]
    return [(f"{a}–{b-1} ms" if b else f"{a} ms 以上", count)
            for a, b, count in zip(lows, highs, values)]


class Dashboard(QWidget):
    inspect = Signal(int)

    def __init__(self, profile):
        super().__init__()
        self.profile, self.data = profile, None
        self.names = [key.label for key in profile.keys]
        self.keys = [(f"{k.label}   ·   {k.coord}", i) for i, k in enumerate(profile.keys)]
        self.overview = self._overview()
        self.timing = self._timing()
        self.flow = self._flow()
        self.details = self._details()
        for field in (self.layer, self.metric, self.key, self.pair, self.origin, self.side):
            field.currentIndexChanged.connect(self.refresh)
        self.board.chosen.connect(self.inspect)
        self.arrows.chosen.connect(lambda i: self.origin.setCurrentIndex(i+1))

    def _overview(self):
        widget, layout = page()
        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.tile = []
        for title in ("総打鍵数", "左手  /  右手", "使用キー", "最多キー"):
            card, box = panel()
            value = label("—", "value")
            box.addWidget(label(title, "small"))
            box.addWidget(value)
            tiles.addWidget(card)
            self.tile.append(value)
        layout.addLayout(tiles)
        self.layer = combo([("全レイヤー", -1)] + [(f"L{i}   {name}", i) for i, name in self.profile.layers.items()])
        self.side = combo([("両手", -1), ("左手", 1), ("右手", 0)])
        card, box = panel("打鍵ヒートマップ", self.side, self.layer)
        self.board = Board(self.profile)
        box.addWidget(self.board, 1)
        legend = row(label("キーを選ぶとタイミングを表示します"), None, label("少"))
        for color in ("#252f41", "#315961", "#3f8981", "#4bbb9e", MINT):
            chip = label("")
            chip.setFixedSize(15, 9)
            chip.setStyleSheet(f"background:{color}; border-radius:3px;")
            legend.addWidget(chip)
        legend.addWidget(label("多"))
        box.addLayout(legend)
        layout.addWidget(card, 3)
        left, a = panel("よく使うキー", label("上位 5 キー"))
        self.ranking = Bars()
        a.addWidget(self.ranking)
        right, b = panel("日別の打鍵数", label("直近 7 日 · 選択期間内"))
        self.trend = Trend()
        b.addWidget(self.trend)
        layout.addLayout(row(left, right), 2)
        return widget

    def _timing(self):
        widget, layout = page()
        self.key = combo([("全キー", -1), *self.keys])
        self.metric = combo([("押下時間", "hold"), ("同じキーの押下間隔", "same_key"),
                             ("直前の打鍵からの間隔", "idle_before_press")])
        frame, box = panel("時間分布", self.key, self.metric)
        self.histogram = Bars(8)
        box.addWidget(self.histogram)
        layout.addWidget(frame, 4)
        self.pair = combo([("近接した押下", "near"), ("重なった押下", "overlap")])
        pair_name = "   ↔   ".join(self.names[i] for i in self.profile.pair)
        frame, box = panel("指定ペア    " + pair_name, label("250 ms 未満"), self.pair)
        self.pair_hist = Bars(6, LILAC)
        box.addWidget(self.pair_hist)
        layout.addWidget(frame, 3)
        layout.addWidget(label("Windows で受信した押下と解放から集計します。旧ファームの履歴には時間分布がありません。"))
        return widget

    def _flow(self):
        widget, layout = page()
        self.origin = combo([("すべての遷移元", -1), *self.keys])
        frame, box = panel("キーの遷移", self.origin)
        self.arrows = Board(self.profile)
        box.addWidget(self.arrows)
        box.addWidget(label("上位 8 組を表示。キーを選ぶと遷移元を絞れます。輪は同じキーの連打です。"))
        layout.addWidget(frame, 3)
        frame, box = panel("連続して押したキー", label("回数順"))
        self.links = Bars(8, LILAC)
        box.addWidget(self.links)
        layout.addWidget(frame, 2)
        return widget

    def _details(self):
        widget, layout = page()
        frame, box = panel("直近のキー別回数", label("最新の集計区間 · 最大 50 打鍵"))
        self.recent = Bars(6)
        box.addWidget(self.recent)
        layout.addWidget(frame, 2)
        left, a = panel("入力元の内訳")
        self.sources = Bars(3, LILAC)
        a.addWidget(self.sources)
        self.info = label("", wrap=True)
        a.addWidget(self.info)
        right, b = panel("計測品質")
        self.quality = []
        for name in ("解放数（左 / 右）", "リピート除外", "位置不明", "押下のない解放", "時間計測の除外"):
            v = label("—","small")
            b.addLayout(row(label(name,"small"), None, v))
            self.quality.append(v)
        layout.addLayout(row(left, right), 2)
        layout.addWidget(label("位置・左右・レイヤーは出力からの推定です。コンボやマクロ、レイヤー切替だけの操作は実際と異なる場合があります。", wrap=True))
        return widget

    def show_data(self, data):
        self.data = data
        for i in sorted(data["layers"]):
            if self.layer.findData(i) == -1:
                self.layer.addItem(f"L{i}  (旧版)", i)
        self.refresh()

    def refresh(self):
        if not self.data:
            return
        data = self.data
        stats = data["stats"]
        presses = stats["presses"]
        total = sum(presses)
        left = sum(v for v,k in zip(presses,self.profile.keys) if k.left)
        peak = self.names[presses.index(max(presses))] if total else "—"
        values = (f"{total:,}", f"{left/total:.0%}  /  {1-left/total:.0%}" if total else "—",
                  f"{sum(v>0 for v in presses)}  /  {len(presses)}", peak)
        for tile, value in zip(self.tile, values):
            tile.setText(value)
        layer, side = self.layer.currentData(), self.side.currentData()
        counts = presses if layer == -1 else data["layers"].get(layer, [0]*len(presses))
        mapped = [v if side in (-1, k.left) else 0 for v,k in zip(counts,self.profile.keys)]
        self.board.render_values(mapped)
        self.ranking.draw(top(mapped, self.names))
        self.trend.data = data["daily"]
        self.trend.update()
        key, metric = self.key.currentData(), self.metric.currentData()
        matrix = stats[metric]
        times = matrix[key] if key >= 0 else list(map(sum, zip(*matrix)))
        self.histogram.draw(bins(HOLD_BINS if metric=="hold" else INTERVAL_BINS,times))
        self.pair_hist.draw(bins(PAIR_BINS, map(sum,zip(*stats[self.pair.currentData()])),250))
        origin = self.origin.currentData()
        links = [(a,b,v) for a, row_values in enumerate(stats["transitions"]) if origin in (-1,a)
                 for b,v in enumerate(row_values) if v]
        links.sort(key=lambda t: -t[2])
        self.arrows.render_values(presses,origin,links[:8])
        self.links.draw([(f"{self.names[a]}  →  {self.names[b]}",v) for a,b,v in links[:8]])
        self.recent.draw(top(stats["recent"],self.names,6))
        self.sources.draw([(title,data["counts"][code]) for code,title in
                           [("usb","USB"),("ble","Bluetooth LE"),("legacy","旧ファーム")]])
        self.info.setText(f"統合済みの記録 {data['files']:,} 件（全期間）   ·   送信待ち {data['pending']} 件")
        for v,n in zip(self.quality,[f"{stats['releases'][1]:,} / {stats['releases'][0]:,}",
                        *[f"{stats[key]:,}" for key in ("repeats","unmapped","orphan_releases","timing_discards")]]):
            v.setText(n)

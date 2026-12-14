"""Qt Widgets dashboard. Views consume only aggregate counts."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)
from PySide6.QtGui import QPainter, QPen, QColor
from appearance import ACCENT, CYAN, HEAT, symbol
from charts import Board, Bars, Trend, LEFT, text
from read_poc import HOLD_BINS, INTERVAL_BINS, PAIR_BINS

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


def mark(name, size=18, color=ACCENT):
    item = label("")
    item.setPixmap(symbol(name, color).pixmap(size, size))
    return item


class Metric(QLabel):
    """Keep the same row height when large totals need smaller type."""

    def __init__(self, primary=False):
        super().__init__("—")
        self.setTextFormat(Qt.PlainText)
        self.setObjectName("total" if primary else "value")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def paintEvent(self, event):
        p = QPainter(self)
        text(p, self.rect().toRectF(), self.text(), 26, self.palette().windowText().color(),
             LEFT, bold=True)
        p.end()


class Segments(QFrame):
    currentIndexChanged = Signal(int)

    def __init__(self, options):
        super().__init__()
        self.setObjectName("range")
        self.group = QButtonGroup(self)
        self.values = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(1)
        for i, (name, value) in enumerate(options):
            item = QPushButton(name)
            item.setObjectName("period")
            item.setCheckable(True)
            item.setCursor(Qt.PointingHandCursor)
            self.group.addButton(item, i)
            self.values.append(value)
            layout.addWidget(item)
        self.group.button(0).setChecked(True)
        self.group.idToggled.connect(self.changed)

    def changed(self, i, checked):
        if checked:
            self.currentIndexChanged.emit(i)

    def currentData(self):
        return self.values[self.group.checkedId()]


def panel(title=None, *controls, glyph=None):
    frame = QFrame()
    frame.setObjectName("panel")
    frame.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(10)
    if title:
        prefix = [mark(glyph)] if glyph else []
        layout.addLayout(row(*prefix, label(title, "heading"), None, *controls))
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
        self.layer.currentRowChanged.connect(self.refresh)
        for field in (self.metric, self.key, self.pair, self.origin, self.side):
            field.currentIndexChanged.connect(self.refresh)
        self.board.chosen.connect(self.inspect)
        self.arrows.chosen.connect(lambda i: self.origin.setCurrentIndex(i+1))

    def _overview(self):
        widget, layout = page()
        self.layer = QListWidget()
        self.layer.setAccessibleName("レイヤー")
        self.layer.setCursor(Qt.PointingHandCursor)
        self.layer.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.layer.setTextElideMode(Qt.ElideRight)
        self.layer.setMinimumHeight(74)
        self.add_layer(-1, "全レイヤー")
        for i, name in self.profile.layers.items():
            self.add_layer(i, name)
        self.layer.setCurrentRow(0)
        self.side = Segments([("両手", -1), ("左手", 1), ("右手", 0)])
        self.board = Board(self.profile)
        layout.addWidget(self.board, 4)
        self.hint = label("キーをクリックしてタイミングを確認")
        legend = row(self.side, None, self.hint, None, label("少"))
        ramp = QHBoxLayout()
        ramp.setSpacing(3)
        for color in HEAT:
            chip = label("")
            chip.setFixedSize(19, 10)
            chip.setStyleSheet(f"background:{color}; border-radius:2px;")
            ramp.addWidget(chip)
        legend.addLayout(ramp)
        legend.addWidget(label("多"))
        layout.addLayout(legend)
        card, box = panel()
        tiles = QHBoxLayout()
        tiles.setSpacing(20)
        self.tile = []
        for i, (name, glyph) in enumerate([("総打鍵数", "pulse"), ("左手  /  右手", "balance"),
                                         ("使用キー", "keyboard"), ("最多キー", "star")]):
            if i:
                line = QFrame()
                line.setObjectName("divider")
                line.setFixedWidth(1)
                tiles.addWidget(line)
            col = QVBoxLayout()
            col.setSpacing(3)
            col.addLayout(row(mark(glyph, 16), label(name, "small"), None))
            value = Metric(primary=i == 0)
            col.addWidget(value)
            tiles.addLayout(col, 5 if i in (0, 1) else 4)
            self.tile.append(value)
        box.addLayout(tiles)
        layout.addWidget(card)
        self.trend_note = label("直近 7 日")
        left, a = panel("日別の打鍵数", self.trend_note, glyph="trend")
        self.trend = Trend()
        a.addWidget(self.trend)
        right, b = panel("よく使うキー", label("上位 5 キー"), glyph="rank")
        self.ranking = Bars(keys=True)
        b.addWidget(self.ranking)
        charts = QHBoxLayout()
        charts.setSpacing(14)
        charts.addWidget(left, 3)
        charts.addWidget(right, 2)
        layout.addLayout(charts, 3)
        return widget

    def add_layer(self, number, name):
        title = name if number == -1 else f"{number}     {name}"
        item = QListWidgetItem(title)
        item.setToolTip(title)
        item.setData(Qt.UserRole, number)
        for row_index in range(self.layer.count()):
            if self.layer.item(row_index).data(Qt.UserRole) > number:
                self.layer.insertItem(row_index, item)
                return
        self.layer.addItem(item)

    def _timing(self):
        widget, layout = page()
        self.key = combo([("全キー", -1), *self.keys])
        self.metric = combo([("押下時間", "hold"), ("同じキーの押下間隔", "same_key"),
                             ("直前の打鍵からの間隔", "idle_before_press")])
        frame, box = panel("時間分布", self.key, self.metric, glyph="clock")
        self.histogram = Bars(8)
        box.addWidget(self.histogram)
        layout.addWidget(frame, 4)
        self.pair = combo([("近接した押下", "near"), ("重なった押下", "overlap")])
        pair_name = "   ↔   ".join(self.names[i] for i in self.profile.pair)
        frame, box = panel("指定ペア    " + pair_name, label("250 ms 未満"), self.pair, glyph="flow")
        self.pair_hist = Bars(6, CYAN)
        box.addWidget(self.pair_hist)
        layout.addWidget(frame, 3)
        layout.addWidget(label("Windows で受信した押下と解放から集計します。旧ファームの履歴には時間分布がありません。"))
        return widget

    def _flow(self):
        widget, layout = page()
        self.origin = combo([("すべての遷移元", -1), *self.keys])
        frame, box = panel("遷移マップ", self.origin, glyph="flow")
        self.arrows = Board(self.profile)
        box.addWidget(self.arrows, 1)
        box.addWidget(label("上位 8 組を表示。キーを選ぶと遷移元を絞れます。輪は同じキーの連打です。"))
        layout.addWidget(frame, 3)
        frame, box = panel("連続して押したキー", label("回数順"), glyph="rank")
        self.links = Bars(8, highlight=True)
        box.addWidget(self.links)
        layout.addWidget(frame, 2)
        return widget

    def _details(self):
        widget, layout = page()
        frame, box = panel("直近のキー別回数", label("最新の集計区間 · 最大 50 打鍵"), glyph="keyboard")
        self.recent = Bars(6, keys=True)
        box.addWidget(self.recent, 1)
        layout.addWidget(frame, 2)
        left, a = panel("入力元の内訳", glyph="bars")
        self.sources = Bars(3, CYAN)
        a.addWidget(self.sources, 1)
        self.info = label("", wrap=True)
        a.addWidget(self.info)
        right, b = panel("計測品質", glyph="pulse")
        self.quality = []
        for name in ("解放数（左 / 右）", "リピート除外", "位置不明", "押下のない解放", "時間計測の除外"):
            v = label("—","small")
            b.addLayout(row(label(name,"small"), None, v))
            self.quality.append(v)
        layout.addLayout(row(left, right), 2)
        layout.addWidget(label("コンボやマクロ、レイヤーの切り替えだけの操作は、実際の打鍵と異なる場合があります。", wrap=True))
        return widget

    def show_data(self, data):
        self.data = data
        for i in sorted(data["layers"]):
            if all(self.layer.item(j).data(Qt.UserRole) != i for j in range(self.layer.count())):
                self.add_layer(i, self.profile.legacy_layers.get(i, "不明なレイヤー"))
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
            tile.setToolTip(value)
        layer, side = self.layer.currentItem().data(Qt.UserRole), self.side.currentData()
        counts = presses if layer == -1 else data["layers"].get(layer, [0]*len(presses))
        mapped = [v if side in (-1, k.left) else 0 for v,k in zip(counts,self.profile.keys)]
        self.hint.setText("キーをクリックしてタイミングを確認" if (layer, side) == (-1, -1)
                          else f"表示中のキー   {sum(mapped):,} 回   /   全体   {total:,} 回")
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

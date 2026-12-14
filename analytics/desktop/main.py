"""Keyscope desktop entry point. No browser, local server or CLI subprocess."""
import json
import os
from pathlib import Path
import sys
import traceback

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from PySide6.QtCore import QFile, QSize, QStandardPaths, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPalette
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout,
                               QMainWindow, QMenu, QMessageBox, QScrollArea, QStackedWidget,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from aroundforty_profile import DEFAULT
from appearance import DIM, INK, STYLE, icon, symbol
from dashboard import Segments, mark, Dashboard, label, button, combo, row, panel, page
from record_recent import atomic_output
from service import Service

PROFILES = {DEFAULT.layout_id: DEFAULT}
PAGES = ["ダッシュボード", "タイミング", "キー遷移", "計測の詳細", "設定"]


class Window(QMainWindow):
    def __init__(self, home, profile, folder=None, preview=False):
        super().__init__()
        self.home, self.profile, self.folder = home, profile, folder
        self.next_profile = profile.layout_id
        self.preview = preview
        if preview:
            self.setAttribute(Qt.WA_DontShowOnScreen)
        self.service = self.tray = None
        self.paused = True
        self.setWindowTitle("Keyscope   ·   " + profile.title)
        self.setWindowIcon(icon())
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1160, available.width()-32), min(824, available.height()-52))
        self.setMinimumSize(860, 530)
        host = QWidget()
        self.setCentralWidget(host)
        root = QVBoxLayout(host)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QFrame()
        header.setObjectName("header")
        logo = label("")
        logo.setPixmap(icon().pixmap(31, 31))
        self.live = label("未開始", "live")
        self.pause_btn = button("計測を開始", self.toggle)
        self.pause_btn.setIcon(symbol("play", INK))
        top = QHBoxLayout()
        top.addLayout(row(logo, label("Keyscope", "brand"), None), 1)
        top.addLayout(row(mark("keyboard", 21, DIM), label(profile.title, "model")))
        top.addLayout(row(None, self.live, self.pause_btn), 1)
        top.setContentsMargins(18, 12, 18, 12)
        header.setLayout(top)
        root.addWidget(header)
        layout = QHBoxLayout()
        layout.setSpacing(0)
        root.addLayout(layout, 1)
        self.views = Dashboard(profile)
        self.views.inspect.connect(self.inspect)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(182)
        nav = QVBoxLayout(rail)
        nav.setContentsMargins(11, 17, 11, 10)
        nav.setSpacing(4)
        self.nav = []
        for i, (name, glyph) in enumerate(zip(PAGES, ("grid", "clock", "flow", "bars", "settings"))):
            if i == 4:
                nav.addSpacing(12)
                self.layer_title = label("   レイヤー", "small")
                nav.addWidget(self.layer_title)
                nav.addSpacing(3)
                nav.addWidget(self.views.layer, 1)
                self.spacer = QWidget()
                nav.addWidget(self.spacer, 1)
            btn = button("  " + name, lambda checked=False, j=i: self.navigate(j), "nav")
            btn.setCheckable(True)
            btn.setIcon(symbol(glyph, DIM))
            btn.setIconSize(QSize(18, 18))
            nav.addWidget(btn)
            self.nav.append(btn)
        self.exit_btn = button("  アプリを終了", self.quit, "nav")
        self.exit_btn.setIcon(symbol("exit", DIM))
        nav.addWidget(self.exit_btn)
        layout.addWidget(rail)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        content, main = page()
        content.setMinimumWidth(652)
        main.setContentsMargins(24, 20, 24, 18)
        self.title = label(PAGES[0], "title")
        self.scope = QWidget()
        self.period = Segments([("全期間", 0), ("今日", 1), ("7 日", 7), ("30 日", 30)])
        self.source = combo([("すべての記録", "all"), ("この PC で記録", "local"),
                             ("USB 有線", "usb"), ("Bluetooth LE", "ble")])
        controls = row(self.period, self.source)
        controls.setContentsMargins(0, 0, 0, 0)
        self.scope.setLayout(controls)
        main.addLayout(row(self.title, None, self.scope))
        self.notice = label("", "warning", True)
        self.notice.hide()
        main.addWidget(self.notice)
        self.period.currentIndexChanged.connect(self.filter)
        self.source.currentIndexChanged.connect(self.filter)
        self.stack = QStackedWidget()
        self.stack.setMinimumHeight(582)
        for widget in (self.views.overview, self.views.timing, self.views.flow, self.views.details,
                       self.preferences()):
            self.stack.addWidget(widget)
        main.addWidget(self.stack, 1)
        self.scroll.setWidget(content)
        layout.addWidget(self.scroll, 1)
        footer = QFrame()
        footer.setObjectName("footer")
        self.place = label("")
        self.sync_time = label("")
        bottom = row(mark("folder", 15, DIM), self.place, self.sync_time, None,
                     label("キー位置・左右・レイヤーは出力からの推定です"))
        bottom.setContentsMargins(19, 6, 19, 6)
        footer.setLayout(bottom)
        root.addWidget(footer)
        self.choose(folder)
        self.navigate(0)
        self.update_place()

    def preferences(self):
        widget, layout = page()
        frame, box = panel("計測するキーボード", glyph="keyboard")
        box.addWidget(label(self.profile.title + "    /    USB  +  Bluetooth LE", "heading"))
        if len(PROFILES) > 1:
            choices = combo([(p.title, p.layout_id) for p in PROFILES.values()])
            choices.setCurrentIndex(choices.findData(self.profile.layout_id))
            choices.activated.connect(lambda: self.change_profile(choices.currentData()))
            box.addLayout(row(label("次回起動時の機種", "small"), choices, None))
        box.addWidget(label("他のアプリの使用中も、このキーボードの入力を集計します。入力した文章、アプリ名、個々の打鍵順は保存しません。", wrap=True))
        layout.addWidget(frame)
        frame, box = panel("記録の保存と統合", glyph="folder")
        self.target = label("", "heading", True)
        box.addWidget(self.target)
        box.addLayout(row(button("この PC のみ", lambda: self.choose(None)),
                          button("フォルダを選ぶ…", self.pick), None))
        box.addWidget(label("複数の PC で使う場合は、各 PC で同じ共有・同期フォルダを選びます。旧版の履歴を使う場合は captures の親フォルダを選んでください。", wrap=True))
        box.addWidget(label("保存先ごとに履歴を分けます。切り替え前の履歴は元の保存先に残ります。", wrap=True))
        self.apply = button("この設定で計測を開始", self.save, "primary")
        box.addLayout(row(self.apply, None))
        layout.addWidget(frame)
        frame, box = panel("アプリの動作", glyph="settings")
        self.autorun = QCheckBox("Windows へのサインイン時に起動")
        self.autorun.setEnabled(bool(getattr(sys, "frozen", False)) and not self.preview)
        if not self.preview:
            startup = Path(QStandardPaths.writableLocation(QStandardPaths.ApplicationsLocation))
            # ApplicationsLocation is the user's Start Menu/Programs directory.
            self.link = startup / "Startup" / "Keyscope.lnk"
            self.autorun.setChecked(self.link.exists())
            self.autorun.clicked.connect(self.startup)
            if (self.link.parent / "AroundForty Analytics.lnk").exists():
                box.addWidget(label("旧版の自動起動が登録されています。旧版を停止し、スタートアップの AroundForty Analytics.lnk を解除してください。", "warning", True))
        box.addWidget(self.autorun)
        box.addWidget(label("× でタスクトレイに格納します。終了するには「アプリを終了」を選びます。", wrap=True))
        self.storage_buttons = [button("保存場所を開く", self.open_folder), button("今すぐ統合", self.refresh)]
        for item in self.storage_buttons:
            item.setEnabled(False)
        box.addLayout(row(*self.storage_buttons, None))
        layout.addWidget(frame)
        layout.addStretch()
        return widget

    def change_profile(self, layout_id):
        if self.preview:
            return
        self.next_profile = layout_id
        if not self.service:
            return
        self.persist(self.paused)
        QMessageBox.information(self, "機種の変更", "アプリを終了し、もう一度開くと選択した機種に切り替わります。")

    def startup(self, enabled):
        target = str(self.link)
        if enabled:
            success = QFile.link(sys.executable, target)
        else:
            success = QFile.remove(target)
        self.autorun.setChecked(self.link.exists())
        if not success:
            QMessageBox.warning(self, "設定", "スタートアップを変更できませんでした。")

    def open_folder(self):
        if self.service:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder or self.service.root)))

    def choose(self, folder):
        self.selected = folder
        self.target.setText("保存先　" + (str(folder) if folder else "この PC のみ"))
        self.apply.setEnabled(not self.service or folder != self.folder)

    def pick(self):
        choice = QFileDialog.getExistingDirectory(self, "保存先を選択", str(self.selected or Path.home()))
        if choice:
            path = Path(choice)
            self.choose(path.parent if path.name.lower()=="captures" else path)

    def save(self):
        if self.preview:
            return
        if self.selected:
            if not self.selected.is_dir() or self.home.resolve() in self.selected.resolve().parents:
                QMessageBox.warning(self, "保存先", "アプリの内部データ以外の使用可能なフォルダを選択してください。")
                return
            if QMessageBox.question(self, "保存と統合",
                    f"{self.selected}\n\nこのフォルダの captures と打鍵統計を共有します。よろしいですか？") != QMessageBox.Yes:
                return
        self.folder = self.selected
        self.persist(False)
        self.start(False)

    def persist(self, paused):
        with atomic_output(self.home / "settings.json") as handle:
            handle.write(json.dumps({"profile": self.next_profile, "paused": paused,
                                     "folder": str(self.folder) if self.folder else None}).encode())

    def update_place(self):
        self.place.setText("  共有フォルダ" if self.folder else "  この PC のみ")
        self.place.setToolTip(str(self.folder or self.home))
        self.sync_time.setText("  履歴を確認中…" if self.service else "  初期設定")

    def start(self, paused):
        if self.service:
            self.service.shutdown()
            self.service.deleteLater()
        self.notice.hide()
        self.service = worker = Service(self.home, self.folder, self.profile)
        self.views.show_data(blank(self.profile))
        self.filter()
        worker.status.connect(self.receiving)
        worker.problem.connect(self.warning)
        worker.updated.connect(self.received)
        worker.sync_status.connect(self.synced)
        worker.stopped.connect(self.stop_display)
        self.update_place()
        self.apply.setText("保存先を切り替えて計測を開始")
        self.apply.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.pause_btn.show()
        for item in self.storage_buttons:
            item.setEnabled(True)
        self.navigate(0)
        self.paused = paused
        if paused:
            self.stop_display()
        else:
            self.pause_btn.setText("一時停止")
            self.pause_btn.setIcon(symbol("pause", INK))
        worker.start(paused)

    def received(self, data):
        if self.sender() == self.service:
            self.views.show_data(data)

    def receiving(self, value):
        if self.sender() == self.service:
            self.live.setText("●   " + value)
            self.live.setToolTip("機器を認識しても、実際に入力が届くまでは記録しません。")
            if self.tray:
                self.tray.setToolTip("Keyscope  ·  " + value)

    def warning(self, error):
        if self.sender() == self.service:
            self.notice.setText(error)
            self.notice.show()
            if self.tray and not self.isVisible():
                self.tray.showMessage("Keyscope", error)

    def synced(self, status, problem):
        if self.sender() != self.service:
            return
        self.sync_time.setText("  " + ("統合を確認" if problem else status))
        self.sync_time.setToolTip(problem or status)
        if problem:
            self.notice.setText("統合  ·  " + problem)
            self.notice.show()
        elif self.notice.text().startswith("統合  ·"):
            self.notice.hide()

    def filter(self):
        self.views.trend.days = 1 if self.period.currentData() == 1 else 7
        self.views.trend_note.setText("今日" if self.views.trend.days == 1 else "直近 7 日")
        self.views.trend.update()
        if self.service:
            self.service.select(self.period.currentData(), self.source.currentData())

    def refresh(self):
        if self.service:
            self.service.refresh()

    def navigate(self, index):
        self.title.setText("打鍵ヒートマップ" if index == 0 else PAGES[index])
        self.views.layer.setVisible(index == 0)
        self.layer_title.setVisible(index == 0)
        self.spacer.setVisible(index != 0)
        self.stack.setCurrentIndex(index)
        self.scroll.verticalScrollBar().setValue(0)
        self.scope.setVisible(index != 4)
        for i, btn in enumerate(self.nav):
            btn.setChecked(i == index)

    def inspect(self, position):
        self.views.key.setCurrentIndex(position+1)
        self.navigate(1)

    def toggle(self):
        if not self.service:
            self.navigate(4)
            return
        if self.paused:
            self.notice.hide()
            self.paused = False
            self.persist(False)
            self.pause_btn.setText("一時停止")
            self.pause_btn.setIcon(symbol("pause", INK))
            self.service.resume()
        else:
            self.pause_btn.setEnabled(False)
            self.persist(True)
            self.service.pause()

    def stop_display(self):
        if self.sender() and self.sender() != self.service:
            return
        self.paused = True
        self.live.setText("一時停止中")
        self.pause_btn.setEnabled(True)
        self.pause_btn.setText("計測を再開")
        self.pause_btn.setIcon(symbol("play", INK))
        if self.tray:
            self.tray.setToolTip("Keyscope  ·  一時停止中")

    def install_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        menu = QMenu(self)
        menu.addAction("Keyscope を開く", self.restore)
        menu.addAction("計測を一時停止 / 再開", self.toggle)
        menu.addSeparator()
        menu.addAction("終了", self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.restore() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def restore(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if self.tray and self.service:
            self.hide()
            event.ignore()
        else:
            self.quit()

    def quit(self):
        QApplication.instance().quit()

    def shutdown(self):
        if self.tray:
            self.tray.hide()
        if self.service:
            self.service.shutdown()


def blank(profile):
    from collections import Counter
    from usb_statistics import empty_stats
    return dict(stats=empty_stats(profile), counts=Counter(), layers={}, daily=Counter(),
                files=0, pending=0, latest=None)


def main():
    test = len(sys.argv) == 3 and sys.argv[1] == "--self-test"
    if test and sys.platform != "win32":
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Keyscope")
    app.setStyle("Fusion")
    palette = app.palette()
    for role, color in ((QPalette.Window, "#1b1f26"), (QPalette.Base, "#252b35"),
                        (QPalette.Text, "#eff4fc"), (QPalette.WindowText, "#eff4fc"),
                        (QPalette.Button, "#252b35"), (QPalette.ButtonText, "#eff4fc"),
                        (QPalette.Highlight, "#433b68")):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
    if test:
        from smoke import exercise
        exercise(app, Window, Path(sys.argv[2]))
        return 0
    home = Path(os.environ["LOCALAPPDATA"]) / "Keyscope"
    home.mkdir(parents=True, exist_ok=True)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    name = "Keyscope-" + os.environ["USERNAME"]
    probe = QLocalSocket()
    probe.connectToServer(name)
    if probe.waitForConnected(250):
        probe.disconnectFromServer()
        return 0
    if not server.listen(name):
        raise RuntimeError(server.errorString())
    config = home / "settings.json"
    options = json.loads(config.read_text(encoding="utf-8")) if config.exists() else {}
    profile = PROFILES[options["profile"]] if options else DEFAULT
    folder = Path(options["folder"]) if options.get("folder") else None
    window = Window(home, profile, folder)
    def activate():
        server.nextPendingConnection().deleteLater()
        window.restore()
    server.newConnection.connect(activate)
    app.aboutToQuit.connect(window.shutdown)
    window.install_tray()
    if options:
        window.start(options.get("paused", False))
    else:
        window.navigate(4)
        window.pause_btn.hide()
    window.show()
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        if "--self-test" in sys.argv:
            if getattr(sys, "frozen", False):
                Path("self-test-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
                sys.exit(1)
            raise
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, traceback.format_exc(), "Keyscope", 0x10)
        sys.exit(1)

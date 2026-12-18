"""Exercise the packaged UI with synthetic aggregates only, on a temporary library."""
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from appearance import INK, icon, symbol
import tempfile
import sys
import time
from service import Service
from aroundforty_profile import DEFAULT
from keyboard_profile import Profile, Key
from record_recent import Recorder
from library_store import Library


class SimulatedKeyboard:
    def __init__(self, profile):
        self.profile = profile

    def run(self, recorder, stop):
        recorder.connect(1, "ble")
        recorder.input(1, 16, 0, 1)
        recorder.input(1, 16, 1, 41)
        recorder.flush()
        stop.wait(10)


def wait_for(app, predicate):
    deadline = time.monotonic() + 6
    while not predicate():
        app.processEvents()
        time.sleep(.02)
        if time.monotonic() > deadline:
            raise RuntimeError("Desktop service timeout")


def exercise(app, window_class, output):
    output.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        from PySide6.QtNetwork import QLocalServer
        from PySide6.QtCore import QStandardPaths
        from PySide6.QtWidgets import QSystemTrayIcon
        assert QLocalServer.UserAccessOption and QSystemTrayIcon.Trigger
        assert QStandardPaths.writableLocation(QStandardPaths.ApplicationsLocation)
    assert icon(256).pixmap(256).save(str(output / "keyscope.ico"), "ICO")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        rec = Recorder(root, 2)
        rec.connect(1, "usb")
        rec.connect(2, "ble")
        for index, (key, (pos, _)) in enumerate(DEFAULT.bindings.items()):
            handle = 1 if index < 30 else 2
            flags = 2 if key > 255 else 0
            for j in range(1 + (index*37) % 91):
                rec.input(handle, key & 255, flags, index*10000 + j*100)
                rec.input(handle, key & 255, flags+1, index*10000 + j*100 + j*2)
        for j in range(500):
            for code in (16, 17, 18, 57):
                rec.input(2, code, 0, 1000000+400*j+code*4)
                rec.input(2, code, 1, 1000080+400*j+code*4)
        rec.flush()
        library = Library(root, None)
        assert not library.collect()
        data = library.summary()
        assert data["files"] == 2 and data["counts"]["ble"] > 0
        library.db.close()
        win = window_class(root, DEFAULT, preview=True)
        win.resize(1160,824)
        win.show()
        win.live.setText("●   サンプルデータ")
        win.pause_btn.setText("一時停止")
        win.pause_btn.setIcon(symbol("pause", INK))
        win.sync_time.setText("  サンプル表示")
        data["daily"] = Counter({date.today()-timedelta(days=i): n for i, n in
                                 enumerate([920, 920, 690, 1116, 405, 896, 655])})
        win.views.show_data(data)
        for i in range(5):
            win.navigate(i)
            app.processEvents()
            assert win.grab().save(str(output / f"page-{i}.png"))
        win.views.board.chosen.emit(4)
        assert win.stack.currentIndex() == 1 and win.views.key.currentData() == 4
        win.views.origin.setCurrentIndex(1)
        win.views.metric.setCurrentIndex(1)
        win.navigate(0)
        win.views.layer.setCurrentRow(2)
        assert win.views.board.values == data["layers"][list(DEFAULT.layers)[1]]
        win.views.side.group.button(1).click()
        assert all(not n for k, n in zip(DEFAULT.keys, win.views.board.values) if not k.left)
        win.period.group.button(1).click()
        assert win.period.currentData() == 1 and win.views.trend.days == 1
        win.period.group.button(2).click()
        assert win.period.currentData() == 7 and win.views.trend.days == 7
        win.views.layer.setCurrentRow(0)
        win.views.side.group.button(0).click()
        assert win.views.board.values == data["stats"]["presses"]
        win.resize(860, 530)
        app.processEvents()
        assert win.grab().save(str(output / "compact.png"))
        assert win.scroll.horizontalScrollBar().maximum() == 0
        for i in range(5):
            win.navigate(i)
            app.processEvents()
            assert win.views.layer.isVisible() == (i == 0)
            assert win.scope.isVisible() == (i != 4)
        win.hide()
        tiny = Profile("test:1", "Two keys", "Synthetic", "AABB", "FF01",
                       (Key("A", "L", 0, 0, True), Key("B", "R", 1, 0, False)),
                       {3: "Base"}, {16: (0,3), 17: (1,3)}, {}, (0,1))
        rec = Recorder(root / "two", 2, profile=tiny)
        rec.connect(1)
        rec.input(1,16,0,50)
        rec.input(1,17,0,61)
        rec.flush()
        library = Library(root / "two", None, tiny)
        assert not library.collect()
        win = window_class(root, tiny, preview=True)
        win.views.show_data(library.summary())
        library.db.close()
        win.resize(1160,824)
        win.show()
        app.processEvents()
        assert win.views.board.values == [1,1] and len(win.views.board.boxes) == 2
        win.hide()
        share = root / "share"
        share.mkdir()
        worker = Service(root / "app", share, DEFAULT, device=SimulatedKeyboard)
        results, errors = [], []
        worker.updated.connect(results.append)
        worker.problem.connect(errors.append)
        try:
            worker.start()
            wait_for(app, lambda: results and results[-1]["counts"]["ble"] == 1)
            worker.pause()
            wait_for(app, lambda: not worker.capture_thread.is_alive())
            worker.resume()
            wait_for(app, lambda: results[-1]["counts"]["ble"] == 2)
            worker.refresh()
            wait_for(app, lambda: len(list(share.rglob("ble-*.json"))) == 2)
            assert not errors, errors
        finally:
            worker.shutdown()
        (output / "passed.txt").write_text("Keyscope self-test passed", encoding="utf8")

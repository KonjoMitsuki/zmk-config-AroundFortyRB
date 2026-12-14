"""Worker threads for capture and replication. No UI code runs in the input loop."""
from datetime import date
from threading import Event, Thread
import time
from PySide6.QtCore import QObject, Signal

from library_store import Library, paths
from record_recent import Recorder, LABELS
from windows_usb import WindowsKeyboards


class DesktopRecorder(Recorder):
    def __init__(self, service):
        super().__init__(service.root, 2, profile=service.profile)
        self.service = service
        self.day = date.today()

    def connect(self, handle, route):
        super().connect(handle, route)
        if not self.current:
            self.service.status.emit("入力待ち")

    def disconnect(self, handle):
        super().disconnect(handle)
        if not self.current:
            self.service.status.emit("入力待ち" if self.routes else "未接続")

    def input(self, handle, make, flags, now):
        if self.service.stop_capture.is_set():
            return
        previous = self.current
        if self.day != date.today():
            self.day = date.today()
            self.current = None
        super().input(handle, make, flags, now)
        if self.current and self.current is not previous:
            self.service.status.emit(LABELS[self.routes[handle]] + "  ·  計測中")

    def flush(self):
        if self.pending:
            try:
                super().flush()
            except OSError as error:
                self.service.problem.emit(f"PC への保存に失敗しました。再試行します。{error}")
                raise
            self.service.wake.set()


class Service(QObject):
    status = Signal(str)
    problem = Signal(str)
    updated = Signal(dict)
    sync_status = Signal(str, str)
    stopped = Signal()

    def __init__(self, home, folder, profile, device=WindowsKeyboards):
        super().__init__()
        self.profile = profile
        self.device = device
        self.root, self.folder = paths(home, folder, profile)
        self.stop_capture, self.closing, self.wake, self.rescan = (Event() for _ in range(4))
        self.filters = (0, "all")
        self.capture_thread = None
        self.sync_thread = Thread(target=self._integrate, daemon=True)

    def start(self, paused=False):
        self.sync_thread.start()
        if not paused:
            self.resume()

    def resume(self):
        if self.capture_thread and self.capture_thread.is_alive():
            return
        self.stop_capture.clear()
        self.status.emit("接続待ち")
        self.capture_thread = Thread(target=self._capture, daemon=True)
        self.capture_thread.start()

    def _capture(self):
        try:
            self.device(self.profile).run(DesktopRecorder(self), stop=self.stop_capture)
        except Exception as error:
            self.problem.emit(f"計測を開始・継続できません。旧版や二重起動をご確認ください。{error}")
        finally:
            self.stopped.emit()

    def pause(self):
        self.stop_capture.set()

    def refresh(self):
        self.rescan.set()
        self.wake.set()

    def select(self, days, source):
        self.filters = (days, source)
        self.wake.set()

    def _integrate(self):
        try:
            library = Library(self.root, self.folder, self.profile)
            try:
                self._loop(library)
            finally:
                library.db.close()
        except Exception as error:
            self.problem.emit(f"履歴の統合が停止しました。{error}")

    def _loop(self, library):
        previous, deadline = None, 0
        while True:
            self.wake.clear()
            final = self.closing.is_set()
            view = (*self.filters, date.today())
            scan = final or self.rescan.is_set() or time.monotonic() >= deadline
            try:
                errors = library.collect()
                if scan:
                    self.rescan.clear()
                    deadline = time.monotonic() + 10
                    try:
                        errors += library.sync()
                    except OSError as error:
                        errors.append(f"保存先に接続できません。{error}")
                if library.dirty or previous != view or scan:
                    self.updated.emit(library.summary(*view[:2]))
                    previous = view
                if errors:
                    self.sync_status.emit("一部の記録を確認してください", errors[0])
                elif scan:
                    self.sync_status.emit(time.strftime("%H:%M:%S") + "  更新", "")
            except (OSError, ValueError) as error:
                self.sync_status.emit("保存先を再確認中", str(error))
            if final:
                return
            self.wake.wait(2)

    def shutdown(self):
        self.pause()
        if self.capture_thread:
            self.capture_thread.join(timeout=5)
        self.closing.set()
        self.wake.set()
        if self.sync_thread.is_alive():
            # The local aggregate is durable even if the share is offline.
            self.sync_thread.join(timeout=3)

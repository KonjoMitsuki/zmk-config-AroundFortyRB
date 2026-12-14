"""Device selection and Windows USB and Bluetooth LE Raw Input for AroundForty RB statistics."""

import ctypes as C
from ctypes import wintypes as W
import re
import sys
import time
from uuid import UUID
from functools import lru_cache

from aroundforty_profile import DEFAULT


@lru_cache(maxsize=16)
def models(vid, pid):
    usb = re.compile(rf"VID_{vid}&PID_{pid}&MI_[0-9A-F]{{2}}")
    ble = re.compile(r"\{00001812-0000-1000-8000-00805F9B34FB\}_DEV_VID&01"
                     + vid + "_PID&" + pid + r"_REV&[0-9A-F]{4}_([0-9A-F]{12})")
    return usb, ble


BUS_DESCRIPTION = UUID("540b947e-8b40-45bc-a8a2-6a0b894cbda2").bytes_le + (4).to_bytes(4, "little")
FRIENDLY_NAME = UUID("a45c254e-df1c-4efd-8020-67d146a850e0").bytes_le + (14).to_bytes(4, "little")


def keyboard_instance(path, profile=DEFAULT):
    usb, ble = models(profile.vid, profile.pid)
    parts = path.upper().split("#")
    if len(parts) != 4 or parts[0] != r"\\?\HID" or not parts[2]:
        return None
    model = re.sub(r"&COL[0-9A-F]{2}$", "", parts[1])
    if not (usb.fullmatch(model) or ble.fullmatch(model)):
        return None
    return "HID\\" + parts[1] + "\\" + parts[2]


def identify(instance, parent_id, name, device_id=None, profile=DEFAULT):
    """Require one consistent PnP chain. Never accept a name or a VID/PID alone."""
    usb, radio = models(profile.vid, profile.pid)
    if name != profile.product:
        return None
    model = re.sub(r"&COL[0-9A-F]{2}$", "", instance.split("\\")[1])
    parent = parent_id.upper().split("\\")
    if len(parent) != 3 or parent[1] != model or not parent[2]:
        return None
    if parent[0] == "USB" and usb.fullmatch(model):
        return "usb"
    ble = radio.fullmatch(model)
    if ble and parent[0] == "BTHLEDEVICE" and device_id:
        device = device_id.upper().split("\\")
        if len(device) == 3 and device[:2] == ["BTHLE", "DEV_" + ble[1]] and device[2]:
            return "ble"
    return None


WM_INPUT_DEVICE_CHANGE = 0x00fe
WM_INPUT = 0x00ff
RID_HEADER = 0x10000005
RID_INPUT = 0x10000003


class Device(C.Structure):
    _fields_ = [("handle", W.HANDLE), ("kind", W.DWORD)]


class Registration(C.Structure):
    _fields_ = [("page", W.USHORT), ("usage", W.USHORT), ("flags", W.DWORD), ("window", W.HWND)]


class Header(C.Structure):
    _fields_ = [("kind", W.DWORD), ("size", W.DWORD), ("handle", W.HANDLE), ("param", W.WPARAM)]


class Keyboard(C.Structure):
    _fields_ = [("header", Header), ("make", W.USHORT), ("flags", W.USHORT),
                ("reserved", W.USHORT), ("vk", W.USHORT), ("message", W.UINT), ("extra", W.DWORD)]


class Message(C.Structure):
    _fields_ = [("window", W.HWND), ("message", W.UINT), ("wparam", W.WPARAM),
                ("lparam", W.LPARAM), ("time", W.DWORD), ("point", W.POINT), ("private", W.DWORD)]


def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes, fn.restype = args, result
    return fn


class WindowsKeyboards:
    def __init__(self, profile=DEFAULT):
        self.profile = profile
        if sys.platform != "win32":
            raise ValueError("Run capture with Windows Python (py -3).")
        user = C.WinDLL("user32", use_last_error=True)
        cm = C.WinDLL("cfgmgr32", use_last_error=True)
        kernel = C.WinDLL("kernel32", use_last_error=True)
        ptr = C.c_void_p
        self.devices = api(user, "GetRawInputDeviceList", W.UINT, ptr, ptr, W.UINT)
        self.info = api(user, "GetRawInputDeviceInfoW", W.UINT, W.HANDLE, W.UINT, ptr, ptr)
        self.locate = api(cm, "CM_Locate_DevNodeW", W.DWORD, ptr, W.LPCWSTR, W.DWORD)
        self.parent = api(cm, "CM_Get_Parent", W.DWORD, ptr, W.DWORD, W.DWORD)
        self.device_id = api(cm, "CM_Get_Device_IDW", W.DWORD, W.DWORD, W.LPWSTR, W.DWORD, W.DWORD)
        self.property = api(cm, "CM_Get_DevNode_PropertyW", W.DWORD, W.DWORD, ptr, ptr, ptr, ptr, W.DWORD)
        self.mutex = api(kernel, "CreateMutexW", W.HANDLE, ptr, W.BOOL, W.LPCWSTR)
        self.close = api(kernel, "CloseHandle", W.BOOL, W.HANDLE)
        self.create = api(user, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR,
                          W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, ptr, ptr, ptr)
        self.destroy = api(user, "DestroyWindow", W.BOOL, W.HWND)
        self.register = api(user, "RegisterRawInputDevices", W.BOOL, ptr, W.UINT, W.UINT)
        self.peek = api(user, "PeekMessageW", W.BOOL, ptr, W.HWND, W.UINT, W.UINT, W.UINT)
        self.dispatch = api(user, "DispatchMessageW", W.LPARAM, ptr)
        self.wait = api(user, "MsgWaitForMultipleObjectsEx", W.DWORD, W.DWORD, ptr, W.DWORD, W.DWORD, W.DWORD)
        self.read = api(user, "GetRawInputData", W.UINT, W.HANDLE, W.UINT, ptr, ptr, W.UINT)

    def _name(self, node, key):
        value = C.create_unicode_buffer(256)
        kind, size = W.DWORD(), W.DWORD(C.sizeof(value))
        if self.property(node, key, C.byref(kind), value, C.byref(size), 0) or kind.value != 18:
            return None
        return value.value

    def _parent(self, node):
        parent = W.DWORD()
        instance = C.create_unicode_buffer(256)
        if (self.parent(C.byref(parent), node, 0)
                or self.device_id(parent, instance, len(instance), 0)):
            return None, ""
        return parent, instance.value

    def transport(self, handle):
        path = C.create_unicode_buffer(1024)
        length = W.UINT(len(path))
        if self.info(handle, 0x20000007, path, C.byref(length)) >= len(path):  # RIDI_DEVICENAME
            return None
        instance = keyboard_instance(path.value, self.profile)
        node = W.DWORD()
        if not instance or self.locate(C.byref(node), instance, 0):
            return None
        parent, parent_id = self._parent(node)
        if parent_id.upper().startswith("USB\\"):
            return identify(instance, parent_id, self._name(parent, BUS_DESCRIPTION), profile=self.profile)
        if parent_id.upper().startswith("BTHLEDEVICE\\"):
            # The HID service has a generic name. The paired radio owns the friendly name.
            radio, radio_id = self._parent(parent)
            if radio_id:
                return identify(instance, parent_id, self._name(radio, FRIENDLY_NAME), radio_id, self.profile)
        return None

    def keyboards(self):
        for _ in range(3):  # The list can grow between the two calls.
            count = W.UINT()
            if self.devices(None, C.byref(count), C.sizeof(Device)) != 0:
                break
            devices = (Device * count.value)()
            size = self.devices(devices, C.byref(count), C.sizeof(Device))
            if size <= len(devices):
                return {d.handle: route for d in devices[:size]
                        if d.kind == 1 and (route := self.transport(d.handle))}
        raise C.WinError(C.get_last_error())

    def run(self, recorder, *, check_only=False, stop=None):
        mutex = self.mutex(None, False, r"Local\AroundFortyRB.USB.Analytics") if not check_only else None
        if not check_only:
            if not mutex:
                raise C.WinError(C.get_last_error())
            if C.get_last_error() == 183:
                self.close(mutex)
                raise ValueError("AroundForty Analytics is already running.")
        window = self.create(0, "STATIC", "AroundForty Analytics", 0, 0, 0, 0, 0, -3, None, None, None)
        try:
            if not window:
                raise C.WinError(C.get_last_error())
            if check_only:
                routes = list(self.keyboards().values())
                print(f"AroundFortyRB detected: USB={routes.count('usb')}, Bluetooth LE={routes.count('ble')}")
                return
            # RIDEV_INPUTSINK | RIDEV_DEVNOTIFY. Leave normal keyboard processing intact.
            registration = Registration(1, 6, 0x2100, window)
            if not self.register(C.byref(registration), 1, C.sizeof(registration)):
                raise C.WinError(C.get_last_error())
            try:
                self._pump(window, recorder, stop)
            finally:
                self.register(C.byref(Registration(1, 6, 1, None)), 1, C.sizeof(registration))
                recorder.flush()
        finally:
            if window:
                self.destroy(window)
            if mutex:
                self.close(mutex)

    def _pump(self, window, recorder, stop=None):
        message, header, packet = Message(), Header(), Keyboard()
        targets = {}
        refresh = 0
        while stop is None or not stop.is_set():
            now = time.monotonic()
            if now >= refresh:
                try:
                    found = self.keyboards()
                except OSError as error:
                    # Device churn can invalidate the list. Clear the allowlist until rechecked.
                    print(f"Unable to check keyboards (will retry): {error}", file=sys.stderr, flush=True)
                    found = {}
                for handle, _ in targets.items() - found.items():
                    recorder.disconnect(handle)
                for handle, route in found.items() - targets.items():
                    recorder.connect(handle, route)
                targets, refresh = found, now + 5
            recorder.tick(now)
            if self.wait(0, None, 100, 0x04ff, 4) == 0xffffffff:
                raise C.WinError(C.get_last_error())
            while self.peek(C.byref(message), None, 0, 0, 1):
                if message.message == 0x0012:  # WM_QUIT
                    return
                if message.window == window and message.message == WM_INPUT_DEVICE_CHANGE:
                    handle = message.lparam
                    if message.wparam == 2 and handle in targets:  # GIDC_REMOVAL
                        del targets[handle]
                        recorder.disconnect(handle)
                    refresh = 0
                    break
                if message.window == window and message.message == WM_INPUT:
                    # Inspect only the source header for non-target keyboards.
                    if (targets and self._read(message.lparam, RID_HEADER, header)
                            and header.kind == 1 and header.handle in targets
                            and self._read(message.lparam, RID_INPUT, packet)
                            and packet.header.handle == header.handle):
                        recorder.input(header.handle, packet.make, packet.flags, message.time)
                self.dispatch(C.byref(message))

    def _read(self, handle, command, result):
        size = W.UINT(C.sizeof(result))
        return self.read(handle, command, C.byref(result), C.byref(size), C.sizeof(Header)) == C.sizeof(result)

"""Synthetic reports only. These tests never subscribe to keyboard input."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import record_recent as recorder
import usb_statistics as usb
from aroundforty_profile import BASE, DEFAULT
import windows_usb


class UsbReports(unittest.TestCase):
    def test_only_matching_usb_interface_and_product(self):
        path = r"\\?\HID#VID_1D50&PID_615E&MI_02&Col01#test#{guid}"
        parent = r"USB\VID_1D50&PID_615E&MI_02\test"
        instance = windows_usb.keyboard_instance(path)
        self.assertEqual(windows_usb.identify(instance, parent, "AroundFortyRB"), "usb")
        for device, ancestor, product in [
            (path, parent, "Other ZMK"),
            (path, parent, "AroundFortyRB Analytics PoC"),
            (path, parent.replace("USB", "BTHLEDEVICE"), "AroundFortyRB"),
            (path.replace("1D50", "1234"), parent, "AroundFortyRB"),
            (path.replace("&MI_02", ""), parent, "AroundFortyRB"),
            ("", parent, "AroundFortyRB"),
        ]:
            instance = windows_usb.keyboard_instance(device)
            self.assertFalse(instance and windows_usb.identify(instance, ancestor, product))

    def test_bluetooth_requires_hid_service_vendor_and_matching_named_radio(self):
        model = "{00001812-0000-1000-8000-00805f9b34fb}_DEV_VID&011D50_PID&615E_REV&0001_123456abcdef"
        path = rf"\\?\HID#{model}&Col01#test#{{guid}}"
        parent = rf"BTHLEDEVICE\{model}\test"
        device = r"BTHLE\Dev_123456ABCDEF\test"
        instance = windows_usb.keyboard_instance(path)
        self.assertEqual(windows_usb.identify(instance, parent, "AroundFortyRB", device), "ble")
        for bad in (path.replace("1812", "180f"), path.replace("011D50", "021D50"),
                    path.replace("615E", "615F")):
            self.assertIsNone(windows_usb.keyboard_instance(bad))
        for service, name, radio in [
            (parent, "Other ZMK", device),
            (parent, None, device),
            (parent, "AroundFortyRB", None),
            (parent, "AroundFortyRB", device.replace("ABCDEF", "000000")),
            (parent.replace("BTHLEDEVICE", "USB"), "AroundFortyRB", device),
            (parent.replace("123456", "654321"), "AroundFortyRB", device),
        ]:
            self.assertIsNone(windows_usb.identify(instance, service, name, radio))

    def test_transport_skips_other_device_payloads_and_stops_on_detach(self):
        transport = object.__new__(windows_usb.WindowsKeyboards)
        transport.keyboards = Mock(side_effect=[{42: "ble"}, {}])
        transport.wait = Mock(return_value=0)
        transport.dispatch = Mock()
        messages = iter([(windows_usb.WM_INPUT, 0, 7), (windows_usb.WM_INPUT, 0, 42),
                         (windows_usb.WM_INPUT_DEVICE_CHANGE, 2, 42),
                         (windows_usb.WM_INPUT, 0, 42), (0x12, 0, 0)])
        payloads = []

        def peek(ptr, *args):
            msg = ptr._obj
            msg.window = 5
            msg.message, msg.wparam, msg.lparam = next(messages)
            msg.time = 100
            return True

        def read(handle, command, target):
            if command == windows_usb.RID_HEADER:
                target.kind, target.handle = 1, handle
            else:
                payloads.append(handle)
                target.header.handle = handle
                target.make = 16
            return True

        transport.peek, transport._read = peek, read
        recording = Mock()
        transport._pump(5, recording)
        self.assertEqual(payloads, [42])
        recording.connect.assert_called_once_with(42, "ble")
        recording.input.assert_called_once_with(42, 16, 0, 100)
        recording.disconnect.assert_called_once_with(42)

    def test_layout_matches_branch(self):
        mapping = Path(__file__).resolve().parents[2] / "tools/around_forty_rb_mapping.json"
        positions = json.loads(mapping.read_text(encoding="utf-8"))["binding_order"]
        self.assertEqual({i for i, k in enumerate(DEFAULT.keys) if k.left}, {i for i, coord in enumerate(positions) if coord.startswith("L")})
        self.assertEqual(set(BASE.values()), set(range(42)) - {40})
        self.assertEqual(DEFAULT.resolve(0x1a, False), (38, 0))
        self.assertEqual(DEFAULT.resolve(0xe04b, False), (15, 4))
        self.assertEqual(DEFAULT.resolve(0x0b, False), (40, 6))
        self.assertEqual(DEFAULT.resolve(0x02, True), (28, 2))

    def test_timing_and_pair_boundaries_wrap_and_repeat(self):
        stats = usb.Statistics()
        for event in [(16, 0, 0xfffffff0), (16, 0, 0), (17, 0, 4), (16, 1, 24),
                      (17, 1, 25), (16, 0, 254), (16, 1, 255), (17, 1, 256)]:
            stats.feed(*event)
        s = stats.stats
        self.assertEqual(s["presses"][:2], [2, 1])
        self.assertEqual(s["repeats"], 1)
        self.assertEqual(s["orphan_releases"], 1)
        self.assertEqual(s["releases"], [0, 3])
        self.assertEqual(s["hold"][0][2], 1)
        self.assertEqual(s["idle_before_press"][1][0], 1)
        self.assertEqual(s["same_key"][0][4], 1)
        self.assertEqual(s["near"][1], [0, 1, 0, 0, 0, 0])
        self.assertEqual(s["overlap"], s["near"])
        self.assertEqual(s["transitions"][0][1], 1)
        self.assertEqual(s["transitions"][1][0], 1)
        usb.validate_stats(s)

    def test_unknown_breaks_transition_and_extended_keys_keep_press_mapping(self):
        stats = usb.Statistics()
        for ms, event in enumerate([(16, 0), (1, 0), (1, 1), (0x4b, 2), (0x4b, 3),
                                    (0x2a, 0), (2, 0), (0x2a, 1), (2, 1)]):
            stats.feed(*event, ms)
        s = stats.stats
        self.assertEqual(s["unmapped"], 1)
        self.assertEqual(s["transitions"][0][15], 0)
        self.assertEqual(s["layers"][15][2], 1)
        self.assertEqual(s["layers"][28][1], 1)
        self.assertEqual(s["hold"][28][0], 1)
        self.assertEqual(s["releases"], [2, 1])


class UsbStorage(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = self.root / "analytics.sqlite3"
        self.rec = recorder.Recorder(self.root, 10)
        quiet = redirect_stdout(StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.rec.connect(1)

    def publish(self):
        summary = recorder.build_database(self.root, self.db, publishing=True)
        out = self.root / recorder.HISTORY_FILENAME
        recorder.export_dashboard(self.db, out)
        return summary, json.loads(out.read_text(encoding="utf-8"))

    def test_reconnect_and_mixed_firmware_history(self):
        recorder.save_capture(self.root, dict(protocol="zmk-analytics-poc", version=3, kind="recent",
                              positions=42, capacity=1024, count=2, next_sequence=2,
                              events=[[1, 10, 0, 1], [2, 30, 1, 1]], layers=[0, 0]))
        self.rec.input(1, 16, 0, 1)
        self.rec.tick(10)
        self.rec.input(1, 17, 0, 21)
        self.rec.disconnect(1)
        self.rec.connect(1)
        self.rec.input(1, 0x1c, 0, 22)
        self.rec.input(1, 0x1c, 1, 42)
        self.rec.flush()
        summary, doc = self.publish()
        self.assertEqual(summary, (3, 5, 3, 0))
        self.assertEqual(doc["windows_usb"]["count"], 3)
        self.assertEqual(doc["presses"][37], [1, 0])
        self.assertEqual(doc["position_counts"]["0"], {"L0": 2})
        self.assertEqual(doc["transitions"][0][1], 2)
        self.assertEqual(sum(map(sum, doc["transitions"])), 2)
        self.assertEqual(doc["timing"]["hold"][37][1], 1)
        self.assertEqual(doc["timing"]["pairs"][0]["overlap"][1][1], 1)
        self.assertEqual(len(doc["events"]), 2)

    def test_switches_while_both_interfaces_stay_present(self):
        self.rec.connect(2, "ble")
        for index, (handle, key) in enumerate([(2, 16), (2, 17), (1, 16), (2, 17)]):
            self.rec.input(handle, key, 0, index * 30)
            self.rec.input(handle, key, 1, index * 30 + 10)
        self.rec.flush()
        summary, doc = self.publish()
        self.assertEqual(summary, (3, 4, 3, 0))
        self.assertEqual(doc["windows_usb"]["by_transport"], {"usb": 1, "ble": 3})
        self.assertEqual(doc["windows_usb"]["latest_transport"], "ble")
        self.assertEqual(doc["transitions"][0][1], 1)
        self.assertEqual(sum(map(sum, doc["transitions"])), 1)
        self.assertEqual(sum(map(sum, doc["timing"]["same_key"])), 0)
        self.assertEqual(sum(map(sum, doc["timing"]["hold"])), 4)
        self.assertEqual(len(list((self.root / "captures").glob("ble-*.json"))), 2)
        self.assertEqual(self.publish(), (summary, doc))

    def test_late_release_does_not_split_new_endpoint(self):
        self.rec.connect(2, "ble")
        self.rec.input(1, 16, 0, 1)
        self.rec.input(2, 17, 0, 10)
        self.rec.input(1, 16, 1, 15)
        self.rec.input(2, 17, 1, 30)
        self.rec.flush()
        summary, doc = self.publish()
        self.assertEqual(summary, (2, 2, 2, 0))
        self.assertEqual(doc["timing"]["hold"][1][1], 1)
        self.assertEqual(doc["windows_usb"]["latest_transport"], "ble")

    def test_export_and_upgrade_usb_only_database(self):
        self.rec.input(1, 16, 0, 0)
        self.rec.flush()
        self.publish()
        with sqlite3.connect(self.db) as db:
            db.execute("ALTER TABLE windows_sessions RENAME TO newer")
            db.execute("CREATE TABLE windows_sessions AS SELECT id, started_at, revision, stats FROM newer")
            db.execute("DROP TABLE newer")
        db.close()
        out = self.root / "old.json"
        recorder.export_dashboard(self.db, out)
        old = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(old["windows_usb"]["by_transport"], {"usb": 1, "ble": 0})
        self.rec.input(1, 17, 0, 10)
        self.rec.connect(2, "ble")
        self.rec.input(2, 16, 0, 20)
        self.rec.flush()
        self.assertEqual(self.publish()[1]["windows_usb"]["by_transport"], {"usb": 2, "ble": 1})

    def test_revisions_duplicates_and_stale_sync(self):
        self.rec.input(1, 16, 0, 10)
        self.rec.flush()
        path, = (self.root / "captures").glob("*.json")
        old = path.read_bytes()
        self.publish()
        self.rec.input(1, 17, 0, 20)
        self.rec.flush()
        copy = path.with_name("OneDrive old.json")
        copy.write_bytes(old)
        shutil.copyfile(path, path.with_name("latest.json"))
        self.assertEqual(self.publish()[0], (1, 2, 1, 0))
        before = self.db.read_bytes()
        path.write_bytes(old)
        path.with_name("latest.json").write_bytes(old)
        with self.assertRaisesRegex(ValueError, "missing or changed"):
            self.publish()
        self.assertEqual(before, self.db.read_bytes())

    def test_retry_and_no_raw_event_log(self):
        self.rec.tick(0)
        self.assertFalse((self.root / "captures").exists())
        for i in range(52):
            self.rec.input(1, 16 if i < 2 else 17, 0, i * 10)
            self.rec.input(1, 16 if i < 2 else 17, 1, i * 10 + 1)
        with patch.object(recorder, "atomic_output", side_effect=OSError("busy")), patch("sys.stderr", StringIO()):
            self.rec.disconnect(1)
        self.assertTrue(self.rec.pending)
        self.rec.flush()
        path, = (self.root / "captures").glob("*.json")
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertNotIn("events", payload["stats"])
        self.assertEqual(payload["stats"]["recent"][:2], [0, 50])
        self.assertEqual(self.publish()[1]["events"], [])
        payload["stats"]["hold"][1][0] = -1
        path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "invalid Windows"):
            self.publish()

"""Desktop storage tests use synthetic reports and independent temporary folders."""
from contextlib import redirect_stdout
from datetime import date, timedelta
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "tools"), str(root / "desktop")]
from aroundforty_profile import DEFAULT
from keyboard_profile import Key, Profile
from library_store import Library, paths
from record_recent import Recorder, save_capture
from windows_usb import keyboard_instance, identify


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        quiet = redirect_stdout(StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.base = Path(self.temp.name)
        self.share = self.base / "共有 フォルダ"
        self.share.mkdir()

    def library(self, name="pc1", shared=True, profile=DEFAULT):
        local, dest = paths(self.base / name, self.share if shared else None, profile)
        db = Library(local, dest, profile)
        self.addCleanup(db.db.close)
        return db

    def record(self, lib, device="usb"):
        rec = Recorder(lib.root, 2, profile=lib.profile)
        rec.connect(1, device)
        rec.input(1, 16, 0, 0)
        rec.input(1, 16, 1, 15)
        rec.flush()
        self.assertFalse(lib.collect())
        return rec

    def test_local_only_stays_local_and_switching_does_not_copy(self):
        db = self.library(shared=False)
        self.record(db)
        self.assertEqual(db.summary()["counts"]["usb"], 1)
        self.assertEqual(db.sync(), [])
        db.db.close()
        other = self.library()
        self.assertNotEqual(other.root, db.root)
        self.assertEqual(other.collect(), [])
        self.assertEqual(other.sync(), [])
        self.assertFalse(list(self.share.rglob("*.json")))
        self.assertEqual(self.library(shared=False).summary()["counts"]["usb"], 1)

    def test_replication_revisions_duplicate_files_and_pc_filters(self):
        a, b = self.library(), self.library("pc2")
        rec = self.record(a)
        self.assertEqual(a.sync(), [])
        self.record(b, "ble")
        self.assertEqual(b.sync(), [])
        rec.input(1, 17, 0, 30)
        rec.flush()
        self.assertEqual(a.collect(), [])
        self.assertEqual(a.sync(), [])
        src, = (self.share / "captures").glob("usb-*.json")
        shutil.copyfile(src, src.with_name("copy.json"))
        for lib in (a,b):
            self.assertEqual(lib.sync(), [])
            self.assertEqual(lib.summary()["counts"], {"usb": 2, "ble": 1})
            self.assertEqual(lib.summary(1, "usb")["stats"]["transitions"][0][1], 1)
            self.assertEqual(lib.summary(1, "ble")["counts"], {"ble": 1})
        self.assertEqual(a.summary(source="local")["counts"], {"usb": 2})
        self.assertEqual(b.summary(source="local")["counts"], {"ble": 1})

    def test_offline_outbox_survives_restart(self):
        db = self.library()
        self.share.rmdir()
        self.record(db, "ble")
        self.assertTrue(db.sync())
        self.assertEqual(db.summary()["pending"], 1)
        db.db.close()
        self.share.mkdir()
        db = self.library()
        self.assertEqual(db.sync(), [])
        self.assertEqual(db.summary()["pending"], 0)
        self.assertEqual(len(list(self.share.rglob("ble-*.json"))), 1)

    def test_legacy_overlap_and_bad_files_do_not_block_new_records(self):
        for first in [1, 2]:
            save_capture(self.share, dict(protocol="zmk-analytics-poc", version=3, kind="recent",
                        positions=42, capacity=1024, count=2, next_sequence=first+1,
                        events=[[i, i*12, i, 1] for i in (first, first+1)], layers=[0, 0]))
        (self.share / "captures" / "bad.json").write_text("invalid", encoding="utf-8")
        db = self.library()
        self.record(db)
        self.assertEqual(len(db.sync()), 1)
        self.assertEqual(db.summary()["counts"], {"legacy": 3, "usb": 1})
        self.assertEqual(sum(map(sum, db.summary()["stats"]["transitions"])), 2)
        self.assertTrue(list(self.share.rglob("usb-*.json")))

    def test_period_filter_uses_local_session_day(self):
        lib = self.library()
        self.record(lib)
        earlier = date.today()-timedelta(days=4)
        with lib.db:
            lib.db.execute("UPDATE windows_sessions SET started_at=?", (str(earlier)+"T12:00:00",))
        self.assertEqual(lib.summary(1)["counts"]["usb"],0)
        self.assertEqual(lib.summary(7)["daily"][earlier],1)

    def test_profile_isolation_and_nonstandard_layer_numbers(self):
        tiny = Profile("test-2", "Two keys", "Other", "00AB", "0012",
                       (Key("A","1",0,0,False),Key("B","2",1,0,True)),
                       {7:"Test"}, {16:(1,7),17:(0,7)}, {}, (0,1))
        path = r"\\?\HID#VID_00AB&PID_0012&MI_02&Col01#test#{guid}"
        instance = keyboard_instance(path, tiny)
        self.assertIsNone(keyboard_instance(path))
        self.assertEqual(identify(instance,r"USB\VID_00AB&PID_0012&MI_02\test","Other",profile=tiny), "usb")
        lib = self.library(profile=tiny)
        self.assertNotEqual(self.library().root,lib.root)
        self.record(lib)
        self.assertEqual(lib.summary()["layers"],{7:[0,1]})
        self.assertEqual(len(lib.summary()["stats"]["transitions"]),2)
        self.assertFalse(lib.sync())
        self.assertNotEqual(lib.shared, self.share)
        self.assertTrue(list(lib.shared.rglob("usb-*.json")))
        self.assertFalse((self.share / "captures").exists())
        self.assertEqual(DEFAULT.size,42)

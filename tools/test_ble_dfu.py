"""Exercise the command without contacting GitHub or a keyboard."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import ble_dfu as dfu


class FirmwareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = patch.object(dfu, "ROOT", Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)

    def test_wait_for_correct_run(self):
        pushed = dict(id=123, head_branch="dev", head_sha="abc", status="queued",
                      path=".github/workflows/build.yml", run_attempt=1, html_url="test")
        runs = [dict(pushed, path=".github/workflows/analytics.yml", id=1),
                dict(pushed, head_branch="other", id=2), dict(pushed, head_sha="bad", id=3),
                pushed]

        def command(args, check):
            self.assertTrue(check)
            self.assertEqual(args[3], "123")
            if args[2] == "download":
                Path(args[-1]).mkdir()

        with patch.object(dfu.subprocess, "check_output", return_value=json.dumps({"workflow_runs": runs})), \
                patch.object(dfu.subprocess, "run", side_effect=command) as run:
            path = dfu.fetch("abc", "dev")
            self.assertTrue(path.is_dir())
            self.assertEqual([c.args[0][2] for c in run.call_args_list], ["watch", "download"])
            self.assertIn("--exit-status", run.call_args_list[0].args[0])

    def test_failed_build_stops(self):
        failed = dict(id=1, path=".github/workflows/build.yml", head_branch="dev",
                      head_sha="abc", status="completed", conclusion="failure", html_url="test")
        with patch.object(dfu.subprocess, "check_output", return_value=json.dumps({"workflow_runs": [failed]})), \
                patch.object(dfu.subprocess, "run") as run, self.assertRaises(SystemExit):
            self.addCleanup(run.assert_not_called)
            dfu.fetch("abc", "dev")

    def test_wrong_side_zip(self):
        app = dict(bin_file="AroundForty-RB_R.bin", dat_file="AroundForty-RB_R.dat")
        lib = Mock()
        lib.NordicLegacyDFU.return_value.manifest = {"manifest": {"application": app, "dfu_version": 0.5}}
        with self.assertRaises(SystemExit):
            dfu.package(lib, dfu.ROOT, "L")


class DeviceTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_before_writing(self):
        candidate = {"aa": object()}
        cases = [
            ([candidate], {}),
            ([{}, {"aa": object(), "bb": object()}], {}),
            ([{}, candidate], {"R": "aa"}),
            ([{}, candidate], {"L": "bb"}),
            ([{}] * 25, {}),
        ]
        for scans, saved in cases:
            updater = AsyncMock()
            with patch.object(dfu, "scan", side_effect=scans), self.assertRaises(SystemExit):
                await dfu.update(None, updater, "L", saved)
            updater.perform_update.assert_not_awaited()

    async def test_new_device_and_record(self):
        device = SimpleNamespace(address="aa", name="AdaDFU")
        unknown = SimpleNamespace(address="bb", name=None)
        adv = SimpleNamespace(local_name=None)
        lib = Mock()
        lib.BleakScanner.discover = AsyncMock(side_effect=[
            {"bb": (unknown, adv)}, {"aa": (device, adv), "bb": (unknown, adv)}])
        updater = AsyncMock()
        with tempfile.TemporaryDirectory() as tmp, patch.object(dfu, "ROOT", Path(tmp)):
            await dfu.update(lib, updater, "L", {})
            updater.perform_update.assert_awaited_once_with(device)
            self.assertEqual(json.loads((dfu.ROOT / "addresses.json").read_text()), {"L": "aa"})

    async def test_transfer_failure_does_not_register(self):
        updater = AsyncMock()
        updater.perform_update.side_effect = RuntimeError("connection lost")
        saved = {}
        with patch.object(dfu, "scan", side_effect=[{}, {"aa": object()}]), self.assertRaises(SystemExit):
            await dfu.update(None, updater, "L", saved)
        self.assertFalse(saved)

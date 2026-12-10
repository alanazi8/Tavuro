"""Logs and the freeze recorder: a freeze is written down with where the window was stuck, and no login is ever
written. Run: python -m unittest discover tests"""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streampilot import diagnostics  # noqa: E402


class NoLoginsInLogs(unittest.TestCase):
    def test_addresses_are_cut_to_their_server(self):
        line = diagnostics.redact("Opening http://prov.example:8080/movie/me/s3cret/123.mkv and "
                                  "https://x.test/get.php?username=me&password=s3cret done")
        self.assertNotIn("s3cret", line)
        self.assertNotIn("/movie/me", line)
        self.assertIn("http://prov.example:8080/…", line)
        self.assertIn("done", line)
        self.assertEqual(diagnostics.redact("password=abc user=bob"), "password=… user=…")


class FreezeRecorder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        patches = [mock.patch.object(diagnostics, "FREEZE_SECONDS", 2), mock.patch.object(diagnostics, "_folder", None),
                   mock.patch.object(diagnostics, "_freeze_file", None), mock.patch.object(diagnostics, "_crash_file", None)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: [h.close() for h in list(diagnostics.log.handlers)])
        self.addCleanup(lambda: [diagnostics.log.removeHandler(h) for h in list(diagnostics.log.handlers)])
        self.addCleanup(lambda: diagnostics._freeze_file and diagnostics._freeze_file.close())
        self.addCleanup(lambda: diagnostics._crash_file and diagnostics._crash_file.close())
        self.addCleanup(lambda: (diagnostics.faulthandler.disable(), diagnostics.faulthandler.enable()))
        diagnostics.setup(self.folder, "test")

    def a_stuck_window(self, seconds):
        time.sleep(seconds)  # stands in for the window waiting on something that doesn't answer

    def test_a_freeze_is_written_down_with_where_it_was_stuck(self):
        diagnostics.mpv_log("v", "cplayer", "Opening http://prov.example/series/me/s3cret/9.mkv")
        diagnostics.log.info("Open episode: Monster S01E12")
        dog = diagnostics.start_watchdog("test", lambda: {"Playing": "episode: Monster S01E12"})
        self.addCleanup(dog.stop)
        dog.beat()
        self.a_stuck_window(5)
        dog.beat()  # the window answers again
        time.sleep(0.2)
        report = Path(self.folder, "logs", "freeze.log").read_text(encoding="utf-8")
        self.assertIn("hasn't answered", report)
        self.assertIn("a_stuck_window", report)  # the stuck place, from the main thread's stack
        self.assertIn("Playing: episode: Monster S01E12", report)
        self.assertIn("Open episode: Monster S01E12", report)
        self.assertIn("http://prov.example/…", report)
        self.assertNotIn("s3cret", report)
        log = Path(self.folder, "logs", "streampilot.log").read_text(encoding="utf-8")
        self.assertIn("answered again", log)


if __name__ == "__main__":
    unittest.main()

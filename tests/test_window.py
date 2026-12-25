"""The whole main window, started by tools/ui_shots.py with an invented library and a stand-in for mpv."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtGui import QImage


class MainWindow(unittest.TestCase):
    def shots(self, size, only, *more):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            env = dict(os.environ, PYTHONUTF8="1", TEMP=folder, TMP=folder, TMPDIR=folder)
            run = subprocess.run([sys.executable, str(ROOT / "tools" / "ui_shots.py"), folder, "--size", size, "--only",
                                  only, *more], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 timeout=90, env=env)
            self.assertEqual(run.returncode, 0, run.stdout[-1500:] + run.stderr[-3000:])
            self.assertNotIn("Traceback", run.stderr)
            return {name: QImage(str(Path(folder) / f"{name}.png")).width() for name in only.split(",")}

    def test_fits_a_small_laptop(self):
        self.assertEqual(self.shots("1280x720", "live,guide,movies"), dict.fromkeys(("live", "guide", "movies"), 1280))

    def test_fits_a_small_laptop_in_arabic(self):
        self.assertEqual(self.shots("1280x720", "live,search", "--lang", "ar"), {"live": 1280, "search": 1280})

    def test_no_painted_text_is_cut_off(self):
        self.shots("1280x720", "live,guide,watching-movies,watching-series", "--find-cut")

    def test_no_painted_text_is_cut_off_in_arabic(self):
        self.shots("1280x720", "live,guide,watching-movies,watching-series", "--find-cut", "--lang", "ar")

    def test_no_painted_text_is_cut_off_in_arabic_left_to_right(self):
        self.shots("1280x720", "live,guide,watching-movies,watching-series", "--find-cut", "--lang", "ar", "--ltr")

    def check(self, name):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            env = dict(os.environ, PYTHONUTF8="1", TEMP=folder, TMP=folder, TMPDIR=folder)
            run = subprocess.run([sys.executable, str(ROOT / "tests" / f"{name}.py")], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", timeout=90, env=env)
        self.assertIn("all good", run.stdout, run.stderr[-3000:])

    def test_settings_ask_for_the_restart_on_top(self):
        self.check("restart_check")

    def test_settings_change_only_what_they_are_about(self):
        self.check("settings_check")

    def test_the_search_above_the_categories(self):
        self.check("categories_check")

    def test_tabs_can_be_hidden(self):
        self.check("tabs_check")


if __name__ == "__main__":
    unittest.main()

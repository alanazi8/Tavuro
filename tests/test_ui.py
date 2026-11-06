"""Widgets that were broken once, driven the way a person drives them. Run: python -m unittest discover tests"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):  # headless Qt on Windows has no fonts of its own
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest import mock  # noqa: E402

from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton  # noqa: E402

from streampilot import db  # noqa: E402
from streampilot.settings import DEFAULTS, SettingsDialog  # noqa: E402
from streampilot.ui import DayBar, SourceForm  # noqa: E402
from streampilot.vod import Transport  # noqa: E402

app = QApplication.instance() or QApplication([])


def click(button):
    button.show()
    QTest.mouseClick(button, Qt.LeftButton)
    app.processEvents()


class ClearGuideButton(unittest.TestCase):
    def test_a_click_reaches_the_app(self):
        dialog = SettingsDialog(dict(DEFAULTS))
        clicks = []
        dialog.clearGuide.connect(lambda: clicks.append(1))
        dialog.show()
        click(next(b for b in dialog.findChildren(QPushButton) if "Clear" in b.text()))
        self.assertEqual(clicks, [1])


class EditPlaylist(unittest.TestCase):
    SAVED = {"name": "Mine", "kind": "xtream", "url": "http://host:8080", "username": "me", "password": "secret",
             "epg_url": "", "user_agent": "Agent/1"}

    def test_the_form_starts_with_the_saved_values_and_hides_the_password(self):
        form = SourceForm("xtream", None, self.SAVED)
        self.assertEqual(form.windowTitle(), "Edit Xtream Codes account")
        self.assertEqual(form.values(), {k: v for k, v in self.SAVED.items()})
        self.assertEqual(form.password.echoMode(), QLineEdit.Password)
        form.show()
        click(next(b for b in form.findChildren(QPushButton) if b.text() == "Show"))
        self.assertEqual(form.password.echoMode(), QLineEdit.Normal)

    def test_m3u_form_too(self):
        saved = dict(self.SAVED, kind="m3u", url="D:/lists/mine.m3u", username="", password="")
        self.assertEqual(SourceForm("m3u", None, saved).values()["url"], "D:/lists/mine.m3u")

    def test_saving_says_whether_the_playlist_must_load_again(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
                mock.patch.object(db, "DB_PATH", Path(folder) / "library.db"):
            lib = db.Library()
            sid = lib.add_source(**{k: v for k, v in self.SAVED.items()})
            self.assertFalse(lib.update_source(sid, **dict(self.SAVED, name="Renamed")))
            self.assertEqual(lib.source(sid)["name"], "Renamed")
            self.assertTrue(lib.update_source(sid, **dict(self.SAVED, password="new")))
            self.assertEqual(lib.source(sid)["password"], "new")
            lib.conn.close()


class Badges(unittest.TestCase):
    def test_old_badges_leave_at_once(self):
        """Not only once Qt gets round to deleting them: a busy event loop must not pile them up."""
        bar = Transport()
        for badges in (["4K", "50 FPS"], ["FHD", "25 FPS"], ["SD"]):
            bar.set_badges(badges)
        self.assertEqual(bar.badge_row.count(), 1)
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


class Days(unittest.TestCase):
    def test_buttons_stop_at_the_stored_days(self):
        bar = DayBar()
        bar.set_range(-2, 1)
        click(bar.earlier)
        click(bar.earlier)
        self.assertEqual(bar.day, -2)
        self.assertFalse(bar.earlier.isEnabled())
        click(bar.today)
        self.assertEqual(bar.day, 0)
        click(bar.later)
        self.assertFalse(bar.later.isEnabled())

    def test_a_channel_with_fewer_days_moves_into_them(self):
        bar = DayBar()
        bar.set_range(-5, 0)
        bar.show_day(-5)
        bar.set_range(-1, 0)
        self.assertEqual(bar.day, -1)


if __name__ == "__main__":
    unittest.main()

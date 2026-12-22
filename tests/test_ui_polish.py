import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QObject, QSettings, QSize, Signal
from PySide6.QtGui import QFontInfo, QStandardItemModel
from PySide6.QtWidgets import QApplication

from streampilot import banner, db, icons
from streampilot.common import THEME
from streampilot.settings import DEFAULTS, SettingsDialog, load_prefs
from streampilot.ui import CARD_ROLE, HintListView, SourcesDialog, WelcomePage, idle_card
from streampilot.vod import placeholder_pixmap

app = QApplication.instance() or QApplication([])
NAMES = ["live", "guide", "movie", "series", "search", "refresh", "catchup", "playlists", "settings", "help", "star",
         "star_outline", "recent", "all", "continue", "play", "lock", "unlock", "bell", "moon", "plus", "info", "stop",
         "fullscreen", "folder"]


class Icons(unittest.TestCase):
    def test_every_icon_draws_something(self):
        for name in NAMES:
            image = icons.pixmap(name, 24, "#ffffff").toImage()
            painted = sum(image.pixelColor(x, y).alpha() > 0 for x in range(0, image.width(), 4)
                          for y in range(0, image.height(), 4))
            self.assertGreater(painted, 5, name)

    def test_unknown_names_are_a_mistake(self):
        with self.assertRaises(KeyError):
            icons.pixmap("nope", 16)

    def test_icons_are_cached_until_the_theme_changes(self):
        self.assertIs(icons.icon("star"), icons.icon("star"))
        first = icons.icon("star")
        icons.clear_cache()
        self.assertIsNot(first, icons.icon("star"))


class EmptyStates(unittest.TestCase):
    def test_hint_shows_only_when_empty(self):
        view = HintListView()
        model = QStandardItemModel()
        view.setModel(model)
        view.set_hint("star", "No favorites yet", "Press Ctrl+D")
        view.resize(400, 300)
        view.grab()
        self.assertEqual(view.hint_title, "No favorites yet")

    def test_welcome_buttons_ask_for_the_right_kind(self):
        page = WelcomePage()
        asked = []
        page.addRequested.connect(asked.append)
        page.xtream.click()
        page.m3u.click()
        self.assertEqual(asked, ["xtream", "m3u"])

    def test_idle_card_scales_with_the_player(self):
        self.assertLess(idle_card(640, 360).width(), idle_card(1920, 1080).width())

    def test_placeholder_poster(self):
        self.assertEqual(placeholder_pixmap(QSize(150, 225), "Up", db.MOVIE).size(), QSize(150, 225))


class FakeVideo(QObject):
    osdResized = Signal()
    streamInfo = Signal(dict)
    tracksChanged = Signal()
    stream_info = {}

    def osd_size(self):
        return 10, 10

    def remove_overlay(self, _id):
        pass

    def lift_subtitles(self, _fraction):
        pass


class BannerTiming(unittest.TestCase):
    def banner(self, seconds, data=None):
        b = banner.Banner(FakeVideo(), None, lambda: data if data is not None else {"live": True})
        b.enabled = True
        b.hide_after_ms = seconds * 1000
        return b

    def test_instant_hides_soon_after_the_mouse_stops(self):
        b = self.banner(0)
        b.poke()
        self.assertTrue(b.visible)
        self.assertEqual(b._hide_timer.interval(), banner.MOUSE_GRACE_MS)

    def test_instant_still_leaves_time_to_read_after_a_channel_change(self):
        b = self.banner(0)
        b.show()
        self.assertEqual(b._hide_timer.interval(), banner.READ_MS)

    def test_a_set_delay_is_kept_for_mouse_and_keys(self):
        b = self.banner(2)
        b.show()
        self.assertEqual(b._hide_timer.interval(), 2000)
        b.poke()
        self.assertEqual(b._hide_timer.interval(), 2000)

    def test_not_hidden_while_in_use_or_paused(self):
        b = self.banner(0)
        b.show()
        b.keep_up = lambda: True
        b.hide()
        self.assertTrue(b.visible)
        b.keep_up = lambda: False
        b.hide()
        self.assertFalse(b.visible)
        paused = self.banner(0, {"live": False, "paused": True})
        paused.show()
        paused.hide()
        self.assertTrue(paused.visible)

    def test_settings_offer_instant_and_short_delays(self):
        dialog = SettingsDialog(dict(DEFAULTS))
        box = dialog.combos["banner_secs"]
        self.assertEqual([box.itemData(i) for i in range(4)], [0, 1, 2, 3])
        self.assertIn("Instantly", box.itemText(0))
        self.assertEqual(box.currentData(), 3)


class TextSize(unittest.TestCase):
    def prefs(self, **saved):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            settings = QSettings(str(Path(folder) / "s.ini"), QSettings.IniFormat)
            for key, value in saved.items():
                settings.setValue(f"prefs/{key}", value)
            first = load_prefs(settings)["text_scale"]
            self.assertEqual(load_prefs(settings)["text_scale"], first)  # converted once, not every time
            self.assertFalse(settings.contains("prefs/text_size"))
            return first

    def test_sizes_saved_before_the_new_100_percent_look_the_same(self):
        self.assertEqual([self.prefs(text_size=n) for n in (85, 100, 115, 130, 150)], [85, 100, 100, 115, 130])
        self.assertEqual(self.prefs(), 100)
        self.assertEqual(self.prefs(text_scale=130), 130)

    def test_an_older_backup_brings_its_size_along(self):
        self.assertEqual(self.prefs(text_scale=85, text_size=130), 115)

    def test_body_text_at_100_percent(self):
        THEME.apply()
        self.assertAlmostEqual(QFontInfo(THEME.font(10)).pointSizeF(), 11.5, delta=0.3)


class Dialogs(unittest.TestCase):
    def test_help_finds_shortcuts(self):
        from streampilot.help import HelpDialog
        dialog = HelpDialog()
        dialog.show()
        dialog.filter.setText("subtitle")
        shown = [card for card in dialog.cards if card.isVisible()]
        self.assertEqual(len(shown), 1)
        self.assertFalse(dialog.nothing.isVisible())
        dialog.filter.setText("no such thing at all")
        self.assertTrue(dialog.nothing.isVisible())
        dialog.filter.clear()
        self.assertTrue(all(card.isVisible() for card in dialog.cards))

    def test_settings_pages_are_all_reachable(self):
        dialog = SettingsDialog(dict(DEFAULTS))
        self.assertEqual(dialog.tabs.count(), 10)
        dialog.tabs.show_page("Video")
        self.assertEqual(dialog.tabs.pages.currentIndex(), 3)
        dialog.tabs.show_page("Parental control")
        self.assertEqual(dialog.tabs.pages.currentIndex(), 7)
        dialog.tabs.show_page("Recording")
        self.assertEqual(dialog.tabs.pages.currentIndex(), 8)
        dialog.tabs.show_page("Backup")
        self.assertEqual(dialog.tabs.pages.currentIndex(), 9)

    def test_playlist_cards(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
                mock.patch.object(db, "DB_PATH", Path(folder) / "library.db"):
            lib = db.Library()
            dialog = SourcesDialog(lib)
            self.assertTrue(dialog.empty.isVisibleTo(dialog))
            self.assertFalse(dialog.edit_button.isEnabled())
            lib.add_source("Mine", "xtream", "http://h", "me", "pw")
            lib.set_account(1, '{"expires": 1, "max_connections": 2}')
            dialog._reload()
            card = dialog.list.item(0).data(CARD_ROLE)
            self.assertEqual(card["name"], "Mine")
            self.assertIn("expired", card["account"])
            self.assertTrue(dialog.edit_button.isEnabled())
            dialog.resize(700, 400)
            dialog.grab()
            lib.conn.close()


if __name__ == "__main__":
    unittest.main()

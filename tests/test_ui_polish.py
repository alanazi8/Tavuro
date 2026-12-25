import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
if sys.platform == "darwin":
    os.environ.setdefault("QT_FONT_DPI", "72")  # a Mac's text size; without a screen Qt takes Windows' 96
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QObject, QSettings, QSize, Signal
from PySide6.QtGui import QFont, QFontDatabase, QFontInfo, QFontMetrics, QStandardItemModel
from PySide6.QtWidgets import QApplication, QWidget

from tavuro import banner, db, icons
from tavuro.common import TEXT_SIZES, THEME
from tavuro.settings import DEFAULTS, SettingsDialog, load_prefs
from tavuro.ui import CARD_ROLE, HintListView, SourcesDialog, WelcomePage, idle_card
from tavuro.vod import fit_facts, placeholder_pixmap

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

    def test_welcome_text_never_holds_the_window_open(self):
        page = WelcomePage()
        page.resize(900, 300)
        page.show()
        QApplication.processEvents()
        self.assertLess(page.minimumSizeHint().height(), 300)
        self.assertGreater(page.scroll.verticalScrollBar().maximum(), 0)
        page.hide()

    def test_idle_card_scales_with_the_player(self):
        self.assertLess(idle_card(640, 360).width(), idle_card(1920, 1080).width())

    def test_placeholder_poster(self):
        self.assertEqual(placeholder_pixmap(QSize(150, 225), "Up", db.MOVIE).size(), QSize(150, 225))


class Cards(unittest.TestCase):
    def test_nothing_in_a_card_is_cut_off(self):
        from buttons import cut_off
        from tavuro import updates
        from tavuro.ui import ReminderToast
        self.addCleanup(THEME.apply)
        self.addCleanup(app.setStyleSheet, app.styleSheet())
        info = {"version": "9.9.9", "size": 69_000_000, "sha256": ""}
        for size in TEXT_SIZES:
            THEME.apply(text_size=size)
            app.setStyleSheet(THEME.stylesheet())
            window = QWidget()
            window.resize(1280, 900)
            window.show()
            card, reminder = updates.UpdateCard(window), ReminderToast()

            def check(name, part):
                app.processEvents()
                self.assertEqual(cut_off(part), [], f"{name}, {size}%")

            for _again in range(2):  # the same card changes while it's open
                for installed in (True, False):
                    with mock.patch.object(updates, "can_install", return_value=installed):
                        card.show_found(info)
                    check("found", card)
                card.show_progress(40)
                check("downloading", card)
                card.show_ready(None, info)
                check("ready", card)
                card.show_failed("no internet connection")
                check("failed", card)
            reminder.show_reminder("Tennis Masters Final, with a title long enough for two lines", "Atlas Sports 1",
                                   window.screen().availableGeometry())
            check("reminder", reminder)
            image = reminder.grab().toImage()
            self.assertEqual(image.pixelColor(image.width() // 2, 6).name(), THEME.colors["input"])
            reminder.hide()
            window.close()


class Fonts(unittest.TestCase):
    def test_english_keeps_its_fonts(self):
        from tavuro import fonts
        for kind, names in fonts.FAMILIES.items():
            installed = [f for f in names if QFontDatabase.hasFamily(f)]
            self.assertEqual([f for f in fonts.families(kind) if f in installed], installed, kind)


class PosterFacts(unittest.TestCase):
    FACTS = ["2026", "★ 7.0", "IMDb 8.4"]

    def test_ratings_are_never_cut_short(self):
        self.addCleanup(THEME.apply)
        for size in TEXT_SIZES:
            THEME.apply(text_size=size)
            fm = QFontMetrics(THEME.font(8.5, QFont.Normal, "num"))
            text = fit_facts(fm, self.FACTS, THEME.poster.width())
            self.assertIn("★ 7.0", text)
            self.assertIn("IMDb 8.4", text)
            self.assertLessEqual(fm.horizontalAdvance(text), THEME.poster.width())

    def test_room_enough_keeps_everything(self):
        fm = QFontMetrics(THEME.font(8.5, QFont.Normal, "num"))
        self.assertEqual(fit_facts(fm, self.FACTS, 1000), "2026   ·   ★ 7.0   ·   IMDb 8.4")
        self.assertEqual(fit_facts(fm, [], 100), "")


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
        # The nearest size in whole pixels, and a pixel is a whole point on a Mac.
        self.assertAlmostEqual(QFontInfo(THEME.font(10)).pointSizeF(), 11.5,
                               delta=0.5 if sys.platform == "darwin" else 0.3)


class Dialogs(unittest.TestCase):
    def test_help_finds_shortcuts(self):
        from tavuro.help import HelpDialog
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

    def test_the_legal_notice_is_on_the_first_screen_and_in_help(self):
        from tavuro import help as help_page
        self.assertIn(help_page.NOTICE, WelcomePage().note.text())
        self.assertIn(help_page.PERSONAL, WelcomePage().note.text())
        with mock.patch.object(help_page.QMessageBox, "information") as shown:
            help_page.HelpDialog().show_notice()
        self.assertIn(help_page.NOTICE, shown.call_args.args[2])
        self.assertIn(help_page.PERSONAL, shown.call_args.args[2])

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

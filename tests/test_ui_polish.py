"""The look: icons, empty states, the welcome page and the Playlists cards. Run: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):  # headless Qt on Windows has no fonts of its own
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QStandardItemModel  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from streampilot import db, icons  # noqa: E402
from streampilot.settings import DEFAULTS, SettingsDialog  # noqa: E402
from streampilot.ui import CARD_ROLE, HintListView, SourcesDialog, WelcomePage, idle_card  # noqa: E402
from streampilot.vod import placeholder_pixmap  # noqa: E402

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
        view.grab()  # paints without errors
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
        self.assertEqual(dialog.tabs.count(), 7)
        dialog.tabs.show_page("Parental control")
        self.assertEqual(dialog.tabs.pages.currentIndex(), 6)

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

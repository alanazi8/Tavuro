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

from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QToolButton  # noqa: E402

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
        eye = form.findChild(QToolButton, "ShowPassword")
        click(eye)
        self.assertEqual(form.password.echoMode(), QLineEdit.Normal)
        self.assertEqual(eye.toolTip(), "Hide the password")
        click(eye)
        self.assertEqual(form.password.echoMode(), QLineEdit.Password)

    def test_backup_password_eye_shows_both_boxes(self):
        from streampilot.ui import BackupPasswordDialog
        dialog = BackupPasswordDialog(None, saving=True)
        dialog.show()
        first, second = dialog.findChildren(QToolButton, "ShowPassword")
        click(second)
        self.assertEqual(dialog.password.echoMode(), QLineEdit.Normal)
        self.assertEqual(dialog.again.echoMode(), QLineEdit.Normal)
        self.assertTrue(first.isChecked())
        click(first)
        self.assertEqual(dialog.again.echoMode(), QLineEdit.Password)
        dialog.close()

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


class TransportFitsNarrowColumns(unittest.TestCase):
    """The control bar gives way when the player column is narrow, so the panel dividers can move freely."""

    def bar(self, width):
        bar = Transport()
        bar.set_badges(["4K", "23.98 FPS", "5.1"])
        bar.set_tracks("English", 2, "English", 3)
        bar.resize(width, 80)
        bar.show()
        app.processEvents()
        self.addCleanup(self.close, bar)
        return bar

    @staticmethod
    def close(bar):  # gone now, not when Python shuts down
        bar.hide()
        bar.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_wide_shows_everything(self):
        bar = self.bar(1600)
        self.assertTrue(bar.badge_box.isVisible() and not bar.badge_box.compact)
        self.assertIn("English", bar.audio_button.text())

    def test_narrow_gives_way_and_still_fits(self):
        bar = self.bar(560)
        self.assertTrue(bar.badge_box.isVisible())  # the stream's chips stay, whatever the width
        self.assertLessEqual(bar.minimumWidth(), 560)
        self.assertLessEqual(bar.layout().minimumSize().width(), 560)
        bar.resize(1600, 80)
        app.processEvents()
        self.assertTrue(bar.badge_box.isVisible() and not bar.badge_box.compact)  # all back
        self.assertGreaterEqual(bar._controls.indexOf(bar.badge_box), 0)

    def test_very_narrow_puts_the_chips_on_a_line_of_their_own(self):
        bar = self.bar(360)
        self.assertTrue(bar.badge_box.isVisible())
        self.assertGreaterEqual(bar.chip_line.indexOf(bar.badge_box), 0)
        self.assertLessEqual(bar.layout().minimumSize().width(), 380)


class SearchSorting(unittest.TestCase):
    """Each Search row has its own order and an arrow that flips it."""

    MOVIES = [
        {"xid": "10", "num": 1, "name": "UFC 333: Volkanovski", "added": 300, "year": "2026", "rating": "8.3",
         "imdb_rating": None, "imdb_votes": None},
        {"xid": "12", "num": 2, "name": "UFC 334: Gane vs. Hokit", "added": 500, "year": "2026", "rating": "7.0",
         "imdb_rating": 7.0, "imdb_votes": 26},
        {"xid": "11", "num": 3, "name": "UFC 289: Rosas", "added": 100, "year": "", "rating": "", "imdb_rating": None,
         "imdb_votes": None},
    ]

    def names(self, rows):
        return [r["name"][:7] for r in rows]

    def test_orders(self):
        from streampilot.search import sort_results
        self.assertEqual(self.names(sort_results(self.MOVIES, db.MOVIE, "added", True)),
                         ["UFC 334", "UFC 333", "UFC 289"])
        self.assertEqual(self.names(sort_results(self.MOVIES, db.MOVIE, "name", False)),
                         ["UFC 289", "UFC 333", "UFC 334"])
        self.assertEqual(self.names(sort_results(self.MOVIES, db.MOVIE, "name", True)),
                         ["UFC 334", "UFC 333", "UFC 289"])
        # Same year: the newer event first. No year: last, whichever way the arrow points.
        self.assertEqual(self.names(sort_results(self.MOVIES, db.MOVIE, "year", True)),
                         ["UFC 334", "UFC 333", "UFC 289"])
        self.assertEqual(self.names(sort_results(self.MOVIES, db.MOVIE, "year", False))[-1], "UFC 289")
        self.assertEqual(self.names(sort_results(self.MOVIES, db.MOVIE, "default", False)),
                         ["UFC 333", "UFC 334", "UFC 289"])

    def test_sort_choice_and_collapse_arrow(self):
        from streampilot.search import SearchPage
        page = SearchPage(LogoStub(), LogoStub())
        self.addCleanup(page.deleteLater)
        page.show()
        page.show_results("ufc", {db.MOVIE: self.MOVIES}, {})
        sort, arrow = page.sort_buttons[db.MOVIE]
        view, model = page.sections[db.MOVIE][2], page.sections[db.MOVIE][3]
        self.assertEqual(self.names(model.rows), ["UFC 334", "UFC 333", "UFC 289"])  # year, newest first
        self.assertIn("newest first", sort.text())
        page._set_sort(db.MOVIE, "year", False)  # the menu's "Oldest first"
        self.assertEqual(self.names(model.rows), ["UFC 333", "UFC 334", "UFC 289"])  # no year: still last
        self.assertEqual(arrow.toolTip(), "Hide these results")
        arrow.click()  # collapse: only the heading stays
        self.assertFalse(view.isVisible())
        self.assertFalse(sort.isVisible())
        self.assertTrue(page.sections[db.MOVIE][1].isVisible())
        self.assertEqual(arrow.toolTip(), "Show these results")
        page.show_results("ufc 3", {db.MOVIE: self.MOVIES}, {})  # stays collapsed for the next search
        self.assertFalse(view.isVisible())
        arrow.click()
        self.assertTrue(view.isVisible())
        page.hide()


class SeekStep(unittest.TestCase):
    def test_settings_offer_the_choices(self):
        from streampilot.settings import SEEK_STEPS
        dialog = SettingsDialog(dict(DEFAULTS))
        box = dialog.combos["seek_step"]
        self.assertEqual([box.itemData(i) for i in range(box.count())], SEEK_STEPS)
        changes = []
        dialog.changed.connect(changes.append)
        box.setCurrentIndex(box.findData(25))
        self.assertEqual(changes[-1]["seek_step"], 25)

    def test_shift_arrows_have_their_own_name(self):
        from PySide6.QtGui import QKeyEvent
        from streampilot.ui import key_name
        shift = QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.ShiftModifier)
        self.assertEqual(key_name(shift), "Shift+RIGHT")
        self.assertEqual(key_name(QKeyEvent(QEvent.KeyPress, Qt.Key_Up, Qt.NoModifier)), "UP")


class SettingsTextWraps(unittest.TestCase):
    def test_a_long_checkbox_wraps_instead_of_widening_the_page(self):
        from streampilot.settings import WrapCheckBox
        box = WrapCheckBox("NVIDIA RTX Video Super Resolution: the graphics card upscales lower-resolution video")
        one_line = box.heightForWidth(4000)
        self.assertGreater(box.heightForWidth(220), one_line)  # narrow: more lines, not more width
        self.assertLess(box.minimumSizeHint().width(), 300)
        toggled = []
        box.toggled.connect(toggled.append)
        box.resize(220, box.heightForWidth(220))
        QTest.mouseClick(box, Qt.LeftButton, pos=box.rect().center())
        self.assertEqual(toggled, [True])  # the text toggles it too


class LongLists(unittest.TestCase):
    def test_a_long_list_reads_pages_as_shown_and_keeps_only_a_few(self):
        from streampilot.common import LazyRows, RowModel
        reads = []

        def fetch(ids):
            reads.append(len(ids))
            return {i: {"id": i, "xid": f"x{i}", "name": f"Film {i}"} for i in ids}

        ids = list(range(10_000))
        rows = LazyRows(ids, [f"x{i}" for i in ids], fetch)
        self.assertEqual((len(rows), reads), (10_000, []))           # nothing read until shown
        self.assertEqual(rows[4321]["name"], "Film 4321")
        self.assertEqual(reads, [LazyRows.PAGE])                       # one page for it
        for i in range(0, 10_000, LazyRows.PAGE):
            rows[i]
        self.assertLessEqual(len(rows._pages), LazyRows.PAGES_KEPT)   # old pages go
        model = RowModel(key="xid")
        model.set_rows(rows)
        before = len(reads)
        self.assertEqual(model.index_of_key("x9999"), 9999)
        self.assertEqual(model.index_of_key("nope"), -1)
        model.set_rows(LazyRows(ids, [f"x{i}" for i in ids], fetch))  # same list again: no reset, no reading
        self.assertEqual(len(reads), before)


class LiveBuffer(unittest.TestCase):
    def test_live_tv_waits_for_the_buffer_and_has_room_for_it(self):
        from streampilot import player
        view = mock.Mock(live_buffer=0)
        self.assertEqual(player.VideoView._live_options(view), {})  # off: as near live as the stream allows
        view.live_buffer = 5
        options = player.VideoView._live_options(view)
        self.assertEqual((options["cache_pause_initial"], options["cache_pause_wait"]), ("yes", "5"))
        view.live_buffer = 60
        self.assertGreaterEqual(int(player.VideoView._live_options(view)["demuxer_max_bytes"][:-3]), 300)

    def test_the_buffering_card_says_how_far_along(self):
        from streampilot import banner
        card = banner.render_buffering(1920, 1080, 3.2, 5.0, live_buffer=True)
        small = banner.render_buffering(640, 360, 3.2, 5.0)
        self.assertFalse(card.isNull())
        self.assertLess(card.width(), 1920 / 2)                 # a card in the middle, not a curtain
        self.assertLessEqual(small.width(), card.width())       # smaller in the small player
        self.assertFalse(banner.render_buffering(800, 450, 9.0, 5.0).isNull())  # more than needed: just full

    def test_settings_offer_off_to_a_minute(self):
        from streampilot.settings import LIVE_BUFFERS
        dialog = SettingsDialog(dict(DEFAULTS))
        box = dialog.combos["live_buffer"]
        self.assertEqual([box.itemData(i) for i in range(box.count())], LIVE_BUFFERS)
        self.assertEqual((LIVE_BUFFERS[0], LIVE_BUFFERS[-1]), (0, 60))
        self.assertEqual(DEFAULTS["live_buffer"], 0)
        self.assertIn("mark_earlier", dialog.combos)


class FontRoles(unittest.TestCase):
    def test_a_bold_only_face_is_kept_for_bold_and_skipped_for_lighter_text(self):
        from streampilot import fonts
        weights = {"Din Only Bold": {"Bold": 700}, "Text Face": {"Regular": 400, "Bold": 700}}
        with mock.patch.object(fonts, "QFontDatabase") as db_:
            db_.hasFamily.side_effect = lambda family: family in weights
            db_.styles.side_effect = lambda family: list(weights[family])
            db_.weight.side_effect = lambda family, style: weights[family][style]
            fonts.resolve.cache_clear()
            try:
                self.assertEqual(fonts.resolve(("Din Only Bold", "Text Face"), 400)[0], ("Text Face",))
                self.assertEqual(fonts.resolve(("Din Only Bold", "Text Face"), 700)[0][0], "Din Only Bold")
            finally:
                fonts.resolve.cache_clear()


class SeriesCards(unittest.TestCase):
    def test_play_sits_on_the_poster_corner_inside_the_card(self):
        from PySide6.QtCore import QRect, QRectF
        from streampilot.common import THEME
        from streampilot.vod import PosterDelegate
        cell = QRect(0, 0, THEME.cell.width(), THEME.cell.height())
        poster = PosterDelegate.poster_rect(cell)
        button = PosterDelegate.play_rect(cell)
        self.assertTrue(QRectF(cell).contains(button))           # clear of the next card
        self.assertTrue(button.intersects(QRectF(poster)))      # half on the poster ...
        self.assertGreater(button.right(), poster.right())      # ... and half off it
        self.assertTrue(PosterDelegate.has_play({"kind": db.SERIES}))
        self.assertFalse(PosterDelegate.has_play({"kind": db.MOVIE}))


class ScheduleDoubleClick(unittest.TestCase):
    def test_says_and_does_what_fits_the_programme(self):
        import time
        from streampilot.ui import MainWindow, ScheduleDelegate
        now = time.time()
        past = {"start": now - 7200, "stop": now - 3600}
        later = {"start": now + 3600, "stop": now + 7200}
        airing = {"start": now - 600, "stop": now + 600}
        self.assertIn("from the start", ScheduleDelegate.hint(past, "catchup", now))
        self.assertIn("archive", ScheduleDelegate.hint(past, "", now))
        self.assertIn("reminder", ScheduleDelegate.hint(later, "", now))
        self.assertIn("cancel", ScheduleDelegate.hint(later, "bell", now))
        calls = []
        win = mock.Mock(playing=None)
        win._playing_kind.return_value = None
        win._play_catchup.side_effect = lambda row, p: calls.append("catchup")
        win._play_channel_of.side_effect = lambda row: calls.append("live")
        win._toggle_reminder.side_effect = lambda row, p: calls.append("reminder")
        row = {"id": 1, "archive_days": 7}
        for p in (dict(past, title="a"), dict(later, title="b"), dict(airing, title="c")):
            MainWindow._activate_programme(win, row, p)
        self.assertEqual(calls, ["catchup", "reminder", "live"])


class RecordForCustomTime(unittest.TestCase):
    def test_limits(self):
        from streampilot.ui import RecordTimeDialog
        d = RecordTimeDialog("Channel")
        self.assertEqual(d.minutes(), 60)  # starts at 1 hour
        d.hours.setValue(99)
        self.assertEqual(d.hours.value(), 12)  # hours stop at 12
        self.assertEqual(d.mins.maximum(), 59)
        d.hours.setValue(0)
        self.assertEqual(d.mins.maximum(), 60)  # 0 h: minutes may reach 60
        d.mins.setValue(60)
        self.assertEqual(d.minutes(), 60)
        d.mins.setValue(0)
        self.assertFalse(d.ok.isEnabled())  # 0:00 can't be recorded
        d.hours.setValue(2)
        d.mins.setValue(45)
        self.assertTrue(d.ok.isEnabled())
        self.assertEqual(d.minutes(), 165)


class TransportRecordButton(unittest.TestCase):
    def test_shown_for_live_and_catchup_only(self):
        bar = Transport()
        clicks = []
        bar.recordRequested.connect(lambda: clicks.append(1))
        bar.show()
        bar.set_live(True)
        self.assertTrue(bar.record_button.isVisible())
        bar.set_recording(True)
        self.assertIn("Recording", bar.record_button.text())
        bar.record_button.click()
        self.assertEqual(clicks, [1])
        bar.set_live(False, catchup=True)
        self.assertIn("Save", bar.record_button.text())
        bar.set_live(False)
        self.assertFalse(bar.record_button.isVisible())
        bar.hide()
        bar.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


class ReadableThemes(unittest.TestCase):
    """Every theme with every accent keeps WCAG AA: 4.5:1 for text, 3:1 for the edges of controls."""

    def test_every_theme_and_accent(self):
        from streampilot.common import ACCENTS, THEME, THEMES, contrast
        try:
            for theme in THEMES:
                for accent in ACCENTS:
                    THEME.apply(theme, accent)
                    c = THEME.colors
                    where = f"{theme}/{accent}"
                    self.assertGreaterEqual(contrast(c["control"], c["input"]), 3.0, where)
                    self.assertGreaterEqual(contrast(c["control"], c["bg"]), 3.0, where)
                    # Text on the accent is black or white, whichever reads better on it.
                    self.assertGreaterEqual(contrast(c["on_accent"], c["accent_fill"]), 4.5, where)
                    # The focus spotlight: its ink, and the secondary text on it.
                    self.assertGreaterEqual(contrast(c["spot_ink"], c["spot"]), 7.0, where)
                    self.assertGreaterEqual(contrast(c["spot_dim"], c["spot"]), 4.5, where)
                    for ground in ("bg", "panel", "input"):
                        self.assertGreaterEqual(contrast(c["accent_text"], c[ground]), 4.5, where)
                    for ground in ("bg", "panel", "input", "selected"):
                        self.assertGreaterEqual(contrast(c["dim"], c[ground]), 4.5, where)
                    for ground in ("bg", "panel", "input"):
                        self.assertGreaterEqual(contrast(c["faint"], c[ground]), 4.5, where)
        finally:
            THEME.apply()


class ProviderTags(unittest.TestCase):
    def test_tiny_tags_become_badges(self):
        from streampilot.common import name_and_tags
        self.assertEqual(name_and_tags("AR 4K: MOVIES 1 ᵁᴴᴰ ³⁸⁴⁰ᵖ"), ("AR 4K: MOVIES 1", ("UHD", "3840P")))
        self.assertEqual(name_and_tags("TUBI: UFC ᴿᴬᵂ"), ("TUBI: UFC", ("RAW",)))
        self.assertEqual(name_and_tags("PT: RTP 1 HD ◉"), ("PT: RTP 1 HD ◉", ()))  # other symbols stay
        self.assertEqual(name_and_tags("Tedʼs channel"), ("Tedʼs channel", ()))  # one stray mark is the name's
        self.assertEqual(name_and_tags("ᴴᴰ"), ("ᴴᴰ", ("HD",)))  # never an empty name


class ImdbLink(unittest.TestCase):
    def test_only_imdb_title_pages(self):
        from streampilot.vod import imdb_url, open_imdb
        self.assertEqual(imdb_url("tt0111161"), "https://www.imdb.com/title/tt0111161/")
        for bad in (None, "", "tt12", "nm0000001", "tt0111161/../x", "javascript:alert(1)"):
            self.assertIsNone(imdb_url(bad))
        with mock.patch("streampilot.vod.QDesktopServices.openUrl") as opened:
            open_imdb("https://evil.example/title/tt0111161/")
            open_imdb("file:///C:/Windows/notepad.exe")
            opened.assert_not_called()
            open_imdb("https://www.imdb.com/title/tt0111161/")
            opened.assert_called_once()


class LogoStub:
    class _Signal:
        def connect(self, _slot):
            pass

    changed = _Signal()

    def get(self, _key):
        return None


class Badges(unittest.TestCase):
    def test_old_badges_leave_at_once(self):
        """The latest stream's chips replace the last ones at once; none pile up."""
        bar = Transport()
        for badges in (["4K", "50 FPS"], ["FHD", "25 FPS"], ["SD"]):
            bar.set_badges(badges)
        self.assertEqual(bar.badge_box.texts, ["SD"])
        self.assertEqual(bar.findChildren(QLabel, "Badge"), [])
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

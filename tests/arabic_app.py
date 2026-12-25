"""The app in Arabic; test_arabic.py runs it, once per layout ("ltr": Arabic text on left-to-right screens)."""
import os
import sys
import time
import unittest
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
if sys.platform == "darwin":
    os.environ.setdefault("QT_FONT_DPI", "72")  # a Mac's text size; without a screen Qt takes Windows' 96
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (QFont, QFontMetrics, QImage, QKeyEvent, QPainter, QStandardItem, QStandardItemModel,
                           QTextLayout, QWheelEvent)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QListView

from tavuro import i18n, rtl

app = QApplication([])
LEFT_TO_RIGHT = "ltr" in sys.argv
rtl.setup(app, "ar", "ltr" if LEFT_TO_RIGHT else "")
mirrored = unittest.skipIf(LEFT_TO_RIGHT, "right-to-left screens")

from tavuro import banner, common, db, fonts, settings, sources, system, ui, vod
from tavuro.common import THEME
from tavuro.guide import EARLIER, LATER, GuideView
from tavuro.help import HelpDialog
from tavuro.search import ResultRow

MARKS = i18n.MARKS_RE


def ink(image, box=None):
    """The columns that have something painted on them, as (first, last)."""
    box = box or image.rect()
    empty = image.pixelColor(box.left(), box.top())
    columns = [x for x in range(box.left(), box.right() + 1)
               if any(image.pixelColor(x, y) != empty for y in range(box.top(), box.bottom() + 1))]
    return (columns[0], columns[-1]) if columns else None


@mirrored
class Texts(unittest.TestCase):
    def test_arabic_and_right_to_left(self):
        self.assertEqual(i18n.language(), "ar")
        self.assertEqual(app.layoutDirection(), Qt.RightToLeft)
        self.assertEqual(ui.ITEM_NOUNS[db.MOVIE], "الأفلام")
        self.assertEqual(settings.DEFAULT_MARK, "  " + i18n.RLM + "(الافتراضي)")

    def test_number_forms(self):
        words = [MARKS.sub("", sources.count_text("live", n)) for n in (0, 1, 2, 5, 11, 100, 103, 1234)]
        self.assertEqual(words, ["0 قناة", "قناة واحدة", "قناتان", "5 قنوات", "11 قناة", "100 قناة", "103 قنوات",
                                 "1,234 قناة"])

    def test_outside_text_keeps_its_own_direction(self):
        self.assertEqual(i18n.tr("Added to favorites: {name}", name="BBC One (HD)"),
                         f"أُضيف إلى المفضلة: {i18n.LRI}BBC One (HD){i18n.PDI}")
        self.assertTrue(i18n.shown("BBC One").startswith(i18n.RLM))
        self.assertIn(f"{i18n.LRI}Ctrl+D{i18n.PDI}", i18n.tr(
            "Select a channel and press Ctrl+D, or right-click it › Add to favorites."))

    def test_dates_and_clock(self):
        self.assertEqual(i18n.date(datetime(2026, 12, 22, 20, 5), "%a %d %b, %H:%M"), "الثلاثاء 22 ديسمبر، 20:05")
        self.assertEqual(i18n.clock("٩:٠٥ PM"), "9:05 م")
        self.assertEqual(MARKS.sub("", i18n.episode_code(1, 2)), "موسم1ح2")

    def test_names_the_app_made_up_are_translated(self):
        self.assertEqual(vod.episode_title("Episode 3", 3), "الحلقة 3")
        self.assertEqual(ui.season_name("Season 2", 2), "الموسم 2")
        self.assertIn("The End", ui.season_name("The End", 3))

    def test_the_system_buttons(self):
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.assertEqual([b.text() for b in box.buttons()], ["موافق", "إلغاء"])


@unittest.skipUnless(LEFT_TO_RIGHT, "left-to-right screens")
class LeftToRightScreens(unittest.TestCase):
    def test_the_screens_do_not_turn_around(self):
        self.assertEqual(app.layoutDirection(), Qt.LeftToRight)
        self.assertEqual(rtl.flip("left"), "left")
        self.assertEqual(rtl.margins(1, 2, 3, 4), (1, 2, 3, 4))
        painter = object()
        self.assertIs(rtl.mirror(painter, QRect()), painter)
        self.assertEqual(ui.HistoryDelegate.remove_rect(QRect(0, 0, 200, 30)).right(), 199)

    def test_arabic_starts_at_the_left_and_reads_from_the_right(self):
        text = i18n.tr("Movies")
        self.assertEqual(text, f"{i18n.LRM}{i18n.RLI}الأفلام{i18n.PDI}")
        self.assertFalse(text.isascii())
        label = QLabel(i18n.tr("Nothing recorded yet. Right-click a program in the TV guide, a schedule or search › "
                               "Record, or right-click the video while watching."))
        label.resize(label.sizeHint().width() + 300, label.sizeHint().height())
        first, last = ink(label.grab().toImage())
        self.assertLess(first, 10)
        self.assertLess(last, label.width() - 250)
        self.addCleanup(label.deleteLater)

    def test_a_whole_line_stays_one_right_to_left_line(self):
        times = banner.time_range(0, 3600)
        if not i18n.ARABIC_RE.search(times):  # a 24-hour clock: nothing but digits, which stay as they are
            self.assertRegex(times, r"^\d\d?:\d\d – \d\d?:\d\d$")
            times = i18n.join(["قناة", times])
        for text in (i18n.join(["قناة", "5 برامج"]), i18n.date(datetime(2026, 12, 22), "%d %b"),
                     times, sources.count_text("live", 5),
                     i18n.tr("Added to favorites: {name}", name="قناة الأخبار 1")):
            self.assertTrue(text.startswith(i18n.LRM + i18n.RLI) and text.endswith(i18n.PDI), ascii(text))
            self.assertEqual(text.count(i18n.LRM), 1)  # one inside would turn the pieces around
            self.assertEqual(text.count(i18n.RLI) + text.count(i18n.LRI), text.count(i18n.PDI))

    def test_english_names_stay_as_they_are(self):
        self.assertEqual(i18n.shown("BBC One"), "BBC One")

    def test_file_dialogs_still_find_their_patterns(self):
        for text in (i18n.tr("Playlists (*.m3u *.m3u8);;All files (*)"), i18n.tr("All files (*)")):
            self.assertIsNone(MARKS.search(text))


class Joined(unittest.TestCase):
    def test_no_letter_spacing(self):
        for font in (THEME.label_font(), THEME.font(20, QFont.DemiBold, "display"), banner._label_font(20)):
            self.assertEqual(font.letterSpacing(), 0)


@mirrored
class Painting(unittest.TestCase):
    AREA = QRect(0, 0, 300, 40)

    def painted(self, draw):
        image = QImage(self.AREA.size(), QImage.Format_RGB32)
        image.fill(Qt.black)
        p = QPainter(image)
        draw(rtl.mirror(p, self.AREA))
        p.end()
        return ink(image)

    def test_text_boxes_and_lines_land_on_the_other_side(self):
        def text(p):
            p.setPen(Qt.white)
            p.setFont(THEME.font(10))
            p.drawText(QRect(10, 0, 200, 40), Qt.AlignLeft | Qt.AlignVCenter, "BBC")
        first, last = self.painted(text)
        self.assertGreater(first, 240)
        self.assertLessEqual(last, 291)
        self.assertEqual(self.painted(lambda p: p.fillRect(QRect(10, 0, 20, 30), Qt.red)), (270, 289))

    def test_progress_fills_from_the_left_like_the_player(self):
        def bar(p):
            common.paint_progress(p, QRect(10, 0, 100, 4), 0.25, Qt.white, Qt.transparent)
        first, last = self.painted(bar)
        self.assertLessEqual(abs(first - 190), 1)  # the bar sits on the other side, at 190 to 290
        self.assertLessEqual(abs(last - 215), 1)

    def test_live_and_movie_bars_fill_the_same_way(self):
        now = time.time()
        shared = {"logo": "", "name": "BBC", "title": "BBC", "volume": 50, "muted": False, "seek_run": None,
                  "audio": "", "subs": "", "hover": None, "paused": False, "has_next": None, "ends_at": None}
        live, _ = banner.render_banner(dict(shared, live=True, number=1, now=(now - 900, now + 2700), next=None), 1920,
                                       1080, {}, None)
        film, hits = banner.render_banner(dict(shared, live=False, subtitle="", position=900.0, duration=3600.0), 1920,
                                          1080, {}, None)
        seek = hits[banner.SEEK]
        for image in (live, film):
            left, right = (image.pixelColor(seek.x() + int(seek.width() * k), seek.center().y()) for k in (0.15, 0.7))
            self.assertGreater(left.red() - left.blue(), 100)  # amber
            self.assertLess(right.red() - right.blue(), 60)

    def test_clicks_find_what_was_painted(self):
        self.assertEqual(rtl.unflip(QPointF(290, 5), self.AREA), QPointF(10, 5))
        self.assertEqual(rtl.unflip(QPoint(299, 5), self.AREA), QPoint(0, 5))

    def test_banner_buttons_are_where_they_are_drawn(self):
        data = {"live": False, "logo": "", "name": "Film", "title": "Film", "subtitle": "", "position": 600.0,
                "duration": 6000.0, "paused": False, "ends_at": None, "has_next": True, "volume": 50, "muted": False,
                "seek_run": None, "audio": "English", "subs": "", "hover": None}
        image, hits = banner.render_banner(data, 1920, 1080, {}, None)
        self.assertGreater(hits[banner.PAUSE].x(), 960)
        self.assertGreater(hits[banner.NEXT].x(), hits[banner.PAUSE].x())  # Next to the right of Pause
        self.assertLess(hits[banner.EXIT].x(), 960)
        seek = hits[banner.SEEK]  # a film's bar still fills from the left
        y = seek.center().y()
        left, right = (image.pixelColor(seek.x() + int(seek.width() * k), y) for k in (0.05, 0.5))
        self.assertNotEqual(left.rgba(), right.rgba())
        spot = hits[banner.PAUSE].center()
        self.assertGreater(image.pixelColor(spot.x() + 18, spot.y()).lightness(), 150)


@mirrored
class Lists(unittest.TestCase):
    def view(self, cls, count=12):
        view = cls()
        model = QStandardItemModel(view)
        for n in range(count):
            model.appendRow(QStandardItem(f"Item {n}"))
        view.setModel(model)
        self.addCleanup(view.deleteLater)
        return view, model

    def test_poster_arrows(self):
        grid, model = self.view(ui.PosterGrid)
        grid.setViewMode(QListView.IconMode)
        grid.setGridSize(QSize(100, 60))
        grid.resize(460, 300)
        grid.show()
        app.processEvents()
        self.assertGreater(grid.visualRect(model.index(0, 0)).x(), grid.visualRect(model.index(1, 0)).x())
        grid.setCurrentIndex(model.index(1, 0))
        QTest.keyClick(grid, Qt.Key_Left)
        self.assertEqual(grid.currentIndex().row(), 2)
        QTest.keyClick(grid, Qt.Key_Right)
        self.assertEqual(grid.currentIndex().row(), 1)

    def test_search_row_arrows(self):
        row, model = self.view(ResultRow, 40)
        row.resize(300, 80)
        row.show()
        app.processEvents()
        self.assertTrue(row.viewport().rect().intersects(row.visualRect(model.index(0, 0))))
        row.setCurrentIndex(model.index(0, 0))
        QTest.keyClick(row, Qt.Key_Left)
        self.assertEqual(row.currentIndex().row(), 1)
        before = row.visualRect(model.index(20, 0)).x()
        row.slide(1)
        QTest.qWait(500)
        self.assertGreater(row.visualRect(model.index(20, 0)).x(), before)  # later items come in from the left
        row.slide(-1)
        QTest.qWait(500)
        self.assertEqual(row.horizontalScrollBar().value(), 0)

    def test_remove_a_recent_search(self):
        rect = QRect(0, 0, 200, 30)
        self.assertEqual(ui.HistoryDelegate.remove_rect(rect).left(), 0)


class Dividers(unittest.TestCase):
    def test_a_divider_stays_under_the_mouse(self):
        first = QLabel("categories")
        splitter = ui.EdgeSplitter(Qt.Horizontal, first)
        self.addCleanup(splitter.deleteLater)
        for widget in (first, QLabel("channels"), QLabel("player")):
            widget.setMinimumWidth(40)
            splitter.addWidget(widget)
        splitter.setHandleWidth(splitter.edge_handle_width())
        splitter.resize(1000, 300)
        splitter.setSizes([300, 300, 344])
        splitter.show()
        app.processEvents()
        for index in (1, 2):
            handle = splitter.handle(index)
            for grab in (3, handle.width() - 4):  # near either edge
                start = handle.mapTo(splitter, QPoint(grab, 40))
                QTest.mousePress(handle, Qt.LeftButton, pos=QPoint(grab, 40))
                for step in (1, -30, 45, 20):
                    QTest.mouseMove(handle, handle.mapFrom(splitter, start + QPoint(step, 0)))
                    app.processEvents()
                    self.assertEqual(handle.x() + grab, start.x() + step, (index, grab, step))
                QTest.mouseRelease(handle, Qt.LeftButton, pos=QPoint(grab, 40))

    def test_dragging_to_the_edge_still_hides_the_categories(self):
        first = QLabel("categories")
        splitter = ui.EdgeSplitter(Qt.Horizontal, first)
        self.addCleanup(splitter.deleteLater)
        for widget in (first, QLabel("channels")):
            widget.setMinimumWidth(100)
            splitter.addWidget(widget)
        splitter.setHandleWidth(splitter.edge_handle_width())
        splitter.resize(800, 300)
        splitter.setSizes([300, 472])
        splitter.show()
        app.processEvents()
        handle = splitter.handle(1)
        QTest.mousePress(handle, Qt.LeftButton, pos=QPoint(5, 40))
        QTest.mouseMove(handle, handle.mapFrom(splitter, QPoint(5 if LEFT_TO_RIGHT else 795, 40)))
        QTest.mouseRelease(handle, Qt.LeftButton, pos=QPoint(5, 40))
        self.assertTrue(splitter.edge_collapsed())


class Guide(unittest.TestCase):
    def test_the_arrows_point_and_move_to_their_own_side(self):
        class Logos(QObject):
            changed = Signal()

            def get(self, _url):
                return None
        view = GuideView(Logos(), lambda _keys, _start, _stop: {})
        self.addCleanup(view.deleteLater)
        view.resize(1200, 400)
        view.set_channels([{"id": 1, "num": 1, "name": "One", "logo": "", "epg_key": None, "catchup_days": 0}])
        view.show()
        app.processEvents()
        view.go_now()
        width = view.viewport().width()
        for left_side in (True, False):
            image = view.grab().toImage()
            later = left_side != LEFT_TO_RIGHT  # Arabic's timeline runs to the left
            area = view._controls[LATER if later else EARLIER]
            spot = rtl.unflip(area.center(), view.viewport().rect())
            self.assertEqual(spot.x() < width * 0.6, left_side)
            y = int(spot.y())
            row = [x for x in range(int(spot.x()) - 10, int(spot.x()) + 11) if image.pixelColor(x, y).lightness() > 120]
            above = [x for x in range(int(spot.x()) - 10, int(spot.x()) + 11)
                     if image.pixelColor(x, y - 6).lightness() > 120]
            self.assertTrue(row and above)
            tip_left = sum(row) / len(row) < sum(above) / len(above)
            self.assertEqual(tip_left, left_side)
            before = view.visible_span()[0]
            QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=spot.toPoint())
            self.assertAlmostEqual(view.visible_span()[0] - before, 3600 if later else -3600, delta=20)


class ImdbBadge(unittest.TestCase):
    def test_the_badge_stays_in_one_piece(self):
        class Images(QObject):
            changed = Signal()

            def get(self, _url):
                return None
        detail = vod.VodDetail(Images())
        self.addCleanup(detail.deleteLater)
        detail.show_imdb = True
        item = dict(kind="movie", poster="", info="", name="Monster", year="2004", rating="", plot="", imdb_rating=8.8,
                    imdb_votes=79000, imdb_id="", xid="1")
        detail.show_item(item, False)
        text = detail.meta.text()
        start = text.index("<span style=\"background:")
        self.assertEqual(text[start - 1], i18n.LRI)
        self.assertRegex(text[start:], "^[^" + i18n.PDI + "]*8.8" + i18n.PDI)  # closed right after the score
        label = QLabel(text)
        label.resize(label.sizeHint())
        image = label.grab().toImage()
        yellow = [x for x in range(image.width())
                  if any(image.pixelColor(x, y).name() == common.IMDB_YELLOW.name() for y in range(image.height()))]
        self.assertEqual(len(yellow), yellow[-1] - yellow[0] + 1)
        label.deleteLater()


class Fonts(unittest.TestCase):
    def test_the_planned_height_is_enough_for_arabic(self):
        self.addCleanup(THEME.apply)
        for size in common.TEXT_SIZES:
            THEME.apply(text_size=size)
            for kind in ("ui", "num", "display"):
                for points in (8.5, 9, 9.5, 10, 12.5, 16):
                    font = THEME.font(points, QFont.Normal, kind)
                    layout = QTextLayout("موسم12ح3 · باقي 21 د", font)
                    layout.beginLayout()
                    line = layout.createLine()
                    layout.endLayout()
                    self.assertLessEqual(line.height(), QFontMetrics(font).height() + 1, f"{kind} {points}, {size}%")

    def test_plain_numbers_keep_the_number_font(self):
        self.assertEqual(fonts.families("digits"), tuple(system.NUMBER_FONTS))


class Keys(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows key codes")
    def test_letters_work_with_an_arabic_keyboard(self):
        event = QKeyEvent(QEvent.KeyPress, 0x0628, Qt.NoModifier, 0, ord("F"), 0, "ب")
        self.assertEqual(ui.key_name(event), "f")


class Dialogs(unittest.TestCase):
    def test_settings_and_language_choice(self):
        dialog = settings.SettingsDialog(dict(settings.DEFAULTS, language="ar"))
        self.addCleanup(dialog.deleteLater)
        combo = dialog.combos["language"]
        self.assertEqual(MARKS.sub("", combo.currentText()), "العربية")

    def test_a_restart_is_offered_only_for_a_visible_change(self):
        now = "ltr" if LEFT_TO_RIGHT else ""
        self.assertFalse(rtl.would_change("ar", now))
        self.assertTrue(rtl.would_change("ar", "" if LEFT_TO_RIGHT else "ltr"))
        self.assertTrue(rtl.would_change("en", now))

    def test_help_keys_stay_left_to_right(self):
        dialog = HelpDialog()
        self.addCleanup(dialog.deleteLater)
        key = next(k for k in dialog.findChildren(QLabel, "Key") if k.text() == "[")
        self.assertEqual(key.layoutDirection(), Qt.LeftToRight)

    def test_addresses_stay_left_to_right(self):
        form = ui.SourceForm("xtream", None, None)
        self.addCleanup(form.deleteLater)
        self.assertEqual(form.url.layoutDirection(), Qt.LeftToRight)
        self.assertEqual(MARKS.sub("", form.windowTitle()), "إضافة حساب Xtream Codes")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])

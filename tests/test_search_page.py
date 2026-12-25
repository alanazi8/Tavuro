"""The rows of the search page, and one kind's results on a page of their own."""
import os
import sys
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from tavuro import db
from tavuro.common import THEME
from tavuro.search import LIVE, RESULT_LIMIT, SearchPage


class Pictures(QObject):
    changed = Signal()

    def get(self, _url):
        return None


def film(i, name=None):
    return {"xid": str(i), "kind": db.MOVIE, "name": name or f"UFC {i:04}", "poster": "", "year": "2024", "rating": "7",
            "num": i, "added": i, "position": None, "duration": None, "imdb_rating": None, "imdb_votes": None}


def programme(i):
    start = int(time.time()) - 86400 + i * 60
    return {"pid": f"p{i}", "id": i, "num": i, "name": f"Sports {i}", "logo": "", "start": start, "stop": start + 3600,
            "title": f"UFC {i} Prelims"}


def turn_wheel(widget, delta):
    """Through the window, as the mouse does it: whoever doesn't want it passes it on to what's behind."""
    spot = widget.mapTo(widget.window(), widget.rect().center())
    QTest.wheelEvent(widget.window().windowHandle(), QPointF(spot), delta)
    app.processEvents()


class Search(unittest.TestCase):
    def setUp(self):
        app.setStyleSheet(THEME.stylesheet())
        self.addCleanup(app.setStyleSheet, "")
        self.page = SearchPage(Pictures(), Pictures())
        self.addCleanup(self.page.deleteLater)
        self.page.resize(900, 500)
        self.page.show()
        self.films = [film(i) for i in range(RESULT_LIMIT + 40)]
        self.search("ufc", {db.CATCHUP: [programme(i) for i in range(30)], db.MOVIE: self.films})

    def search(self, text, results, favorites=None):
        self.page.show_results(text, self.page.in_order(results), favorites or {})
        app.processEvents()

    def bar(self, kind):
        return self.page.sections[kind][2].horizontalScrollBar()

    def wait_until_still(self, bar):
        last = None
        while last != bar.value():
            last = bar.value()
            QTest.qWait(80)

    def test_the_wheel_scrolls_the_page_and_never_a_row(self):
        view = self.page.sections[db.CATCHUP][2]
        down = self.page.rows_page.verticalScrollBar()
        self.assertGreater(self.bar(db.CATCHUP).maximum(), 0)
        for widget in (view.viewport(), view.horizontalScrollBar()):
            for delta in (QPoint(0, -120), QPoint(-120, 0), QPoint(-60, -120)):
                down.setValue(0)
                turn_wheel(widget, delta)
                self.assertEqual(self.bar(db.CATCHUP).value(), 0)
                self.assertEqual(down.value() > 0, delta.y() < 0)

    def test_the_arrows_move_a_row_by_whole_cards(self):
        back, on, _every = self.page.move_buttons[db.CATCHUP]
        view, bar = self.page.sections[db.CATCHUP][2], self.bar(db.CATCHUP)
        self.assertTrue(on.isVisible() and on.isEnabled())
        self.assertFalse(back.isEnabled())
        on.click()
        self.wait_until_still(bar)
        card = view.sizeHintForColumn(0)
        self.assertEqual(bar.value(), view.viewport().width() // card * card)
        self.assertTrue(back.isEnabled())
        for _ in range(3):  # quicker than it moves: every click counts
            on.click()
        self.wait_until_still(bar)
        self.assertEqual(bar.value(), 4 * (view.viewport().width() // card) * card)
        for _ in range(30):
            on.click()
        self.wait_until_still(bar)
        self.assertEqual(bar.value(), bar.maximum())
        self.assertFalse(on.isEnabled())
        for _ in range(40):
            back.click()
        self.wait_until_still(bar)
        self.assertEqual(bar.value(), 0)

    def test_no_arrows_where_everything_fits(self):
        self.search("one", {db.MOVIE: self.films[:1]})
        back, on, every = self.page.move_buttons[db.MOVIE]
        self.assertFalse(back.isVisible() or on.isVisible())
        self.assertTrue(every.isVisible())

    def test_see_all_shows_every_result_of_that_row_only(self):
        self.page.move_buttons[db.MOVIE][2].click()
        self.assertIs(self.page.currentWidget(), self.page.all_page)
        self.assertEqual(len(self.page.sections[db.MOVIE][3].rows), RESULT_LIMIT)
        self.assertEqual(len(self.page.shown_rows(db.MOVIE)), len(self.films))
        self.assertIn("Movies", self.page.all_title.text())
        self.assertIn("ufc", self.page.all_title.text())
        self.assertEqual(self.page.current()[0], db.MOVIE)

    def test_back_returns_to_the_rows_as_they_were(self):
        down, bar = self.page.rows_page.verticalScrollBar(), self.bar(db.CATCHUP)
        down.setValue(20)
        self.page.move_buttons[db.CATCHUP][1].click()
        self.wait_until_still(bar)
        was = down.value(), bar.value()
        self.page.see_all(db.CATCHUP)
        app.processEvents()
        self.page.back.click()
        app.processEvents()
        self.assertIs(self.page.currentWidget(), self.page.rows_page)
        self.assertEqual((down.value(), bar.value()), was)
        self.assertFalse(self.page.close_all())

    def test_escape_and_backspace_go_back(self):
        for key in (Qt.Key_Escape, Qt.Key_Backspace):
            self.page.see_all(db.CATCHUP)
            QTest.keyClick(self.page.grid, key)
            self.assertIs(self.page.currentWidget(), self.page.rows_page)

    def test_enter_plays_with_all_results_behind_it(self):
        played = []
        self.page.activated.connect(lambda *a: played.append(a))
        self.page.see_all(db.MOVIE)
        self.page.grid.setCurrentIndex(self.page.all_model.index(3))
        self.page.grid.activated.emit(self.page.grid.currentIndex())
        kind, row, rows, index = played[0]
        self.assertEqual((kind, index, len(rows)), (db.MOVIE, 3, len(self.films)))
        self.assertEqual(rows[3], row)

    def test_new_text_shows_all_kinds_again(self):
        self.page.see_all(db.CATCHUP)
        self.search("ufc 3", {db.CATCHUP: [programme(3)]})
        self.assertIs(self.page.currentWidget(), self.page.rows_page)

    def test_an_update_keeps_the_page_and_the_place(self):
        self.page.see_all(db.CATCHUP)
        self.page.grid.setCurrentIndex(self.page.all_model.index(5))
        chosen = self.page.current()[1]["pid"]
        self.search("ufc", {db.CATCHUP: [programme(i) for i in range(33)]})
        self.assertIs(self.page.currentWidget(), self.page.all_page)
        self.assertEqual(self.page.current()[1]["pid"], chosen)
        self.search("ufc", {db.MOVIE: self.films})
        self.assertIs(self.page.currentWidget(), self.page.rows_page)

    def test_the_order_is_the_same_on_both_pages(self):
        self.page.see_all(db.MOVIE)
        self.page._set_sort(db.MOVIE, "name", True)
        names = [r["name"] for r in self.page.all_model.rows]
        self.assertEqual(names, sorted(names, reverse=True))
        self.assertEqual(self.page.all_sort.text(), self.page.sort_buttons[db.MOVIE][0].text())
        self.assertEqual(self.page.sections[db.MOVIE][3].rows[0]["name"], names[0])

    def test_a_narrow_page_drops_the_words_of_the_order_first(self):
        choice, header = self.page.sort_buttons[db.CATCHUP][0], self.page.sections[db.CATCHUP][1]
        words, icon = self.page.order_widths[db.CATCHUP]

        def leave(room):
            """As wide as the row's header needs with only `room` for its sort button."""
            now = choice.sizeHint().width() if choice.isVisible() else 0
            beside = self.page.width() - header.width()
            self.page.resize(beside + header.layout().sizeHint().width() - now + room + THEME.px(12), 500)
            for _ in range(3):
                app.processEvents()
            self.assertEqual(self.page.rows_page.horizontalScrollBar().maximum(), 0)
        self.search("ufc", {db.CATCHUP: [programme(i) for i in range(30)]})
        self.assertIn("latest first", choice.text())
        leave(words - 20)
        self.assertEqual(choice.text(), "")
        self.assertIn("latest first", choice.toolTip())
        self.assertTrue(choice.isVisible())
        self.page.resize(900, 500)
        app.processEvents()
        self.assertIn("latest first", choice.text())
        leave(icon - 20)
        self.assertFalse(choice.isVisible())
        self.assertTrue(self.page.move_buttons[db.CATCHUP][2].isVisible())
        self.page.resize(900, 500)
        app.processEvents()
        self.assertTrue(choice.isVisible())

    def test_a_long_search_leaves_room_for_the_count(self):
        self.search("ufc " * 60, {db.CATCHUP: [programme(i) for i in range(30)]})
        self.page.see_all(db.CATCHUP)
        app.processEvents()
        page = self.page
        self.assertEqual((page.width(), page.all_sort.text()), (900, ""))
        self.assertLess(page.all_title.geometry().right(), page.all_count.geometry().left())
        self.assertLess(page.all_count.geometry().right(), page.all_sort.geometry().left())
        self.assertTrue(page.rect().contains(page.all_sort.geometry()))

    def test_cards_share_the_width(self):
        self.page.see_all(db.CATCHUP)
        app.processEvents()
        grid, model = self.page.grid, self.page.all_model
        first, second = grid.visualRect(model.index(0)), grid.visualRect(model.index(1))
        self.assertEqual(first.width(), grid.gridSize().width())
        self.assertEqual(second.left(), first.right() + 1)
        self.assertFalse(grid.grab().isNull())

    def test_stars_show_on_the_page_too(self):
        self.page.see_all(db.MOVIE)
        self.page.set_favorites(db.MOVIE, {"7"})
        self.assertEqual(self.page.all_model.favorites, {"7"})


if __name__ == "__main__":
    unittest.main()

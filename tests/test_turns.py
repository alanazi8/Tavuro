"""A background update never makes the window wait, and writes only what changed."""
import json
import os
import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tavuro import db, sources
from test_guide import HOUR, GuideCase, xmltv


def film(i, name=None):
    return {"xid": str(i), "name": name or f"Film {i}", "cat": "Films", "poster": "", "year": "2020", "rating": "7",
            "url": f"u{i}", "plot": "p", "added": i}


def channel(i, name=None, tvg_id=""):
    return {"name": name or f"Channel {i}", "grp": "News", "logo": "", "url": f"http://a/{i}", "tvg_id": tvg_id}


class WindowGoesFirst(GuideCase):
    def test_a_click_waits_for_one_step_only(self):
        lib = self.library()
        started, waits = threading.Event(), []

        def update():
            conn = db.connect()
            rows = list(range(60))
            db.TURNS.steps(conn, rows, lambda some: (conn.execute("UPDATE sources SET name='y'"), started.set(),
                                                     time.sleep(0.03)), size=1)
            conn.close()
        thread = threading.Thread(target=update)
        thread.start()
        started.wait(5)
        while thread.is_alive() and len(waits) < 8:
            began = time.perf_counter()
            lib.add_recent(1, "One")
            waits.append(time.perf_counter() - began)
            time.sleep(0.01)
        still_writing = thread.is_alive()
        thread.join()
        self.assertTrue(still_writing, "the clicks had to wait for the whole update")
        self.assertLess(max(waits), 0.5, waits)

    def test_no_reminders_means_no_write(self):
        lib = self.library()
        other = db.connect()
        self.addCleanup(other.close)
        other.execute("UPDATE sources SET name='busy'")  # holds the write lock
        lib.conn.execute("PRAGMA busy_timeout=0")
        self.assertEqual(lib.due_reminders(), [])
        other.rollback()

    def test_the_guide_is_read_without_holding_the_library(self):
        lib = self.library()
        lib.conn.execute("PRAGMA busy_timeout=0")
        seen = []

        def progress(_text):
            lib.add_recent(1, "One")  # would fail with "database is locked"
            seen.append(1)
        path = Path(self.dir.name) / "g.xml"
        path.write_text(xmltv(*[("one", self.now + i * 60, self.now + i * 60 + 60, f"T{i}") for i in range(5000)]), "utf-8")
        conn = db.connect()
        self.addCleanup(conn.close)
        self.assertEqual(sources.import_xmltv(conn, 1, str(path), progress, "guide"), 5000)
        self.assertTrue(seen)


class OnlyWhatChanged(GuideCase):
    def rows(self, lib, table):
        return [tuple(r) for r in lib.conn.execute(f"SELECT id, num, name FROM {table} ORDER BY num")]

    def test_films(self):
        lib = self.library()
        sources.store_vod(lib.conn, 1, "movie", [film(i) for i in range(1, 6)])
        lib.conn.execute("UPDATE vod SET info='{}', info_at=5, plot='fetched' WHERE xid='2'")
        lib.conn.commit()
        before = {r[2]: r[0] for r in self.rows(lib, "vod")}
        changes = lib.conn.total_changes
        sources.store_vod(lib.conn, 1, "movie", [film(i) for i in range(1, 6)])
        self.assertEqual(lib.conn.total_changes, changes, "the same list was written again")
        sources.store_vod(lib.conn, 1, "movie", [film(9), film(1), film(2, "Renamed"), film(4), film(5)])
        rows = self.rows(lib, "vod")
        self.assertEqual([r[1:] for r in rows], [(1, "Film 9"), (2, "Film 1"), (3, "Renamed"), (4, "Film 4"), (5, "Film 5")])
        self.assertEqual({r[2]: r[0] for r in rows}["Film 4"], before["Film 4"])
        kept = lib.vod_item(1, "movie", "2")
        self.assertEqual((kept["plot"], kept["info_at"]), ("fetched", 5))

    def test_two_entries_with_one_id_both_stay(self):
        lib = self.library()
        for _ in range(2):
            sources.store_vod(lib.conn, 1, "series", [film(1, "A"), film(1, "B")])
            self.assertEqual([r[1:] for r in self.rows(lib, "vod")], [(1, "A"), (2, "B")])

    def test_channels_keep_their_guide(self):
        lib = self.library()
        sources.store_channels(lib.conn, 1, [channel(1, "One"), channel(2, "Two", "two")])
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "News")))
        sources.store_channels(lib.conn, 1, [channel(3, "Three"), channel(1, "One"), channel(2, "Two", "2.tv")])
        self.assertEqual([(r["name"], r["epg_key"]) for r in lib.channels(1)], [("Three", ""), ("One", "one"), ("Two", "2.tv")])

    def test_episodes(self):
        lib = self.library()
        episode = lambda i: {"series_xid": "s", "season": 1, "episode": i, "xid": f"e{i}", "title": "t", "url": "u", "still": ""}
        sources.store_m3u_episodes(lib.conn, 1, [episode(1), episode(2)])
        sources.store_m3u_episodes(lib.conn, 1, [episode(2), episode(3)])
        self.assertEqual([r["xid"] for r in lib.episodes(1, "s")], ["e2", "e3"])


class LongLists(unittest.TestCase):
    def test_sorting_in_pieces_is_sorting(self):
        rnd = random.Random(5)
        rows = [(rnd.randint(0, 300), i) for i in range(5000)]
        for reverse in (False, True):
            self.assertEqual(db.sort_in_pieces(rows, lambda r: r[0], reverse, piece=300),
                             sorted(rows, key=lambda r: r[0], reverse=reverse))

    def test_loops_wait_while_the_window_is_busy_but_never_for_long(self):
        turns = db._Turns()
        turns.window_awake()
        threading.Timer(0.03, turns.window_idle).start()
        began = time.perf_counter()
        self.assertEqual(list(turns.gently(range(3), every=1)), [0, 1, 2])
        self.assertGreater(time.perf_counter() - began, 0.02)
        turns.window_awake()
        began = time.perf_counter()
        turns.let_window()
        self.assertLess(time.perf_counter() - began, 0.4)


class ReadingInTheBackground(GuideCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QCoreApplication
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        super().setUp()
        from tavuro.loader import ListLoader
        self.lib, self.loader, self.found = self.library(), ListLoader(), []
        self.addCleanup(self.loader.stop)

    def settle(self, slot="live"):
        end = time.monotonic() + 10
        while self.loader.busy(slot) and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.002)

    def test_only_the_newest_request_counts(self):
        for i in range(5):
            self.loader.request("live", self.lib, lambda lib, i=i: (time.sleep(0.02), i)[1], self.found.append)
        self.settle()
        time.sleep(0.05)
        self.app.processEvents()
        self.assertEqual(self.found, [4])

    def test_a_long_search_is_cut_short(self):
        forever = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n) SELECT COUNT(*) FROM n"
        self.loader.request("live", self.lib, lambda lib: lib.conn.execute(forever).fetchone(), self.found.append)
        time.sleep(0.2)
        self.loader.request("live", self.lib, lambda lib: [r["name"] for r in lib.channels(1)], self.found.append)
        self.settle()
        self.assertEqual(self.found, [["One"]])

    def test_forgotten_requests_show_nothing(self):
        self.loader.request("live", self.lib, lambda lib: 1, self.found.append)
        self.loader.forget("live")
        time.sleep(0.1)
        self.app.processEvents()
        self.assertEqual(self.found, [])

    def test_locked_and_hidden_follow_the_window(self):
        self.lib.show_hidden, self.lib.unlocked = True, True
        self.loader.request("live", self.lib, lambda lib: (lib.show_hidden, lib.unlocked), self.found.append)
        self.settle()
        self.assertEqual(self.found, [(True, True)])


class LongAnswers(unittest.TestCase):
    def same(self, text, piece):
        with mock.patch.object(sources, "PIECE", piece):
            found = list(sources.json_entries(bytearray(text.encode("utf-8"))))
        expected = json.loads(text)
        self.assertEqual(found, list(expected.items()) if isinstance(expected, dict) else expected)

    def test_reads_what_json_reads(self):
        rnd = random.Random(3)
        value = lambda deep: rnd.choice([
            lambda: rnd.randint(-10**9, 10**9), lambda: rnd.random() * 1e9, lambda: None, lambda: True,
            lambda: "نص \"quoted\" }],[{ \\ \u20ac \n 😀" * rnd.randint(0, 3),
            lambda: [value(deep + 1) for _ in range(rnd.randint(0, 3))] if deep < 3 else [],
            lambda: {f"k{i}é": value(deep + 1) for i in range(rnd.randint(0, 3))} if deep < 3 else {}])()
        for i in range(150):
            data = [value(0) for _ in range(rnd.randint(0, 6))]
            if i % 2:
                data = {f"n{n}": v for n, v in enumerate(data)}
            text = json.dumps(data, ensure_ascii=bool(i % 3), indent=rnd.choice((None, 2)))
            for piece in (1, 2, 7, 64, 1 << 20):
                self.same("  " + text + "\n ", piece)

    def test_refuses_what_json_refuses(self):
        for text in ("", " ", "[", "[1", "[1,", "[1,]", "[1 2]", "[] x", '{"a"}', '{"a":1', '{"a":1,}', "{1:2}", "<html>",
                     '[{"a":]', "12", '"x"', '["a]'):
            for piece in (1, 5, 100):
                with self.subTest(text=text, piece=piece), mock.patch.object(sources, "PIECE", piece), \
                        self.assertRaises(ValueError):
                    list(sources.json_entries(bytearray(text.encode())))


if __name__ == "__main__":
    unittest.main()

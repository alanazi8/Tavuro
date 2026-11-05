"""Keeping the TV guide for a chosen number of days. Run: python -m unittest discover tests"""
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streampilot import db, sources  # noqa: E402

HOUR, DAY = 3600, 86400
OLD_PROGRAMMES = """CREATE TABLE programmes(source_id INTEGER NOT NULL, epg_key TEXT NOT NULL, start INTEGER NOT NULL,
    stop INTEGER NOT NULL, title TEXT NOT NULL, descr TEXT NOT NULL DEFAULT '');
    CREATE INDEX ix_programmes ON programmes(source_id, epg_key, start);"""


def stamp(epoch):
    return time.strftime("%Y%m%d%H%M%S +0000", time.gmtime(epoch))


def xmltv(*programmes):
    body = "".join(f'<programme start="{stamp(a)}" stop="{stamp(b)}" channel="{ch}"><title>{t}</title>'
                   f"<desc>{t} desc</desc></programme>" for ch, a, b, t in programmes)
    return f'<tv><channel id="one"><display-name>One</display-name></channel>{body}</tv>'


class GuideCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        patcher = mock.patch.object(db, "DB_PATH", Path(self.dir.name) / "library.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = int(time.time()) // HOUR * HOUR

    def library(self):
        lib = db.Library()
        self.addCleanup(lib.conn.close)
        lib.add_source("x", "m3u", "http://a/p.m3u")
        lib.conn.execute("INSERT INTO channels(source_id, num, name, url, epg_key) VALUES(1, 1, 'One', 'http://a/1', 'one')")
        lib.conn.commit()
        return lib

    def load(self, lib, text, keep_days=7):
        path = Path(self.dir.name) / "guide.xml"
        path.write_text(text, encoding="utf-8")
        return sources.import_xmltv(lib.conn, 1, str(path), lambda _m: None, "guide", keep_days)

    def titles(self, lib, start=-30 * DAY, stop=30 * DAY):
        return [r["title"] for r in lib.schedule(1, "one", self.now + start, self.now + stop)]


class Retention(GuideCase):
    def test_older_days_stay_when_the_feed_moves_on(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now - 2 * DAY, self.now - 2 * DAY + HOUR, "Old")))
        self.load(lib, xmltv(("one", self.now - HOUR, self.now + HOUR, "New")))
        self.assertEqual(self.titles(lib), ["Old", "New"])

    def test_the_feed_replaces_what_it_covers(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "Before"), ("one", self.now + HOUR, self.now + 2 * HOUR, "Dropped")))
        self.load(lib, xmltv(("one", self.now, self.now + 2 * HOUR, "After")))
        self.assertEqual(self.titles(lib), ["After"])

    def test_a_programme_running_into_the_feed_stays(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now - 3 * HOUR, self.now - HOUR, "Long film")))
        self.load(lib, xmltv(("one", self.now - 2 * HOUR, self.now + HOUR, "Feed starts here")))
        self.assertEqual(self.titles(lib), ["Long film", "Feed starts here"])

    def test_a_channel_missing_from_the_feed_keeps_its_rows(self):
        lib = self.library()
        self.load(lib, xmltv(("two", self.now, self.now + HOUR, "Other"), ("one", self.now, self.now + HOUR, "A")))
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "B")))
        self.assertEqual(len(lib.schedule(1, "two", self.now - DAY, self.now + DAY)), 1)

    def test_days_past_the_setting_are_removed(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now - 5 * DAY, self.now - 5 * DAY + HOUR, "Five"),
                             ("one", self.now - 2 * DAY, self.now - 2 * DAY + HOUR, "Two")), keep_days=7)
        self.assertEqual(self.titles(lib), ["Five", "Two"])
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "Now")), keep_days=3)
        self.assertEqual(self.titles(lib), ["Two", "Now"])

    def test_titles_nothing_uses_go_too(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now - 5 * DAY, self.now - 5 * DAY + HOUR, "Gone")), keep_days=7)
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "Now")), keep_days=1)
        self.assertEqual([r[0] for r in lib.conn.execute("SELECT title FROM epg_titles")], ["Now"])

    def test_a_broken_feed_changes_nothing(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "Kept")))
        with self.assertRaises(Exception):
            self.load(lib, xmltv(("one", self.now, self.now + HOUR, "Lost")) + "<broken")
        self.assertEqual(self.titles(lib), ["Kept"])

    def test_repeat_rows_in_a_feed_become_one(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "A"), ("one", self.now, self.now + HOUR, "A")))
        self.assertEqual(self.titles(lib), ["A"])

    def test_clear_removes_everything(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "A")))
        lib.clear_guide()
        self.assertEqual(lib.guide_stats(), (0, None))
        self.assertEqual(lib.source(1)["epg_updated_at"], 0)


class Queries(GuideCase):
    def test_channel_list_shows_what_is_on_now(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now - 2 * HOUR, self.now - HOUR, "Earlier"),
                             ("one", self.now - HOUR, self.now + HOUR, "Current")))
        rows = lib.channels(1)
        self.assertEqual([(r["name"], r["now_title"]) for r in rows], [("One", "Current")])

    def plan(self, lib, sql, args):
        return [r[3] for r in lib.conn.execute("EXPLAIN QUERY PLAN " + sql, args)]

    def assert_guide_ids_come_first(self, steps):
        """Starting from the programmes turned a 0.1 s list into half an hour, which only shows with a full guide."""
        keys = next(i for i, s in enumerate(steps) if s.startswith("SCAN k"))
        programmes = next(i for i, s in enumerate(steps) if s.startswith("SEARCH p "))
        self.assertLess(keys, programmes, steps)
        self.assertIn("epg_key=?", steps[programmes])

    def test_on_now_goes_from_guide_ids_to_their_programmes(self):
        lib = self.library()
        self.assert_guide_ids_come_first(self.plan(
            lib, "WITH keys AS (SELECT DISTINCT epg_key FROM channels)" + db.ON_NOW, {"sid": 1, "now": self.now}))

    def test_catchup_search_goes_from_guide_ids_to_their_programmes(self):
        lib = self.library()
        calls = []
        lib.conn.set_trace_callback(calls.append)
        lib.search_catchup(1, "show")
        lib.conn.set_trace_callback(None)
        sql = next(c for c in calls if c.lstrip().startswith("WITH keys"))
        self.assert_guide_ids_come_first(self.plan(lib, sql, {}))

    def test_title_gets_a_search_key(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "أحلام")))
        self.assertEqual(lib.conn.execute("SELECT skey FROM epg_titles").fetchone()[0], "احلام")

    def test_removing_a_source_removes_its_titles(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "A")))
        lib.remove_source(1)
        self.assertEqual(lib.conn.execute("SELECT COUNT(*) FROM epg_titles").fetchone()[0], 0)


class ProgrammeSearch(GuideCase):
    def found(self, lib, text="show"):
        return [(r["title"], r["name"]) for r in lib.search_programmes(1, text)]

    def test_now_and_later_soonest_first(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now + 2 * HOUR, self.now + 3 * HOUR, "Show Later"),
                             ("one", self.now - HOUR, self.now + HOUR, "Show Now")))
        self.assertEqual(self.found(lib), [("Show Now", "One"), ("Show Later", "One")])

    def test_finished_programmes_are_left_out(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now - 3 * HOUR, self.now - 2 * HOUR, "Show Over")))
        self.assertEqual(self.found(lib), [])

    def test_filler_titles_are_left_out_but_real_ones_stay(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "TimeShift 23"),
                             ("one", self.now + HOUR, self.now + 2 * HOUR, "TimeShift"),
                             ("one", self.now + 2 * HOUR, self.now + 3 * HOUR, "Time Shift 04"),
                             ("one", self.now + 3 * HOUR, self.now + 4 * HOUR, "Timeshifters")))
        self.assertEqual(self.found(lib, "time"), [("Timeshifters", "One")])

    def test_channels_sharing_a_guide_id_give_one_result_the_first_channel(self):
        lib = self.library()
        lib.conn.execute("INSERT INTO channels(source_id, num, name, url, epg_key) VALUES(1, 9, 'One HD', 'http://a/9', 'one')")
        lib.conn.commit()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "Show")))
        rows = lib.search_programmes(1, "show")
        self.assertEqual([(r["name"], r["url"], r["num"]) for r in rows], [("One", "http://a/1", 1)])

    def test_hidden_categories_stay_hidden(self):
        lib = self.library()
        lib.conn.execute("UPDATE channels SET grp='Adults'")
        lib.conn.commit()
        lib.set_groups_hidden(1, "live", ["Adults"], True)
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "Show")))
        self.assertEqual(self.found(lib), [])

    def test_arabic_spelling_variants_match(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now, self.now + HOUR, "أحلام")))
        self.assertEqual(self.found(lib, "احلام"), [("أحلام", "One")])

    def test_a_channel_without_a_guide_has_no_range(self):
        lib = self.library()
        self.assertEqual(lib.guide_range(1, "none"), (None, None))


class Upgrade(GuideCase):
    def old_library(self):
        conn = sqlite3.connect(db.DB_PATH)
        conn.executescript(OLD_PROGRAMMES)
        rows = [(1, "one", self.now, self.now + HOUR, "Show", "About it"), (1, "one", self.now, self.now + HOUR, "Show", "Twice"),
                (1, "one", self.now + HOUR, self.now + 2 * HOUR, "Next", "")]
        conn.executemany("INSERT INTO programmes VALUES(?,?,?,?,?,?)", rows)
        conn.commit()
        conn.close()

    def test_the_guide_survives_and_a_backup_is_made(self):
        self.old_library()
        conn = db.connect()
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM programmes").fetchone()[0], 2)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM epg_titles").fetchone()[0], 2)
        self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='programmes_old'").fetchone())
        backup = sqlite3.connect(db.DB_PATH.with_name("library-before-1.9.db"))
        self.addCleanup(backup.close)
        self.assertEqual(backup.execute("SELECT COUNT(*) FROM programmes").fetchone()[0], 3)

    def test_an_interrupted_upgrade_finishes_next_time(self):
        self.old_library()
        conn = sqlite3.connect(db.DB_PATH)
        conn.execute("DROP INDEX ix_programmes")
        conn.execute("ALTER TABLE programmes RENAME TO programmes_old")
        conn.commit()
        conn.close()
        conn = db.connect()
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM programmes").fetchone()[0], 2)

    def test_opening_twice_changes_nothing(self):
        self.old_library()
        db.connect().close()
        conn = db.connect()
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM programmes").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()

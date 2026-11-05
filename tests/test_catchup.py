"""Catch-up: what the archive holds, how its URLs are built. Run: python -m unittest discover tests"""
import calendar
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streampilot import db, sources  # noqa: E402
from test_guide import DAY, HOUR, GuideCase, xmltv  # noqa: E402

CHANNEL = {"archive_days": 3, "stream_id": 77, "catchup_mode": "xc", "catchup_source": "",
           "url": "http://host:8080/live/me/p%2Fw/77.ts"}
SOURCE = {"server_tz": "Europe/Amsterdam", "server_offset": 3600}


def epoch(*parts):
    return calendar.timegm((*parts, 0, 0, 0))


class Reach(unittest.TestCase):
    NOW = 2_000_000_000

    def ok(self, start, channel=CHANNEL):
        return db.catchup_ok(channel, {"start": self.NOW - start}, self.NOW)

    def test_inside_the_archive(self):
        self.assertTrue(self.ok(HOUR))
        self.assertTrue(self.ok(2.9 * DAY))

    def test_past_the_exact_limit_is_refused(self):
        self.assertFalse(self.ok(3 * DAY))
        self.assertFalse(self.ok(3.1 * DAY))

    def test_a_margin_is_kept_at_the_old_edge(self):
        self.assertFalse(self.ok(3 * DAY - 100))
        self.assertTrue(self.ok(3 * DAY - 400))

    def test_not_started_is_refused(self):
        self.assertFalse(self.ok(-HOUR))
        self.assertFalse(self.ok(10))

    def test_on_now_works_once_it_has_been_on_a_moment(self):
        self.assertTrue(self.ok(120))

    def test_channels_without_an_archive(self):
        self.assertFalse(self.ok(HOUR, {"archive_days": 0}))


class Urls(unittest.TestCase):
    def test_start_is_on_the_servers_clock(self):
        url = sources.catchup_url(SOURCE, CHANNEL, epoch(2026, 10, 30, 11) + 25 * 60, 45)
        self.assertEqual(url, "http://host:8080/timeshift/me/p%2Fw/45/2026-10-30:12-25/77.ts")

    def test_clock_changes_follow_the_zone(self):
        """Amsterdam moved from +2 to +1 on 25 Oct 2026: a fixed offset would be an hour out before it."""
        self.assertIn("/2026-10-24:14-00/", sources.catchup_url(SOURCE, CHANNEL, epoch(2026, 10, 24, 12), 30))
        self.assertIn("/2026-10-26:13-00/", sources.catchup_url(SOURCE, CHANNEL, epoch(2026, 10, 26, 12), 30))

    def test_unknown_zone_uses_the_servers_offset(self):
        for zone in ("", "Not/AZone"):
            source = dict(SOURCE, server_tz=zone)
            self.assertIn("/2026-10-30:12-00/", sources.catchup_url(source, CHANNEL, epoch(2026, 10, 30, 11), 30))


class ServerClock(unittest.TestCase):
    def test_read_from_login(self):
        info = {"server_info": {"timezone": "Europe/Amsterdam", "timestamp_now": 1793411801,
                                "time_now": "2026-10-31 02:56:41"}}
        self.assertEqual(sources.server_clock(info), ("Europe/Amsterdam", 3600))

    def test_missing_or_odd_answers(self):
        for info in (None, {}, {"server_info": None}, {"server_info": {"time_now": "soon", "timestamp_now": 1}}):
            self.assertEqual(sources.server_clock(info), ("", 0))


class Detection(unittest.TestCase):
    def fetch(self, streams):
        x = mock.Mock(base="http://h", u="u", p="p", user="u", password="p")
        x.login.return_value = {"server_info": {"timezone": "Europe/Amsterdam"}}
        x.categories.return_value = {}
        x.items.return_value = streams
        with mock.patch.object(sources, "Xtream", return_value=x):
            return sources.fetch_xtream(dict(name="x"), lambda _m: None)

    def test_only_channels_flagged_as_archived(self):
        channels, _url, clock = self.fetch([
            {"stream_id": 1, "tv_archive": 1, "tv_archive_duration": "7"},
            {"stream_id": "2", "tv_archive": "1", "tv_archive_duration": 3},
            {"stream_id": 3, "tv_archive": 0, "tv_archive_duration": 7},
            {"stream_id": 4},
        ])
        self.assertEqual([(c["stream_id"], c["archive_days"]) for c in channels], [(1, 7), (2, 3), (3, 0), (4, 0)])
        self.assertEqual(clock[0], "Europe/Amsterdam")


class CatchupSearch(GuideCase):
    def archived(self, days=3):
        lib = self.library()
        lib.conn.execute("UPDATE channels SET stream_id=77, archive_days=?", (days,))
        lib.conn.commit()
        return lib

    def found(self, lib, text="show"):
        return [r["title"] for r in lib.search_catchup(1, text)]

    def test_finished_programmes_newest_first(self):
        lib = self.archived()
        self.load(lib, xmltv(("one", self.now - 5 * HOUR, self.now - 4 * HOUR, "Show Older"),
                             ("one", self.now - 3 * HOUR, self.now - 2 * HOUR, "Show Newer")))
        self.assertEqual(self.found(lib), ["Show Newer", "Show Older"])

    def test_on_now_and_later_stay_in_the_guide_row(self):
        lib = self.archived()
        self.load(lib, xmltv(("one", self.now - HOUR, self.now + HOUR, "Show Now"),
                             ("one", self.now + HOUR, self.now + 2 * HOUR, "Show Later")))
        self.assertEqual(self.found(lib), [])

    def test_past_the_archive_is_left_out(self):
        lib = self.archived(days=1)
        self.load(lib, xmltv(("one", self.now - 2 * DAY, self.now - 2 * DAY + HOUR, "Show Gone"),
                             ("one", self.now - 3 * HOUR, self.now - 2 * HOUR, "Show Kept")))
        self.assertEqual(self.found(lib), ["Show Kept"])

    def test_channels_without_an_archive_are_left_out(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now - 3 * HOUR, self.now - 2 * HOUR, "Show")))
        self.assertEqual(self.found(lib), [])

    def test_filler_is_left_out(self):
        lib = self.archived()
        self.load(lib, xmltv(("one", self.now - 3 * HOUR, self.now - 2 * HOUR, "TimeShift 04")))
        self.assertEqual(self.found(lib, "time"), [])

    def test_results_agree_with_the_archive_check(self):
        lib = self.archived()
        self.load(lib, xmltv(("one", self.now - 3 * HOUR, self.now - 2 * HOUR, "Show")))
        row = lib.search_catchup(1, "show")[0]
        self.assertTrue(db.catchup_ok(row, row))

    def test_a_channel_with_an_archive_wins_over_a_sibling_without(self):
        lib = self.archived()
        lib.conn.execute("INSERT INTO channels(source_id, num, name, url, epg_key) VALUES(1, 0, 'Plain', 'http://a/0', 'one')")
        lib.conn.commit()
        self.load(lib, xmltv(("one", self.now - 3 * HOUR, self.now - 2 * HOUR, "Show")))
        self.assertEqual([r["name"] for r in lib.search_catchup(1, "show")], ["One"])


class Upgrade(GuideCase):
    def test_older_library_gains_the_columns_and_refreshes_soon(self):
        conn = db.connect()
        conn.execute("INSERT INTO sources(name, kind, url, updated_at) VALUES('x', 'xtream', 'http://a', 123)")
        conn.commit()
        conn.close()
        import sqlite3
        conn = sqlite3.connect(db.DB_PATH)
        for table, column in (("channels", "stream_id"), ("channels", "archive_days"), ("channels", "catchup_mode"),
                              ("channels", "catchup_source"), ("sources", "server_tz"), ("sources", "server_offset"),
                              ("sources", "history_at"), ("sources", "history_from")):
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.commit()
        conn.close()
        conn = db.connect()
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT updated_at, server_tz FROM sources").fetchone()[:2], (0, ""))
        self.assertEqual(conn.execute("SELECT archive_days, stream_id FROM channels").fetchall(), [])
        self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='ix_programmes_stop'").fetchone())


if __name__ == "__main__":
    unittest.main()

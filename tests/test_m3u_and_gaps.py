"""Catch-up from M3U playlists, and filling in past programmes. Run: python -m unittest discover tests"""
import base64
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streampilot import sources  # noqa: E402
from test_guide import DAY, HOUR, GuideCase, xmltv  # noqa: E402

START = 1_800_000_000  # 2027-01-15 08:00:00 UTC
NOW = START + 7200


def channel(url="http://a/ch1/index.m3u8", mode="", source=""):
    return {"url": url, "catchup_mode": mode, "catchup_source": source}


class Tags(unittest.TestCase):
    def parsed(self, text):
        fd, path = tempfile.mkstemp()
        os.close(fd)
        self.addCleanup(os.remove, path)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return sources.parse_m3u(path)[0]

    def test_tags_on_a_channel(self):
        c = self.parsed('#EXTM3U\n#EXTINF:-1 catchup="append" catchup-days="7" catchup-source="?t={utc}",One\nhttp://a/1\n')[0]
        self.assertEqual((c["catchup_mode"], c["archive_days"], c["catchup_source"]), ("append", 7, "?t={utc}"))

    def test_tags_on_the_header_apply_to_all_and_a_channel_can_override(self):
        rows = self.parsed('#EXTM3U catchup="shift" catchup-days="3"\n#EXTINF:-1,One\nhttp://a/1\n'
                           '#EXTINF:-1 catchup-days="1",Two\nhttp://a/2\n')
        self.assertEqual([(c["catchup_mode"], c["archive_days"]) for c in rows], [("shift", 3), ("shift", 1)])

    def test_no_tags_no_catchup(self):
        self.assertNotIn("archive_days", self.parsed("#EXTM3U\n#EXTINF:-1,One\nhttp://a/1\n")[0])

    def test_kinds_and_their_other_names(self):
        for tag, mode in (("fs", "flussonic"), ("flussonic-ts", "flussonic"), ("xc", "xc"), ("timeshift", "shift")):
            self.assertEqual(sources.catchup_fields({"catchup": tag}, {})["catchup_mode"], mode)

    def test_days_alone_mean_the_shift_style(self):
        for tag in ("timeshift", "tvg-rec", "catchup-days"):
            self.assertEqual(sources.catchup_fields({tag: "3"}, {}), {
                "catchup_mode": "shift", "archive_days": 3, "catchup_source": ""})

    def test_a_template_alone_means_the_default_style(self):
        self.assertEqual(sources.catchup_fields({"catchup-source": "http://a/{utc}"}, {})["catchup_mode"], "default")

    def test_missing_days_get_the_usual_default(self):
        self.assertEqual(sources.catchup_fields({"catchup": "shift"}, {})["archive_days"], sources.DEFAULT_CATCHUP_DAYS)

    def test_styles_that_need_a_template_without_one_are_ignored(self):
        self.assertEqual(sources.catchup_fields({"catchup": "append"}, {}), {})
        self.assertEqual(sources.catchup_fields({"catchup": "default"}, {}), {})

    def test_unknown_style_is_ignored(self):
        self.assertEqual(sources.catchup_fields({"catchup": "vod", "catchup-days": "3"}, {}), {})


class Urls(unittest.TestCase):
    def url(self, c, minutes=30):
        with mock.patch.object(sources.time, "time", return_value=NOW):
            return sources.catchup_url({"server_tz": "", "server_offset": 0}, c, START, minutes)

    def test_default_uses_the_template_alone(self):
        self.assertEqual(self.url(channel(mode="default", source="http://b/{utc}/{utcend}")),
                         f"http://b/{START}/{START + 1800}")

    def test_append_adds_to_the_stream_url(self):
        self.assertEqual(self.url(channel("http://a/1.ts", "append", "?utc=${start}&lutc=${now}")),
                         f"http://a/1.ts?utc={START}&lutc={NOW}")

    def test_shift(self):
        self.assertEqual(self.url(channel("http://a/1.ts", "shift")), f"http://a/1.ts?utc={START}&lutc={NOW}")

    def test_shift_when_the_url_has_a_query_already(self):
        self.assertEqual(self.url(channel("http://a/1?k=2", "shift")), f"http://a/1?k=2&utc={START}&lutc={NOW}")

    def test_template_fields(self):
        source = "x/{Y}-{m}-{d}/{H}{M}{S}/{duration}/{duration:60}/${duration}/{offset:60}/{lutc}"
        self.assertEqual(self.url(channel(mode="default", source=source)),
                         f"x/2027-01-15/080000/1800/30/1800/120/{NOW}")

    def test_unknown_fields_are_left_alone(self):
        self.assertEqual(self.url(channel(mode="default", source="x/{nope}/{utc}")), f"x/{{nope}}/{START}")

    def test_flussonic_hls(self):
        self.assertEqual(self.url(channel("http://a/ch/index.m3u8?token=1", "flussonic")),
                         f"http://a/ch/index-{START}-1800.m3u8?token=1")

    def test_flussonic_mpegts(self):
        self.assertEqual(self.url(channel("http://a/ch/mpegts", "flussonic")), f"http://a/ch/timeshift_abs-{START}.ts")

    def test_xtream_style_from_an_m3u_url(self):
        c = channel("http://a:80/me/pw/77.ts", "xc")
        self.assertEqual(self.url(c), "http://a:80/timeshift/me/pw/30/2027-01-15:08-00/77.ts")


class PlainPlaylistFromAnXtreamServer(unittest.TestCase):
    def link(self, channels, streams=(), error=None):
        x = mock.Mock()
        x.login.side_effect = error
        x.login.return_value = {"server_info": {"timezone": "Europe/Amsterdam"}}
        x.items.return_value = list(streams)
        with mock.patch.object(sources, "Xtream", return_value=x) as made:
            return sources.link_xtream_channels({"url": "", "username": "", "password": ""}, channels), made

    def test_days_come_from_the_server_matched_by_stream_id(self):
        rows = [{"url": "http://a/live/me/p%40w/77.ts"}, {"url": "http://a/me/p%40w/78"}]
        clock, made = self.link(rows, [{"stream_id": 77, "tv_archive": 1, "tv_archive_duration": 3},
                                       {"stream_id": 78, "tv_archive": 0}])
        self.assertEqual(rows[0]["archive_days"], 3)
        self.assertEqual(rows[0]["catchup_mode"], "xc")
        self.assertEqual(rows[1]["archive_days"], 0)
        self.assertEqual(made.call_args[0][0]["password"], "p@w")
        self.assertEqual(clock[0], "Europe/Amsterdam")

    def test_a_playlist_with_its_own_tags_is_left_alone(self):
        rows = [{"url": "http://a/me/pw/77.ts", "archive_days": 2}]
        _clock, made = self.link(rows)
        made.assert_not_called()
        self.assertEqual(rows[0]["archive_days"], 2)

    def test_other_urls_ask_nobody(self):
        _clock, made = self.link([{"url": "http://a/stream/index.m3u8"}, {"url": "http://a/1"}])
        made.assert_not_called()

    def test_a_server_that_isnt_xtream_changes_nothing(self):
        rows = [{"url": "http://a/me/pw/77.ts"}]
        clock, _made = self.link(rows, error=sources.SourceError("no"))
        self.assertIsNone(clock)
        self.assertNotIn("archive_days", rows[0])


def b64(text):
    return base64.b64encode(text.encode()).decode()


class FillGaps(GuideCase):
    def library(self):
        lib = super().library()
        lib.conn.execute("UPDATE channels SET stream_id=77, archive_days=3, catchup_mode='xc'")
        lib.conn.commit()
        return lib

    def fill(self, lib, answers, keep_days=7, stopped=lambda: False):
        x = mock.Mock()
        x.call.side_effect = answers
        with mock.patch.object(sources, "Xtream", return_value=x), mock.patch.object(sources, "FILL_PAUSE", 0):
            added = sources.fill_gaps(lib.conn, lib.source(1), lambda _m: None, keep_days, stopped)
        return added, x

    def three_channels(self, lib):
        lib.conn.executemany("INSERT INTO channels(source_id, num, name, url, epg_key, stream_id, archive_days)"
                             " VALUES(?,?,?,?,?,?,?)",
                             [(1, n, f"C{n}", f"http://a/{n}", f"key{n}", n, 3) for n in (2, 3)])
        lib.conn.commit()

    def test_closing_the_app_stops_it_and_the_next_run_carries_on(self):
        lib = self.library()
        self.three_channels(lib)
        answers = iter([False, False, True])
        _added, x = self.fill(lib, [self.listing()] * 3, stopped=lambda: next(answers))
        self.assertEqual(x.call.call_count, 2)
        self.assertEqual(lib.source(1)["history_from"], "key3")
        self.assertEqual(lib.source(1)["history_at"], 0)
        _added, x = self.fill(lib, [self.listing()] * 3)
        self.assertEqual(x.call.call_count, 1)  # only the channel still to do
        self.assertEqual(lib.source(1)["history_from"], "")
        self.assertGreater(lib.source(1)["history_at"], 0)

    def test_giving_up_keeps_the_place_too(self):
        lib = self.library()
        self.three_channels(lib)
        lib.conn.execute("INSERT INTO channels(source_id, num, name, url, epg_key, stream_id, archive_days)"
                         " VALUES(1, 4, 'C4', 'http://a/4', 'key4', 4, 3)")
        lib.conn.commit()
        with self.assertRaises(sources.SourceError):
            self.fill(lib, [self.listing()] + [sources.SourceError("x")] * 3)
        self.assertEqual(lib.source(1)["history_from"], "key2")

    def test_clearing_the_guide_starts_over(self):
        lib = self.library()
        self.three_channels(lib)
        self.fill(lib, [self.listing()] * 3, stopped=iter([False, True]).__next__)
        lib.clear_guide()
        self.assertEqual((lib.source(1)["history_from"], lib.source(1)["history_at"]), ("", 0))

    def listing(self, *rows):
        return {"epg_listings": [{"start_timestamp": str(a), "stop_timestamp": str(b), "title": b64(t),
                                  "description": b64(t + " about")} for a, b, t in rows]}

    def test_empty_time_is_filled(self):
        lib = self.library()
        added, x = self.fill(lib, [self.listing((self.now - 2 * DAY, self.now - 2 * DAY + HOUR, "Back Then"))])
        self.assertEqual(added, 1)
        x.call.assert_called_once_with("get_simple_data_table", stream_id=77)
        row = lib.schedule(1, "one", self.now - 3 * DAY, self.now)[0]
        self.assertEqual((row["title"], row["descr"]), ("Back Then", "Back Then about"))

    def test_the_new_rows_are_searchable_and_watchable(self):
        lib = self.library()
        self.fill(lib, [self.listing((self.now - DAY, self.now - DAY + HOUR, "Back Then"))])
        self.assertEqual([r["title"] for r in lib.search_catchup(1, "back then")], ["Back Then"])

    def test_what_is_stored_wins_even_with_slightly_different_times(self):
        lib = self.library()
        self.load(lib, xmltv(("one", self.now - 2 * HOUR, self.now - HOUR, "Stored")))
        added, _x = self.fill(lib, [self.listing((self.now - 2 * HOUR + 60, self.now - HOUR + 60, "Other"))])
        self.assertEqual(added, 0)
        self.assertEqual(self.titles(lib), ["Stored"])

    def test_future_and_too_old_rows_are_skipped(self):
        lib = self.library()
        added, _x = self.fill(lib, [self.listing((self.now + HOUR, self.now + 2 * HOUR, "Later"),
                                                 (self.now - 9 * DAY, self.now - 9 * DAY + HOUR, "Long Gone"))])
        self.assertEqual(added, 0)

    def test_it_marks_when_it_ran(self):
        lib = self.library()
        self.fill(lib, [self.listing()])
        self.assertGreater(lib.source(1)["history_at"], 0)

    def test_channels_sharing_a_guide_id_are_asked_about_once(self):
        lib = self.library()
        lib.conn.execute("INSERT INTO channels(source_id, num, name, url, epg_key, stream_id, archive_days)"
                         " VALUES(1, 2, 'One HD', 'http://a/2', 'one', 78, 3)")
        lib.conn.commit()
        _added, x = self.fill(lib, [self.listing()])
        self.assertEqual(x.call.call_count, 1)

    def test_channels_without_catchup_are_not_asked_about(self):
        lib = self.library()
        lib.conn.execute("UPDATE channels SET archive_days=0")
        lib.conn.commit()
        _added, x = self.fill(lib, [])
        x.call.assert_not_called()

    def test_one_failing_channel_is_skipped(self):
        lib = self.library()
        lib.conn.execute("INSERT INTO channels(source_id, num, name, url, epg_key, stream_id, archive_days)"
                         " VALUES(1, 2, 'Two', 'http://a/2', 'two', 78, 3)")
        lib.conn.commit()
        added, _x = self.fill(lib, [sources.SourceError("x"),
                                    self.listing((self.now - DAY, self.now - DAY + HOUR, "Kept"))])
        self.assertEqual(added, 1)

    def test_it_gives_up_when_the_provider_keeps_failing(self):
        lib = self.library()
        rows = [(1, n, f"C{n}", f"http://a/{n}", f"k{n}", n, 3) for n in range(10, 20)]
        lib.conn.executemany("INSERT INTO channels(source_id, num, name, url, epg_key, stream_id, archive_days)"
                             " VALUES(?,?,?,?,?,?,?)", rows)
        lib.conn.commit()
        with self.assertRaises(sources.SourceError):
            self.fill(lib, [sources.SourceError("x")] * 20)
        self.assertEqual(lib.source(1)["history_at"], 0)  # so the next refresh tries again

    def test_plain_text_titles_still_work(self):
        self.assertEqual(sources._decoded("Not base64!"), "Not base64!")
        self.assertEqual(sources._decoded(b64("أحلام")), "أحلام")
        self.assertEqual(sources._decoded(None), "")


if __name__ == "__main__":
    unittest.main()

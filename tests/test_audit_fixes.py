import gzip
import json
import os
import sys
import time
import tracemalloc
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tavuro import sources
from tavuro.player import VideoView, safe_lang
from test_guide import GuideCase, xmltv

U, P = sources.USER_TOKEN, sources.PASS_TOKEN


class LoginGoesOnlyToItsOwnServer(unittest.TestCase):
    A = {"kind": "xtream", "url": "prov-a.test:8080", "username": "alice", "password": "pw-A"}
    B = {"kind": "xtream", "url": "http://prov-b.test:8080", "username": "bob", "password": "pw-B"}

    def test_own_server_gets_the_login(self):
        self.assertEqual(sources.stream_address(self.A, f"http://prov-a.test:8080/live/{U}/{P}/11.ts"),
                         "http://prov-a.test:8080/live/alice/pw-A/11.ts")

    def test_another_server_gets_no_login(self):
        url = sources.stream_address(self.B, f"http://prov-a.test:8080/live/{U}/{P}/11.ts")
        self.assertNotIn("bob", url)
        self.assertNotIn("pw-B", url)

    def test_a_lookalike_host_gets_no_login(self):
        url = sources.stream_address(self.A, f"http://prov-a.test:8080.evil.test/live/{U}/{P}/1.ts")
        self.assertNotIn("pw-A", url)

    def test_a_playlist_that_writes_the_placeholders_gets_no_login(self):
        m3u = {"kind": "m3u", "url": "http://lists.test/p.m3u", "username": "alice", "password": "pw-A"}
        self.assertNotIn("pw-A", sources.stream_address(m3u, f"http://lists.test/{U}/{P}/1.ts"))

    def test_replays_use_the_playlist_the_row_came_from(self):
        from tavuro import ui
        win = mock.MagicMock()
        win._playing_kind.return_value = ui.LIVE
        row = {"id": 1, "name": "A one", "url": "x"}
        win.previous = (row, [row], 0, 7)
        win.play_source = 7
        win.play_list, win.play_index = [row, row], 0
        win._playing_vod.return_value = False
        ui.MainWindow.last_channel(win)
        self.assertEqual(win.play_row.call_args.kwargs["sid"], 7)
        win.play_row.reset_mock()
        win._playing_kind.return_value = "other"
        ui.MainWindow.zap(win, 1)
        self.assertEqual(win.play_row.call_args.kwargs["sid"], 7)


class TrackLanguagesStayLanguages(unittest.TestCase):
    def test_only_language_codes_are_kept(self):
        for good in ("en", "eng", "pt-BR", "zh_Hant"):
            self.assertEqual(safe_lang(good), good)
        for bad in ("fr,stream-record=/tmp/x.mkv", "en=1", "e", "", None, "eng]"):
            self.assertEqual(safe_lang(bad), "")

    def options(self, session_audio=None, session_subs=None, audio="", subs=""):
        view = types.SimpleNamespace(_session_audio=session_audio, _session_subs=session_subs,
                                     preferred_audio=audio, preferred_subs=subs, _chosen={})
        return VideoView._track_options(view)

    def test_values_are_quoted_so_a_comma_cant_start_an_option(self):
        opts = self.options(session_audio="eng", audio="deu", subs="fra")
        self.assertEqual(opts["alang"], "[eng,deu]")
        self.assertEqual(opts["slang"], "[fra]")
        joined = ",".join(f"{k}={v}" for k, v in opts.items())
        self.assertEqual(joined.count("="), len(opts))

    def test_a_poisoned_language_never_reaches_mpv(self):
        opts = self.options(session_audio="fr,stream-record=/tmp/x.mkv", session_subs="en,stream-record=/tmp/y")
        self.assertFalse(any("stream-record" in v for v in opts.values()))

    def test_subtitles_off_still_works(self):
        opts = self.options(subs="off")
        self.assertEqual((opts["slang"], opts["sid"]), ("", "no"))


class PlaylistParsingIsLinear(unittest.TestCase):
    def test_long_attribute_and_name_runs_are_fast(self):
        t = time.monotonic()
        sources.ATTR_RE.findall("#EXTINF:" + "a" * 200_000)
        sources.episode_of("a" + "-" * 200_000 + "x")
        sources.episode_of("Show S1" + " " * 200_000 + "x")
        self.assertLess(time.monotonic() - t, 1.0)

    def test_episode_names_still_split(self):
        for name, show, season, episode in (
                ("The Show S01E02", "The Show", 1, 2), ("The.Show.S1.E12.1080p", "The.Show", 1, 12),
                ("Show - s03 e04", "Show", 3, 4), ("Show | S10E100", "Show", 10, 100)):
            m, got = sources.episode_of(name)
            self.assertEqual((got, int(m["season"]), int(m["episode"])), (show, season, episode), name)
        self.assertIsNone(sources.episode_of("Movie (2020)")[0])

    def test_attributes_still_parse(self):
        line = '#EXTINF:-1 tvg-id="a.b" tvg-logo="http://l/x.png" group-title="News",Name'
        head, _name = sources._split_extinf(line)
        self.assertEqual(dict(sources.ATTR_RE.findall(head)),
                         {"tvg-id": "a.b", "tvg-logo": "http://l/x.png", "group-title": "News"})


class ParsedSizeIsCapped(GuideCase):
    def gz(self, name, text):
        path = Path(self.dir.name) / name
        path.write_bytes(gzip.compress(text.encode()))
        return str(path)

    def test_playlist_entry_count_is_capped(self):
        path = self.gz("p.m3u", "#EXTM3U\n" + "#EXTINF:,\nh\n" * 101)
        with mock.patch.object(sources, "MAX_M3U_ENTRIES", 100):
            with self.assertRaisesRegex(sources.SourceError, "more than 100 entries"):
                sources.parse_m3u(path)

    def test_playlist_parse_stops_when_asked(self):
        path = self.gz("p.m3u", "#EXTM3U\n" + "#EXTINF:,\nh\n" * 30_000)
        with self.assertRaisesRegex(sources.SourceError, "stopped"):
            sources.parse_m3u(path, stopped=lambda: True)

    def test_guide_junk_is_released(self):
        lib = self.library()
        path = self.gz("junk.xml", "<tv>" + "<x/>" * 200_000 + "</tv>")
        tracemalloc.start()
        sources.import_xmltv(lib.conn, 1, path, lambda _m: None, "guide")
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertLess(peak, 8 << 20)

    def test_wrapped_guide_entries_are_refused(self):
        lib = self.library()
        body = "".join("<programme start='20300101000000 +0000' channel='one'><title>T</title></programme>"
                       for _ in range(sources.MAX_GUIDE_ITEM))
        with self.assertRaisesRegex(sources.SourceError, "too large"):
            sources.import_xmltv(lib.conn, 1, self.gz("w.xml", f"<tv><w>{body}</w></tv>"), lambda _m: None, "guide")

    def test_normal_guide_still_loads(self):
        lib = self.library()
        now = self.now
        self.assertEqual(self.load(lib, xmltv(("one", now, now + 3600, "News"))), 1)

    def test_xtream_answer_object_count_is_capped(self):
        x = sources.Xtream({"url": "h", "username": "u", "password": "p", "user_agent": ""})
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.read1.side_effect = [("[" + "{}," * 50 + "{}]").encode(), b""]
        with mock.patch.object(sources, "MAX_API_OBJECTS", 40), \
                mock.patch.object(sources.urllib.request, "urlopen", return_value=resp):
            with self.assertRaisesRegex(sources.SourceError, "more than 40 entries"):
                x.items("get_live_streams")


class ImpossibleDates(GuideCase):
    def test_impossible_programme_times_are_skipped(self):
        lib = self.library()
        now = self.now
        text = ('<tv><channel id="one"><display-name>One</display-name></channel>'
                '<programme start="00010101000000 +2359" stop="99991231235959 -2359" channel="one"><title>Bad</title>'
                '</programme></tv>')
        self.assertEqual(self.load(lib, text), 0)
        self.assertEqual(self.load(lib, xmltv(("one", now, now + 3600, "Good"))), 1)

    def test_impossible_expiry_is_unknown(self):
        for value in ("1e15", "inf", "-5", "1e999"):
            self.assertEqual(sources.account_summary({"user_info": {"exp_date": value}})["expires"], 0, value)
        self.assertEqual(sources.account_summary({"user_info": {"exp_date": "1900000000"}})["expires"], 1900000000)

    def test_showing_a_stored_bad_value_never_raises(self):
        from tavuro import common, ui
        for bad in (-62135683140, 253402387139, 10 ** 15):
            self.assertEqual(common.day_name(bad), "")
            self.assertEqual(common.day_offset(bad), 0)
            self.assertIn("unknown", ui.account_text(json.dumps({"expires": bad})))


class OldBackupHoldsNoLogin(unittest.TestCase):
    def test_logins_and_addresses_are_blanked_and_the_file_compacted(self):
        import sqlite3
        import tempfile
        from tavuro import db
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / db.BACKUP_NAME
            b = sqlite3.connect(path)
            b.execute("CREATE TABLE sources(id INTEGER, url TEXT, username TEXT, password TEXT, epg_url TEXT)")
            b.execute("CREATE TABLE channels(id INTEGER, url TEXT)")
            b.execute("CREATE TABLE programmes(title TEXT)")
            b.execute("INSERT INTO sources VALUES(1, 'http://p.test', 'me', 'Secret-4410', 'http://g/?password=Secret-4410')")
            b.execute("INSERT INTO channels VALUES(1, 'http://p.test/live/me/Secret-4410/1.ts')")
            b.execute("INSERT INTO programmes VALUES('News')")
            b.commit()
            b.close()
            db.scrub_backup(path)
            db.scrub_backup(path)
            self.assertNotIn(b"Secret-4410", path.read_bytes())
            b = sqlite3.connect(path)
            self.assertEqual(b.execute("SELECT url, username, password, epg_url FROM sources").fetchone(), ("", "", "", ""))
            self.assertEqual(b.execute("SELECT title FROM programmes").fetchone(), ("News",))
            b.close()

    def test_no_backup_is_fine(self):
        from tavuro import db
        db.scrub_backup(Path("does-not-exist") / db.BACKUP_NAME)


class PlaylistNamedLogins(unittest.TestCase):
    def channels(self, n):
        return [{"url": f"http://h{i}.test/u{i}/p{i}/{i}.ts"} for i in range(n)]

    def test_only_a_few_servers_are_asked(self):
        with mock.patch.object(sources, "Xtream") as X:
            X.return_value.login.return_value = {}
            X.return_value.items.return_value = []
            sources.link_xtream_channels({"user_agent": ""}, self.channels(10))
        self.assertEqual(X.call_count, sources.MAX_LINKED_LOGINS)

    def test_closing_stops_it(self):
        with mock.patch.object(sources, "Xtream") as X:
            with self.assertRaisesRegex(sources.SourceError, "stopped"):
                sources.link_xtream_channels({"user_agent": ""}, self.channels(5), stopped=lambda: True)
        X.assert_not_called()


class MacDolbyVisionWindow(unittest.TestCase):
    def test_the_window_has_the_apps_keys_and_volume(self):
        from tavuro import player
        args = player.dolby_vision_args("/opt/homebrew/bin/mpv", "/tmp/sp/mpv.sock", "UA/1", "/tmp/sp/input.conf",
                                        volume=140, muted=False)
        self.assertEqual(args[0], "/opt/homebrew/bin/mpv")
        self.assertIn("--input-conf=/tmp/sp/input.conf", args)
        self.assertIn("--volume=140", args)
        self.assertIn("--volume-max=200", args)
        vod = player.dolby_vision_keys(live=False, seek_step=25)
        self.assertIn("LEFT seek -25", vod)
        self.assertIn("RIGHT seek 25", vod)
        self.assertIn("Shift+RIGHT seek 60", vod)
        self.assertIn("UP add volume 5", vod)
        live = player.dolby_vision_keys(live=True, seek_step=25)
        self.assertIn("LEFT add volume -5", live)
        self.assertNotIn("seek", live)

    def test_the_address_is_not_on_the_command_line(self):
        from tavuro import player
        args = player.dolby_vision_args("/opt/homebrew/bin/mpv", "/tmp/sp/mpv.sock", "UA/1")
        joined = " ".join(args)
        self.assertNotIn("http", joined.replace("protocol_whitelist=[http,https", ""))
        self.assertIn("--input-ipc-server=/tmp/sp/mpv.sock", args)
        self.assertIn("--vo=gpu-next", args)
        self.assertIn("--gpu-context=macvk", args)
        self.assertTrue(any(a.startswith("--stream-lavf-o=") and "protocol_whitelist" in a for a in args))


    def test_mpv_lets_go_of_the_old_callback_before_it_is_freed(self):
        """On a Mac, mpv's video thread may be calling it just as the app closes: that crashed."""
        import weakref
        import mpv
        alive, render = [], mpv.MpvRenderContext.__new__(mpv.MpvRenderContext)
        render._handle = None
        view = types.SimpleNamespace(_render=render, makeCurrent=lambda: None, doneCurrent=lambda: None)
        old = lambda: None
        # Plain functions: a Mock would keep the callback alive itself.
        with mock.patch.object(mpv, "_mpv_render_context_set_update_callback",
                               lambda *_a: alive.append(old() is not None)), \
                mock.patch.object(mpv, "_mpv_render_context_free", lambda _handle: None):
            render.update_cb = lambda: None
            old = weakref.ref(render._update_fn_wrapper)
            VideoView._free_render(view)
        self.assertEqual(alive, [False, True])
        self.assertIsNone(old())
        self.assertIsNone(view._render)

    def test_the_packaged_app_uses_its_own_mpv(self):
        import tempfile
        from tavuro import player
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(sys, "_MEIPASS", folder, create=True), \
                mock.patch.object(player.shutil, "which", return_value="/elsewhere/mpv"):
            self.assertEqual(player.mpv_app(), "/elsewhere/mpv")
            program = os.path.join(folder, "mpv")
            with open(program, "w"):
                pass
            os.chmod(program, 0o755)
            self.assertEqual(player.mpv_app(), program)


class PortableCopy(unittest.TestCase):
    def test_marker_next_to_the_exe_selects_its_data_folder(self):
        import tempfile
        from tavuro import system
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            exe = Path(d) / "Tavuro.exe"
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", str(exe)):
                self.assertIsNone(system.portable_dir())
                (Path(d) / system.PORTABLE_MARKER).write_text("portable")
                self.assertEqual(system.portable_dir(), Path(d).resolve() / "data")
                with mock.patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("TAVURO_DATA_DIR", None)
                    self.assertEqual(system.data_dir(), Path(d).resolve() / "data")

    def test_running_from_source_is_never_portable(self):
        from tavuro import system
        self.assertIsNone(system.portable_dir())


if __name__ == "__main__":
    unittest.main()

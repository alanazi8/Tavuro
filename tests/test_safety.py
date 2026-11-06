"""Guardrails for what a playlist or provider can send. Run: python -m unittest discover tests"""
import gzip
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streampilot import sources  # noqa: E402
from streampilot.logos import image_format  # noqa: E402


class ImageFormat(unittest.TestCase):
    def test_known_formats(self):
        self.assertEqual(image_format(b"\x89PNG\r\n\x1a\n...."), "PNG")
        self.assertEqual(image_format(b"\xff\xd8\xff\xe0...."), "JPG")
        self.assertEqual(image_format(b"GIF89a......"), "GIF")
        self.assertEqual(image_format(b"RIFF\x00\x00\x00\x00WEBP"), "WEBP")

    def test_everything_else_is_refused(self):
        for head in (b"", b"<svg xmlns=", b"BM\x00\x00", b"<!DOCTYPE html>", b"RIFF\x00\x00\x00\x00WAVE"):
            self.assertIsNone(image_format(head))


class SizeLimits(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp()
        os.close(fd)
        self.addCleanup(os.remove, self.path)

    def test_gzip_stops_at_the_limit(self):
        with gzip.open(self.path, "wb") as f:
            f.write(b"x" * 100_000)
        with mock.patch.object(sources, "MAX_UNPACKED", 1000), sources.open_maybe_gzip(self.path) as f:
            with self.assertRaises(sources.SourceError):
                while f.read(4096):
                    pass

    def test_line_reading_stops_at_the_limit(self):
        with open(self.path, "wb") as f:
            f.write(b"#EXTM3U\n" * 1000)
        with mock.patch.object(sources, "MAX_UNPACKED", 100), sources.open_maybe_gzip(self.path) as f:
            with self.assertRaises(sources.SourceError):
                list(f)

    def test_normal_file_reads_whole(self):
        with gzip.open(self.path, "wb") as f:
            f.write(b"#EXTM3U\n#EXTINF:-1,One\nhttp://a/1\n")
        channels, _epg = sources.parse_m3u(self.path)
        self.assertEqual([c["name"] for c in channels], ["One"])

    def test_api_response_stops_at_the_limit(self):
        with mock.patch.object(sources, "MAX_API_RESPONSE", 10):
            with self.assertRaises(sources.SourceError):
                sources.read_limited(io.BytesIO(b"x" * (2 << 20)), "test")
        self.assertEqual(sources.read_limited(io.BytesIO(b"[1]"), "test"), b"[1]")


class Trickle:
    """A server that sends one byte at a time, for ever."""

    def read1(self, _n):
        return b"x"


class TimeLimits(unittest.TestCase):
    def test_a_trickling_server_is_given_up_on(self):
        clock = iter(range(0, 10_000_000, 7))
        with mock.patch.object(sources.time, "monotonic", lambda: next(clock)):
            with self.assertRaisesRegex(sources.SourceError, "longer than"):
                for _chunk in sources.chunks(Trickle(), "guide", 600):
                    pass

    def test_closing_the_app_stops_a_download(self):
        calls = iter(range(100))
        with self.assertRaisesRegex(sources.SourceError, "stopped"):
            for _chunk in sources.chunks(Trickle(), "guide", 600, lambda: next(calls) > 3):
                pass

    def test_api_answers_have_a_deadline_too(self):
        clock = iter(range(0, 10_000_000, 60))
        with mock.patch.object(sources.time, "monotonic", lambda: next(clock)):
            with self.assertRaises(sources.SourceError):
                sources.read_limited(Trickle(), "get_live_streams")


class PlaylistGuideAddress(unittest.TestCase):
    """A guide address named inside a playlist must be a web address; the viewer's own may be a file."""

    def refresh(self, playlist_epg, own_epg=""):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE sources(id, name, kind, url, user_agent, epg_url, history_at, history_from,"
                     " epg_updated_at)")
        conn.execute("INSERT INTO sources VALUES(1, 'x', 'm3u', 'http://a/p.m3u', '', ?, 0, '', 0)", (own_epg,))
        conn.execute("CREATE TABLE channels(source_id, name)")  # store_channels is mocked: the guide needs one
        conn.execute("INSERT INTO channels VALUES(1, 'One')")
        entries = [{"name": "One", "grp": "G", "logo": "", "tvg_id": "", "type": "", "url": "http://a/1"}]
        fetched = []

        def fake_download(url, *_args):
            fetched.append(url)
            fd, path = tempfile.mkstemp()
            os.close(fd)
            return path

        with mock.patch.object(sources, "download", fake_download), \
                mock.patch.object(sources, "parse_m3u", return_value=(entries, playlist_epg)), \
                mock.patch.object(sources, "store_channels"), mock.patch.object(sources, "store_vod"), \
                mock.patch.object(sources, "store_m3u_episodes"), \
                mock.patch.object(sources, "import_xmltv", return_value=0):
            sources.refresh_source(conn, 1, lambda _m: None)
        return fetched[1:]  # the first download is the playlist itself

    def test_web_guide_is_used(self):
        self.assertEqual(self.refresh("https://a/guide.xml"), ["https://a/guide.xml"])

    def test_paths_from_a_playlist_are_ignored(self):
        for bad in (r"\\attacker\share\guide.xml", r"C:\Windows\win.ini", "file:///C:/Windows/win.ini",
                    "ftp://a/guide.xml", "smb://a/guide.xml"):
            self.assertEqual(self.refresh(bad), [], bad)

    def test_viewers_own_file_still_works(self):
        self.assertEqual(self.refresh("", r"D:\guides\mine.xml"), [r"D:\guides\mine.xml"])


if __name__ == "__main__":
    unittest.main()

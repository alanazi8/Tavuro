"""Recording: live streams saved as they air, archive downloads, HLS, and the recordings list.
Run: python -m unittest discover tests"""
import http.server
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streampilot import db, recorder  # noqa: E402
from streampilot.recorder import Recorder, RecordingError, file_name  # noqa: E402

SEGMENTS = {f"/seg{i}.ts": bytes([i]) * 1000 for i in range(6)}


MOVIE = bytes(range(256)) * 1200


class Handler(http.server.BaseHTTPRequestHandler):
    plain_requests = {}
    live_window = [0]  # first segment of the live playlist's sliding window

    def log_message(self, *args):
        pass

    def send(self, body, kind="video/mp2t"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if p == "/archive.ts":
            self.send(b"A" * 50_000)
        elif p == "/live.ts":  # a live channel: data until the client hangs up
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
            self.end_headers()
            try:
                for _ in range(200):
                    self.wfile.write(b"L" * 4096)
                    self.wfile.flush()
                    time.sleep(0.02)
            except OSError:
                pass
        elif p == "/master.m3u8":
            self.send(b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=500000\nlow.m3u8\n"
                      b"#EXT-X-STREAM-INF:BANDWIDTH=4000000\nhigh.m3u8\n", "application/vnd.apple.mpegurl")
        elif p == "/high.m3u8":
            self.send(b"#EXTM3U\n#EXT-X-TARGETDURATION:2\n" + b"".join(
                f"#EXTINF:2,\nseg{i}.ts\n".encode() for i in range(3)) + b"#EXT-X-ENDLIST\n",
                "application/vnd.apple.mpegurl")
        elif p == "/low.m3u8":
            self.send(b"#EXTM3U\n#EXTINF:2,\nseg5.ts\n#EXT-X-ENDLIST\n", "application/vnd.apple.mpegurl")
        elif p == "/livehls.m3u8":  # a sliding window that moves one segment each time it's asked for
            first = min(self.live_window[0], 3)
            self.live_window[0] += 1
            self.send(b"#EXTM3U\n#EXT-X-TARGETDURATION:1\n" + b"".join(
                f"#EXTINF:1,\nseg{i}.ts\n".encode() for i in range(first, first + 3)), "application/x-mpegurl")
        elif p == "/locked.m3u8":
            self.send(b"#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"k\"\n#EXTINF:2,\nseg0.ts\n#EXT-X-ENDLIST\n",
                      "application/vnd.apple.mpegurl")
        elif p in ("/movie.mkv", "/no-range.mp4"):  # a 300 kB file; the first plain request drops halfway
            body = MOVIE
            ranged = self.headers.get("Range") if p == "/movie.mkv" else None
            if ranged:
                start = int(ranged.split("=")[1].split("-")[0])
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
                self.send_header("Content-Length", str(len(body) - start))
                self.end_headers()
                self.wfile.write(body[start:])
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            Handler.plain_requests[p] = Handler.plain_requests.get(p, 0) + 1
            if Handler.plain_requests[p] == 1:
                self.wfile.write(body[:len(body) // 2])  # and the connection drops
                self.wfile.flush()
                self.connection.close()
                return
            self.wfile.write(body)
        elif p == "/master-to-file.m3u8":  # the best quality named as a file (a network share on Windows)
            self.send(b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=500000\nlow.m3u8\n"
                      b"#EXT-X-STREAM-INF:BANDWIDTH=9000000\nfile:///C:/Windows/win.ini\n",
                      "application/vnd.apple.mpegurl")
        elif p == "/to-file":
            self.send_response(302)
            self.send_header("Location", "file:///C:/Windows/win.ini")
            self.end_headers()
        elif p in SEGMENTS:
            self.send(SEGMENTS[p])
        else:
            self.send_response(404)
            self.end_headers()


class Server:
    def __enter__(self):
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


class Recording(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        server = Server()
        self.base = server.__enter__()
        self.addCleanup(server.__exit__)

    def run_recorder(self, path, **kw):
        out = os.path.join(self.folder, "out.ts")
        rec = Recorder(self.base + path, "UA", out, **kw)
        rec.start()
        rec.join(20)
        self.assertFalse(rec.is_alive())
        data = Path(out).read_bytes() if os.path.exists(out) else b""
        return rec, data

    def test_archive_download_to_its_end(self):
        rec, data = self.run_recorder("/archive.ts", deadline=time.time() + 60)
        self.assertEqual(rec.state, "done")
        self.assertEqual(data, b"A" * 50_000)

    def test_live_until_the_end_time(self):
        start = time.time()
        rec, data = self.run_recorder("/live.ts", until=time.time() + 1.5)
        self.assertEqual(rec.state, "done")
        self.assertGreater(len(data), 0)
        self.assertEqual(set(data), {ord("L")})
        self.assertLess(time.time() - start, 6)

    def test_hls_takes_the_best_quality_in_order(self):
        rec, data = self.run_recorder("/master.m3u8", deadline=time.time() + 60)
        self.assertEqual(rec.state, "done")
        self.assertEqual(data, SEGMENTS["/seg0.ts"] + SEGMENTS["/seg1.ts"] + SEGMENTS["/seg2.ts"])

    def test_live_hls_saves_each_segment_once(self):
        Handler.live_window[0] = 0
        rec, data = self.run_recorder("/livehls.m3u8", until=time.time() + 3)
        self.assertIn(rec.state, ("done",))
        chunks = [data[i:i + 1000] for i in range(0, len(data), 1000)]
        self.assertEqual(chunks, [SEGMENTS[f"/seg{i}.ts"] for i in range(len(chunks))])  # 0,1,2,3,… no repeats

    def test_encrypted_hls_is_refused(self):
        rec, data = self.run_recorder("/locked.m3u8", deadline=time.time() + 30)
        self.assertEqual(rec.state, "failed")
        self.assertIn("encrypted", rec.error)
        self.assertFalse(os.path.exists(os.path.join(self.folder, "out.ts")))  # nothing saved: no empty file

    def test_a_redirect_off_the_web_is_not_followed(self):
        with mock.patch.object(recorder, "RETRY_PAUSE", 0.01):
            rec, data = self.run_recorder("/to-file", deadline=time.time() + 30)
        self.assertEqual(rec.state, "failed")
        self.assertEqual(data, b"")

    def test_a_quality_playlist_off_the_web_is_not_opened(self):
        import urllib.request
        with mock.patch.object(recorder, "RETRY_PAUSE", 0.01), \
                mock.patch.object(urllib.request.FileHandler, "file_open", side_effect=OSError("opened")) as f:
            rec, data = self.run_recorder("/master-to-file.m3u8", deadline=time.time() + 30)
        f.assert_not_called()  # on Windows a file: address can name a network share
        self.assertEqual(rec.state, "failed")
        self.assertIn("isn't a web address", rec.error)
        self.assertEqual(data, b"")

    def test_the_opener_opens_web_addresses_only(self):
        import urllib.error
        for url in (Path(__file__).as_uri(), "ftp://127.0.0.1/x", "data:,hello"):
            with self.assertRaises(urllib.error.URLError, msg=url):
                recorder._opener.open(url, timeout=5)

    def test_stop_keeps_what_was_saved(self):
        out = os.path.join(self.folder, "out.ts")
        rec = Recorder(self.base + "/live.ts", "UA", out, until=time.time() + 60)
        rec.start()
        time.sleep(0.8)
        rec.stop()
        rec.join(10)
        self.assertEqual(rec.state, "stopped")
        self.assertGreater(os.path.getsize(out), 0)

    def test_a_dropped_download_carries_on(self):
        Handler.plain_requests.clear()
        with mock.patch.object(recorder, "RETRY_PAUSE", 0.01):
            rec, data = self.run_recorder("/movie.mkv", resumable=True)
        self.assertEqual(rec.state, "done")
        self.assertEqual(data, MOVIE)  # the second half came from where it stopped: no repeat, nothing missing
        self.assertEqual(rec.total, len(MOVIE))
        self.assertEqual(Handler.plain_requests["/movie.mkv"], 1)

    def test_resume_a_stopped_download(self):
        out = os.path.join(self.folder, "out.ts")
        Path(out).write_bytes(MOVIE[:100_000])  # what an earlier, stopped download saved
        rec = Recorder(self.base + "/movie.mkv", "UA", out, resumable=True)
        rec.start()
        rec.join(20)
        self.assertEqual(rec.state, "done")
        self.assertEqual(Path(out).read_bytes(), MOVIE)

    def test_a_server_without_ranges_starts_again(self):
        Handler.plain_requests.clear()
        with mock.patch.object(recorder, "RETRY_PAUSE", 0.01):
            rec, data = self.run_recorder("/no-range.mp4", resumable=True)
        self.assertEqual(rec.state, "done")
        self.assertEqual(data, MOVIE)

    def test_only_web_addresses(self):
        for url in ("file:///C:/x.ts", "C:/x.ts", "ftp://host/x.ts"):
            with self.assertRaises(RecordingError):
                Recorder(url, "UA", os.path.join(self.folder, "x.ts"))


class FileNames(unittest.TestCase):
    def test_downloads_keep_the_file_type(self):
        from streampilot.recorder import download_name
        self.assertEqual(download_name("Dune: Part Two (2024)", "http://h/movie/u/p/12.mkv"), "Dune  Part Two (2024).mkv")
        self.assertEqual(download_name("A", "http://h/a/index.m3u8"), "A.ts")
        self.assertEqual(download_name("A", "http://h/a/12.MP4?token=x"), "A.mp4")

    def test_safe_on_every_system(self):
        name = file_name('beIN: Sports 1 | HD', 'Match "Final" / Part 2?', 0)
        self.assertTrue(name.endswith(".ts"))
        for bad in '<>:"/\\|?*':
            self.assertNotIn(bad, name[:-3].split(" - ")[0] + name[:-3].split(" - ")[1])


class RecordingsList(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        with mock.patch.object(db, "DB_PATH", Path(folder.name) / "library.db"):
            self.lib = db.Library()
        self.addCleanup(self.lib.conn.close)
        self.sid = self.lib.add_source("Mine", "m3u", "http://h/list.m3u")
        self.prog = {"epg_key": "k", "start": 2_000_000_000, "stop": 2_000_003_600, "title": "Final"}

    def test_listed_once_and_found(self):
        rid = self.lib.add_recording(self.sid, "live", "Sport 1", self.prog)
        self.assertIsNotNone(rid)
        self.assertIsNone(self.lib.add_recording(self.sid, "live", "Sport 1", self.prog))  # already there
        self.assertEqual(self.lib.find_recording(self.sid, "Sport 1", self.prog["start"])["id"], rid)
        self.assertEqual(self.lib.recording_keys(self.sid), {("Sport 1", self.prog["start"])})
        self.assertEqual([r["id"] for r in self.lib.scheduled_recordings()], [rid])

    def test_downloads_are_listed_by_title(self):
        now = 2_000_000_000
        first = self.lib.add_recording(self.sid, "movie", "Movie", {"start": now, "stop": now, "title": "Dune"}, xid="12")
        self.assertIsNotNone(first)
        self.assertIsNone(self.lib.add_recording(self.sid, "movie", "Movie", {"start": now + 9, "stop": now + 9,
                                                                             "title": "Dune"}, xid="12"))
        self.assertIsNone(self.lib.downloaded(self.sid, "movie", "12"))
        self.lib.update_recording(first, status="done", path="C:/Dune.mkv")
        self.assertEqual(self.lib.downloaded(self.sid, "movie", "12")["id"], first)
        self.assertIsNotNone(self.lib.add_recording(self.sid, "movie", "Movie", {"start": now, "stop": now,
                                                                                "title": "Dune"}, xid="12"))

    def test_removing_a_playlist_keeps_finished_recordings(self):
        done = self.lib.add_recording(self.sid, "live", "Sport 1", self.prog)
        self.lib.update_recording(done, status="done", path="C:/x.ts", size=10)
        waiting = self.lib.add_recording(self.sid, "live", "Sport 2", self.prog)
        self.lib.remove_source(self.sid)
        self.assertIsNotNone(self.lib.recording(done))
        self.assertIsNone(self.lib.recording(waiting))


if __name__ == "__main__":
    unittest.main()

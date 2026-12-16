"""Another player (Settings › Video): the stream goes to it in a playlist file, never on its command line.
Run: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streampilot import externals  # noqa: E402

URL = "http://host:8080/movie/me/s3cret/123.mkv"


class OtherPlayer(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.program = os.path.join(folder.name, "mpc-hc64.exe")
        Path(self.program).write_bytes(b"")

    def launch(self, key, url=URL, start=0.0, local=False):
        with mock.patch.object(externals.subprocess, "Popen") as popen:
            externals.play(key, self.program, url, "Dune: Part Two", "Agent/1", start, local=local)
        return popen.call_args[0][0]

    def test_mpc_gets_a_playlist_and_the_start(self):
        args = self.launch("mpc-hc", start=754.2)
        self.assertEqual(args[0], self.program)
        self.assertNotIn("s3cret", " ".join(args))  # the login stays out of the command line
        playlist = Path(args[1]).read_text(encoding="utf-8")
        self.assertIn(URL, playlist)
        self.assertIn("#EXTVLCOPT:http-user-agent=Agent/1", playlist)
        self.assertEqual(args[2:], ["/start", "754200"])

    def test_vlc_start_time(self):
        args = self.launch("vlc", start=90)
        self.assertEqual(args[1], "--start-time=90")

    def test_a_recording_goes_as_it_is(self):
        args = self.launch("mpc-hc", url=self.program, local=True)
        self.assertEqual(args[1], self.program)

    def test_a_playlist_cant_name_a_file_or_another_scheme(self):
        for url in (self.program, r"\\attacker\share\x.mkv", "file:///C:/Windows/win.ini", "screen://"):
            with mock.patch.object(externals.subprocess, "Popen") as popen:
                with self.assertRaises(externals.BlockedAddress, msg=url):
                    externals.play("vlc", self.program, url, "x")
            popen.assert_not_called()

    def test_a_missing_program_says_so(self):
        with self.assertRaises(OSError):
            externals.play("mpc-hc", self.program + ".gone", URL, "x")


if __name__ == "__main__":
    unittest.main()

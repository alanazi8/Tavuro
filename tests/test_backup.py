"""Backup and restore: one file with the playlists, their logins (encrypted with a password) and your own things.
Run: python -m unittest discover tests"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streampilot import backup, db, vault  # noqa: E402

FAST = mock.patch.multiple(backup, SCRYPT_N=2 ** 10)  # the real cost is slow on purpose; tests don't need it
PIN = vault.hash_pin("2468")


class Library:
    """A fresh library in a temporary folder."""

    def __init__(self, test):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        test.addCleanup(folder.cleanup)
        patch = mock.patch.object(db, "DB_PATH", Path(folder.name) / "library.db")
        patch.start()
        self.lib = db.Library()
        patch.stop()
        test.addCleanup(self.lib.conn.close)
        self.folder = Path(folder.name)


@FAST
class BackupAndRestore(unittest.TestCase):
    SETTINGS = {"prefs/theme": "light", "prefs/seek_step": 25, "sort/movie/items": "year", "parental/pin": PIN,
                "search_history/all": ["ufc", "news"], "geometry": b"\x01\x02", "volume": 140, "source": 3,
                "splitter_vod": "abc", "subtitles/folder": "C:/Users/me/Downloads"}

    def setUp(self):
        self.home = Library(self)
        lib = self.home.lib
        self.sid = lib.add_source("My TV", "xtream", "http://host:8080", "me", "s3cret", "", "Agent/1")
        lib.conn.execute("INSERT INTO favorites VALUES(?, ?)", (self.sid, "beIN Sports 1"))
        lib.conn.execute("INSERT INTO vod_favorites VALUES(?, 'movie', '42')", (self.sid,))
        lib.conn.execute("INSERT INTO resume VALUES(?, 'movie:42', 600.5, 7200, 1)", (self.sid,))
        lib.conn.execute("INSERT INTO group_prefs(source_id, tab, grp, hidden, pos, locked) VALUES(?, 'live', 'Adult',"
                         " 0, 3, 1)", (self.sid,))
        lib.conn.execute("INSERT INTO folders VALUES(?, 'live', 'Sport', 0, 1)", (self.sid,))
        lib.conn.commit()

    def saved(self, password="correct horse"):
        data = backup.make_backup(self.home.lib, self.SETTINGS, password)
        path = self.home.folder / f"b{backup.EXTENSION}"
        backup.write(path, data)
        return path

    def test_the_file_holds_no_readable_login(self):
        text = self.saved().read_text(encoding="utf-8")
        for secret in ("s3cret", "http://host:8080", '"me"', PIN.split("$")[3]):  # the PIN hash is sealed too
            self.assertNotIn(secret, text)
        self.assertIn("beIN Sports 1", text)  # your own things are plain

    def test_only_settings_that_travel(self):
        data = backup.read(self.saved())
        self.assertEqual(data["settings"]["prefs/seek_step"], 25)
        self.assertEqual(data["settings"]["search_history/all"], ["ufc", "news"])
        for local in ("geometry", "volume", "source", "splitter_vod", "subtitles/folder"):
            self.assertNotIn(local, data["settings"])

    def test_restore_on_another_computer(self):
        other = Library(self).lib
        settings, added, merged, left_out = backup.restore(other, backup.read(self.saved()), "correct horse")
        self.assertEqual((added, merged, left_out), (1, 0, []))
        src = other.sources()[0]
        self.assertEqual((src["name"], src["url"], src["username"], src["password"], src["user_agent"]),
                         ("My TV", "http://host:8080", "me", "s3cret", "Agent/1"))
        sid = src["id"]
        self.assertEqual(other.favorite_names(sid), {"beIN Sports 1"})
        self.assertEqual(other.resume_position(sid, "movie:42"), 600.5)
        row = other.conn.execute("SELECT locked, pos FROM group_prefs WHERE source_id=? AND grp='Adult'",
                                 (sid,)).fetchone()
        self.assertEqual(tuple(row), (1, 3))
        self.assertEqual(settings["prefs/theme"], "light")
        self.assertEqual(settings["parental/pin"], PIN)

    def test_wrong_password_changes_nothing(self):
        other = Library(self).lib
        with self.assertRaises(backup.WrongPassword):
            backup.restore(other, backup.read(self.saved()), "wrong one")
        self.assertEqual(other.sources(), [])

    def test_a_playlist_already_here_is_filled_in_not_doubled(self):
        data = backup.read(self.saved())
        self.home.lib.conn.execute("DELETE FROM favorites")
        self.home.lib.conn.commit()
        _settings, added, merged, _left_out = backup.restore(self.home.lib, data, "correct horse")
        self.assertEqual((added, merged), (0, 1))
        self.assertEqual(len(self.home.lib.sources()), 1)
        self.assertEqual(self.home.lib.favorite_names(self.sid), {"beIN Sports 1"})

    def test_short_password_refused(self):
        with self.assertRaises(backup.BackupError):
            backup.make_backup(self.home.lib, {}, "123")

    def test_not_a_backup(self):
        path = self.home.folder / "x.spbackup"
        for content in ("not json", json.dumps({"format": "something else"}),
                        json.dumps({"format": backup.FORMAT, "version": 99, "playlists": [], "settings": {},
                                    "logins": {}})):
            path.write_text(content, encoding="utf-8")
            with self.assertRaises(backup.BackupError):
                backup.read(path)

    def test_a_tampered_file_cant_make_restore_hang(self):
        data = backup.read(self.saved())
        data["logins"]["n"] = 2 ** 30
        with self.assertRaises(backup.BackupError):
            backup.restore(Library(self).lib, data, "correct horse")

    def test_unknown_tables_and_columns_are_ignored(self):
        data = backup.read(self.saved())
        data["playlists"][0]["tables"]["sources"] = {"columns": ["name"], "rows": [["evil"]]}
        data["playlists"][0]["tables"]["favorites"]["columns"] = ["name", "evil_column"]
        data["playlists"][0]["tables"]["favorites"]["rows"] = [["Channel A", "x"]]
        other = Library(self).lib
        backup.restore(other, data, "correct horse")
        self.assertEqual(len(other.sources()), 1)
        self.assertEqual(other.favorite_names(other.sources()[0]["id"]), {"Channel A"})


class MarkWatched(unittest.TestCase):
    """Marking episodes watched (seen somewhere else) and back, and what plays next."""

    def setUp(self):
        self.lib = Library(self).lib
        self.sid = self.lib.add_source("My TV", "xtream", "http://host:8080", "me", "s3cret", "", "Agent/1")
        cols = [r[1] for r in self.lib.conn.execute("PRAGMA table_info(episodes)")]
        for n in range(1, 11):
            values = {"source_id": self.sid, "series_xid": "s1", "season": 1, "episode": n, "xid": f"e{n}",
                      "title": f"Episode {n}", "url": f"http://host/{n}.mkv"}
            values.update({c: (2700 if c == "duration" else "") for c in cols if c not in values})
            self.lib.conn.execute(f"INSERT INTO episodes({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                                  [values[c] for c in cols])

    def episodes(self):
        return self.lib.episodes(self.sid, "s1")

    def watched(self):
        return [e["episode"] for e in self.episodes() if db.finished(e["position"] or 0, e["watched_duration"])]

    def test_marked_episodes_count_as_watched_and_up_next_follows_the_last(self):
        eps = self.episodes()
        self.lib.set_episodes_watched(self.sid, eps[3:7], True)  # 4 to 7, as if picked "mark the ones before too"
        self.assertEqual(self.watched(), [4, 5, 6, 7])
        nxt, resume = db.up_next(self.episodes())
        self.assertEqual((nxt["episode"], resume), (8, False))  # the last one marked is the newest

    def test_unmarking_clears_only_that_episode(self):
        eps = self.episodes()
        self.lib.set_episodes_watched(self.sid, eps[:5], True)
        self.lib.set_episodes_watched(self.sid, [self.episodes()[4]], False)
        self.assertEqual(self.watched(), [1, 2, 3, 4])

    def test_an_episode_with_no_known_length_still_counts(self):
        self.lib.conn.execute("UPDATE episodes SET duration=0 WHERE xid='e2'")
        self.lib.set_episodes_watched(self.sid, [self.episodes()[1]], True)
        self.assertIn(2, self.watched())


if __name__ == "__main__":
    unittest.main()

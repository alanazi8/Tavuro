import base64
import importlib.util
import os
import tempfile
import sys
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):  # headless Qt on Windows has no fonts of its own
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from streampilot import db, sources, system, vault
from streampilot.guide import EARLIER, HOLD_MS, LATER, NOW, REPEAT_MS, GuideView
from test_guide import HOUR, GuideCase

app = QApplication.instance() or QApplication([])


class FakeDpapi:
    def protect(self, data):
        return b"enc:" + data[::-1]

    def unprotect(self, data):
        if not data.startswith(b"enc:"):
            raise OSError("not ours")
        return data[4:][::-1]


class Vault(unittest.TestCase):
    def test_round_trip_and_plain_values_pass_through(self):
        with mock.patch.object(vault, "backend", FakeDpapi()):
            secret = vault.protect("p@ss")
            self.assertTrue(secret.startswith(vault.PREFIX))
            self.assertNotIn("p@ss", secret)
            self.assertEqual(vault.unprotect(secret), "p@ss")
            self.assertEqual(vault.protect(secret), secret)
            self.assertEqual(vault.unprotect("plain"), "plain")
            self.assertEqual(vault.protect(""), "")

    def test_someone_elses_secret_reads_as_empty(self):
        with mock.patch.object(vault, "backend", FakeDpapi()):
            self.assertEqual(vault.unprotect(vault.PREFIX + base64.b64encode(b"junk").decode()), "")
        with mock.patch.object(vault, "backend", None):
            self.assertEqual(vault.unprotect(vault.PREFIX + "abc"), "")
            self.assertEqual(vault.protect("x"), "x")

    def test_pin_hash(self):
        stored = vault.hash_pin("2468")
        self.assertNotIn("2468", stored)
        self.assertTrue(vault.check_pin("2468", stored))
        self.assertFalse(vault.check_pin("2469", stored))
        self.assertNotEqual(stored, vault.hash_pin("2468"))
        for broken in ("", "nonsense", "md5$1$00$00", None):
            self.assertFalse(vault.check_pin("2468", broken))


class MemoryKeyring:
    def __init__(self):
        self.saved = {}

    def get_password(self, service, name):
        return self.saved.get((service, name))

    def set_password(self, service, name, value):
        self.saved[(service, name)] = value


HAVE_CRYPTOGRAPHY = importlib.util.find_spec("cryptography") is not None


@unittest.skipUnless(HAVE_CRYPTOGRAPHY, "cryptography is only installed on Linux and macOS")
class KeyringBackend(unittest.TestCase):
    def test_round_trip_and_one_key_per_keyring(self):
        store = MemoryKeyring()
        first = vault._KeyringAesGcm(store)
        with mock.patch.object(vault, "backend", first):
            secret = vault.protect("hunter2")
        self.assertTrue(secret.startswith(vault.KEYRING_PREFIX))
        self.assertNotIn("hunter2", secret)
        self.assertEqual(len(store.saved), 1)
        with mock.patch.object(vault, "backend", vault._KeyringAesGcm(store)):
            self.assertEqual(vault.unprotect(secret), "hunter2")
        with mock.patch.object(vault, "backend", vault._KeyringAesGcm(MemoryKeyring())):
            self.assertEqual(vault.unprotect(secret), "")

    def test_values_from_the_other_platform_read_as_empty(self):
        with mock.patch.object(vault, "backend", vault._KeyringAesGcm(MemoryKeyring())):
            self.assertEqual(vault.unprotect(vault.PREFIX + "AAAA"), "")

    def test_no_keyring_means_stored_as_typed(self):
        with mock.patch.object(vault, "backend", vault._UNSET), \
                mock.patch.object(vault, "_KeyringAesGcm", side_effect=RuntimeError("no keyring")), \
                mock.patch.object(vault.sys, "platform", "linux"):
            self.assertFalse(vault.available())
            self.assertEqual(vault.protect("x"), "x")


class DataFolder(unittest.TestCase):
    def folder(self, platform, env, existing=()):
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {k: v.replace("~", home) for k, v in env.items()}, clear=True), \
                mock.patch.object(system.Path, "home", return_value=system.Path(home)), \
                mock.patch.multiple(system, WINDOWS=platform == "win32", MACOS=platform == "darwin"):
            for path in existing:
                (system.Path(home) / path).mkdir(parents=True)
            return system.data_dir().relative_to(home).as_posix()

    def test_each_platform_has_its_usual_place(self):
        self.assertEqual(self.folder("linux", {}), ".local/share/StreamPilot")
        self.assertEqual(self.folder("linux", {"XDG_DATA_HOME": "~/data"}), "data/StreamPilot")
        self.assertEqual(self.folder("darwin", {}), "Library/Application Support/StreamPilot")
        self.assertEqual(self.folder("win32", {"APPDATA": "~/AppData/Roaming"}), "AppData/Roaming/StreamPilot")

    def test_an_existing_library_is_kept_where_it_is(self):
        self.assertEqual(self.folder("linux", {}, ["StreamPilot"]), "StreamPilot")

    def test_override(self):
        self.assertEqual(self.folder("linux", {"STREAMPILOT_DATA_DIR": "~/elsewhere"}), "elsewhere")


class StreamAddresses(unittest.TestCase):
    SRC = {"kind": "xtream", "url": "host:8080", "username": "me@x", "password": "p/w&1"}

    def test_login_goes_back_in_just_before_playing(self):
        x = sources.Xtream(dict(self.SRC, url="host:8080", user_agent=""))
        stored = x.stream_url("movie", 5, "mkv")
        self.assertNotIn("p/w", stored)
        self.assertEqual(sources.stream_address(self.SRC, stored), "http://host:8080/movie/me%40x/p%2Fw%261/5.mkv")

    def test_other_addresses_are_left_alone(self):
        for url in ("http://a/b/c/1.ts", "", "https://x/{utc}"):
            self.assertEqual(sources.stream_address(self.SRC, url), url)

    def test_catchup_works_from_a_stored_address(self):
        channel = {"catchup_mode": "xc", "catchup_source": "",
                   "url": f"http://h:80/live/{sources.USER_TOKEN}/{sources.PASS_TOKEN}/7.ts"}
        src = dict(self.SRC, url="h:80", server_tz="UTC", server_offset=0)
        url = sources.catchup_url(src, channel, 1_800_000_000, 30)
        self.assertTrue(url.startswith("http://h:80/timeshift/me%40x/p%2Fw%261/30/"), url)

    def test_fetched_channels_carry_no_login(self):
        x = mock.Mock(base="http://h", user="me", password="secret")
        x.login.return_value = {"user_info": {"exp_date": "1900000000", "max_connections": "2", "active_cons": "1",
                                              "status": "Active", "is_trial": "0"}}
        x.categories.return_value = {}
        x.items.return_value = [{"stream_id": 9, "name": "A"}]
        account = {}
        with mock.patch.object(sources, "Xtream", return_value=x):
            channels, _epg, _clock = sources.fetch_xtream(dict(name="x"), lambda _m: None, account)
        self.assertNotIn("secret", channels[0]["url"])
        self.assertEqual((account["expires"], account["max_connections"], account["active_connections"]),
                         (1900000000, 2, 1))


class Library(GuideCase):
    def library(self):
        lib = super().library()
        lib.conn.executemany(
            "INSERT INTO channels(source_id, num, name, grp, url, epg_key, skey) VALUES(1, ?, ?, ?, ?, ?, lower(?2))",
            [(2, "Two", "Kids", "http://a/2", "two"), (3, "Three", "News", "http://a/3", "three")])
        lib.conn.execute("UPDATE channels SET grp='News' WHERE name='One'")
        lib.conn.commit()
        return lib

    def test_logins_are_encrypted_at_rest(self):
        with mock.patch.object(vault, "backend", FakeDpapi()):
            lib = db.Library()
            self.addCleanup(lib.conn.close)
            sid = lib.add_source("p", "xtream", "http://h", "me", "hunter2", "http://h/xmltv.php?password=hunter2")
            raw = lib.conn.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
            self.assertNotIn("hunter2", raw["password"] + raw["epg_url"])
            self.assertEqual(lib.source(sid)["password"], "hunter2")
            self.assertFalse(lib.update_source(sid, "renamed", "http://h", "me", "hunter2",
                                               "http://h/xmltv.php?password=hunter2"))

    def test_older_libraries_are_encrypted_on_opening(self):
        with mock.patch.object(vault, "backend", None):
            lib = db.Library()
            lib.add_source("p", "xtream", "http://h", "me", "hunter2")
            lib.conn.close()
        with mock.patch.object(vault, "backend", FakeDpapi()):
            lib = db.Library()
            self.addCleanup(lib.conn.close)
            raw = lib.conn.execute("SELECT password FROM sources").fetchone()[0]
            self.assertTrue(raw.startswith(vault.PREFIX))
            self.assertEqual(lib.sources()[0]["password"], "hunter2")

    def test_recently_watched_newest_first(self):
        lib = self.library()
        lib.add_recent(1, "Three")
        with mock.patch.object(db.time, "time", return_value=time.time() + 5):
            lib.add_recent(1, "One")
        self.assertEqual([r["name"] for r in lib.channels(1, db.RECENT)], ["One", "Three"])
        lib.clear_recent(1)
        self.assertEqual(lib.channels(1, db.RECENT), [])

    def test_recently_watched_keeps_the_last_few(self):
        lib = self.library()
        for i in range(db.RECENT_MAX + 5):
            with mock.patch.object(db.time, "time", return_value=1000 + i):
                lib.add_recent(1, f"c{i}")
        self.assertEqual(len(lib.recent_times(1)), db.RECENT_MAX)
        self.assertIn(f"c{db.RECENT_MAX + 4}", lib.recent_times(1))

    def test_reminders_go_off_once(self):
        lib = self.library()
        start = self.now + 2 * HOUR
        programme = {"epg_key": "one", "start": start, "stop": start + HOUR, "title": "Match"}
        self.assertTrue(lib.toggle_reminder(1, "One", programme))
        self.assertEqual(lib.reminder_keys(1), {("one", start)})
        self.assertEqual(lib.due_reminders(start - HOUR), [])
        due = lib.due_reminders(start - 30)
        self.assertEqual([(r["title"], r["channel"]) for r in due], [("Match", "One")])
        self.assertEqual(lib.due_reminders(start), [])
        self.assertTrue(lib.toggle_reminder(1, "One", programme))
        self.assertFalse(lib.toggle_reminder(1, "One", programme))
        self.assertEqual(lib.reminder_keys(1), set())

    def test_locked_categories_stay_out_until_unlocked(self):
        lib = self.library()
        lib.toggle_favorite(1, "Two")
        lib.add_recent(1, "Two")
        lib.set_groups_locked(1, db.LIVE, ["Kids"], True)
        self.assertEqual(lib.locked_groups(1, db.LIVE), {"Kids"})
        for unlocked, expected in ((False, 2), (True, 3)):
            lib.unlocked = unlocked
            self.assertEqual(lib.channel_count(1), expected)
            self.assertEqual(len(lib.channels(1, db.ALL)), expected)
            self.assertEqual(len(lib.channels(1, db.ALL, "two")), expected - 2)
            self.assertEqual(len(lib.channels(1, db.FAVORITES)), expected - 2)
            self.assertEqual(len(lib.channels(1, db.RECENT)), expected - 2)

    def test_guide_block(self):
        lib = self.library()
        lib.conn.execute("INSERT INTO epg_titles(id, source_id, title) VALUES(1, 1, 'News at six')")
        lib.conn.executemany("INSERT INTO programmes VALUES(1, ?, ?, ?, 1, '')",
                             [("one", self.now, self.now + HOUR), ("two", self.now + HOUR, self.now + 2 * HOUR),
                              ("one", self.now + 9 * HOUR, self.now + 10 * HOUR)])
        block = lib.guide_block(1, ["one", "two", "three", ""], self.now, self.now + 2 * HOUR)
        self.assertEqual({k: [p["start"] for p in v] for k, v in block.items()},
                         {"one": [self.now], "two": [self.now + HOUR], "three": []})


class Logos(QObject):
    changed = Signal()

    def get(self, _url):
        return None


class Grid(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time()) // 1800 * 1800
        self.rows = [{"id": i, "num": i, "name": f"Ch {i}", "logo": "", "epg_key": f"k{i}", "archive_days": 0}
                     for i in range(1, 4)]
        self.programmes = {f"k{i}": [{"start": self.now + n * 1800, "stop": self.now + (n + 1) * 1800,
                                      "title": f"{i}/{n}", "descr": ""} for n in range(-4, 8)] for i in (1, 2)}
        self.loads = []

        def fetch(keys, start, stop):
            self.loads.append(tuple(keys))
            return {k: [p for p in self.programmes.get(k, []) if p["stop"] > start and p["start"] < stop]
                    for k in keys}

        self.view = GuideView(Logos(), fetch)
        self.view.resize(1200, 500)
        self.view.set_channels(self.rows)
        self.view.show()
        app.processEvents()
        self.view.go_now()
        self.addCleanup(self.view.close)

    def key(self, key):
        QTest.keyClick(self.view, key)
        return self.view.current()

    def test_starts_on_what_is_on_now(self):
        row, p = self.view.current()
        self.assertEqual((row["id"], p["title"]), (1, "1/0"))

    def test_arrows_move_through_programmes_and_channels(self):
        self.assertEqual(self.key(Qt.Key_Right)[1]["title"], "1/1")
        self.assertEqual(self.key(Qt.Key_Right)[1]["title"], "1/2")
        row, p = self.key(Qt.Key_Down)
        self.assertEqual((row["id"], p["title"]), (2, "2/2"))
        self.assertEqual(self.key(Qt.Key_Left)[1]["title"], "2/1")
        row, p = self.key(Qt.Key_Down)
        self.assertEqual((row["id"], p), (3, None))
        self.assertEqual(self.key(Qt.Key_Down)[0]["id"], 3)
        self.assertEqual(self.key(Qt.Key_Home)[1], None)

    def test_enter_reports_the_programme(self):
        got = []
        self.view.activated.connect(lambda row, p: got.append((row["id"], p and p["title"])))
        self.key(Qt.Key_Right)
        self.key(Qt.Key_Return)
        self.assertEqual(got, [(1, "1/1")])

    def test_selection_survives_a_refreshed_list(self):
        self.key(Qt.Key_Down)
        self.view.set_channels(list(reversed(self.rows)))
        self.assertEqual(self.view.current()[0]["id"], 2)

    def test_paints_without_errors_and_loads_only_what_it_needs(self):
        self.view.grab()
        self.assertTrue(self.loads)
        self.assertTrue(all(len(keys) <= len(self.rows) for keys in self.loads))

    def test_back_to_now_shows_when_the_red_line_is_off_screen(self):
        self.view.grab()
        self.assertIsNone(self.view._controls.get(NOW))
        self.view.scroll_to_time(self.now + 6 * HOUR)
        self.view.grab()
        pill = self.view._controls.get(NOW)
        self.assertIsNotNone(pill)
        self.assertLess(pill.center().x(), self.view.viewport().width() / 2)
        QTest.mouseClick(self.view.viewport(), Qt.LeftButton, pos=pill.center().toPoint())
        self.view.grab()
        self.assertIsNone(self.view._controls.get(NOW))
        v0, v1 = self.view.visible_span()
        self.assertTrue(v0 <= time.time() <= v1)

    def click(self, name, click=QTest.mouseClick):
        self.view.grab()
        click(self.view.viewport(), Qt.LeftButton, pos=self.view._controls[name].center().toPoint())
        return self.view.visible_span()[0]

    def test_header_arrows_move_an_hour(self):
        start = self.view.visible_span()[0]
        current = self.view.current()
        self.assertAlmostEqual(self.click(LATER) - start, HOUR, delta=20)
        self.assertAlmostEqual(self.click(LATER, QTest.mouseDClick) - start, 2 * HOUR, delta=40)
        for _ in range(2):
            self.click(EARLIER)
        self.assertAlmostEqual(self.view.visible_span()[0], start, delta=60)
        self.assertEqual(self.view.current(), current)  # looking around picks nothing
        self.assertLess(self.view._controls[EARLIER].x(), self.view._controls[LATER].x())

    def test_header_arrows_stop_at_the_ends(self):
        bar = self.view.horizontalScrollBar()
        bar.setValue(bar.maximum())
        self.click(LATER)
        self.assertEqual(bar.value(), bar.maximum())
        bar.setValue(0)
        self.click(EARLIER)
        self.assertEqual(bar.value(), 0)

    def test_holding_an_arrow_keeps_moving_until_it_is_let_go(self):
        self.view.grab()
        start = self.view.visible_span()[0]
        spot = self.view._controls[LATER].center().toPoint()
        QTest.mousePress(self.view.viewport(), Qt.LeftButton, pos=spot)
        QTest.qWait(HOLD_MS + REPEAT_MS + 100)
        QTest.mouseRelease(self.view.viewport(), Qt.LeftButton, pos=spot)
        moved = self.view.visible_span()[0]
        self.assertGreater(moved - start, 1.9 * HOUR)
        QTest.qWait(HOLD_MS)
        self.assertEqual(self.view.visible_span()[0], moved)

    def test_the_arrows_do_not_cover_back_to_now(self):
        for hours in (-6, 6):
            self.view.scroll_to_time(self.now + hours * HOUR)
            self.view.grab()
            areas = [self.view._controls[name] for name in (EARLIER, NOW, LATER)]
            self.assertFalse(areas[0].intersects(areas[1]) or areas[1].intersects(areas[2]))


if __name__ == "__main__":
    unittest.main()

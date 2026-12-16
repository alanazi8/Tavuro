"""Regression tests for the second security audit (December 2026): what a provider, a network attacker or someone
else's backup file can no longer make StreamPilot do. Run: python -m unittest discover tests"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6 import QtGui  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QTextDocument  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from streampilot import backup, db, sources, vault  # noqa: E402
from streampilot.common import rich_safe  # noqa: E402
from test_guide import GuideCase  # noqa: E402

app = QApplication.instance() or QApplication([])
FAST = mock.patch.multiple(backup, SCRYPT_N=2 ** 10)  # the real cost is slow on purpose; tests don't need it
U, P = sources.USER_TOKEN, sources.PASS_TOKEN


def insert(conn, table, **values):
    """A row with the given values and an empty or zero value in every other required column."""
    cols = [r for r in conn.execute(f"PRAGMA table_info({table})")]
    for c in cols:
        if c["name"] not in values and c["notnull"] and c["dflt_value"] is None and not c["pk"]:
            values[c["name"]] = 0 if "INT" in (c["type"] or "").upper() else ""
    conn.execute(f"INSERT INTO {table}({', '.join(values)}) VALUES({', '.join('?' * len(values))})",
                 list(values.values()))


class ProviderTextShowsAsWritten(unittest.TestCase):
    """Names from the provider (or a backup file) in message boxes, dialog labels and tooltips: no HTML."""
    NAME = 'News <img src="file://attacker/share/x.png"> & <b>more</b>\n\n  •  second line'

    def test_qt_would_render_the_raw_name_but_shows_the_safe_one_as_written(self):
        self.assertTrue(QtGui.Qt.mightBeRichText(self.NAME))  # why it matters: Qt guesses HTML from the name itself
        doc = QTextDocument()
        doc.setHtml(rich_safe(self.NAME))
        self.assertEqual(doc.toPlainText(), self.NAME)
        self.assertEqual(rich_safe(""), "")  # no empty tooltip

    def test_record_dialog_label_is_plain_text(self):
        from streampilot.ui import RecordTimeDialog
        dialog = RecordTimeDialog(self.NAME)
        self.assertEqual(dialog.question.textFormat(), Qt.PlainText)
        self.assertIn(self.NAME, dialog.question.text())

    def test_recordings_tooltips_are_escaped(self):
        from streampilot.recordings import RecordingsDialog
        row = {"id": 1, "kind": "live", "start": time.time(), "stop": time.time() + 60, "status": "done",
               "error": "", "size": 0, "title": self.NAME, "channel": self.NAME, "path": ""}
        lib = mock.Mock(recordings=lambda: [row])
        dialog = RecordingsDialog(lib, lambda: {})
        self.addCleanup(dialog._timer.stop)
        self.assertEqual(dialog.table.item(0, 1).toolTip(), rich_safe(self.NAME))


class ExternalPlayerGetsWebAddressesOnly(unittest.TestCase):
    """See also test_externals.py."""

    def test_network_and_local_paths_never_reach_the_file_system(self):
        from streampilot import externals
        program = Path(__file__)  # any file that exists stands in for the player program
        for url in (r"\\attacker\share\x.mkv", "//attacker/share/x.mkv", "file:////attacker/share/x.mkv",
                    r"C:\Windows\win.ini", "screen://", "dshow://"):
            with mock.patch.object(externals.subprocess, "Popen") as popen, \
                    mock.patch.object(externals.os.path, "isfile", wraps=os.path.isfile) as isfile:
                with self.assertRaises(externals.BlockedAddress, msg=url):
                    externals.play("vlc", str(program), url, "x")
            popen.assert_not_called()
            self.assertNotIn(mock.call(url), isfile.call_args_list, url)  # no SMB connection to look


class GuideEntriesAreCappedAsTheyOpen(GuideCase):
    def path(self, text):
        p = Path(self.dir.name) / "guide.xml"
        p.write_text(text, encoding="utf-8")
        return str(p)

    def test_elements_that_never_close_are_counted(self):
        lib = self.library()
        text = "<tv><programme start='20300101000000 +0000' channel='one'>" + "<a>" * (sources.MAX_GUIDE_ITEM + 5)
        with self.assertRaisesRegex(sources.SourceError, "too large"):  # not a parse error at the very end
            sources.import_xmltv(lib.conn, 1, self.path(text), lambda _m: None, "guide")

    def test_an_entrys_own_text_counts(self):
        lib = self.library()
        text = ("<tv><programme start='20300101000000 +0000' channel='one'>" + "x" * 5000
                + "<title>T</title></programme></tv>")
        with mock.patch.object(sources, "MAX_GUIDE_TEXT", 1000):
            with self.assertRaisesRegex(sources.SourceError, "too large"):
                sources.import_xmltv(lib.conn, 1, self.path(text), lambda _m: None, "guide")

    def test_a_normal_guide_still_loads(self):
        lib = self.library()
        start = time.strftime("%Y%m%d%H%M%S +0000", time.gmtime(self.now))
        text = (f"<tv><channel id='one'><display-name>One</display-name></channel><programme start='{start}' "
                "channel='one'><title>News</title><desc>d</desc><credits><actor>A</actor><actor>B</actor></credits>"
                "</programme></tv>")
        self.assertEqual(sources.import_xmltv(lib.conn, 1, self.path(text), lambda _m: None, "guide"), 1)


class XtreamTriesHttpsFirst(GuideCase):
    """An account saved as host:port (no http:// or https://) used to go over plain http, login and all."""

    def setUp(self):
        super().setUp()
        self.lib = db.Library()
        self.addCleanup(self.lib.conn.close)
        self.sid = self.lib.add_source("p", "xtream", "host:8080", "me", "pw")
        insert(self.lib.conn, "channels", source_id=self.sid, num=1, name="One",
               url=f"http://host:8080/live/{U}/{P}/1.ts")
        insert(self.lib.conn, "vod", source_id=self.sid, kind="movie", xid="9", name="M",
               url=f"http://host:8080/movie/{U}/{P}/9.mkv")
        insert(self.lib.conn, "channels", source_id=self.sid, num=2, name="Elsewhere",
               url="http://host:80800/live/x/y/2.ts")  # another server that merely starts the same
        self.lib.conn.commit()

    def prefer(self, answers):
        """answers: the schemes whose login works."""
        def login(x):
            if not x.base.startswith(answers):
                raise sources.SourceError("login: no answer")
            return {"user_info": {"auth": 1}}
        with mock.patch.object(sources.Xtream, "login", autospec=True, side_effect=login) as tried:
            src, note = sources.prefer_https(self.lib.conn, db.load_source(self.lib.conn, self.sid))
        return src, note, [c.args[0].base for c in tried.call_args_list]

    def urls(self, table):
        return [r[0] for r in self.lib.conn.execute(f"SELECT url FROM {table} WHERE source_id=? ORDER BY rowid",
                                                    (self.sid,))]

    def test_https_is_kept_and_the_stored_addresses_move_along(self):
        src, note, tried = self.prefer(("https://",))
        self.assertEqual((src["url"], note), ("https://host:8080", ""))
        self.assertEqual(tried, ["https://host:8080"])
        self.assertEqual(self.urls("channels"),
                         [f"https://host:8080/live/{U}/{P}/1.ts", "http://host:80800/live/x/y/2.ts"])
        self.assertEqual(self.urls("vod"), [f"https://host:8080/movie/{U}/{P}/9.mkv"])
        # and they still get the login, as the account's own server's addresses
        self.assertEqual(sources.stream_address(src, self.urls("vod")[0]), "https://host:8080/movie/me/pw/9.mkv")

    def test_http_only_server_is_saved_as_http_with_a_note(self):
        src, note, tried = self.prefer(("http://",))
        self.assertEqual((src["url"], note), ("http://host:8080", sources.PLAIN_HTTP_NOTE))
        self.assertEqual(tried, ["https://host:8080", "http://host:8080"])
        self.assertEqual(self.urls("vod"), [f"http://host:8080/movie/{U}/{P}/9.mkv"])

    def test_no_answer_changes_nothing(self):
        src, note, _tried = self.prefer(("nothing://",))
        self.assertEqual((src["url"], note), ("host:8080", ""))
        self.assertEqual(db.load_source(self.lib.conn, self.sid)["url"], "host:8080")

    def test_an_address_with_its_scheme_is_left_alone(self):
        self.lib.update_source(self.sid, "p", "http://host:8080", "me", "pw")
        src, note, tried = self.prefer(("https://", "http://"))
        self.assertEqual((src["url"], note, tried), ("http://host:8080", "", []))


class PinHash(unittest.TestCase):
    def test_a_huge_iteration_count_opens_nothing_and_takes_no_time(self):
        good = vault.hash_pin("2468")
        _scheme, _n, salt, digest = good.split("$")
        huge = f"pbkdf2$100000000000${salt}${digest}"
        t = time.monotonic()
        self.assertFalse(vault.check_pin("2468", huge))
        self.assertLess(time.monotonic() - t, 1.0)
        self.assertFalse(vault.is_pin_hash(huge))
        self.assertTrue(vault.is_pin_hash(good))
        for broken in ("", None, 5, "pbkdf2$x", f"pbkdf2$200000${salt}$zz", f"sha1$200000${salt}${digest}"):
            self.assertFalse(vault.is_pin_hash(broken), broken)


@FAST
class BackupFromSomeoneElse(unittest.TestCase):
    PIN = vault.hash_pin("2468")

    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        self.home = self.library("home")

    def library(self, name):
        with mock.patch.object(db, "DB_PATH", Path(self.dir) / f"{name}.db"):
            lib = db.Library()
        self.addCleanup(lib.conn.close)
        return lib

    def backup_of(self, playlists, settings=None):
        """playlists: (name, kind, url, epg_url)."""
        for name, kind, url, epg in playlists:
            self.home.add_source(name, kind, url, "me", "pw", epg)
        return backup.make_backup(self.home, settings or {}, "correct horse")

    def test_the_pin_hash_is_sealed_with_the_logins(self):
        data = self.backup_of([("TV", "xtream", "http://host:8080", "")], {"parental/pin": self.PIN})
        self.assertNotIn(self.PIN.split("$")[3], str(data))  # not readable without the password
        self.assertNotIn("parental/pin", data["settings"])
        settings, *_ = backup.restore(self.library("other"), data, "correct horse")
        self.assertEqual(settings["parental/pin"], self.PIN)

    def test_a_pin_hash_this_app_cant_check_is_not_restored(self):
        good = self.PIN.split("$")
        for bad in (f"pbkdf2$100000000000${good[2]}${good[3]}", "pbkdf2$x"):
            data = self.backup_of([], {"parental/pin": bad})
            settings, *_ = backup.restore(self.library(f"o{len(bad)}"), data, "correct horse")
            self.assertNotIn("parental/pin", settings)

    def test_a_version_1_file_still_restores(self):
        self.home.add_source("TV", "xtream", "http://host:8080", "me", "pw")
        logins = [{k: self.home.sources()[0][k] for k in backup.LOGIN_FIELDS}]
        data = {"format": backup.FORMAT, "version": 1, "settings": {"parental/pin": self.PIN, "prefs/theme": "light"},
                "playlists": [{"name": "TV", "kind": "xtream", "user_agent": "", "tables": {}}],
                "logins": backup._seal(logins, "correct horse")}
        settings, added, _merged, left_out = backup.restore(self.library("other"), data, "correct horse")
        self.assertEqual((settings["parental/pin"], settings["prefs/theme"], added, left_out),
                         (self.PIN, "light", 1, []))

    def test_scrypt_cost_is_bounded(self):
        data = self.backup_of([])
        for n, r, p in ((2 ** 20, 32, 1), (2 ** 15, 8, 16), (2 ** 16, 16, 1)):
            box = dict(data["logins"], n=n, r=r, p=p)
            with self.assertRaisesRegex(backup.BackupError, "encryption settings", msg=(n, r, p)):
                backup._open(box, "correct horse")
        self.assertLessEqual(128 * backup.SCRYPT_R * 2 ** 15, backup.MAX_SCRYPT_MEMORY)  # the real cost still opens

    def test_network_share_addresses_are_left_out(self):
        shares = (r"\\attacker\share\p.m3u", "//attacker/share/p.m3u", "file:////attacker/share/p.m3u",
                  "file://attacker/share/p.m3u", "smb://attacker/share/p.m3u", "ftp://attacker/p.m3u")
        data = self.backup_of([(f"S{i}", "m3u", url, "") for i, url in enumerate(shares)]
                              + [("Guide", "m3u", "http://ok/p.m3u", r"\\attacker\share\g.xml"),
                                 ("Local", "m3u", r"C:\Users\me\p.m3u", "file:///C:/Users/me/g.xml"),
                                 ("Web", "xtream", "host:8080", "")])
        other = self.library("other")
        _settings, added, _merged, left_out = backup.restore(other, data, "correct horse")
        self.assertEqual(left_out, [f"S{i}" for i in range(len(shares))] + ["Guide (TV guide)"])
        restored = {s["name"]: (s["url"], s["epg_url"]) for s in other.sources()}
        self.assertEqual(restored, {"Guide": ("http://ok/p.m3u", ""),
                                    "Local": (r"C:\Users\me\p.m3u", "file:///C:/Users/me/g.xml"),
                                    "Web": ("host:8080", "")})
        self.assertEqual(added, 3)


if __name__ == "__main__":
    unittest.main()

import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from tavuro import APP_VERSION, updates
from tavuro.updates import UpdateCard, UpdateError, Updates

app = QApplication.instance() or QApplication([])
KEY = Ed25519PrivateKey.generate()
PUBLIC = base64.b64encode(KEY.public_key().public_bytes_raw()).decode()
SETUP = b"a new Tavuro " * 5000


def update_json(version="99.0.0", data=SETUP, key=KEY, label=updates.SIGNED_AS, **other):
    signed = json.dumps({"app": "Tavuro", "version": version, "size": len(data),
                         "sha256": hashlib.sha256(data).hexdigest()} | other)
    return json.dumps({"signed": signed, "signature": base64.b64encode(key.sign(label + signed.encode())).decode()})


class Response(io.BytesIO):
    pass


class Signature(unittest.TestCase):
    def refused(self, raw, keys=(PUBLIC,)):
        with self.assertRaises(UpdateError):
            updates.read_info(raw, keys)

    def test_the_right_key_is_accepted(self):
        info = updates.read_info(update_json(), (PUBLIC,))
        self.assertEqual((info["version"], info["size"]), ("99.0.0", len(SETUP)))
        other = base64.b64encode(Ed25519PrivateKey.generate().public_key().public_bytes_raw()).decode()
        self.assertEqual(updates.read_info(update_json(), (other, PUBLIC))["version"], "99.0.0")

    def test_everything_else_is_refused(self):
        self.refused(update_json(key=Ed25519PrivateKey.generate()))
        self.refused(update_json(label=b""))
        changed = json.loads(update_json())
        changed["signed"] = changed["signed"].replace("99.0.0", "99.0.1")
        self.refused(json.dumps(changed))
        for raw in ("", "[]", "{}", "null", '{"signed": 1, "signature": 2}', '{"signed": "x", "signature": "x"}'):
            self.refused(raw)
        self.refused(update_json(), ("",))   # no key in the app: nothing passes
        self.refused(update_json(), ())

    def test_signed_nonsense_is_refused_too(self):
        for wrong in (dict(version="../1"), dict(version="1"), dict(size=0), dict(size=1 << 40), dict(size="5"),
                      dict(size=True), dict(sha256="abc"), dict(app="Other")):
            self.refused(update_json(**wrong))

    def test_the_app_has_a_key(self):
        self.assertTrue(updates.PUBLIC_KEYS)
        for key in updates.PUBLIC_KEYS:
            self.assertEqual(len(base64.b64decode(key, validate=True)), 32)

    def test_versions_compare_as_numbers(self):
        self.assertTrue(updates.is_newer("2.10.0", "2.9.9"))
        self.assertTrue(updates.is_newer("2.1", "2.0.9"))
        self.assertFalse(updates.is_newer("2.1.0", "2.1"))
        self.assertFalse(updates.is_newer("2.0.9", "2.1.0"))  # an old signed file can't take anyone back


class Download(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "updates"
        patch = mock.patch.object(updates, "updates_dir", lambda: self.folder)
        patch.start()
        self.addCleanup(patch.stop)
        self.info = updates.read_info(update_json(), (PUBLIC,))

    def get(self, data, **more):
        with mock.patch.object(updates, "_open", return_value=Response(data)) as opened:
            return updates.download(self.info, **more), opened

    def test_the_published_file_arrives_and_is_not_downloaded_twice(self):
        path, opened = self.get(SETUP)
        self.assertEqual(path.read_bytes(), SETUP)
        self.assertEqual(opened.call_args[0][0],
                         f"{updates.RELEASES}/download/v99.0.0/Tavuro-99.0.0-setup.exe")
        _path, opened = self.get(b"")
        opened.assert_not_called()

    def test_any_other_file_is_thrown_away(self):
        for wrong in (SETUP[:-1], SETUP + b"x", SETUP[:-1] + b"x", b""):
            with self.assertRaises(UpdateError):
                self.get(wrong)
            self.assertFalse(self.folder.exists())

    def test_cancel_leaves_nothing(self):
        path, _opened = self.get(SETUP, stopped=lambda: True)
        self.assertIsNone(path)
        self.assertFalse(self.folder.exists())

    def test_a_file_changed_after_the_download_is_not_started(self):
        path, _opened = self.get(SETUP)
        path.write_bytes(SETUP[:-1] + b"x")
        with mock.patch.object(updates.subprocess, "Popen") as started, self.assertRaises(UpdateError):
            updates.start_installer(path, self.info)
        started.assert_not_called()

    def test_running_from_source_never_installs(self):
        self.assertFalse(updates.can_install())


class When(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.settings = QSettings(str(Path(folder.name) / "s.ini"), QSettings.IniFormat)
        self.updates = Updates(self.settings)
        self.seen, self.said = [], []
        self.updates.found.connect(lambda info: self.seen.append(info["version"]))
        self.updates.status.connect(self.said.append)
        patch = mock.patch.object(updates, "updates_dir", lambda: Path(folder.name) / "updates")
        patch.start()
        self.addCleanup(patch.stop)

    def checked(self, info, error="", asked=False):
        self.updates.asked, self.updates._check = asked, mock.Mock()
        self.updates._on_checked(info, error)

    def test_once_a_day_or_week_or_never(self):
        now = 1_800_000_000
        self.assertTrue(self.updates.due(now))
        self.settings.setValue("update/last_check", now - 3600)
        self.assertFalse(self.updates.due(now))
        self.assertTrue(self.updates.due(now + updates.DAY))
        self.updates.every = "weekly"
        self.assertFalse(self.updates.due(now + updates.DAY))
        self.assertTrue(self.updates.due(now + 7 * updates.DAY))
        self.updates.every = "never"
        self.assertFalse(self.updates.due(now + 99 * updates.DAY))
        self.updates.every = "daily"
        self.settings.setValue("update/last_check", now + 5 * updates.DAY)  # the clock was wrong once
        self.assertTrue(self.updates.due(now))

    def test_a_skipped_version_stays_quiet_until_asked_or_newer(self):
        info = {"version": "99.0.0", "size": 1, "sha256": ""}
        self.updates.skip(info)
        self.checked(info)
        self.assertEqual(self.seen, [])
        self.checked(info, asked=True)
        self.checked({**info, "version": "99.0.1"})
        self.assertEqual(self.seen, ["99.0.0", "99.0.1"])

    def test_nothing_new_and_no_answer(self):
        self.checked({"version": APP_VERSION, "size": 1, "sha256": ""})
        self.assertIn("newest", self.said[-1])
        self.settings.remove("update/last_check")
        self.checked(None, "no internet")
        self.assertIn("no internet", self.said[-1])
        self.assertEqual((self.seen, self.updates.last_check()), ([], 0.0))

    def test_says_once_that_it_was_updated(self):
        self.assertEqual(self.updates.note_version(), "")   # the very first start
        self.settings.setValue("update/version", "1.0.0")
        self.assertEqual(self.updates.note_version(), "1.0.0")
        self.assertEqual(self.updates.note_version(), "")


class Card(unittest.TestCase):
    INFO = {"version": "99.0.0", "size": 69_000_000, "sha256": ""}

    def card(self):
        window = QWidget()
        window.resize(1000, 700)
        card = UpdateCard(window)
        window.show()
        self.addCleanup(window.deleteLater)
        return card

    @staticmethod
    def buttons(card):
        app.processEvents()
        return {b.text(): b for b in card.findChildren(QPushButton) if b.isVisible()}

    def test_installed_copies_update_and_others_get_the_page(self):
        card, asked = self.card(), []
        card.updateRequested.connect(asked.append)
        with mock.patch.object(updates, "can_install", return_value=True):
            card.show_found(self.INFO)
        self.assertEqual(list(self.buttons(card)), ["Update", "Not now", "What's new", "Skip this version"])
        self.buttons(card)["Update"].click()
        self.assertEqual(asked, [self.INFO])
        with mock.patch.object(updates, "can_install", return_value=False):
            card.show_found(self.INFO)
        self.assertNotIn("Update", self.buttons(card))
        with mock.patch.object(updates.QDesktopServices, "openUrl") as opened:
            self.buttons(card)["Open the download page"].click()
        self.assertEqual(opened.call_args[0][0].toString(), f"{updates.RELEASES}/tag/v99.0.0")

    def test_download_ready_and_failure(self):
        card = self.card()
        card.info = self.INFO
        card.show_progress(0)
        card.show_progress(40)
        self.assertEqual((card.bar.value(), list(self.buttons(card))), (40, ["Cancel"]))
        card.show_ready(Path("x"), self.INFO)
        self.assertFalse(card.bar.isVisible())
        self.assertIn("Restart and update", self.buttons(card))
        card.show_failed("the download is damaged")
        self.assertIn("The download is damaged. ", card.detail.text())

    def test_the_card_stays_inside_the_window(self):
        card = self.card()
        card.show_found(self.INFO)
        QTest.qWait(10)
        self.assertTrue(card.parentWidget().rect().contains(card.geometry()))


if __name__ == "__main__":
    unittest.main()

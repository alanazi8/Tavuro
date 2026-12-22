"""The app was called StreamPilot until 2.0.1: what it saved then has to carry over."""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QByteArray, QSettings

from tavuro import APP_NAME, OLD_NAME, backup, i18n, rtl, system, vault


class Folder(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        for patch in (mock.patch.dict(os.environ, {"APPDATA": home.name}, clear=True),
                      mock.patch.multiple(system, WINDOWS=True, MACOS=False)):
            patch.start()
            self.addCleanup(patch.stop)
        self.old, self.new = self.home / OLD_NAME, self.home / APP_NAME

    def library(self, folder, text="playlists"):
        folder.mkdir(exist_ok=True)
        (folder / system.LIBRARY).write_text(text)

    def test_the_old_folder_moves_whole(self):
        self.library(self.old)
        (self.old / "logs").mkdir()
        system.move_old_data()
        self.assertFalse(self.old.exists())
        self.assertEqual((self.new / system.LIBRARY).read_text(), "playlists")
        self.assertTrue((self.new / "logs").is_dir())
        self.assertEqual(system.data_dir(), self.new)

    def test_an_empty_new_folder_is_no_obstacle(self):
        self.library(self.old)
        self.new.mkdir()
        system.move_old_data()
        self.assertEqual(system.data_dir(), self.new)
        self.assertEqual((self.new / system.LIBRARY).read_text(), "playlists")

    def test_a_folder_that_cant_move_is_used_where_it_is(self):
        self.library(self.old)
        with mock.patch.object(system.Path, "rename", side_effect=PermissionError):
            system.move_old_data()
        self.assertEqual(system.data_dir(), self.old)
        self.assertEqual((self.old / system.LIBRARY).read_text(), "playlists")
        system.move_old_data()
        self.assertEqual(system.data_dir(), self.new)

    def test_a_new_library_is_never_replaced(self):
        self.library(self.old, "old")
        self.library(self.new, "new")
        system.move_old_data()
        self.assertEqual((self.new / system.LIBRARY).read_text(), "new")
        self.assertEqual((self.old / system.LIBRARY).read_text(), "old")

    def test_nothing_to_move(self):
        system.move_old_data()
        self.assertEqual(system.data_dir(), self.new)


class Settings(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.addCleanup(QSettings.setDefaultFormat, QSettings.defaultFormat())
        QSettings.setDefaultFormat(QSettings.IniFormat)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, folder.name)

    def test_copied_once(self):
        old = QSettings(QSettings.defaultFormat(), QSettings.UserScope, OLD_NAME, OLD_NAME)
        values = {"prefs/theme": "light", "volume": 80, "geometry": QByteArray(b"\x01\x02"),
                  "search_history/all": ["ufc", "news"]}
        for key, value in values.items():
            old.setValue(key, value)
        old.sync()
        rtl.copy_old_settings()
        new = rtl.app_settings()
        self.assertEqual({k: new.value(k, type=type(v)) for k, v in values.items()}, values)
        new.setValue("prefs/theme", "dark")
        new.sync()
        rtl.copy_old_settings()
        self.assertEqual(rtl.app_settings().value("prefs/theme"), "dark")


class Secrets(unittest.TestCase):
    def test_the_old_keyring_key_still_opens_logins(self):
        from test_features import MemoryKeyring
        store = MemoryKeyring()
        vault._KeyringAesGcm(store)
        key = store.saved.pop((APP_NAME, vault.KEYRING_KEY))
        store.saved[(OLD_NAME, vault.KEYRING_KEY)] = key
        vault._KeyringAesGcm(store)
        self.assertEqual(store.saved[(APP_NAME, vault.KEYRING_KEY)], key)

    def test_old_backups_open(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f"b{backup.OLD_EXTENSION}"
            path.write_text(json.dumps({"format": "StreamPilot backup", "version": 2, "playlists": [], "settings": {},
                                        "logins": {}}), encoding="utf-8")
            self.assertEqual(backup.read(path)["playlists"], [])


class Wording(unittest.TestCase):
    def test_no_screen_or_document_has_the_old_name(self):
        for english, arabic in i18n.load("ar").items():
            self.assertNotRegex(f"{english} {arabic}", re.compile(OLD_NAME, re.I))
        for path in (*ROOT.glob("README*.md"), ROOT / "THIRD-PARTY-NOTICES.md",
                     *(ROOT / "installer").glob("*.*")):
            if path.suffix == ".iss":  # it removes the old name's files
                continue
            self.assertNotRegex(path.read_text("utf-8"), re.compile(OLD_NAME, re.I), path.name)


if __name__ == "__main__":
    unittest.main()

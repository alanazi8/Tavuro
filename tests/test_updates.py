"""Updates on the viewer's schedule, one part of a playlist at a time. Run: python -m unittest discover tests"""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):  # headless Qt on Windows has no fonts of its own
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from streampilot import db, sources  # noqa: E402
from streampilot.settings import DEFAULTS, SettingsDialog  # noqa: E402
from test_guide import DAY, HOUR, GuideCase  # noqa: E402

app = QApplication.instance() or QApplication([])
EVERY_DAY = {part: 1 for part in db.PARTS}


class Schedule(GuideCase):
    def setUp(self):
        super().setUp()
        self.lib = self.library()
        for part in db.PARTS:
            db.mark_updated(self.lib.conn, 1, part, self.now - 2 * HOUR)

    def due(self, policies, opening=False, now=None):
        return db.parts_due(self.lib.conn, policies, opening, now or self.now).get(1, set())

    def test_nothing_is_due_soon_after_an_update(self):
        self.assertEqual(self.due(EVERY_DAY), set())

    def test_each_part_keeps_its_own_time(self):
        db.mark_updated(self.lib.conn, 1, "movie", self.now - 3 * DAY)
        self.assertEqual(self.due(EVERY_DAY), {"movie"})
        self.assertEqual(self.due(dict(EVERY_DAY, movie=4)), set())

    def test_every_n_days(self):
        later = self.now + 2 * DAY
        self.assertEqual(self.due({p: 2 for p in db.PARTS}, now=later), set(db.PARTS))
        self.assertEqual(self.due({p: 3 for p in db.PARTS}, now=later), set())

    def test_every_time_the_app_opens(self):
        policies = dict(EVERY_DAY, guide=db.UPDATE_ON_OPEN)
        self.assertEqual(self.due(policies, opening=True), {"guide"})
        self.assertEqual(self.due(policies, opening=False), set())  # not on the hourly check

    def test_never_means_never(self):
        never = {p: db.UPDATE_NEVER for p in db.PARTS}
        self.assertEqual(self.due(never, opening=True, now=self.now + 30 * DAY), set())

    def test_a_part_never_loaded_is_due_unless_set_to_never(self):
        with self.lib.conn:
            self.lib.conn.execute("DELETE FROM source_state WHERE key='updated:series'")
            self.lib.conn.execute("UPDATE sources SET updated_at=0, epg_updated_at=?", (self.now,))
        self.assertIn("series", self.due(EVERY_DAY))
        self.assertNotIn("series", self.due(dict(EVERY_DAY, series=db.UPDATE_NEVER)))

    def test_unfinished_filling_in_carries_on(self):
        with self.lib.conn:
            self.lib.conn.execute("UPDATE sources SET history_from='bbc.uk'")
        self.assertEqual(self.due(EVERY_DAY), {"guide"})

    def test_older_libraries_use_the_times_they_kept(self):
        with self.lib.conn:
            self.lib.conn.execute("DELETE FROM source_state")
            self.lib.conn.execute("UPDATE sources SET updated_at=?, epg_updated_at=?", (self.now - 3 * DAY, self.now))
        self.assertEqual(self.due(EVERY_DAY), {"live", "movie", "series"})


class OnePartAtATime(GuideCase):
    def setUp(self):
        super().setUp()
        self.lib = self.library()
        self.downloads = []

    def refresh(self, parts, kind="xtream"):
        with self.lib.conn:
            self.lib.conn.execute("UPDATE sources SET kind=?, username='me', password='pw', url='http://h'", (kind,))
        fetched = []

        def fake_download(url, *_args):
            self.downloads.append(url)
            return "unused"

        with mock.patch.object(sources, "fetch_xtream", side_effect=lambda *a: fetched.append("live") or ([], "", None)), \
                mock.patch.object(sources, "fetch_xtream_movies", side_effect=lambda *a: fetched.append("movie") or []), \
                mock.patch.object(sources, "fetch_xtream_series", side_effect=lambda *a: fetched.append("series") or []), \
                mock.patch.object(sources, "fill_gaps", return_value=0), \
                mock.patch.object(sources, "download", fake_download), \
                mock.patch.object(sources, "import_xmltv", return_value=12), \
                mock.patch.object(sources, "parse_m3u", return_value=(
                    [{"name": "One", "grp": "G", "logo": "", "tvg_id": "", "type": "", "url": "http://a/1"}],
                    "http://a/guide.xml")), \
                mock.patch.object(sources.os, "remove"):
            message = sources.refresh_source(self.lib.conn, 1, lambda _m: None, parts=parts)
        return fetched, message

    def test_only_the_asked_part_is_fetched(self):
        self.assertEqual(self.refresh({"movie"})[0], ["movie"])
        self.assertEqual(self.refresh({"series"})[0], ["series"])
        self.assertEqual(self.refresh({"live"})[0], ["live"])
        self.assertEqual(self.downloads, [])  # and no guide

    def test_guide_alone_needs_no_channel_list_download(self):
        fetched, message = self.refresh({"guide"})
        self.assertEqual(fetched, [])
        self.assertEqual(len(self.downloads), 1)
        self.assertIn("xmltv.php", self.downloads[0])
        self.assertIn("12 programmes", message)

    def test_each_part_records_its_own_time(self):
        self.refresh({"movie"})
        times = db.part_times(self.lib.conn, 1)
        self.assertGreater(times["movie"], 0)
        self.assertEqual(db.get_state(self.lib.conn, 1, "updated:series"), "")

    def test_m3u_guide_uses_the_address_the_playlist_gave_last_time(self):
        self.refresh({"live"}, kind="m3u")
        self.downloads.clear()
        self.refresh({"guide"}, kind="m3u")
        self.assertEqual(self.downloads, ["http://a/guide.xml"])  # not the playlist again


class SettingsPage(unittest.TestCase):
    def test_update_now_buttons_name_their_part(self):
        dialog = SettingsDialog(dict(DEFAULTS))
        asked = []
        dialog.updateNow.connect(asked.append)
        dialog.tabs.show_page("Updates")
        buttons = [b for b in dialog.findChildren(QPushButton) if "Update" in b.text()]
        for b in buttons:
            b.click()
        self.assertEqual(asked, [*db.PARTS, "all"])
        dialog.set_update_times({"live": "Thu 05 Nov, 07:43"})
        self.assertIn("07:43", dialog.update_times["live"].text())

    def test_every_choice_is_offered(self):
        dialog = SettingsDialog(dict(DEFAULTS))
        box = dialog.combos["update_guide"]
        self.assertEqual([box.itemData(i) for i in range(box.count())], [0, 1, 2, 3, 4, 5, 6, 7, -1])
        self.assertEqual(box.currentData(), 1)  # every day by default


if __name__ == "__main__":
    unittest.main()

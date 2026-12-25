"""What the video settings ask of mpv."""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, QPoint, QSize, Qt
from PySide6.QtGui import QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tavuro import player, rtl
from tavuro.banner import badges_for
from tavuro.vod import StreamChips, Transport

app = QApplication.instance() or QApplication([])


class SuperResolution(unittest.TestCase):
    def filter_for(self, height, screen):
        view = mock.Mock(super_resolution=True, _url="u", _info={"h": height}, _vsr=None)
        view._mpv.hwdec_current = "d3d11va"
        view.screen.return_value = mock.Mock(size=lambda: QSize(*screen), devicePixelRatio=lambda: 1.0)
        with mock.patch.object(player, "WINDOWS", True):
            player.VideoView._apply_super_resolution(view)
        return view._mpv.command_async.call_args

    def test_the_picture_gets_exactly_the_screens_height(self):
        for screen in ((2560, 1440), (3840, 2160), (1920, 1200)):
            for height in (432, 480, 540, 576, 720, 1080):
                factor = float(self.filter_for(height, screen).args[2].split("scale=")[1].split(":")[0])
                if factor < 4:
                    self.assertAlmostEqual(height * factor, screen[1], delta=0.05, msg=(height, screen))

    def test_video_as_large_as_the_screen_stays_alone(self):
        self.assertIsNone(self.filter_for(1440, (2560, 1440)))
        self.assertIsNone(self.filter_for(2160, (2560, 1440)))


class Deinterlacing(unittest.TestCase):
    def options(self, **chosen):
        sent = {}
        view = mock.Mock(_mpv_defaults={})
        view._mpv.command.side_effect = lambda name, *a: sent.update([a]) if name == "set" else ""
        player.VideoView.set_video_options(view, **chosen)
        return sent

    def test_on_unless_turned_off(self):
        self.assertEqual(self.options()["deinterlace"], "auto")
        self.assertEqual(self.options(deinterlace=False)["deinterlace"], "no")

    def test_an_older_mpv_without_auto_still_gets_the_rest(self):
        sent = {}

        def command(name, *a):
            if name == "set" and a[0] == "deinterlace":
                raise SystemError("unsupported format for accessing property")
            if name == "set":
                sent.update([a])
            return ""
        view = mock.Mock(_mpv_defaults={})
        view._mpv.command.side_effect = command
        player.VideoView.set_video_options(view, smooth_motion=True)
        self.assertEqual(sent["interpolation"], "yes")


class InterlacedTag(unittest.TestCase):
    CHANNEL = {"w": 1920, "h": 1080, "fps": 25.0, "channels": 2, "interlaced": True}

    def tags(self, **more):
        return badges_for({**self.CHANNEL, **more})

    def test_other_channels_look_the_same_as_before(self):
        self.assertEqual(self.tags(interlaced=False), ["FHD", "25 FPS", "STEREO"])

    def test_fixed_is_quiet_and_shows_the_real_frame_rate(self):
        tags = self.tags(deinterlacing=True)
        self.assertEqual(tags, ["FHD", "1080i", "50 FPS", "STEREO"])
        self.assertFalse(tags[1].alert)
        self.assertTrue(tags[1].note)

    def test_gold_only_when_it_is_turned_off(self):
        self.assertTrue(self.tags(comb_lines=True)[1].alert)
        self.assertFalse(self.tags()[1].alert)  # an mpv that can't do it: nothing to click

    def test_only_a_click_on_the_gold_tag_turns_it_on(self):
        for direction in (False, True):
            with self.subTest(rtl=direction), mock.patch.object(rtl, "mirrored", return_value=direction):
                chips, clicked = StreamChips(), []
                chips.alertClicked.connect(lambda: clicked.append(1))
                chips.set_chips(self.tags(comb_lines=True))
                chips.resize(chips.sizeHint())
                for text, r in chips._spots():
                    x = chips.width() - r.center().x() if direction else r.center().x()
                    QTest.mouseClick(chips, Qt.LeftButton, pos=QPoint(int(x), chips.height() // 2))
                    self.assertEqual(len(clicked), int(text == "1080i" or bool(clicked)))
                self.assertEqual(len(clicked), 1)

    def test_each_tag_has_its_own_note_on_hover(self):
        chips, notes = StreamChips(), {}
        chips.set_chips(self.tags(deinterlacing=True))
        chips.resize(chips.sizeHint())
        with mock.patch("tavuro.vod.QToolTip.showText", side_effect=lambda _at, text, _w: shown.append(text)):
            for text, r in chips._spots():
                shown = []
                QApplication.sendEvent(chips, QHelpEvent(QEvent.ToolTip, r.center().toPoint(), QPoint(0, 0)))
                notes[text] = shown[0]
        self.assertIn("half a picture", notes["1080i"])
        self.assertNotIn("half a picture", notes["FHD"])

    def test_the_bar_notices_when_only_the_color_changes(self):
        bar = Transport()
        bar.set_badges(self.tags(comb_lines=True, fps=50.0))
        bar.set_badges(self.tags(deinterlacing=True))
        self.assertFalse(bar.badge_box.texts[1].alert)


if __name__ == "__main__":
    unittest.main()

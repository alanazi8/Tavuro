"""What the video settings ask of mpv."""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QSize

from tavuro import player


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


if __name__ == "__main__":
    unittest.main()

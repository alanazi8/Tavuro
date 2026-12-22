"""The box behind subtitles, drawn by the real libmpv: one even shade in either color
at any opacity, however many lines or subtitles show at once."""
import os
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
VENDOR = ROOT / "vendor"
if (VENDOR / "libmpv-2.dll").exists():
    os.environ["PATH"] = str(VENDOR) + os.pathsep + os.environ["PATH"]

from PySide6.QtGui import QImage

from tavuro import player
from tavuro.settings import SUB_BG_OPACITIES

GRAY = 128   # the picture behind: a black box darkens it, a white one lightens it
CASES = {"two lines": ["- Mornin', Bill.\n- Mornin', Joe."],
         "uneven lines": ['"Sacrifice in March,\ncorn have plenty starch."'],
         "arabic": ["صباح الخير يا بيل.\nصباح الخير يا جو، كيف حالك؟"],
         "two subtitles at once": ["First speaker here", "Second speaker, longer"]}


class Box(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.mpv = player.mpv.MPV(vo="null", ao="null", pause=True, config=False, sub_font=player.MPV_FONT)
        self.addCleanup(self.mpv.terminate)

    def show(self, cues):
        subs = self.folder / "s.srt"
        subs.write_text("\n\n".join(f"{i}\n00:00:00,000 --> 00:00:20,000\n{cue}" for i, cue in enumerate(cues, 1)),
                        encoding="utf-8")
        self.mpv.play(f"av://lavfi:color=c=0x{GRAY:02X}{GRAY:02X}{GRAY:02X}:s=1280x720:d=20")
        end = time.monotonic() + 10
        while not (self.mpv.video_params and self.mpv.duration):
            self.assertLess(time.monotonic(), end, "the test picture never loaded")
            time.sleep(0.02)
        self.mpv.command("sub-add", str(subs), "select")
        time.sleep(0.2)

    def rows(self):
        """How many pixels of each shade there are in each row of the picture's lower part."""
        shot = self.folder / "s.png"
        self.mpv.command("screenshot-to-file", str(shot), "subtitles")
        image = QImage(str(shot)).convertToFormat(QImage.Format_Grayscale8)
        data, step = bytes(image.constBits()), image.bytesPerLine()
        return [Counter(data[y * step:y * step + image.width()]) for y in range(image.height() // 2, image.height())]

    def test_no_part_of_the_box_is_covered_twice(self):
        video = type("Video", (), {"_sub_style_defaults": None, "_mpv": self.mpv})()
        for name, cues in CASES.items():
            self.show(cues)
            for style, ink in (("black", 0), ("white", 255)):
                for opacity in SUB_BG_OPACITIES:
                    with self.subTest(name, style=style, opacity=opacity):
                        player.VideoView.set_sub_background(video, style, opacity)
                        rows = self.rows()
                        once = GRAY + (ink - GRAY) * opacity / 100
                        twice = once + (ink - once) * opacity / 100
                        self.assertGreater(sum(row[s] for row in rows for s in row if abs(s - once) <= 2), 5000)
                        if opacity < 100:
                            near = min(3, abs(twice - once) / 3)
                            self.assertLess(max(sum(row[s] for s in row if abs(s - twice) <= near) for row in rows), 75)

    def test_turning_it_off_puts_the_usual_look_back(self):
        video = type("Video", (), {"_sub_style_defaults": None, "_mpv": self.mpv})()
        before = {key: self.mpv[key] for key in player.SUB_STYLE_KEYS}
        for style in ("black", "white"):
            player.VideoView.set_sub_background(video, style, 75)
            self.assertNotEqual({key: self.mpv[key] for key in player.SUB_STYLE_KEYS}, before)
        player.VideoView.set_sub_background(video, "none", 75)
        self.assertEqual({key: self.mpv[key] for key in player.SUB_STYLE_KEYS}, before)

    def test_an_older_mpv_gets_the_box_it_knows(self):
        class Older(dict):
            def __setitem__(self, key, value):
                if value == "background-box":
                    raise TypeError("invalid value")
                super().__setitem__(key, value)

        older = Older(dict.fromkeys(player.SUB_STYLE_KEYS, ""))
        player.VideoView.set_sub_background(type("Video", (), {"_sub_style_defaults": None, "_mpv": older})(), "black", 50)
        self.assertEqual((older["sub-border-style"], older["sub-outline-color"]), ("opaque-box", "0/0/0/0.50"))


if __name__ == "__main__":
    unittest.main()

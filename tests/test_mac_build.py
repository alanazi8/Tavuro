"""The Mac app in a release has to be GitHub's, of the same files and version."""
import hashlib
import io
import plistlib
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import mac_build


def app(version="2.2.0", oldest="15.0", text="Tavuro/START HERE.txt"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(text, "steps")
        z.writestr("Tavuro/Tavuro.app/Contents/Info.plist", plistlib.dumps(
            {"CFBundleShortVersionString": version, "LSMinimumSystemVersion": oldest}))
    return out.getvalue()


class MacBuild(unittest.TestCase):
    def check(self, data, digest=None):
        return mac_build.problem(data, digest or "sha256:" + hashlib.sha256(data).hexdigest(), "2.2.0")

    def test_the_right_app(self):
        self.assertEqual(self.check(app()), "")

    def test_wrong_apps_are_refused(self):
        self.assertIn("damaged", self.check(app(), "sha256:0"))
        self.assertIn("2.1.1", self.check(app(version="2.1.1")))
        self.assertIn("27.2", self.check(app(oldest="27.2")))
        self.assertIn("START HERE", self.check(app(text="Tavuro/other.txt")))

    def test_only_a_build_that_passed_with_the_same_files(self):
        run = lambda n, conclusion="success", event="push": dict(id=n, head_sha=f"c{n}", conclusion=conclusion, event=event)
        runs = [run(5), run(4, event="pull_request"), run(3, "failure"), run(2), run(1)]
        self.assertEqual(mac_build.find(runs, lambda c: c in ("c2", "c3", "c4"))["id"], 2)
        self.assertIsNone(mac_build.find(runs, lambda c: False))

    def test_texts_do_not_need_a_new_build_but_the_app_does(self):
        self.assertTrue(mac_build.same_app("HEAD"))
        self.assertFalse(mac_build.same_app("no-such-commit"))
        for path in mac_build.NOT_IN_IT:
            self.assertTrue((ROOT / path).exists(), path)
            self.assertFalse(path.startswith(("tavuro", "main.py", "build-macos", "requirements", "licenses")))


if __name__ == "__main__":
    unittest.main()

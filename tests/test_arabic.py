"""The translation file against the texts in the code. How the app looks in Arabic is in arabic_app.py: the language is
set before the app's modules load, so it runs in a process of its own."""
import ast
import os
import re
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tavuro import i18n

FORMS = {"one", "two", "few", "many", "other"}


def texts_in_code():
    """Every tr("…") and trn("…", "…", n) text."""
    single, plural = set(), set()
    for path in (ROOT / "tavuro").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            name = getattr(node.func, "id", getattr(node.func, "attr", "")) if isinstance(node, ast.Call) else ""
            if name in ("tr", "trn"):
                text = node.args[name == "trn"]
                if isinstance(text, ast.Constant):
                    (plural if name == "trn" else single).add(text.value)
    return single, plural


def slots(text, but=()):
    return sorted(s for s in re.findall(r"\{[^}]*\}", text) if not s.startswith(but))


class TranslationFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.texts = i18n.load("ar")
        cls.single, cls.plural = texts_in_code()

    def test_every_text_is_translated(self):
        self.assertEqual([t for t in sorted(self.single | self.plural) if not self.texts.get(t)], [])
        self.assertGreater(len(self.single), 700)

    def test_the_same_values_and_spacing(self):
        for text in self.single:
            self.assertEqual(slots(self.texts[text]), slots(text), text)
            # The app splits some texts at their double spaces.
            self.assertEqual(self.texts[text].count("  "), text.count("  "), text)

    def test_numbers_have_all_five_forms(self):
        for text in self.plural:
            forms = self.texts[text]
            self.assertEqual(set(forms), FORMS, text)
            for form, words in forms.items():
                self.assertEqual(slots(words, "{n"), slots(text, "{n"), text)
                if form in ("few", "many", "other"):
                    self.assertIn("{n", words, text)

    def test_failures_are_recognized(self):
        for text in self.single:
            if text.endswith("failed: {error}"):
                self.assertIn(self.texts["failed"], self.texts[text], text)


class English(unittest.TestCase):
    def test_nothing_changes(self):
        self.assertEqual(i18n.language(), "en")
        self.assertEqual(i18n.tr("Added to favorites: {name}", name="قناة"), "Added to favorites: قناة")
        self.assertEqual(i18n.trn("{n} day", "{n} days", 1), "1 day")
        self.assertEqual(i18n.shown("BBC"), "BBC")
        self.assertEqual(i18n.date(datetime(2026, 12, 22), "%a %d %b"), datetime(2026, 12, 22).strftime("%a %d %b"))

    def test_a_broken_file_means_english_not_a_crash(self):
        self.addCleanup(i18n.set_language, "en")
        original = i18n.load
        self.addCleanup(setattr, i18n, "load", original)

        def broken(_language):
            raise ValueError("a missing comma")
        i18n.load = broken
        i18n.set_language("ar")
        self.assertEqual((i18n.language(), i18n.tr("Movies")), ("en", "Movies"))


@unittest.skipUnless(sys.platform == "darwin", "macOS")
class MacLanguage(unittest.TestCase):
    """An app that Finder opens gets no language from its environment, only from macOS."""
    CODE = ("import sys; from PySide6.QtCore import QCoreApplication; app = QCoreApplication(sys.argv);"
            "from datetime import datetime; from tavuro import banner, rtl;"
            "print(rtl.system_language(), ascii(banner.clock_text(datetime(2026, 12, 22, 19).timestamp())))")

    def on_a_mac(self, language, region, *more):
        env = {k: v for k, v in os.environ.items() if k != "LANG" and not k.startswith("LC_")}
        run = subprocess.run([sys.executable, "-c", self.CODE, "-AppleLanguages", f"({language})", "-AppleLocale", region,
                              *more], capture_output=True, text=True, timeout=60, env=env,
                             cwd=Path(__file__).resolve().parent.parent)
        return run.stdout.split(maxsplit=1)

    def test_the_first_language(self):
        self.assertEqual(self.on_a_mac("ar", "ar_SA")[0], "ar")
        self.assertEqual(self.on_a_mac("en-SA", "en_SA")[0], "en")

    def test_the_clock(self):
        self.assertIn("PM", self.on_a_mac("en-US", "en_US")[1])
        self.assertIn("19:00", self.on_a_mac("en-US", "en_US", "-AppleICUForce24HourTime", "<true/>")[1])
        self.assertIn("19:00", self.on_a_mac("de-DE", "de_DE")[1])


class ArabicApp(unittest.TestCase):
    def test_right_to_left(self):
        self.run_app()

    def test_left_to_right(self):
        self.run_app("ltr")

    def run_app(self, *layout):
        run = subprocess.run([sys.executable, str(Path(__file__).with_name("arabic_app.py")), *layout],
                             capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=120,
                             env=dict(os.environ, PYTHONUTF8="1"))
        self.assertEqual(run.returncode, 0, run.stderr[-6000:])


if __name__ == "__main__":
    unittest.main()

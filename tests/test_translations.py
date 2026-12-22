"""Every language's file, whoever sent it: nothing in it can break the app or say more than the English does."""
import json
import re
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import translations as tool
from tavuro import i18n

EXTRAS = re.compile(r"https?://[^\s)`]+|www\.\S+|<[^>]*>")
HIDDEN = re.compile("[\x00-\x09\x0b-\x1f\u200b\u202a-\u202e\u2066-\u2069]")
SLOTS = re.compile(r"\{[^}]*\}")
NUMBER = re.compile(r"\{n(\W.*)?\}")


def problems(language, data, english):
    """What is wrong with a language's file, in words for whoever sent it."""
    about, found = data.get(i18n.ABOUT), []
    if not isinstance(about, dict) or not str(about.get("name") or "").strip():
        return [f'"{i18n.ABOUT}" needs the language\'s name']
    forms, rule = i18n.number_forms(language)
    for section, texts in data.items():
        if not isinstance(texts, dict) or section == i18n.ABOUT:
            continue
        for text, words in texts.items():
            if text not in english:
                continue  # a text the app no longer has
            if isinstance(words, dict) != english[text]:
                found.append(f"{text!r}: should {'' if english[text] else 'not '}have a form for each number")
                continue
            if isinstance(words, dict) and set(words) != set(forms):
                found.append(f"{text!r}: the forms are {', '.join(forms)}")
            for one in words.values() if isinstance(words, dict) else (words,):
                if not isinstance(one, str):
                    found.append(f"{text!r}: isn't text")
                    continue
                if not one:
                    continue
                slots, wanted = sorted(SLOTS.findall(one)), sorted(SLOTS.findall(text))
                if isinstance(words, dict):  # "one day" may leave its number out
                    slots, wanted = ([s for s in x if not NUMBER.fullmatch(s)] for x in (slots, wanted))
                    if any(NUMBER.fullmatch(s) and s not in ("{n}", "{n:,}") for s in SLOTS.findall(one)):
                        found.append(f"{text!r}: the number is {{n}}")
                if slots != wanted:
                    found.append(f"{text!r}: keep {' '.join(wanted) or 'it without braces'}")
                if one.count("{") != len(SLOTS.findall(one)) or one.count("}") != len(SLOTS.findall(one)):
                    found.append(f"{text!r}: a brace is missing")
                if set(EXTRAS.findall(one)) - set(EXTRAS.findall(text)):
                    found.append(f"{text!r}: has a link or a tag that the English doesn't")
                if HIDDEN.search(one):
                    found.append(f"{text!r}: has a hidden character")
                if not isinstance(words, dict) and one.count("  ") != text.count("  "):
                    found.append(f"{text!r}: keep the double spaces")
    return found


def english_texts():
    """Every text, and whether it has forms for numbers."""
    return {text: isinstance(words, dict) for name, part in i18n.read("ar").items()
            if isinstance(part, dict) and name != i18n.ABOUT for text, words in part.items()}


class Files(unittest.TestCase):
    def test_every_language_file_is_sound(self):
        files = [p for p in i18n.FOLDER.glob("*.json") if p != tool.TEMPLATE]
        self.assertIn("ar", [p.stem for p in files])
        for path in files:
            with self.subTest(path.name):
                self.assertRegex(path.stem, rf"^(?:{i18n.FILE_RE.pattern})$", "name it with the language's code: fr.json")
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                self.assertEqual(problems(path.stem, data, english_texts()), [])
                self.assertIn(path.stem, i18n.LANGUAGES)

    def test_the_template_has_every_text(self):
        self.assertEqual(tool.TEMPLATE.read_text(encoding="utf-8"), tool.as_text(tool.in_step({}, ("one", "other"))),
                         "run tools\\translations.py")
        self.assertNotIn("template", i18n.LANGUAGES)

    def test_mistakes_are_caught(self):
        english = {"Hello {name}": False, "{n} days": True, "Close": False}
        def check(**texts):
            return problems("fr", {i18n.ABOUT: {"name": "Français"}, "Any": texts}, english)
        self.assertEqual(check(**{"Hello {name}": "Bonjour {name}", "{n} days": {"one": "un jour", "other": "{n} jours"},
                                  "Close": ""}), [])
        for bad in ({"Hello {name}": "Bonjour"}, {"Hello {name}": "Bonjour {nom}"}, {"Hello {name}": "Bonjour {name"},
                    {"Hello {name}": "{name.__class__}"}, {"Close": "Fermer https://example.com"}, {"Close": "<b>Fermer</b>"},
                    {"Close": "Fermer\u202e"}, {"Close": ["Fermer"]}, {"{n} days": "jours"}, {"{n} days": {"one": "jour"}},
                    {"{n} days": {"one": "{n.real}", "other": "{n} jours"}}):
            self.assertTrue(check(**bad), bad)
        self.assertTrue(problems("fr", {"Any": {}}, english))


class NewLanguage(unittest.TestCase):
    """A file alone adds a language."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        original = i18n.FOLDER
        self.addCleanup(lambda: (setattr(i18n, "FOLDER", original), i18n.find_languages(), i18n.set_language("en")))
        i18n.FOLDER = Path(folder.name)

    def add(self, code, texts, **about):
        (i18n.FOLDER / f"{code}.json").write_text(json.dumps({i18n.ABOUT: about, "Any": texts}), encoding="utf-8")
        i18n.find_languages()

    def test_it_is_offered_and_the_rest_stays_english(self):
        self.add("fr", {"Close": "Fermer", "Apply": "", "{n} days": {"one": "{n} jour", "other": "{n} jours"},
                        "{n} hours": {"one": "", "other": ""}, "Tuesday": "mardi"}, name="Français")
        self.assertEqual(i18n.LANGUAGES, {"en": "English", "fr": "Français"})
        i18n.set_language("fr")
        self.assertEqual((i18n.tr("Close"), i18n.tr("Apply"), i18n.tr("Not in the file")), ("Fermer", "Apply", "Not in the file"))
        self.assertEqual([i18n.trn("{n} day", "{n} days", n) for n in (0, 1, 2)], ["0 jour", "1 jour", "2 jours"])
        self.assertEqual(i18n.trn("{n} hour", "{n} hours", 1), "1 hour")
        self.assertEqual(i18n.date(datetime(2026, 12, 22, 20, 5), "%a %d %b, %H:%M"), "mardi 22 December, 20:05")
        self.assertEqual((i18n.clock("9:05 PM"), i18n.comma(), i18n.rtl()), ("9:05 PM", ", ", False))

    def test_its_own_comma_and_direction(self):
        self.add("fa", {}, name="فارسی", comma="،", **{"right to left": True})
        i18n.set_language("fa")
        self.assertEqual((i18n.comma(), i18n.rtl()), ("، ", True))
        self.assertIn("،", i18n.date(datetime(2026, 12, 22), "%a, %b"))

    def test_a_broken_file_is_left_out(self):
        (i18n.FOLDER / "fr.json").write_text("{ a missing quote", encoding="utf-8")
        self.add("de", {}, name="Deutsch")
        self.add("Klingon", {}, name="tlhIngan Hol")
        self.assertEqual(i18n.LANGUAGES, {"en": "English", "de": "Deutsch"})

    def test_numbers(self):
        for language, wanted in {
                "de": {0: "other", 1: "one", 2: "other"}, "ja": {1: "other", 5: "other"}, "pt-BR": {0: "one", 2: "other"},
                "he": {1: "one", 2: "two", 3: "other"}, "cs": {1: "one", 4: "few", 5: "other", 22: "other"},
                "pl": {1: "one", 3: "few", 12: "other", 21: "other", 22: "few"}, "ro": {0: "few", 1: "one", 19: "few", 20: "other"},
                "ru": {1: "one", 2: "few", 5: "other", 11: "other", 12: "other", 21: "one", 24: "few", 111: "other"},
                "ar": {0: "other", 1: "one", 2: "two", 10: "few", 11: "many", 100: "other", 103: "few"}}.items():
            forms, rule = i18n.number_forms(language)
            self.assertEqual({n: rule(n) for n in wanted}, wanted, language)
            self.assertLessEqual({rule(n) for n in range(300)}, set(forms), language)

    def test_the_tool_keeps_what_is_translated(self):
        i18n.FOLDER = tool.TEMPLATE.parent
        old = {i18n.ABOUT: {"name": "Français"}, "Elsewhere": {"Close": "Fermer", "No longer in the app": "x"}}
        new = tool.in_step(old, ("one", "other"))
        texts = {k: v for name, part in new.items() if isinstance(part, dict) for k, v in part.items()}
        self.assertEqual((texts["Close"], texts["Apply"], new[i18n.ABOUT]["name"]), ("Fermer", "", "Français"))
        self.assertNotIn("No longer in the app", texts)


if __name__ == "__main__":
    unittest.main()

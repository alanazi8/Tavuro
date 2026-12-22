"""tools\\translations.py: keeps the translation files in step with ar.json, which has every text of the app.

Run it after adding or changing a text (and its Arabic). It rewrites template.json, the empty file a new language starts
from, and gives every other language the new texts, empty, so the app shows them in English until they're translated.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tavuro import i18n

TEMPLATE = i18n.FOLDER / "template.json"
ABOUT_FILE = [
    "The English is on the left. Write your language on the right, between the quotes. Leave it empty to show English.",
    "Keep the {names} in braces: the app puts a number, a title or a time there.",
    "\\n is a new line, and two spaces in a row are on purpose. Text between `backticks` stays as it is.",
    "How to add a language: README.md in this folder."]


def in_step(old, forms):
    """`old` with exactly the texts of ar.json, in its order; what isn't translated yet is empty."""
    done = {text: words for part in old.values() if isinstance(part, dict) for text, words in part.items()}
    about = {"name": "", "comma": ",", "right to left": False, **(old.get(i18n.ABOUT) or {})}
    new = {i18n.ABOUT: about, "About this file": ABOUT_FILE}
    for section, texts in i18n.read("ar").items():
        if not isinstance(texts, dict) or section == i18n.ABOUT:
            continue
        new[section] = {}
        for text, arabic in texts.items():
            words = done.get(text)
            if isinstance(arabic, dict):
                words = words if isinstance(words, dict) else {}
                new[section][text] = {form: words.get(form, "") for form in forms}
            else:
                new[section][text] = words if isinstance(words, str) else ""
    return new


def as_text(texts):
    return json.dumps(texts, ensure_ascii=False, indent=2) + "\n"


def missing(texts):
    return sum(not all(words.values()) if isinstance(words, dict) else not words
               for name, part in texts.items() if isinstance(part, dict) and name != i18n.ABOUT for words in part.values())


def main():
    TEMPLATE.write_text(as_text(in_step({}, ("one", "other"))), encoding="utf-8", newline="\n")
    for code in i18n.LANGUAGES:
        if code in ("en", "ar"):
            continue
        texts = in_step(i18n.read(code), i18n.number_forms(code)[0])
        (i18n.FOLDER / f"{code}.json").write_text(as_text(texts), encoding="utf-8", newline="\n")
        print(f"{code}: {missing(texts)} texts to translate")


if __name__ == "__main__":
    main()

"""The app's language. English is in the code; each other language is one file in translations/, English to translated.

No Qt here, so the library code (db, sources) can use it too. The language is set before the other modules load
(rtl.setup), since many of their texts are made on import.
"""
import json
import re
from pathlib import Path

FOLDER = Path(__file__).parent / "translations"
ABOUT = "About this language"   # the part of a language's file with its name, comma and direction
FILE_RE = re.compile("[a-z]{2,3}(-[A-Z]{2})?")
LANGUAGES = {"en": "English"}   # and every file in translations/
RTL = set()
_commas = {}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
ARABIC_RE = re.compile("[\u0590-\u08ff\ufb1d-\ufefc]")
LATIN_RE = re.compile("[A-Za-z\u00c0-\u024f\u0370-\u052f]")
MARKS_RE = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
KEYS_RE = re.compile(r"(?:Ctrl|Shift|Alt)\+[^\s()،]+")
CODE_RE = re.compile("`([^`]+)`")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
LRM, RLM, LRI, RLI, PDI = "\u200e", "\u200f", "\u2066", "\u2067", "\u2069"

_language = "en"
_left_to_right = False   # the screens stay as they are in English, whatever the language
_texts = {}


def read(language):
    return json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8-sig"))


def load(language):
    texts = {}
    for name, section in read(language).items():
        if isinstance(section, dict) and name != ABOUT:
            texts.update(section)
    return texts


def find_languages():
    """A file in translations/ is all a language needs to be offered. One with a mistake in it is left out."""
    for known in (LANGUAGES, RTL, _commas):
        known.clear()
    LANGUAGES["en"] = "English"
    for path in sorted(FOLDER.glob("*.json")):
        code = path.stem
        if code == "en" or not FILE_RE.fullmatch(code):
            continue
        try:
            about = read(code)[ABOUT]
            LANGUAGES[code] = str(about["name"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        _commas[code] = str(about.get("comma") or ",")
        if about.get("right to left") is True:
            RTL.add(code)


find_languages()


def set_language(language, left_to_right=False):
    global _language, _texts, _left_to_right
    _left_to_right = left_to_right
    _language = language if language in LANGUAGES else "en"
    try:
        _texts = {} if _language == "en" else load(_language)
    except (OSError, ValueError):  # a slip while editing the file: English rather than no app
        _language, _texts = "en", {}


def language():
    return _language


def rtl():
    """The words run right to left; mirrored() says whether the screens do too."""
    return _language in RTL


def mirrored():
    return rtl() and not _left_to_right


def line(text):
    """Arabic on a left-to-right screen: starts at the left like any other text there, and still reads right to left."""
    return "\n".join(f"{LRM}{RLI}{part.replace(LRM + RLI, RLI)}{PDI}" if ARABIC_RE.search(part) else part
                     for part in text.split("\n"))


def iso(text):
    """Text from outside (a channel's name, a path) inside right-to-left text: kept whole, so its brackets, digits
    and punctuation stay on their own side."""
    if not rtl() or not text or "\n" in text:
        return text
    if not mirrored() and ARABIC_RE.search(text):
        return line(text)[1:]
    if MARKS_RE.match(text):
        return text
    if ARABIC_RE.search(text):
        return f"{RLI}{text}{PDI}"
    return f"{LRI}{text}{PDI}" if LATIN_RE.search(text) else text


def whole(markup, side=""):
    """Rich text of several parts kept together; `side` "ltr" for a part that is English, such as the IMDb badge."""
    if not rtl():
        return markup
    return f"{RLI if mirrored() and side != 'ltr' else LRI}{markup}{PDI}"


def is_whole(text):
    return text.startswith((LRI, RLI))


def shown(text):
    """A whole label. Qt puts a label on the side its first letter belongs to, so an English name would go left."""
    if not rtl() or not text or text.startswith(RLM):
        return text
    if not mirrored():
        return line(text)
    return RLM + (text if ARABIC_RE.search(text) else iso(text))


def plain(text):
    return MARKS_RE.sub("", text)


def rich(markup):
    return f'<div dir="{"rtl" if mirrored() else "ltr"}">{markup}</div>' if rtl() and markup else markup


def _finish(text, values):
    if values:
        if rtl():
            values = {k: iso(str(v)) if isinstance(v, (str, Exception)) else v for k, v in values.items()}
        text = text.format(**values)
    if rtl() and text:
        if ARABIC_RE.search(text):
            text = KEYS_RE.sub(lambda m: f"{LRI}{m[0]}{PDI}", text)
            text = CODE_RE.sub(lambda m: f"{LRI}{m[1]}{PDI}", text)
        if not mirrored():
            text = text if "(*" in text else line(text)  # a file dialog reads its "(*.m3u)" itself
        elif not ARABIC_RE.match(text):
            text = RLM + text
    return text


def lookup(text):
    found = _texts.get(text)
    return found if isinstance(found, str) else ""


def tr(text, /, **values):
    return _finish(lookup(text) or text, values)


def comma():
    """What stands between the items of a list, with its space."""
    return _commas.get(_language, ",") + " "


def _arabic(n):
    if n in (1, 2):
        return ("one", "two")[n - 1]
    if 3 <= n % 100 <= 10:
        return "few"
    return "many" if n % 100 >= 11 else "other"


def _east_slavic(n):
    if n % 10 == 1 and n % 100 != 11:
        return "one"
    return "few" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "other"


def _polish(n):
    return "one" if n == 1 else "few" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "other"


def _romanian(n):
    return "one" if n == 1 else "few" if n == 0 or 1 <= n % 100 <= 19 else "other"


# Which form of a text goes with a number, by language: the names a translator fills in, and the rule. The Unicode
# CLDR's rules for whole numbers; its "many" is called "other" here where a language has no other use for that.
_TWO = (("one", "other"), lambda n: "one" if n == 1 else "other")
_ZERO_IS_ONE = (("one", "other"), lambda n: "one" if n in (0, 1) else "other")
_ONLY_ONE = (("other",), lambda n: "other")
_SLAVIC = (("one", "few", "other"), _east_slavic)
_CZECH = (("one", "few", "other"), lambda n: "one" if n == 1 else "few" if 2 <= n <= 4 else "other")
NUMBER_FORMS = {
    "ar": (("one", "two", "few", "many", "other"), _arabic),
    "he": (("one", "two", "other"), lambda n: {1: "one", 2: "two"}.get(n, "other")),
    "pl": (("one", "few", "other"), _polish), "ro": (("one", "few", "other"), _romanian),
    **dict.fromkeys(("ru", "uk", "be", "sr", "hr", "bs"), _SLAVIC), **dict.fromkeys(("cs", "sk"), _CZECH),
    **dict.fromkeys(("fr", "pt-BR", "hi", "fa", "bn"), _ZERO_IS_ONE),
    **dict.fromkeys(("zh-CN", "zh-TW", "zh", "ja", "ko", "vi", "th", "id", "ms"), _ONLY_ONE),
}


def number_forms(language):
    """(the forms' names, the rule); most languages have the two that English has."""
    return NUMBER_FORMS.get(language) or NUMBER_FORMS.get(language.split("-")[0]) or _TWO


def trn(one, many, n, /, **values):
    """A text that depends on a number."""
    values["n"] = n
    forms = _texts.get(many)
    if isinstance(forms, dict):
        text = forms.get(number_forms(_language)[1](n)) or forms.get("other")
        if text:
            return _finish(text, values)
    return _finish(one if n == 1 else many, values)


def join(parts, sep="   ·   "):
    parts = [p for p in parts if p]
    if not rtl():
        return sep.join(parts)
    text = sep.join(iso(p.removeprefix(RLM)) for p in parts)
    return line(text) if not mirrored() else RLM + text if text else ""


def episode_code(season, episode):
    return tr("S{season} E{episode}", season=season, episode=episode)


def date(dt, fmt):
    """strftime with the day and month names in the app's language."""
    if _language != "en":
        day, month = DAYS[dt.weekday()], MONTHS[dt.month - 1]
        day, month = lookup(day) or day, lookup(month) or month
        fmt = fmt.replace("%A", day).replace("%a", day).replace("%B", month).replace("%b", month)
        fmt = fmt.replace(",", comma().strip())
    return shown(dt.strftime(fmt)) if rtl() and not mirrored() else dt.strftime(fmt)


def clock(text):
    """The system's own time format, with its AM and PM in the app's language."""
    if _language == "en":
        return text
    text = text.translate(DIGITS).replace("AM", lookup("AM") or "AM").replace("PM", lookup("PM") or "PM")
    return text if mirrored() else line(text)


def is_failure(message):
    return (lookup("failed") or "failed") in message

"""The app's language. English is in the code; each other language is one file in translations/, English to translated.

No Qt here, so the library code (db, sources) can use it too. The language is set before the other modules load
(rtl.setup), since many of their texts are made on import.
"""
import json
import re
from pathlib import Path

LANGUAGES = {"en": "English", "ar": "العربية"}
RTL = {"ar"}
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


def load(language):
    path = Path(__file__).parent / "translations" / f"{language}.json"
    texts = {}
    for section in json.loads(path.read_text(encoding="utf-8-sig")).values():
        if isinstance(section, dict):
            texts.update(section)
    return texts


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


def arabic_form(n):
    if n in (1, 2):
        return ("one", "two")[n - 1]
    if 3 <= n % 100 <= 10:
        return "few"
    return "many" if n % 100 >= 11 else "other"


def trn(one, many, n, /, **values):
    """A text that depends on a number. Arabic has five forms: 1, 2, 3-10, 11-99, 100."""
    values["n"] = n
    forms = _texts.get(many)
    if isinstance(forms, dict):
        return _finish(forms.get(arabic_form(n)) or forms["other"], values)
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
        day, month = lookup(DAYS[dt.weekday()]), lookup(MONTHS[dt.month - 1])
        fmt = fmt.replace("%A", day).replace("%a", day).replace("%B", month).replace("%b", month).replace(",", "،")
    return shown(dt.strftime(fmt)) if rtl() and not mirrored() else dt.strftime(fmt)


def clock(text):
    """The system's own time format, with its AM and PM in the app's language."""
    if _language == "en":
        return text
    text = text.translate(DIGITS).replace("AM", lookup("AM")).replace("PM", lookup("PM"))
    return text if mirrored() else line(text)


def is_failure(message):
    return (lookup("failed") or "failed") in message

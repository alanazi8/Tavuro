"""Qt lists Segoe UI's semibold as a family of its own; asked for semibold, it rounds up to Bold."""
from functools import lru_cache

from PySide6.QtGui import QFont, QFontDatabase, QRawFont

from .i18n import tr
from .system import ARABIC_FONTS, DISPLAY_FONTS, NUMBER_FONTS, UI_FONTS

FAMILIES = {"ui": UI_FONTS, "display": DISPLAY_FONTS, "num": NUMBER_FONTS, "digits": NUMBER_FONTS}
SEMIBOLD = 600


@lru_cache(maxsize=64)
def writes(family, letters):
    font = QRawFont.fromFont(QFont(family))
    return all(font.supportsCharacter(ord(c)) for c in letters if c.isalpha())


def families(kind):
    """The fonts of a kind that have the letters of the app's language.

    Letters that a font doesn't have are drawn with another, often taller one. QFontMetrics doesn't know, so half of
    the text was cut off: Bahnschrift and Segoe UI Variable have no Arabic. "digits" is only for numbers and Latin tags
    (FHD, 4K) and always keeps the number font.
    """
    fonts = FAMILIES[kind]
    if kind == "digits":
        return tuple(fonts)
    letters = tr("Movies") + tr("Series")
    able = lambda names: tuple(f for f in names if QFontDatabase.hasFamily(f) and writes(f, letters))
    return able(fonts) or able(ARABIC_FONTS) or tuple(fonts)


@lru_cache(maxsize=64)
def resolve(families, weight):
    weight = int(weight)
    for i, family in enumerate(families):
        if not QFontDatabase.hasFamily(family):
            continue
        styles = QFontDatabase.styles(family)
        weights = [w for w in (QFontDatabase.weight(family, style) for style in styles) if w >= 0]
        if weights and min(weights) >= int(QFont.Bold) and weight < SEMIBOLD and i + 1 < len(families):
            continue
        if weight == SEMIBOLD and "Semibold" not in styles and QFontDatabase.hasFamily(f"{family} Semibold"):
            return (f"{family} Semibold", *families[i:]), int(QFont.Normal)
        return tuple(families[i:]), weight
    return tuple(families), weight


def make(kind, weight=QFont.Normal):
    names, weight = resolve(families(kind), int(weight))
    f = QFont()
    f.setFamilies(list(names))
    f.setWeight(QFont.Weight(weight))
    return f


def css(kind, weight=400):
    names, weight = resolve(families(kind), int(weight))
    names = ", ".join(f"'{name}'" for name in names) + ", sans-serif"
    return f"font-family: {names}; font-weight: {weight};"

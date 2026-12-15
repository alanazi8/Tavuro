"""Fonts by role and weight, as the system really has them.

Windows' variable Segoe UI comes through Qt's DirectWrite font list as "Segoe UI Variable Text" with only Regular and
Bold, while its semibold cut is a family of its own, "Segoe UI Variable Text Semibold". Asked for semibold, Qt would
round up to Bold. These helpers pick the semibold family where the system splits it out like that, so a semibold
label looks semibold on every PC (and falls back to the plain families elsewhere). A family that only comes in bold,
like the Mac's DIN Alternate, is kept for bold text and skipped for lighter text.
"""
from functools import lru_cache

from PySide6.QtGui import QFont, QFontDatabase

from .system import DISPLAY_FONTS, NUMBER_FONTS, UI_FONTS

FAMILIES = {"ui": UI_FONTS, "display": DISPLAY_FONTS, "num": NUMBER_FONTS}
SEMIBOLD = 600


@lru_cache(maxsize=64)
def resolve(families, weight):
    """(families, weight) to ask Qt for: `families` (a tuple) as given, or led by a separate semibold family."""
    weight = int(weight)
    for i, family in enumerate(families):
        if not QFontDatabase.hasFamily(family):
            continue
        styles = QFontDatabase.styles(family)
        weights = [w for w in (QFontDatabase.weight(family, style) for style in styles) if w >= 0]
        if weights and min(weights) >= int(QFont.Bold) and weight < SEMIBOLD and i + 1 < len(families):
            continue  # a face that only comes in bold (the Mac's DIN Alternate): lighter text takes the next one
        if weight == SEMIBOLD and "Semibold" not in styles and QFontDatabase.hasFamily(f"{family} Semibold"):
            return (f"{family} Semibold", *families[i:]), int(QFont.Normal)
        return tuple(families[i:]), weight  # the first family the system has (in a weight it has) decides
    return tuple(families), weight


def make(kind_or_families, weight=QFont.Normal):
    """A QFont for a role ("ui", "display", "num") or a list of families, at this weight; no size set."""
    families = FAMILIES.get(kind_or_families) if isinstance(kind_or_families, str) else kind_or_families
    families, weight = resolve(tuple(families), int(weight))
    f = QFont()
    f.setFamilies(list(families))
    f.setWeight(QFont.Weight(weight))
    return f


def css(kind, weight=400):
    """font-family and font-weight for a style sheet rule."""
    families, weight = resolve(tuple(FAMILIES[kind]), int(weight))
    names = ", ".join(f"'{name}'" for name in families) + ", sans-serif"
    return f"font-family: {names}; font-weight: {weight};"

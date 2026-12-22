"""Qt lists Segoe UI's semibold as a family of its own; asked for semibold, it rounds up to Bold."""
from functools import lru_cache

from PySide6.QtGui import QFont, QFontDatabase

from .system import DISPLAY_FONTS, NUMBER_FONTS, UI_FONTS

FAMILIES = {"ui": UI_FONTS, "display": DISPLAY_FONTS, "num": NUMBER_FONTS}
SEMIBOLD = 600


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


def make(kind_or_families, weight=QFont.Normal):
    families = FAMILIES.get(kind_or_families) if isinstance(kind_or_families, str) else kind_or_families
    families, weight = resolve(tuple(families), int(weight))
    f = QFont()
    f.setFamilies(list(families))
    f.setWeight(QFont.Weight(weight))
    return f


def css(kind, weight=400):
    families, weight = resolve(tuple(FAMILIES[kind]), int(weight))
    names = ", ".join(f"'{name}'" for name in families) + ", sans-serif"
    return f"font-family: {names}; font-weight: {weight};"

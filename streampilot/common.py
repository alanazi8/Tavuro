"""Theme (colors, text size, layout sizes), roles and the list model shared by the live and VOD views."""
import html
import re
import time
from collections import OrderedDict
import unicodedata
from datetime import date, datetime, timedelta
from functools import lru_cache

from PySide6.QtCore import QAbstractListModel, QModelIndex, QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen
from PySide6.QtWidgets import QLabel, QStyle

from . import fonts
from .banner import clock_text
from .db import data_dir

ROW_ROLE = Qt.UserRole + 1


def rich_safe(text):
    """Text for a Qt widget that guesses its format from the text itself: message boxes, input dialog labels,
    tooltips. Those render whatever looks like HTML, so a channel or category a provider names '<img src=…>' would
    draw (and on Windows fetch from a network share) an image. The text is escaped and marked as rich text, so it
    shows exactly as written, line breaks and spaces included. Empty text stays empty (no tooltip)."""
    text = str(text or "")
    return f'<p style="white-space:pre-wrap">{html.escape(text, quote=False)}</p>' if text else ""

# The looks. Warm neutrals rather than blue-gray: the pictures (logos, posters, the video) bring the color.
# spot / spot_ink: the focus spotlight, the row the keyboard is on, drawn like a TV box's highlight (light on the dark
#   themes, ink on Light). tile: the dark plate every channel logo sits on, in every theme, so white logos never vanish.
# faint: tertiary text (counts, past times). raise: tonal buttons.
THEMES = {
    "dark": dict(label="Dark", bg="#0e0e0f", panel="#131314", input="#1b1b1d", border="#262628",
                 hover="#19191b", hover2="#232326", selected="#2c2c30", text="#f2f0eb", dim="#a29e96",
                 faint="#77736c", status="#0e0e0f", ph1="#29282c", ph2="#151517", outline="#5a5751",
                 hover_outline="#3c3b3f", spot="#f2f0eb", spot_ink="#141414", tile="#1f1f22", raise_="#262629"),
    # A theater with the house lights down: brown-black, warm paper text; the amber cue light sits at home in it.
    "cinema": dict(label="Cinema (warm)", bg="#110d0a", panel="#16110d", input="#201914", border="#2e251e",
                   hover="#1b1510", hover2="#261e18", selected="#31271f", text="#f4ece1", dim="#b0a291",
                   faint="#85786a", status="#110d0a", ph1="#2d241d", ph2="#18130f", outline="#6b5d4f",
                   hover_outline="#47392d", spot="#f4ece1", spot_ink="#17120e", tile="#221b16", raise_="#2a221b"),
    # A softer dark for a bright room: the same warm grays a few steps up, so the screen isn't a black hole.
    "graphite": dict(label="Graphite (softer)", bg="#1e1d1b", panel="#242321", input="#2c2b29", border="#393735",
                     hover="#292826", hover2="#33312e", selected="#3d3b38", text="#f2f0eb", dim="#b3aea5",
                     faint="#8e8981", status="#1e1d1b", ph1="#3a3835", ph2="#262523", outline="#77726a",
                     hover_outline="#514e4a", spot="#f2f0eb", spot_ink="#1c1b19", tile="#2a2927", raise_="#34322f"),
    # True black for OLED screens and a dark room; the grays on it lean warm like the rest.
    "midnight": dict(label="Midnight (black)", bg="#000000", panel="#070706", input="#121211", border="#1f1e1d",
                     hover="#10100f", hover2="#1a1918", selected="#252423", text="#f3f1ec", dim="#9d9a94",
                     faint="#6d6a65", status="#000000", ph1="#1d1c1b", ph2="#0b0b0a", outline="#585651",
                     hover_outline="#363533", spot="#f3f1ec", spot_ink="#000000", tile="#161615", raise_="#1c1b1a"),
    # Cool blue-gray, kept for those who chose it.
    "slate": dict(label="Slate", bg="#15181d", panel="#1a1e24", input="#222730", border="#2d333c",
                  hover="#1f242b", hover2="#282e37", selected="#323945", text="#eef1f5", dim="#9ca5b2",
                  faint="#727b88", status="#15181d", ph1="#323946", ph2="#1f242c", outline="#69727f",
                  hover_outline="#465061", spot="#eef1f5", spot_ink="#15181d", tile="#252b34", raise_="#2a303a"),
    "light": dict(label="Light", bg="#f3f1ec", panel="#faf9f6", input="#ffffff", border="#e0dcd4",
                  hover="#ebe8e1", hover2="#e3dfd7", selected="#dad5cb", text="#1b1a17", dim="#5f5b54",
                  faint="#87827a", status="#f3f1ec", ph1="#e3dfd7", ph2="#cfc9be", outline="#8c877e",
                  hover_outline="#bcb6aa", spot="#1b1a17", spot_ink="#faf9f6", tile="#25252a", raise_="#e6e2da"),
}
# Amber, like the cue light in a studio and the old amber displays on hi-fi and VCRs: the default. Red stays for LIVE
# and recording (the tally light), so it isn't offered as the accent's only job; it's kept for those who chose it.
ACCENTS = {
    "amber": ("Amber", "#f2a93b"), "blue": ("Blue", "#5b9dff"), "teal": ("Teal", "#35c6b3"),
    "green": ("Green", "#4fcf75"), "orange": ("Orange", "#ff8143"), "red": ("Red", "#f2575d"),
    "pink": ("Pink", "#f2679f"), "purple": ("Purple", "#9f86f7"),
}
TEXT_SIZES = [85, 100, 115, 130, 150]   # percent
POSTER_SIZES = {"small": ("Small", QSize(120, 180)), "medium": ("Medium", QSize(150, 225)),
                "large": ("Large", QSize(190, 285))}
DENSITIES = {"comfortable": "Comfortable", "compact": "Compact"}


def check_image(color="#ffffff"):
    """A tick for checked boxes (style sheets need an image file), drawn once into the data folder."""
    folder = data_dir() / "ui"
    folder.mkdir(exist_ok=True)
    path = folder / f"check-{color.lstrip('#')}.png"
    if not path.exists():
        image = QImage(48, 48, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(color), 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(12, 25), QPointF(20, 33), QPointF(36, 15)])
        p.end()
        image.save(str(path))
    return path.as_posix()


def chevron_image(color):
    """A small down chevron for drop-down boxes (style sheets need an image file), drawn once into the data folder."""
    folder = data_dir() / "ui"
    folder.mkdir(exist_ok=True)
    path = folder / f"chevron-{color.lstrip('#')}.png"
    if not path.exists():
        image = QImage(48, 48, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(color), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(12, 18), QPointF(24, 30), QPointF(36, 18)])
        p.end()
        image.save(str(path))
    return path.as_posix()


def _luminance(color):
    def channel(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    c = QColor(color)
    return 0.2126 * channel(c.redF()) + 0.7152 * channel(c.greenF()) + 0.0722 * channel(c.blueF())


def contrast(a, b):
    """WCAG contrast ratio between two colors (1 to 21)."""
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def reach_contrast(color, against, ratio, lighter):
    """`color` made lighter (or darker) in small steps until it has `ratio` contrast with every color in `against`,
    keeping its hue. Returns a hex string."""
    c = QColor(color)
    for _ in range(100):
        c = QColor(c.name())  # judged as it is stored, rounded to whole RGB steps
        if all(contrast(c, a) >= ratio for a in against):
            break
        h, s, light, _a = c.getHslF()
        light = min(1.0, light + 0.01) if lighter else max(0.0, light - 0.01)
        c = QColor.fromHslF(max(h, 0.0), s, light)
    return c.name()


def mix(a, b, amount):
    """a moved `amount` (0..1) of the way toward b, as a hex string."""
    a, b = QColor(a), QColor(b)
    return QColor.fromRgbF(*(x + (y - x) * amount for x, y in zip(a.getRgbF()[:3], b.getRgbF()[:3]))).name()


# The guidelines this theme keeps (WCAG 2.1 AA): 4.5:1 for text, 3:1 for the edges of buttons and boxes.
TEXT_CONTRAST, CONTROL_CONTRAST = 4.5, 3.0


def css_family(kind):
    return ", ".join(f"'{name}'" for name in fonts.FAMILIES[kind]) + ", sans-serif"


class Theme:
    """The current look. Delegates read it at paint time, so changes apply on the next repaint.

    The system, in short:
      - focus is a spotlight: the row or cell the keyboard is on turns light (spot) with dark ink, like a TV box;
        with the focus elsewhere it keeps a soft fill and an accent tick, so you can still see what's picked;
      - the accent marks state, never decoration: progress, the tab you're on, what's playing, switches that are on;
      - red is only LIVE and recording;
      - three voices of type: UI text, display titles, and a DIN face for times, numbers and small capital labels.
    """

    def __init__(self):
        self.apply()

    def apply(self, name="dark", accent="amber", text_size=100, poster="medium", density="comfortable"):
        self.name = name if name in THEMES else "dark"
        self.accent_name = accent if accent in ACCENTS else "amber"
        self.text_size = text_size if text_size in TEXT_SIZES else 100
        self.poster_name = poster if poster in POSTER_SIZES else "medium"
        self.density = density if density in DENSITIES else "comfortable"
        self.colors = c = dict(THEMES[self.name])
        c["accent"] = ACCENTS[self.accent_name][1]
        light = self.name == "light"
        # Derived so every theme and accent passes, whatever its own colors:
        # control: the edge of boxes (text fields, lists), visible against both the page and the box itself;
        # on_accent: black or white, whichever reads better on the accent (amber takes black, blue white);
        # accent_fill: the accent, deepened only if neither reads well enough on it;
        # accent_text: the accent as text, readable on the page and on cards;
        # dim: secondary text, readable on a selected row too.
        c["control"] = reach_contrast(c["border"], (c["input"], c["bg"]), CONTROL_CONTRAST, lighter=not light)
        dark_ink, white = "#121212", "#ffffff"
        c["on_accent"] = dark_ink if contrast(c["accent"], dark_ink) >= contrast(c["accent"], white) else white
        c["accent_fill"] = (c["accent"] if contrast(c["accent"], c["on_accent"]) >= TEXT_CONTRAST else
                            reach_contrast(c["accent"], (c["on_accent"],), TEXT_CONTRAST,
                                           lighter=c["on_accent"] == dark_ink))
        c["accent_text"] = reach_contrast(c["accent"], (c["bg"], c["panel"], c["input"]), TEXT_CONTRAST,
                                          lighter=not light)
        c["dim"] = reach_contrast(c["dim"], (c["bg"], c["panel"], c["input"], c["selected"]), TEXT_CONTRAST,
                                  lighter=not light)
        c["spot_dim"] = reach_contrast(mix(c["spot_ink"], c["spot"], 0.42), (c["spot"],), TEXT_CONTRAST,
                                       lighter=light)  # secondary text on the spotlight
        c["faint"] = reach_contrast(c["faint"], (c["bg"], c["panel"], c["input"]), TEXT_CONTRAST, lighter=not light)
        for key, value in self.colors.items():
            if key != "label":
                setattr(self, key, QColor(value))
        self.light = self.name == "light"
        self.scale = self.text_size / 100
        self._fonts = {}  # font(): made once per size (the scale is in the key; fonts on the system don't change)
        self.poster = POSTER_SIZES[self.poster_name][1]
        self._cell = None

    @property
    def cell(self):
        """Poster grid cell: poster, up to two title lines and a line of facts (needs a QApplication)."""
        if self._cell is None:
            title = QFontMetrics(self.font(9.5, QFont.DemiBold)).height()
            small = QFontMetrics(self.font(8.5, QFont.Normal, "num")).height()
            self._cell = QSize(self.poster.width() + self.px(28),
                               self.poster.height() + self.px(14) + self.px(10) + 2 * title + small + self.px(14))
        return self._cell

    def font(self, points, weight=QFont.Normal, kind="ui"):
        """kind: "ui" for reading, "display" for big titles, "num" for times, numbers and labels.
        Made once per size and kept (painted lists ask for the same few fonts for every row); each caller gets
        its own copy, so changing it changes nothing else."""
        key = (points, int(weight), kind, self.scale)
        f = self._fonts.get(key)
        if f is None:
            f = fonts.make(kind, weight)
            f.setPointSizeF(points * self.scale)
            if kind == "display" and points >= 13:
                f.setLetterSpacing(QFont.PercentageSpacing, 98.5)  # big type sits a little tighter
            self._fonts[key] = f
        return QFont(f)

    def label_font(self, points=7.6):
        """Small capitals for section labels: ON NOW, CATEGORIES, UP NEXT."""
        key = ("label", points, self.scale)
        f = self._fonts.get(key)
        if f is None:
            f = self.font(points, QFont.DemiBold, "num")
            f.setCapitalization(QFont.AllUppercase)
            f.setLetterSpacing(QFont.AbsoluteSpacing, 1.4 * self.scale)
            self._fonts[key] = f
        return QFont(f)

    def px(self, value):
        return int(round(value * self.scale))

    def stylesheet(self):
        c = self.colors
        pt = lambda points: f"{points * self.scale:.1f}pt"
        px = self.px
        on_accent = c["on_accent"]
        box, check = px(17), check_image(on_accent)
        font = fonts.css
        return f"""
QWidget {{ background: {c['bg']}; color: {c['text']}; {font('ui', 400)} font-size: {pt(10)}; }}
QToolTip {{ background: {c['input']}; color: {c['text']}; border: 1px solid {c['control']}; padding: 6px 9px; }}

/* Lists. The painted lists (categories, channels, posters, the guide) draw their own rows; these rules are for the
   plain ones: Settings, Playlists, the schedule's fallbacks. */
QListView, QListWidget {{ background: {c['panel']}; border: none; outline: 0; }}
QListView#Content {{ background: {c['bg']}; }}
QListWidget::item {{ padding: {px(9)}px {px(12)}px; border-radius: {px(9)}px; margin: 1px {px(6)}px; }}
QListWidget::item:hover {{ background: {c['hover']}; }}
QListWidget::item:selected {{ background: {c['selected']}; color: {c['text']}; }}
QListWidget[focused="true"]::item:selected {{ background: {c['spot']}; color: {c['spot_ink']}; }}

/* Fields */
QLineEdit, QComboBox, QSpinBox {{ background: {c['input']}; border: 1px solid {c['control']}; border-radius: {px(10)}px;
    padding: {px(7)}px {px(12)}px; selection-background-color: {c['accent_fill']}; selection-color: {on_accent}; }}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{ border-color: {c['outline']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {c['accent']}; }}
QLineEdit#Search {{ background: {c['input']}; border-radius: {px(19)}px; padding-left: {px(8)}px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; border: none;
    width: {px(28)}px; }}
QComboBox::down-arrow {{ image: url({chevron_image(c['dim'])}); width: {px(12)}px; height: {px(12)}px; }}
QComboBox:disabled {{ background: transparent; color: {c['dim']}; border-style: dashed; }}
QComboBox QAbstractItemView {{ background: {c['input']}; border: 1px solid {c['control']}; padding: 4px;
    selection-background-color: {c['hover2']}; selection-color: {c['text']}; outline: 0; }}

/* Buttons: one primary (the spotlight colors: "Play", "Add"), tonal for the rest, ghost in bars. */
QPushButton {{ background: {c['raise_']}; border: 1px solid {c['border']}; border-radius: {px(10)}px;
    padding: {px(7)}px {px(16)}px; {font('ui', 600)} }}
QPushButton:hover {{ background: {c['selected']}; border-color: {c['hover_outline']}; }}
QPushButton:pressed {{ background: {c['hover2']}; }}
QPushButton:focus {{ border-color: {c['accent']}; }}
QPushButton:disabled {{ color: {c['faint']}; background: transparent; border-color: {c['border']}; }}
QPushButton#Primary {{ background: {c['spot']}; border: 1px solid {c['spot']}; color: {c['spot_ink']}; {font('ui', 700)}
    padding: {px(10)}px {px(22)}px; }}
QPushButton#Primary:hover {{ background: {c['text'] if self.light else '#ffffff'}; border-color: {c['accent']}; }}
QPushButton#Primary:pressed {{ background: {c['dim']}; }}
QPushButton#Secondary {{ padding: {px(10)}px {px(22)}px; }}
QPushButton#Flat {{ background: transparent; border: 1px solid transparent; padding: {px(5)}px {px(10)}px; }}
QPushButton#Flat:hover {{ background: {c['hover2']}; }}
QPushButton#Flat:disabled {{ color: {c['faint']}; }}
QPushButton#Ghost {{ background: transparent; border: 1px solid transparent; color: {c['dim']};
    padding: {px(7)}px {px(12)}px; }}
QPushButton#Ghost:hover {{ background: {c['hover2']}; color: {c['text']}; }}
QPushButton#Ghost:checked {{ color: {c['text']}; }}

/* The main tabs: words, with an accent bar under the one you're on. */
QPushButton#Tab {{ background: transparent; border: none; border-bottom: 2px solid transparent; border-radius: 0;
    color: {c['dim']}; {font('display', 600)} font-size: {pt(11)};
    padding: {px(8)}px {px(2)}px {px(7)}px {px(2)}px; margin: 0 {px(11)}px; }}
QPushButton#Tab:hover {{ color: {c['text']}; }}
QPushButton#Tab:checked {{ color: {c['text']}; border-bottom-color: {c['accent']}; }}

QPushButton#IconButton, QToolButton#IconButton {{ background: transparent; border: 1px solid transparent;
    border-radius: {px(10)}px; padding: {px(7)}px; }}
QPushButton#IconButton:hover, QToolButton#IconButton:hover {{ background: {c['hover2']}; }}
QPushButton#IconButton:pressed, QToolButton#IconButton:pressed {{ background: {c['selected']}; }}
QToolButton#IconButton {{ padding-right: {px(18)}px; }}
QToolButton#IconButton::menu-button {{ border: none; width: {px(16)}px; }}
QToolButton#IconButton::menu-arrow {{ width: {px(8)}px; height: {px(8)}px; }}
QToolButton#ClearButton {{ background: transparent; border: none; border-radius: {px(15)}px; }}
QToolButton#ClearButton:hover {{ background: {c['hover2']}; }}

/* The small bar above each list: its name, and how it's sorted. */
QWidget#ListHeaderRow {{ background: {c['panel']}; }}
QWidget#ListHeaderRow[content="true"] {{ background: {c['bg']}; }}
QPushButton#ListHeader {{ background: transparent; border: 1px solid transparent; color: {c['dim']}; {font('ui', 600)}
    font-size: {pt(9)}; padding: {px(5)}px {px(10)}px; text-align: left; border-radius: {px(8)}px; }}
QPushButton#ListHeader:hover {{ background: {c['hover2']}; color: {c['text']}; }}

QProgressBar#Busy {{ background: {c['hover2']}; border: none; border-radius: 2px; }}
QProgressBar#Busy::chunk {{ background: {c['accent']}; border-radius: 2px; }}

#Hero {{ {font('display', 700)} font-size: {pt(26)}; }}
#Lead {{ font-size: {pt(12)}; color: {c['dim']}; }}
QListWidget#SettingsNav {{ background: {c['panel']}; border-radius: {px(14)}px; padding: {px(8)}px; }}
QListWidget#SettingsNav::item {{ padding: {px(10)}px {px(12)}px; border-left: 3px solid transparent; }}
QListWidget#SettingsNav::item:hover {{ background: {c['hover']}; }}
QListWidget#SettingsNav::item:selected {{ background: {c['hover2']}; color: {c['text']}; border-left-color: {c['accent']}; }}
#Toast {{ background: {c['input']}; border-radius: {px(14)}px; }}
QFrame#Card {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: {px(14)}px; }}
QFrame#Card QLabel, QFrame#Card QWidget {{ background: transparent; }}
QLabel#Key {{ background: {c['input']}; border: 1px solid {c['outline']}; border-bottom-width: 2px; border-radius: 6px;
    padding: 1px 7px; {font('num', 600)} font-size: {pt(9)}; }}

/* Pills: the player's Audio and Subtitles, Record, Watch from start. */
QPushButton#TrackPill {{ background: {c['raise_']}; border: 1px solid {c['border']}; border-radius: {px(17)}px;
    padding: {px(7)}px {px(16)}px; {font('ui', 600)} }}
QPushButton#TrackPill:hover {{ background: {c['selected']}; border-color: {c['hover_outline']}; }}
QPushButton#TrackPill:pressed {{ background: {c['spot']}; color: {c['spot_ink']}; border-color: {c['spot']}; }}
QPushButton#TrackPill:disabled {{ background: transparent; border: 1px solid {c['border']}; color: {c['faint']};
    {font('ui', 400)} }}

QCheckBox {{ spacing: {px(10)}px; background: transparent; }}
QCheckBox::indicator {{ width: {box}px; height: {box}px; border: 2px solid {c['outline']}; border-radius: {px(6)}px;
    background: {c['input']}; }}
QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
QCheckBox::indicator:checked {{ background: {c['accent_fill']}; border-color: {c['accent_fill']}; image: url({check}); }}
QCheckBox::indicator:disabled {{ border-color: {c['border']}; }}
QSplitter::handle {{ background: {c['bg']}; width: 2px; }}
QScrollBar:vertical {{ background: transparent; width: {px(14)}px; margin: 2px 2px 2px 4px; border-radius: {px(7)}px; }}
QScrollBar:horizontal {{ background: transparent; height: {px(14)}px; margin: 4px 2px 2px 2px; border-radius: {px(7)}px; }}
QScrollBar:hover {{ background: {c['hover']}; }}
QScrollBar::handle {{ background: {c['hover_outline']}; border-radius: {px(5)}px; margin: {px(2)}px; }}
QScrollBar::handle:vertical {{ min-height: 60px; }}
QScrollBar::handle:horizontal {{ min-width: 60px; }}
QScrollBar::handle:hover, QScrollBar::handle:pressed {{ background: {c['accent']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['selected']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['spot']}; width: 14px; margin: -5px 0; border-radius: 7px; }}
QStatusBar {{ background: {c['status']}; color: {c['dim']}; border-top: 1px solid {c['border']}; font-size: {pt(9)}; }}
QStatusBar QLabel {{ background: transparent; }}
QListView#SearchHistory {{ background: {c['input']}; border: 1px solid {c['control']}; border-radius: {px(10)}px; padding: 4px; }}
QListView#SearchHistory::item {{ padding: 7px {px(38)}px 7px 8px; border-radius: 7px; }}
QListView#SearchHistory::item:selected {{ background: {c['hover2']}; color: {c['text']}; }}
QListView#SearchHistory::item:hover:!selected {{ background: {c['hover']}; }}
QMenu {{ background: {c['input']}; border: 1px solid {c['control']}; padding: {px(6)}px; }}
QMenu::item {{ padding: {px(8)}px {px(22)}px {px(8)}px {px(30)}px; border-radius: 7px; background: transparent; }}
QMenu::item:selected {{ background: {c['hover2']}; color: {c['text']}; }}
QMenu::item:disabled {{ color: {c['faint']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: {px(5)}px {px(10)}px; }}
QMenu::indicator {{ width: 14px; left: 9px; }}
QTableView, QTreeView {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: {px(12)}px;
    gridline-color: {c['border']}; outline: 0; selection-background-color: {c['selected']};
    selection-color: {c['text']}; }}
QTableView::item, QTreeView::item {{ padding: {px(6)}px {px(8)}px; border: none; }}
QTableView::item:hover, QTreeView::item:hover {{ background: {c['hover']}; }}
QTableView::item:selected, QTreeView::item:selected {{ background: {c['selected']}; color: {c['text']}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: {c['panel']}; color: {c['dim']}; border: none; border-bottom: 1px solid {c['border']};
    padding: {px(8)}px {px(10)}px; {font('num', 600)} font-size: {pt(8.5)}; }}
QTableCornerButton::section {{ background: {c['panel']}; border: none; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: {px(10)}px; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {c['dim']}; padding: 7px 16px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
#Title {{ {font('display', 600)} font-size: {pt(14)}; }}
QWidget#TopBar {{ background: {c['bg']}; border-bottom: 1px solid {c['border']}; }}
QWidget#TopBar QLabel {{ background: transparent; }}
#Detail QLabel {{ background: transparent; }}
#DetailTitle {{ {font('display', 700)} font-size: {pt(21)}; }}
#DetailTitleTall {{ {font('display', 700)} font-size: {pt(27)}; }}
#InfoChannel {{ {font('display', 600)} font-size: {pt(14)}; }}
#NowHeadline {{ {font('display', 600)} font-size: {pt(18)}; }}
#DayLabel {{ {font('num', 600)} font-size: {pt(10.5)}; }}
#Brand {{ {font('display', 700)} font-size: {pt(12.5)}; }}
#ChannelTitle {{ {font('display', 600)} font-size: {pt(17)}; }}
#NowTitle {{ font-size: {pt(10.5)}; color: {c['text']}; }}
#Dim {{ color: {c['dim']}; }}
#Faint {{ color: {c['faint']}; }}
#Hint {{ color: {c['dim']}; font-size: {pt(8.5)}; padding-bottom: {px(4)}px; }}
#Times {{ {font('num', 400)} font-size: {pt(10)}; color: {c['dim']}; }}
#Badge {{ background: {c['dim']}; color: {c['spot_ink']}; border: none;
    border-radius: 5px; padding: 1px 6px; {font('num', 700)} font-size: {pt(8)}; }}
#Badge[compact="true"] {{ border-radius: 4px; padding: 0px 4px; font-size: {pt(7)}; }}
#LiveTag {{ background: #e5312f; color: #ffffff; border-radius: {px(5)}px; padding: 1px {px(7)}px; {font('num', 700)}
    font-size: {pt(8.5)}; }}
"""
THEME = Theme()


def hhmm(ts):
    return clock_text(ts)


def local_dt(ts):
    """This moment as a local datetime, or None when it can't be one (a stored value outside what the system can
    show: before 1970 or after 3000 on Windows). Date display uses this so a bad value never stops a window opening."""
    try:
        return datetime.fromtimestamp(ts)
    except (ValueError, OSError, OverflowError, TypeError):
        return None


def date_text(ts, fmt, default=""):
    dt = local_dt(ts)
    return f"{dt:{fmt}}" if dt else default


def day_offset(ts):
    """Calendar days from today to this moment, negative in the past (0 when the moment can't be shown)."""
    dt = local_dt(ts)
    return (dt.date() - date.today()).days if dt else 0


def day_bounds(offset):
    """(start, end) of the calendar day this many days from today."""
    midnight = datetime.combine(date.today() + timedelta(days=offset), datetime.min.time())
    return int(midnight.timestamp()), int((midnight + timedelta(days=1)).timestamp())


def day_name(ts):
    if local_dt(ts) is None:
        return ""
    named = {-1: "Yesterday", 0: "Today", 1: "Tomorrow"}.get(day_offset(ts))
    return named or date_text(ts, "%a %d %b")


def when_text(start, stop):
    """When a program airs or aired: "Now, until 9:30 PM", "Tomorrow  8:00 AM", "Yesterday  3:04 PM"."""
    if start <= time.time() < stop:
        return f"Now, until {hhmm(stop)}"
    return f"{day_name(start)}  {hhmm(start)}"


def _is_tag_char(ch):
    if ch.isspace():
        return False
    name = unicodedata.name(ch, "")
    return "SUPERSCRIPT" in name or "SUBSCRIPT" in name or name.startswith("MODIFIER LETTER")


TAG_SPLIT_RE = re.compile(r"\s+")


@lru_cache(maxsize=20000)
def name_and_tags(name):
    """A channel name without the provider's tiny tags, and the tags as words:
    "AR 4K: MOVIES 1 ᵁᴴᴰ ³⁸⁴⁰ᵖ" → ("AR 4K: MOVIES 1", ("UHD", "3840P")). Providers write these in superscript or
    small-capital letters, so they're found by their characters; anything else in the name is left as it is."""
    out, tags, i = [], [], 0
    while i < len(name):
        if _is_tag_char(name[i]):
            j = i
            while j < len(name) and (_is_tag_char(name[j]) or (name[j] == " " and j + 1 < len(name)
                                                                 and _is_tag_char(name[j + 1]))):
                j += 1
            run = name[i:j]
            if sum(_is_tag_char(c) for c in run) >= 2:  # one stray mark (ʼ) is part of the name
                tags.extend(w.upper() for w in TAG_SPLIT_RE.split(unicodedata.normalize("NFKC", run)) if w)
            else:
                out.append(run)
            i = j
        else:
            out.append(name[i])
            i += 1
    clean = " ".join("".join(out).split())
    return (clean or name), tuple(tags)


def tag_font():
    return THEME.font(7, QFont.DemiBold, "num")


def tags_width(tags):
    if not tags:
        return 0
    fm = QFontMetrics(tag_font())
    return sum(fm.horizontalAdvance(t) + THEME.px(10) for t in tags) + THEME.px(4) * (len(tags) - 1)


def draw_tags(p, x, center_y, tags, color=None):
    """The tags as small outlined badges from x, centered on center_y. Returns the x after the last one."""
    if not tags:
        return x
    p.save()
    font = tag_font()
    fm = QFontMetrics(font)
    p.setFont(font)
    h = fm.height() + THEME.px(2)
    pen = QColor(color) if color is not None else THEME.dim
    for tag in tags:
        w = fm.horizontalAdvance(tag) + THEME.px(10)
        box = QRectF(x, center_y - h / 2, w, h)
        p.setPen(QPen(pen, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        p.drawText(box, Qt.AlignCenter, tag)
        x += w + THEME.px(4)
    p.restore()
    return x


class SectionLabel(QLabel):
    """Small capitals (CATEGORIES, ON NOW, SCHEDULE), drawn in the theme's label font so they follow the text size."""

    def __init__(self, text="", parent=None, color_key="dim"):
        super().__init__(text, parent)
        self.color_key = color_key
        self.setTextFormat(Qt.PlainText)
        self.setStyleSheet("background: transparent;")

    def sizeHint(self):
        fm = QFontMetrics(THEME.label_font())
        return QSize(fm.horizontalAdvance(self.text().upper()) + THEME.px(6), fm.height() + THEME.px(4))

    def minimumSizeHint(self):
        return QSize(0, self.sizeHint().height())  # in a tight header it gives way before the buttons do

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setFont(THEME.label_font())
        p.setPen(getattr(THEME, self.color_key))
        p.drawText(self.rect(), Qt.AlignVCenter | (self.alignment() & Qt.AlignHorizontal_Mask), self.text())


# Painting helpers shared by the painted lists, so every list selects, shows logos and progress the same way.

def row_look(p, rect, state, focused, radius=None, tick=True):
    """A row's or card's background in the house style; returns (ink, dim ink, spotlit).

    The keyboard's row (selected, list focused) is the spotlight: a light fill with dark ink. Selected without the
    focus: a soft fill with a short accent tick at the left, so you can still see what's picked. Under the mouse:
    a faint fill."""
    t = THEME
    r = t.px(10) if radius is None else radius
    rect = QRectF(rect)
    selected = bool(state & QStyle.State_Selected)
    p.save()
    p.setPen(Qt.NoPen)
    if selected and focused:
        p.setBrush(t.spot)
        p.drawRoundedRect(rect, r, r)
        p.restore()
        return t.spot_ink, t.spot_dim, True
    if selected:
        p.setBrush(t.selected)
        p.drawRoundedRect(rect, r, r)
        if tick:
            h = max(8.0, rect.height() * 0.42)
            p.setBrush(t.accent)
            p.drawRoundedRect(QRectF(rect.left() + 3, rect.center().y() - h / 2, 3, h), 1.5, 1.5)
    elif state & QStyle.State_MouseOver:
        p.setBrush(t.hover2)
        p.drawRoundedRect(rect, r, r)
    p.restore()
    return t.text, t.dim, False


def initials(name):
    return "".join(w[0] for w in name.split()[:2] if w).upper() or "?"


def paint_logo(p, box, pixmap, name, radius=None, fit=True):
    """A channel logo on its plate: the same dark tile in every theme, so white and colored logos both show."""
    t = THEME
    box = QRectF(box)
    r = t.px(7) if radius is None else radius
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(t.tile)
    p.drawRoundedRect(box, r, r)
    if pixmap is not None:
        inner = box.adjusted(t.px(5), t.px(4), -t.px(5), -t.px(4))
        size = QSizeF(pixmap.size()) / max(1.0, pixmap.devicePixelRatio())
        if fit or size.width() > inner.width() or size.height() > inner.height():
            size = size.scaled(inner.size(), Qt.KeepAspectRatio)
        p.drawPixmap(QRectF(inner.center().x() - size.width() / 2, inner.center().y() - size.height() / 2,
                            size.width(), size.height()), pixmap, QRectF(pixmap.rect()))
    else:
        p.setPen(QColor("#b9b4ab"))
        p.setFont(t.font(9 if box.height() < t.px(44) else 11, QFont.Bold, "num"))
        p.drawText(box, Qt.AlignCenter, initials(name))
    p.restore()


def paint_progress(p, rect, frac, color, track=None):
    """A thin progress line: the track, then how far."""
    rect = QRectF(rect)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(track if track is not None else QColor(128, 128, 128, 60))
    r = rect.height() / 2
    p.drawRoundedRect(rect, r, r)
    if frac > 0:
        p.setBrush(color)
        p.drawRoundedRect(QRectF(rect.left(), rect.top(), max(rect.height(), rect.width() * min(1.0, frac)),
                                 rect.height()), r, r)
    p.restore()


def paint_playing(p, x, center_y, color, height=None):
    """The "playing" mark: three short level bars, as on a mixing desk. Returns its width."""
    t = THEME
    h = height or t.px(12)
    bar, gap = max(2.0, h * 0.2), max(1.5, h * 0.14)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    for i, level in enumerate((0.55, 1.0, 0.75)):
        bh = h * level
        p.drawRoundedRect(QRectF(x + i * (bar + gap), center_y + h / 2 - bh, bar, bh), bar / 2, bar / 2)
    p.restore()
    return 3 * bar + 2 * gap


def minutes_left(stop, now=None):
    """'57 min' or '1 h 20' left of a program."""
    left = max(0, int((stop - (now or time.time())) // 60))
    if left >= 60:
        return f"{left // 60} h {left % 60:02d}"
    return f"{max(1, left)} min"


def field(row, key, default=None):
    """row[key] for sqlite rows and dicts, or default when the column is absent."""
    return row[key] if key in row.keys() else default


IMDB_YELLOW = QColor("#f5c518")


def provider_rating(text):
    """The provider's rating as a 0–10 score, or None when it is missing or something else (a year, a genre)."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 10 else None


def score_text(value):
    return "10" if value >= 10 else f"{value:.1f}"


def votes_text(votes):
    if votes >= 1_000_000:
        return f"{votes / 1_000_000:.1f}M"
    return f"{votes / 1000:.0f}K" if votes >= 10_000 else f"{votes:,}"


class LazyRows:
    """The rows of a long list (all 187,000 films of a big playlist), read from the library a page at a time as
    they're shown: only each row's id and key stay in memory, and the last few pages."""

    PAGE = 400
    PAGES_KEPT = 12

    def __init__(self, ids, keys, fetch):
        self.ids, self.keys, self.fetch = ids, keys, fetch  # fetch(ids) -> {id: row}
        self._pages = OrderedDict()

    def __len__(self):
        return len(self.ids)

    def __bool__(self):
        return bool(self.ids)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        if i < 0:
            i += len(self.ids)
        page = i // self.PAGE
        rows = self._pages.get(page)
        if rows is None:
            chunk = self.ids[page * self.PAGE:(page + 1) * self.PAGE]
            found = self.fetch(chunk)
            rows = self._pages[page] = [found.get(x) for x in chunk]
            while len(self._pages) > self.PAGES_KEPT:
                self._pages.popitem(last=False)
        else:
            self._pages.move_to_end(page)
        return rows[i - page * self.PAGE]

    def __iter__(self):
        return (self[i] for i in range(len(self.ids)))

    def forget(self):
        """Read the rows again when next shown (resume points, ratings changed)."""
        self._pages.clear()


class RowModel(QAbstractListModel):
    """A flat list of sqlite rows. `key` names the column that identifies a row."""

    def __init__(self, parent=None, key="id"):
        super().__init__(parent)
        self.key = key
        self.rows = []
        self.favorites = set()
        self.playing_id = None

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        if role == ROW_ROLE:
            return row
        if role == Qt.DisplayRole:
            return row["name"] if "name" in row.keys() else row["title"]
        return None

    def set_rows(self, rows):
        key = self.key
        old_keys = self.rows.keys if isinstance(self.rows, LazyRows) else [r[key] for r in self.rows]
        new_keys = rows.keys if isinstance(rows, LazyRows) else [r[key] for r in rows]
        if new_keys == old_keys:
            # Same list (e.g. the minute tick): update in place, keep scroll/selection.
            self.rows = rows
            if rows:
                self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
            return
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def index_of_key(self, value):
        """The row whose key column is value, or -1: without reading every row of a long list."""
        if isinstance(self.rows, LazyRows):
            try:
                return self.rows.keys.index(value)
            except ValueError:
                return -1
        return self.row_of(lambda r: r[self.key] == value)

    def row_of(self, predicate):
        return next((i for i, r in enumerate(self.rows) if predicate(r)), -1)

    def refresh_all(self):
        if self.rows:
            self.dataChanged.emit(self.index(0), self.index(len(self.rows) - 1))

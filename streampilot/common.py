"""Theme (colors, text size, layout sizes), roles and the list model shared by the live and VOD views."""
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from functools import lru_cache

from PySide6.QtCore import QAbstractListModel, QModelIndex, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen

from .banner import clock_text
from .db import data_dir
from .system import UI_FONTS, css_fonts

ROW_ROLE = Qt.UserRole + 1

THEMES = {
    "dark": dict(label="Dark", bg="#0f1115", panel="#13161c", input="#1a1e26", border="#262c38",
                 hover="#1c212b", hover2="#232936", selected="#2a3140", text="#e8ebf1", dim="#8b93a3",
                 status="#0b0d10", ph1="#232a38", ph2="#161a22", outline="#59627a", hover_outline="#3a4253"),
    "midnight": dict(label="Midnight (black)", bg="#000000", panel="#050505", input="#111111", border="#242424",
                     hover="#141414", hover2="#1c1c1c", selected="#262626", text="#f2f2f2", dim="#8c8c8c",
                     status="#000000", ph1="#1c1c1c", ph2="#0c0c0c", outline="#5c5c5c", hover_outline="#3a3a3a"),
    "slate": dict(label="Slate", bg="#1e222a", panel="#232831", input="#2b313c", border="#3a414e",
                  hover="#2b313c", hover2="#333a47", selected="#3c4453", text="#eceff4", dim="#9aa3b2",
                  status="#191c22", ph1="#363d4b", ph2="#262b35", outline="#6b7486", hover_outline="#4a5262"),
    "light": dict(label="Light", bg="#f3f4f7", panel="#ffffff", input="#ffffff", border="#d3d8e0",
                  hover="#eceef3", hover2="#e2e5eb", selected="#dce2ec", text="#1b1f27", dim="#5f6775",
                  status="#e8eaee", ph1="#dfe3ea", ph2="#cbd2dd", outline="#8f98a8", hover_outline="#b5bccb"),
}
ACCENTS = {
    "blue": ("Blue", "#3d8bfd"), "purple": ("Purple", "#8b5cf6"), "teal": ("Teal", "#14b8a6"),
    "green": ("Green", "#22c55e"), "orange": ("Orange", "#f97316"), "red": ("Red", "#ef4444"),
    "pink": ("Pink", "#ec4899"),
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
        if all(contrast(c, a) >= ratio for a in against):
            break
        h, s, light, _a = c.getHslF()
        light = min(1.0, light + 0.01) if lighter else max(0.0, light - 0.01)
        c = QColor.fromHslF(max(h, 0.0), s, light)
    return c.name()


# The guidelines this theme keeps (WCAG 2.1 AA): 4.5:1 for text, 3:1 for the edges of buttons and boxes.
TEXT_CONTRAST, CONTROL_CONTRAST = 4.5, 3.0


class Theme:
    """The current look. Delegates read it at paint time, so changes apply on the next repaint."""

    def __init__(self):
        self.apply()

    def apply(self, name="dark", accent="blue", text_size=100, poster="medium", density="comfortable"):
        self.name = name if name in THEMES else "dark"
        self.accent_name = accent if accent in ACCENTS else "blue"
        self.text_size = text_size if text_size in TEXT_SIZES else 100
        self.poster_name = poster if poster in POSTER_SIZES else "medium"
        self.density = density if density in DENSITIES else "comfortable"
        self.colors = c = dict(THEMES[self.name])
        c["accent"] = ACCENTS[self.accent_name][1]
        light = self.name == "light"
        # Derived so every theme and accent passes, whatever its own colors:
        # control: the edge of buttons, boxes and menus, visible against both the page and the box itself;
        # accent_fill: the accent deep enough for white text on it (selected menu items, the Play button);
        # accent_text: the accent as text, readable on the page and on cards;
        # dim: secondary text, readable on a selected row too.
        c["control"] = reach_contrast(c["border"], (c["input"], c["bg"]), CONTROL_CONTRAST, lighter=not light)
        c["accent_fill"] = reach_contrast(c["accent"], ("#ffffff",), TEXT_CONTRAST, lighter=False)
        c["accent_text"] = reach_contrast(c["accent"], (c["bg"], c["panel"], c["input"]), TEXT_CONTRAST,
                                          lighter=not light)
        c["dim"] = reach_contrast(c["dim"], (c["bg"], c["panel"], c["input"], c["selected"]), TEXT_CONTRAST,
                                  lighter=not light)
        for key, value in self.colors.items():
            if key != "label":
                setattr(self, key, QColor(value))
        self.light = self.name == "light"
        self.scale = self.text_size / 100
        self.poster = POSTER_SIZES[self.poster_name][1]
        self._cell = None

    @property
    def cell(self):
        """Poster grid cell: poster plus two title lines and the year (needs a QApplication)."""
        if self._cell is None:
            title = QFontMetrics(self.font(9, QFont.DemiBold)).height()
            small = QFontMetrics(self.font(8)).height()
            self._cell = QSize(self.poster.width() + 24, self.poster.height() + 10 + 8 + 2 * title + small + 10)
        return self._cell

    def font(self, points, weight=QFont.Normal):
        f = QFont()
        f.setFamilies(UI_FONTS)
        f.setPointSizeF(points * self.scale)
        f.setWeight(weight)
        return f

    def px(self, value):
        return int(round(value * self.scale))

    def stylesheet(self):
        c = self.colors
        pt = lambda points: f"{points * self.scale:.1f}pt"
        on_accent = "#ffffff"
        box, check = self.px(16), check_image(on_accent)
        return f"""
QWidget {{ background: {c['bg']}; color: {c['text']}; font-family: {css_fonts()}; font-size: {pt(10)}; }}
QListView, QListWidget {{ background: {c['panel']}; border: none; outline: 0; }}
QListWidget::item {{ padding: 9px 12px; border-radius: 8px; margin: 1px 6px; }}
QListWidget::item:hover {{ background: {c['hover']}; }}
QListWidget::item:selected {{ background: {c['selected']}; color: {c['text']}; }}
QListWidget[focused="true"]::item:selected {{ background: {c['selected']}; color: {c['text']};
    border: 2px solid {c['accent']}; }}
QLineEdit, QComboBox, QSpinBox {{ background: {c['input']}; border: 1px solid {c['control']}; border-radius: 8px; padding: 6px 10px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QComboBox:disabled {{ background: transparent; color: {c['dim']}; border-style: dashed; }}
QComboBox QAbstractItemView {{ background: {c['input']}; border: 1px solid {c['control']};
    selection-background-color: {c['accent_fill']}; selection-color: {on_accent}; }}
QPushButton {{ background: {c['input']}; border: 1px solid {c['control']}; border-radius: 8px; padding: 6px 14px; }}
QPushButton:hover {{ background: {c['hover2']}; }}
QPushButton:focus {{ border-color: {c['accent']}; }}
QPushButton:disabled {{ color: {c['dim']}; border-color: {c['border']}; }}
QPushButton#ListHeader {{ background: transparent; border: 1px solid transparent; color: {c['dim']}; font-weight: 600;
    padding: 5px 10px; text-align: left; }}
QPushButton#ListHeader:hover {{ background: {c['hover2']}; border-color: {c['control']}; color: {c['text']}; }}
QWidget#ListHeaderRow {{ background: {c['panel']}; }}
QPushButton#Tab {{ background: transparent; border: none; color: {c['dim']}; font-weight: 600; padding: 6px 16px; }}
QPushButton#Tab:hover {{ color: {c['text']}; }}
QPushButton#Tab:checked {{ background: {c['hover2']}; color: {c['text']}; }}
QPushButton#IconButton {{ background: transparent; border: 1px solid transparent; border-radius: 8px;
    padding: {self.px(6)}px; }}
QPushButton#IconButton:hover {{ background: {c['hover2']}; border-color: {c['control']}; }}
QToolButton#IconButton {{ background: transparent; border: 1px solid transparent; border-radius: 8px;
    padding: {self.px(6)}px; padding-right: {self.px(18)}px; }}
QToolButton#IconButton:hover {{ background: {c['hover2']}; border-color: {c['control']}; }}
QToolButton#IconButton::menu-button {{ border: none; width: {self.px(16)}px; }}
QToolButton#IconButton::menu-arrow {{ width: {self.px(8)}px; height: {self.px(8)}px; }}
QToolButton#ClearButton {{ background: transparent; border: none; border-radius: {self.px(15)}px; }}
QToolButton#ClearButton:hover {{ background: {c['hover2']}; }}
QProgressBar#Busy {{ background: {c['hover']}; border: none; border-radius: 2px; }}
QProgressBar#Busy::chunk {{ background: {c['accent']}; border-radius: 2px; }}
QPushButton#Primary {{ background: {c['accent_fill']}; border-color: {c['accent_fill']}; color: {on_accent}; font-weight: 600;
    padding: {self.px(10)}px {self.px(22)}px; }}
QPushButton#Primary:hover {{ background: {c['accent_fill']}; border-color: {c['text']}; }}
QPushButton#Secondary {{ padding: {self.px(10)}px {self.px(22)}px; font-weight: 600; }}
#Hero {{ font-size: {pt(22)}; font-weight: 700; }}
#Lead {{ font-size: {pt(11.5)}; color: {c['dim']}; }}
QListWidget#SettingsNav {{ background: {c['panel']}; border-radius: 10px; padding: 6px; }}
QListWidget#SettingsNav::item {{ padding: {self.px(10)}px {self.px(12)}px; }}
QListWidget#SettingsNav::item:selected {{ background: {c['accent_fill']}; color: {on_accent}; }}
#Toast {{ background: {c['input']}; border-radius: 12px; }}
QFrame#Card {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QFrame#Card QLabel, QFrame#Card QWidget {{ background: transparent; }}
QLabel#Key {{ background: {c['input']}; border: 1px solid {c['outline']}; border-bottom-width: 2px; border-radius: 6px;
    padding: 1px 7px; font-size: {pt(9)}; font-weight: 600; }}
QPushButton#Flat {{ background: transparent; border: none; padding: 4px 8px; }}
QPushButton#Flat:hover {{ background: {c['hover2']}; }}
QPushButton#Flat:disabled {{ color: {c['border']}; }}
QPushButton#TrackPill {{ background: {c['hover2']}; border: 1px solid {c['outline']}; border-radius: {self.px(14)}px;
    padding: {self.px(7)}px {self.px(18)}px; font-weight: 600; }}
QPushButton#TrackPill:hover {{ background: {c['selected']}; border-color: {c['accent']}; }}
QPushButton#TrackPill:pressed {{ background: {c['accent_fill']}; color: {on_accent}; border-color: {c['accent_fill']}; }}
QPushButton#TrackPill:disabled {{ background: transparent; border: 1px solid {c['border']}; color: {c['dim']};
    font-weight: normal; }}
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: {box}px; height: {box}px; border: 2px solid {c['outline']}; border-radius: 5px;
    background: {c['input']}; }}
QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
QCheckBox::indicator:checked {{ background: {c['accent_fill']}; border-color: {c['accent_fill']}; image: url({check}); }}
QCheckBox::indicator:disabled {{ border-color: {c['border']}; }}
QSplitter::handle {{ background: {c['bg']}; width: 2px; }}
QScrollBar:vertical {{ background: {c['hover']}; width: {self.px(14)}px; margin: 2px 2px 2px 4px;
    border-radius: {self.px(7)}px; }}
QScrollBar:horizontal {{ background: {c['hover']}; height: {self.px(14)}px; margin: 4px 2px 2px 2px;
    border-radius: {self.px(7)}px; }}
QScrollBar::handle {{ background: {c['outline']}; border-radius: {self.px(7)}px; }}
QScrollBar::handle:vertical {{ min-height: 60px; }}
QScrollBar::handle:horizontal {{ min-width: 60px; }}
QScrollBar::handle:hover, QScrollBar::handle:pressed {{ background: {c['accent']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['selected']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {'#ffffff' if not self.light else c['accent']}; width: 12px; margin: -5px 0; border-radius: 6px; }}
QStatusBar {{ background: {c['status']}; color: {c['dim']}; }}
QListView#SearchHistory {{ background: {c['input']}; border: 1px solid {c['control']}; border-radius: 8px; }}
QListView#SearchHistory::item {{ padding: 7px {self.px(38)}px 7px 8px; border-radius: 6px; }}
QListView#SearchHistory::item:selected {{ background: {c['accent_fill']}; color: {on_accent}; }}
QListView#SearchHistory::item:hover:!selected {{ background: {c['hover2']}; }}
QMenu {{ background: {c['input']}; border: 1px solid {c['control']}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px 6px 28px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['accent_fill']}; color: {on_accent}; }}
QMenu::item:disabled {{ color: {c['dim']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 8px; }}
QMenu::indicator {{ width: 14px; left: 8px; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {c['dim']}; padding: 7px 16px; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
#Title {{ font-size: {pt(13)}; font-weight: 600; }}
#ChannelTitle {{ font-size: {pt(15)}; font-weight: 600; }}
#NowTitle {{ font-size: {pt(11)}; color: {c['text']}; }}
#Dim {{ color: {c['dim']}; }}
#Badge {{ background: {'#ffffff' if not self.light else '#1b1f27'}; color: {'#111318' if not self.light else '#ffffff'};
    border-radius: 4px; padding: 1px 6px; font-size: {pt(8)}; font-weight: 700; }}
#LiveTag {{ background: #e5312f; color: #ffffff; border-radius: 4px; padding: 1px 6px; font-size: {pt(8)}; font-weight: 700; }}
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
    """When a programme airs or aired: "Now, until 9:30 PM", "Tomorrow  8:00 AM", "Yesterday  3:04 PM"."""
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
    return THEME.font(6.5, QFont.Bold)


def tags_width(tags):
    if not tags:
        return 0
    fm = QFontMetrics(tag_font())
    return sum(fm.horizontalAdvance(t) + THEME.px(10) for t in tags) + THEME.px(4) * (len(tags) - 1)


def draw_tags(p, x, center_y, tags, color=None):
    """The tags as small outlined badges from x, centred on center_y. Returns the x after the last one."""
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
        if [r[key] for r in rows] == [r[key] for r in self.rows]:
            # Same list (e.g. the minute tick): update in place, keep scroll/selection.
            self.rows = rows
            if rows:
                self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
            return
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def row_of(self, predicate):
        return next((i for i, r in enumerate(self.rows) if predicate(r)), -1)

    def refresh_all(self):
        if self.rows:
            self.dataChanged.emit(self.index(0), self.index(len(self.rows) - 1))

"""Main window: Live TV / Movies / Series tabs, categories | list or poster grid | preview + details,
with a fullscreen player mode and an info banner drawn on the video."""
import html
import json
import math
import os
import sys
import time
from datetime import datetime

from PySide6.QtCore import (
    QEvent, QPoint, QPointF, QProcess, QRect, QRectF, QSettings, QSize, QStandardPaths, Qt, QThread, QTimer, Signal,
)
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut,
    QStandardItem, QStandardItemModel, QTextLayout,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QCompleter, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QApplication, QCheckBox, QMessageBox, QProgressBar, QProxyStyle, QPushButton, QSpinBox, QToolButton, QSplitter, QSplitterHandle, QStackedWidget, QStyle,
    QStyledItemDelegate, QStyleFactory, QSystemTrayIcon, QToolTip, QVBoxLayout, QWidget,
)

from . import APP_NAME, APP_VERSION, backup, banner, db, diagnostics, externals, fonts, icons, sources, system, vault
from .banner import AUDIO, EXIT, MUTE, NEXT, PAUSE, SUBS, VOLUME, Banner, badges_for, duration_text
from .common import (ROW_ROLE, THEME, LazyRows, RowModel, SectionLabel, css_family, date_text, draw_tags, name_and_tags, tags_width, day_bounds, day_name, day_offset, field, hhmm, local_dt,
                     minutes_left, paint_logo, paint_playing, paint_progress, rich_safe, row_look, when_text)
from .guide import GuideView
from .help import HelpDialog
from .imdb import ImdbWorker
from .logos import LogoCache
from .recorder import (
    CATCHUP_SLACK, PAD_AFTER, PAD_BEFORE, KeepAwake, Recorder, RecordingError, download_name, file_name, unique_path,
)
from .recordings import RecordingsDialog, open_folder
from .player import PICTURE_MODES, SPEEDS, SUBTITLE_FILES, VideoView, speed_text, track_label, track_name
from .search import SearchPage
from .settings import SUB_KEYS, SettingsDialog, SubtitleDialog, load_prefs, record_folder, save_prefs
from .vod import EpisodeDelegate, InfoFetcher, PosterDelegate, Transport, VodDetail, needs_info

UPDATE_CHECK_MS = 3600_000  # how often the update schedule is checked while the app runs
PART_ICONS = {"live": "live", "guide": "guide", "movie": "movie", "series": "series"}
PART_LABELS = {"live": "Live TV channels", "guide": "TV guide", "movie": "movies", "series": "series"}
NOW_REFRESH_MS = 60_000
RESUME_SAVE_TICKS = 20  # position ticks (500 ms each) between resume saves
LIVE, EPISODE, CATCHUP = "live", "episode", db.CATCHUP
RECORDING = "recording"  # playing a recorded file
DOWNLOAD_KINDS = (db.MOVIE, EPISODE)  # recordings rows that are downloads of a movie or an episode
GUIDE_KINDS = (db.EPG, CATCHUP)  # Search rows of programs rather than channels
CATCHUP_LAG = 120      # seconds behind live the archive is trusted to reach
CATCHUP_NEAR_LIVE = 120  # this close to the present, go live instead of opening the archive again
CATCHUP_MIN_PLAYED = 5  # seconds a stream has to play before reopening it counts as progress
SEEK_DELAY_MS = 400    # catch-up: wait for key repeats and drags to settle before reopening the stream
SEEK_RUN_MS = 2000     # how long "[+1:20]" (moved so far) stays after the last skip
TABS =[(LIVE, "Live TV"), (db.MOVIE, "Movies"), (db.SERIES, "Series")]
SEARCH_HINT = "Search channels, guide, movies, series"
RECORD_RED = QColor("#ef4444")
LAZY_LIST_FROM = 2000  # movie and series lists longer than this are read a page at a time (common.LazyRows)
GAP = "  "  # between a button's icon and its text: Qt's own gap is very tight
ITEM_SORTS = {LIVE: db.CHANNEL_SORTS, db.MOVIE: db.VOD_SORTS, db.SERIES: db.VOD_SORTS}
ITEM_NOUNS = {LIVE: "channels", db.MOVIE: "movies", db.SERIES: "series"}
# Short names for the sort buttons ("Channels: A–Z", "Categories: Custom"); the menus use the full labels.
ITEM_SHORT = {"number": "Number", "default": "Provider order", "name": "A–Z", "name_desc": "Z–A",
              "prefix": "Prefix A–Z", "prefix_desc": "Prefix Z–A", "added": "Recently added",
              "rating": "Highest rated", "imdb": "IMDb rating", "year": "Newest", "year_asc": "Oldest"}
GROUP_SHORT = {"default": "Provider order", "name": "A–Z", "name_desc": "Z–A", "prefix": "Prefix A–Z",
               "prefix_desc": "Prefix Z–A", "count": "Most items", "custom": "Custom"}
SEARCH_HISTORY_MAX = 15
SEARCH_MIN_CHARS = 2  # one letter matches nearly everything and takes a moment on a big library
PINNED = (db.CONTINUE, db.FAVORITES, db.ALL)  # always at the top of the categories, never moved or hidden
# Category list entries: Continue watching / Favorites / All, then the viewer's folders (each followed by its
# categories while open), then the other categories.
KIND_ROLE = Qt.UserRole + 1
FOLDER_KINDS = ("folder", "folder_open")
KIND_RANK = {"pinned": 0, "folder": 1, "folder_open": 1, "child": 1, "group": 2}
IMDB_START_DELAY_MS = 20_000
SPLITTER_KEYS = ((LIVE, "splitter"), ("vod", "splitter_vod"), ("guide", "splitter_guide"))
# Default window and panel sizes (categories | list | player); the splitter scales them to the window.
DEFAULT_WINDOW = QSize(2211, 1153)
DEFAULT_SPLITS = {LIVE: [449, 578, 1186], "vod": [349, 993, 871], "guide": [300, 1290, 621]}
GUIDE = "guide"  # Live TV shown as the TV guide grid rather than the channel list
LIVE_HINTS = {
    db.FAVORITES: ("star", "No favorite channels yet",
                   "Select a channel and press Ctrl+D, or right-click it › Add to favorites."),
    db.RECENT: ("recent", "Nothing watched yet", "Channels you play show up here, newest first."),
}
VOD_HINTS = {
    db.CONTINUE: ("continue", "Nothing to continue",
                  "Movies and series you start show up here, so you can pick up where you left off."),
    db.FAVORITES: ("star", "No favorites yet", "Right-click a poster › Add to favorites, or press Ctrl+D."),
}
REMINDER_CHECK_MS = 15_000
RECORD_CHECK_MS = 5_000
RECORD_NOW_CHOICES = (30, 60, 120, 180)  # minutes, for a channel without a guide
REMINDER_SHOW_MS = 90_000
SLEEP_CHOICES = (15, 30, 45, 60, 90, 120)  # minutes
PIN_MIN_DIGITS = 4
PIN_TRIES = 3          # wrong PINs in a row before a pause
PIN_PAUSE = 30         # seconds

QT_KEYS = {
    Qt.Key_Up: "UP", Qt.Key_Down: "DOWN", Qt.Key_Left: "LEFT", Qt.Key_Right: "RIGHT",
    Qt.Key_PageUp: "PGUP", Qt.Key_PageDown: "PGDWN", Qt.Key_Return: "ENTER", Qt.Key_Enter: "ENTER",
    Qt.Key_Escape: "ESC", Qt.Key_Backspace: "BS", Qt.Key_Space: "SPACE", Qt.Key_F: "f",
    Qt.Key_F11: "f", Qt.Key_G: "g", Qt.Key_W: "w", Qt.Key_M: "m", Qt.Key_L: "l", Qt.Key_I: "i", Qt.Key_A: "a", Qt.Key_S: "s", Qt.Key_Plus: "+",
    Qt.Key_Equal: "+", Qt.Key_Minus: "-", Qt.Key_F1: "F1", Qt.Key_Home: "HOME",
    Qt.Key_BracketLeft: "[", Qt.Key_BracketRight: "]",
    **{getattr(Qt, f"Key_{d}"): str(d) for d in range(10)},
}
NAV_KEYS = ("UP", "DOWN", "LEFT", "RIGHT", "PGUP", "PGDWN", "HOME", "ENTER", "ESC", "BS")
LEAVE_KEYS = ("ESC", "BS", "f", "MBTN_LEFT_DBL")
BUTTONS = (PAUSE, NEXT, MUTE, AUDIO, SUBS, EXIT)



def key_name(event):
    if event.modifiers() & Qt.ControlModifier:
        return "Ctrl+d" if event.key() == Qt.Key_D else None
    if event.modifiers() & Qt.AltModifier:
        return None
    if event.modifiers() & Qt.ShiftModifier and event.key() in (Qt.Key_Left, Qt.Key_Right):
        return "Shift+" + QT_KEYS[event.key()]  # movies and episodes: a minute back or forward
    return QT_KEYS.get(event.key())


# Channel list

class ChannelDelegate(QStyledItemDelegate):
    """A channel row:   12   [logo]  Name  ᴴᴰ ★                         57 min
                                     What's on now
                                     ━━━━━━━━━━━━━━━━━━━──────────────────────"""

    def __init__(self, view, model, logos):
        super().__init__(view)
        self.view, self.model, self.logos = view, model, logos

    @staticmethod
    def compact():
        return THEME.density == "compact"

    def sizeHint(self, option, index):
        return QSize(0, THEME.px(52 if self.compact() else 70))

    def paint(self, p, option, index):
        row = index.data(ROW_ROLE)
        if row is None:
            return
        t = THEME
        compact = self.compact()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRect(option.rect).adjusted(t.px(8), t.px(2), -t.px(8), -t.px(2))
        ink, dim, spot = row_look(p, r, option.state, self.view.hasFocus())
        playing = row["id"] == self.model.playing_id

        x = r.left() + t.px(8)
        num_w = t.px(34)
        p.setFont(t.font(10.5, QFont.DemiBold, "num"))
        p.setPen(t.accent_text if playing and not spot else dim)
        p.drawText(QRect(x, r.top(), num_w, r.height()), Qt.AlignVCenter | Qt.AlignRight, str(row["num"]))
        x += num_w + t.px(14)

        box = QRect(0, 0, t.px(60), t.px(36)) if compact else QRect(0, 0, t.px(74), t.px(46))
        box.moveCenter(QPoint(x + box.width() // 2, r.center().y()))
        paint_logo(p, box, self.logos.get(row["logo"]), row["name"])
        x = box.right() + t.px(14)

        name_font, small_font = t.font(10.5, QFont.DemiBold), t.font(9.5)
        num_font = t.font(9, QFont.Normal, "num")
        name_fm, small_fm = QFontMetrics(name_font), QFontMetrics(small_font)
        name_h, now_h = name_fm.height(), small_fm.height()
        right = r.right() - t.px(16)
        has_now = bool(row["now_title"])
        left_text = minutes_left(row["now_stop"]) if has_now else ""
        meter_w = t.px(58) if has_now else 0
        left_w = max(QFontMetrics(num_font).horizontalAdvance(left_text), meter_w) if left_text else 0
        width = right - x - (left_w + t.px(16) if left_w else 0)
        block = name_h + (now_h + t.px(3) if has_now else 0)
        top = r.center().y() - block // 2

        if playing:
            step = int(paint_playing(p, x, top + name_h / 2, ink if spot else t.accent, t.px(11))) + t.px(8)
            x += step
            width -= step
        name, tags = name_and_tags(row["name"])  # the provider's tiny tags (ᵁᴴᴰ ³⁸⁴⁰ᵖ) become badges
        favorite = row["name"] in self.model.favorites
        star_w = t.px(20) if favorite else 0
        badges = tags_width(tags)
        room = width - star_w
        if badges and badges > room // 3:  # a narrow column: the name comes first
            tags, badges = (), 0
        name_w = min(name_fm.horizontalAdvance(name), room - badges - (t.px(8) if badges else 0))
        p.setFont(name_font)
        p.setPen(ink)
        p.drawText(QRect(x, top, name_w + 2, name_h), Qt.AlignLeft | Qt.AlignVCenter,
                   name_fm.elidedText(name, Qt.ElideRight, name_w + 2))
        after = draw_tags(p, x + name_w + t.px(8), top + name_h / 2, tags, dim) if tags else x + name_w
        if favorite:
            p.drawPixmap(int(after + t.px(6)), int(top + (name_h - t.px(13)) / 2),
                         icons.pixmap("star", t.px(13), FAVORITE_COLOR))
        if has_now:
            y = top + name_h + t.px(3)
            p.setFont(small_font)
            p.setPen(dim)
            p.drawText(QRect(x, y, width, now_h), Qt.AlignLeft | Qt.AlignVCenter,
                       small_fm.elidedText(row["now_title"], Qt.ElideRight, width))
            # How long it has left: the minutes, and a short bar under them.
            p.setFont(num_font)
            p.drawText(QRect(right - left_w, top, left_w, name_h), Qt.AlignRight | Qt.AlignVCenter, left_text)
            span = max(1, row["now_stop"] - row["now_start"])
            frac = min(1.0, max(0.0, (time.time() - row["now_start"]) / span))
            track = QColor(ink)
            track.setAlpha(40 if spot else 34)
            fill = QColor(ink) if spot else (t.accent if playing else t.dim)
            paint_progress(p, QRectF(right - meter_w, y + now_h / 2 - t.px(1.5), meter_w, max(3, t.px(3))), frac,
                           fill, track)
        p.restore()


class CategoryDelegate(QStyledItemDelegate):
    """A category row: its icon (pinned entries, folders, locks), the name, and the count on the right. A hairline
    sets the pinned entries (Favorites, All…) apart from the provider's categories."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def _divider_after(self, index):
        if index.data(KIND_ROLE) != "pinned":
            return False
        below = index.sibling(index.row() + 1, 0)
        return below.isValid() and below.data(KIND_ROLE) != "pinned"

    def sizeHint(self, option, index):
        h = THEME.px(40)
        return QSize(0, h + (THEME.px(17) if self._divider_after(index) else 0))

    @staticmethod
    def split(text):
        """("name", "count", hidden) from the item's text, "Name   1,234" or "Name   12   · hidden"."""
        hidden = text.endswith("   · hidden")
        if hidden:
            text = text[: -len("   · hidden")]
        name, _sep, count = text.rpartition("   ")
        if not _sep:
            return text, "", hidden
        return name, count, hidden

    def paint(self, p, option, index):
        t = THEME
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRect(option.rect).adjusted(t.px(8), 1, -t.px(8), -1)
        divider = self._divider_after(index)
        if divider:
            r.setHeight(t.px(40) - 2)
        ink, dim, spot = row_look(p, r, option.state, self.view.hasFocus())
        kind = index.data(KIND_ROLE)
        name, count, hidden = self.split(index.data(Qt.DisplayRole) or "")
        x = r.left() + t.px(12)
        if kind == "child":
            x += t.px(6)
        icon = index.data(Qt.DecorationRole)
        icon_w, icon_h = t.px(icons.LIST_ICON_W), t.px(icons.LIST_ICON_H)
        if isinstance(icon, QIcon) and not icon.isNull():
            # The list icons have a spotlight version; folders and branches keep their own colors.
            mode = QIcon.Selected if spot and kind not in ("folder", "folder_open", "child") else QIcon.Normal
            icon.paint(p, QRect(x, r.center().y() - icon_h // 2, icon_w, icon_h), Qt.AlignCenter, mode)
        x += icon_w + t.px(10)
        count_font = t.font(9, QFont.Normal, "num")
        count_w = QFontMetrics(count_font).horizontalAdvance(count) if count else 0
        right = r.right() - t.px(12)
        font = t.font(10, QFont.DemiBold if kind in ("pinned", "folder", "folder_open") else QFont.Normal)
        font.setItalic(hidden)
        fm = QFontMetrics(font)
        p.setFont(font)
        p.setPen(dim if hidden else ink)
        room = right - x - count_w - t.px(10)
        p.drawText(QRect(x, r.top(), room, r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(name, Qt.ElideRight, room))
        if count:
            p.setFont(count_font)
            p.setPen(dim if spot else t.faint if not option.state & QStyle.State_Selected else dim)
            p.drawText(QRect(right - count_w, r.top(), count_w, r.height()), Qt.AlignRight | Qt.AlignVCenter, count)
        if divider:
            y = option.rect.bottom() - t.px(8)
            p.setPen(QPen(t.border, 1))
            p.drawLine(option.rect.left() + t.px(20), y, option.rect.right() - t.px(20), y)
        p.restore()


def list_panel(sort_button, body, title="", content=False):
    """A list with a slim header above it: its name in small capitals on the left, the sort button on the right."""
    panel = QWidget()
    column = QVBoxLayout(panel)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    header = QWidget(objectName="ListHeaderRow")
    header.setProperty("content", content)
    row = QHBoxLayout(header)
    row.setContentsMargins(THEME.px(20), THEME.px(10), THEME.px(10), THEME.px(6))
    panel.title = SectionLabel(title)
    row.addWidget(panel.title)
    row.addStretch()
    row.addWidget(sort_button)
    column.addWidget(header)
    column.addWidget(body, 1)
    return panel


class BigMenuIcons(QProxyStyle):
    """Menu icons sized for the fullscreen menus' TV-sized text."""

    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PM_SmallIconSize:
            return THEME.px(30)
        return super().pixelMetric(metric, option, widget)


class HistoryDelegate(QStyledItemDelegate):
    """Recent-search rows with a ✕ on the right that removes the entry."""

    @staticmethod
    def remove_rect(rect):
        side = rect.height()
        return QRect(rect.right() - side + 1, rect.top(), side, side)

    def paint(self, p, option, index):
        super().paint(p, option, index)
        r = self.remove_rect(option.rect)
        over = r.contains(self.parent().viewport().mapFromGlobal(QCursor.pos()))
        selected = bool(option.state & QStyle.State_Selected)
        ink = QColor("#ffffff") if selected else QColor(THEME.text if over else THEME.dim)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if over:
            halo = QColor(ink)
            halo.setAlpha(45)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            inset = r.height() * 0.2
            p.drawEllipse(QRectF(r).adjusted(inset, inset, -inset, -inset))
        pen = QPen(ink, max(1.4, THEME.scale * 1.6))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        c, a = QRectF(r).center(), r.height() * 0.13
        p.drawLine(QPointF(c.x() - a, c.y() - a), QPointF(c.x() + a, c.y() + a))
        p.drawLine(QPointF(c.x() - a, c.y() + a), QPointF(c.x() + a, c.y() - a))
        p.restore()


FOLDER_COLOR = QColor("#f2b84b")
FAVORITE_COLOR = QColor("#f5c518")
TAB_ICONS = {LIVE: "live", db.MOVIE: "movie", db.SERIES: "series"}
# The pinned entries at the top of the category list: label and icon.
PINNED_LOOK = {db.CONTINUE: ("Continue watching", "continue"), db.FAVORITES: ("Favorites", "star"),
               db.RECENT: ("Recently watched", "recent")}


def brand_pixmap(size):
    """The app's mark: a play button cut into a light tile, with a small cue light in the accent color."""
    k = 4
    pixmap = QPixmap(size * k, size * k)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * k / 24, size * k / 24)
    p.setPen(Qt.NoPen)
    p.setBrush(THEME.spot)
    p.drawRoundedRect(QRectF(0.5, 0.5, 23, 23), 6.5, 6.5)
    play = QPainterPath()
    play.moveTo(9.2, 7.0)
    play.lineTo(9.2, 17.0)
    play.lineTo(17.4, 12.0)
    play.closeSubpath()
    p.setBrush(THEME.spot_ink)
    p.setPen(QPen(THEME.spot_ink, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(play)
    p.setPen(Qt.NoPen)
    p.setBrush(THEME.bg)
    p.drawEllipse(QPointF(20.2, 3.8), 4.4, 4.4)
    p.setBrush(THEME.accent)
    p.drawEllipse(QPointF(20.2, 3.8), 2.9, 2.9)
    p.end()
    pixmap.setDevicePixelRatio(k)
    return pixmap


def pinned_icon(key):
    name = PINNED_LOOK[key][1] if key in PINNED_LOOK else "all"
    return icons.list_icon(name, FAVORITE_COLOR if key == db.FAVORITES else None)


def folder_icon(is_open):
    """An amber folder for a folder in the category list, in the icon column like every other row. The mark on it
    says whether it's open (⌄) or closed (›); clicking the folder opens or closes it."""
    return QIcon(_folder_pixmap(is_open, FOLDER_COLOR))


def _folder_pixmap(is_open, color):
    k = 4
    pixmap = QPixmap(icons.LIST_ICON_W * k, icons.LIST_ICON_H * k)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(k, k)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(0.5, 1.5, 8, 4), 1.2, 1.2)  # the tab
    p.setBrush(QColor(color).lighter(115) if is_open else color)
    p.drawRoundedRect(QRectF(0.5, 3.5, 19, 11.5), 1.8, 1.8)
    pen = QPen(QColor("#3a2a00"), 1.6)  # dark on amber, in every theme
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    if is_open:
        p.drawPolyline([QPointF(6.5, 7.5), QPointF(10, 11), QPointF(13.5, 7.5)])
    else:
        p.drawPolyline([QPointF(8.5, 5.8), QPointF(12, 9.3), QPointF(8.5, 12.8)])
    p.end()
    pixmap.setDevicePixelRatio(1)
    return pixmap


def branch_icon():
    """A tree branch under the folder icon, marking a category that sits in a folder."""
    k = 4
    pixmap = QPixmap(icons.LIST_ICON_W * k, icons.LIST_ICON_H * k)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(k, k)
    pen = QPen(THEME.outline, 1.2)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawPolyline([QPointF(6, 0), QPointF(6, 8), QPointF(17, 8)])
    p.end()
    return QIcon(pixmap)


def history_icon():
    """A small clock for the recent-searches dropdown, in the theme's dim text color."""
    size = 32
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(THEME.dim, 2.6))
    p.drawEllipse(4, 4, size - 8, size - 8)
    p.drawPolyline([QPoint(16, 9), QPoint(16, 16), QPoint(21, 19)])
    p.end()
    return QIcon(pixmap)


class EdgeHandle(QSplitterHandle):
    """A splitter handle: a hairline with a round knob on it, the way a before / after slider looks.
    ‹ › on the knob: drag to resize. Right of the category list the knob holds one chevron instead: click it to
    hide or show the list (the list can also be dragged shut, and then the lit knob is the way back)."""

    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self._press = None
        self._hover = False   # over the knob
        self._over = False    # anywhere over the handle
        self._dragging = False
        self.setCursor(Qt.SplitHCursor)

    def has_tab(self):
        s = self.splitter()
        i = s.indexOf(self)
        return i > 0 and s.widget(i - 1) is s.edge_widget

    def knob_rect(self):
        d = min(self.width() - 2, THEME.px(26))
        return QRectF((self.width() - d) / 2, (self.height() - d) / 2, d, d)

    def tab_rect(self):
        """Where a click toggles the category list: the knob and a little around it."""
        h = THEME.px(48)
        return QRect(0, (self.height() - h) // 2, self.width(), h)

    def _on_tab(self, pos):
        return self.has_tab() and self.tab_rect().contains(pos)

    def mousePressEvent(self, event):
        on = event.button() == Qt.LeftButton and self._on_tab(event.position().toPoint())
        self._press = event.globalPosition().toPoint() if on else None
        self._dragging = event.button() == Qt.LeftButton
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self._dragging = False
        self.update()
        press, self._press = self._press, None
        if press is not None and (event.globalPosition().toPoint() - press).manhattanLength() < 4:
            self.splitter().toggle_edge()  # a click, not a drag

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        hover = self._on_tab(event.position().toPoint())
        if hover != self._hover or not self._over:
            self._hover, self._over = hover, True
            self.setCursor(Qt.PointingHandCursor if hover else Qt.SplitHCursor)
            self.setToolTip(("Show" if self.splitter().edge_collapsed() else "Hide") + " the categories"
                            if hover else "Drag to resize")
            self.update()

    def leaveEvent(self, event):
        self._hover = self._over = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        t = THEME
        p = QPainter(self)
        p.fillRect(self.rect(), t.bg)
        p.setRenderHint(QPainter.Antialiasing)
        tab = self.has_tab()
        collapsed = tab and self.splitter().edge_collapsed()
        active = self._over or self._dragging
        lit = (self._hover if tab else active) or collapsed or self._dragging
        # The line: a hairline at rest, brighter while the handle is under the mouse.
        cx = self.width() / 2
        p.setPen(QPen(t.dim if active else t.border, 2 if active else 1))
        p.drawLine(QPointF(cx, 0), QPointF(cx, self.height()))
        knob = self.knob_rect()
        p.setPen(Qt.NoPen if lit else QPen(t.border, 1))
        p.setBrush(t.spot if lit else t.raise_)
        p.drawEllipse(knob)
        ink = QColor(t.spot_ink if lit else t.dim)
        p.setPen(QPen(ink, max(1.6, knob.width() * 0.085), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        c, u = knob.center(), knob.width() / 24  # drawn on a 24-unit grid, like an icon
        if tab:
            # One chevron, pointing where the list will go: › brings it back, ‹ tucks it away.
            sx = 2.5 * u if collapsed else -2.5 * u
            p.drawPolyline([QPointF(c.x() - sx, c.y() - 5 * u), QPointF(c.x() + sx, c.y()),
                            QPointF(c.x() - sx, c.y() + 5 * u)])
        else:
            for side in (-1, 1):  # ‹ ›
                tip, back = c.x() + side * 7.5 * u, c.x() + side * 3 * u
                p.drawPolyline([QPointF(back, c.y() - 4.5 * u), QPointF(tip, c.y()), QPointF(back, c.y() + 4.5 * u)])


class EdgeSplitter(QSplitter):
    """The main splitter: the handle right of edge_widget (the category list) gets a show / hide tab."""

    def __init__(self, orientation, edge_widget):
        super().__init__(orientation)
        self.edge_widget = edge_widget
        self._edge_width = 0  # its width before it was hidden
        self.splitterMoved.connect(lambda *_: [self.handle(i).update() for i in range(self.count())])

    def createHandle(self):
        return EdgeHandle(self.orientation(), self)

    def edge_handle_width(self):
        return THEME.px(28)

    def restoreState(self, state):
        # A saved state carries the handle width it was saved with (a thin one, from older versions): keep ours.
        ok = super().restoreState(state)
        self.setHandleWidth(self.edge_handle_width())
        return ok

    def edge_collapsed(self):
        i = self.indexOf(self.edge_widget)
        return i >= 0 and self.sizes()[i] == 0

    def toggle_edge(self):
        i = self.indexOf(self.edge_widget)
        sizes = self.sizes()
        if i < 0 or i + 1 >= len(sizes):
            return
        if sizes[i] > 0:
            self._edge_width = sizes[i]
            sizes[i + 1] += sizes[i]
            sizes[i] = 0
        else:
            width = max(self._edge_width, self.edge_widget.minimumWidth(), THEME.px(240))
            sizes[i] = width
            sizes[i + 1] = max(0, sizes[i + 1] - width)
        self.setSizes(sizes)
        for j in range(self.count()):
            self.handle(j).update()


class HintListView(QListView):
    """A list that says something useful when it's empty, instead of showing a blank panel."""

    def __init__(self, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.hint_icon, self.hint_title, self.hint_text = "", "", ""

    def set_hint(self, icon_name, title, text=""):
        if (icon_name, title, text) != (self.hint_icon, self.hint_title, self.hint_text):
            self.hint_icon, self.hint_title, self.hint_text = icon_name, title, text
            self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.model() is None or self.model().rowCount() or not self.hint_title:
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        r = self.viewport().rect().adjusted(32, 0, -32, 0)
        size = THEME.px(40)
        top = r.center().y() - THEME.px(80)
        if self.hint_icon:
            disc = QRectF(r.center().x() - size, top - size / 2, size * 2, size * 2)
            p.setPen(Qt.NoPen)
            p.setBrush(THEME.hover2)
            p.drawEllipse(disc)
            p.drawPixmap(int(disc.center().x() - size / 2), int(disc.center().y() - size / 2),
                         icons.pixmap(self.hint_icon, size, THEME.dim))
            top += size // 2 + THEME.px(8)
        title_font, text_font = THEME.font(13, QFont.DemiBold, "display"), THEME.font(10)
        y = top + size + THEME.px(16)
        p.setFont(title_font)
        p.setPen(THEME.text)
        title_h = QFontMetrics(title_font).height()
        p.drawText(QRect(r.left(), y, r.width(), title_h), Qt.AlignHCenter | Qt.AlignTop, self.hint_title)
        if self.hint_text:
            p.setFont(text_font)
            p.setPen(THEME.dim)
            p.drawText(QRect(r.left(), y + title_h + THEME.px(8), r.width(), THEME.px(120)),
                       Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.hint_text)


class PosterGrid(HintListView):
    """The poster grid: the columns share the width evenly, so there's no ragged gap at the right.
    A series card has a play button on its poster's corner (under the mouse, and on the picked card): a click on
    it carries on watching; a double-click on the card opens its episodes."""

    playRequested = Signal(object)  # the index whose play button was clicked

    def __init__(self, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.setMouseTracking(True)
        self._play_pressed = None

    def _play_at(self, pos):
        """The index whose play button is at pos, or None."""
        delegate = self.itemDelegate()
        index = self.indexAt(pos)
        if not index.isValid() or not hasattr(delegate, "play_rect"):
            return None
        row = index.data(ROW_ROLE)
        if delegate.has_play(row) and delegate.play_rect(self.visualRect(index)).contains(QPointF(pos)):
            return index
        return None

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        index = self._play_at(event.position().toPoint())
        xid = index.data(ROW_ROLE)["xid"] if index is not None else None
        delegate = self.itemDelegate()
        if getattr(delegate, "play_hover", None) != xid:
            delegate.play_hover = xid
            self.viewport().setCursor(Qt.PointingHandCursor if index is not None else Qt.ArrowCursor)
            self.viewport().update()

    def leaveEvent(self, event):
        delegate = self.itemDelegate()
        if getattr(delegate, "play_hover", None) is not None:
            delegate.play_hover = None
            self.viewport().setCursor(Qt.ArrowCursor)
            self.viewport().update()
        super().leaveEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.ToolTip:
            index = self._play_at(event.pos())
            if index is not None:
                note = field(index.data(ROW_ROLE), "note")
                QToolTip.showText(event.globalPos(), f"Play  ·  {note}" if note else "Play the first episode", self)
                return True
        return super().viewportEvent(event)

    def mousePressEvent(self, event):
        index = self._play_at(event.position().toPoint()) if event.button() == Qt.LeftButton else None
        self._play_pressed = index
        if index is not None:
            self.setCurrentIndex(index)  # the card it plays is picked too, without the drag a press would start
            self.setFocus()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        pressed, self._play_pressed = self._play_pressed, None
        if pressed is not None:
            if self._play_at(event.position().toPoint()) == pressed:
                self.playRequested.emit(pressed)  # a push button: it acts on release over the same button
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._play_at(event.position().toPoint()) is not None:
            return  # the first click already played: a quick second one neither plays again nor opens the series
        super().mouseDoubleClickEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_columns()

    def fit_columns(self):
        cell = THEME.cell
        # Room for the scroll bar is kept either way, so the columns don't change when it comes and goes.
        width = self.width() - 2 * self.frameWidth() - self.verticalScrollBar().sizeHint().width() - THEME.px(8)
        columns = max(1, width // cell.width())
        size = QSize(max(cell.width(), width // columns), cell.height())
        if size != self.gridSize():
            self.setGridSize(size)


class EpisodeList(HintListView):
    """The episodes: each row ends in a watched circle. A click on it marks the episode watched or not; it never
    plays (a double-click on it doesn't either)."""

    markRequested = Signal(object)  # the index whose circle was clicked

    def __init__(self, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.setMouseTracking(True)
        self._mark_pressed = None

    def _mark_at(self, pos):
        index = self.indexAt(pos)
        delegate = self.itemDelegate()
        if not index.isValid() or not hasattr(delegate, "mark_rect"):
            return None
        hit = delegate.mark_rect(self.visualRect(index)).adjusted(-THEME.px(6), -THEME.px(6), THEME.px(6),
                                                                  THEME.px(6))
        return index if hit.contains(QPointF(pos)) else None

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        index = self._mark_at(event.position().toPoint())
        xid = index.data(ROW_ROLE)["xid"] if index is not None else None
        delegate = self.itemDelegate()
        if getattr(delegate, "mark_hover", None) != xid:
            delegate.mark_hover = xid
            self.viewport().setCursor(Qt.PointingHandCursor if index is not None else Qt.ArrowCursor)
            self.viewport().update()

    def leaveEvent(self, event):
        delegate = self.itemDelegate()
        if getattr(delegate, "mark_hover", None) is not None:
            delegate.mark_hover = None
            self.viewport().setCursor(Qt.ArrowCursor)
            self.viewport().update()
        super().leaveEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.ToolTip:
            index = self._mark_at(event.pos())
            if index is not None:
                row = index.data(ROW_ROLE)
                watched = db.finished(row["position"] or 0, row["watched_duration"] or row["duration"])
                QToolTip.showText(event.globalPos(), "Mark as not watched" if watched else "Mark as watched", self)
                return True
        return super().viewportEvent(event)

    def mousePressEvent(self, event):
        index = self._mark_at(event.position().toPoint()) if event.button() == Qt.LeftButton else None
        self._mark_pressed = index
        if index is not None:
            self.setCurrentIndex(index)
            self.setFocus()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        pressed, self._mark_pressed = self._mark_pressed, None
        if pressed is not None:
            if self._mark_at(event.position().toPoint()) == pressed:
                self.markRequested.emit(pressed)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._mark_at(event.position().toPoint()) is not None:
            return  # quick clicks on the circle mark and unmark; they never start the episode
        super().mouseDoubleClickEvent(event)


class ChoiceCard(QPushButton):
    """A big choice on the welcome page: an icon, a name, a line on what it needs, and an arrow."""

    def __init__(self, icon_name, title, text, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.icon_name, self.title, self.text_ = icon_name, title, text
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)

    def sizeHint(self):
        return QSize(THEME.px(330), THEME.px(178))

    def minimumSizeHint(self):
        return QSize(THEME.px(250), THEME.px(178))

    def paintEvent(self, _event):
        t = THEME
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        over = self.underMouse()
        p.setPen(QPen(t.accent if self.hasFocus() else t.hover_outline if over else t.border, 2 if self.hasFocus() else 1))
        p.setBrush(t.hover2 if self.isDown() else t.hover if over else t.panel)
        p.drawRoundedRect(r, t.px(16), t.px(16))
        pad = t.px(22)
        disc = QRectF(r.left() + pad, r.top() + pad, t.px(40), t.px(40))
        p.setPen(Qt.NoPen)
        p.setBrush(t.spot if over else t.hover2)
        p.drawEllipse(disc)
        size = t.px(20)
        p.drawPixmap(int(disc.center().x() - size / 2), int(disc.center().y() - size / 2),
                     icons.pixmap(self.icon_name, size, t.spot_ink if over else t.text))
        y = disc.bottom() + t.px(16)
        title_font = t.font(13, QFont.DemiBold, "display")
        p.setFont(title_font)
        p.setPen(t.text)
        th = QFontMetrics(title_font).height()
        p.drawText(QRectF(r.left() + pad, y, r.width() - 2 * pad, th), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(t.font(9.5))
        p.setPen(t.dim)
        p.drawText(QRectF(r.left() + pad, y + th + t.px(4), r.width() - 2 * pad - t.px(30), r.bottom() - y - th),
                   Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, self.text_)
        arrow = icons.pixmap("chevron_right", t.px(18), t.text if over else t.dim)
        p.drawPixmap(int(r.right() - pad - t.px(14)), int(disc.center().y() - t.px(9)), arrow)


class WelcomePage(QWidget):
    """First run: what the app is, and the two ways to add a provider, each saying what it needs."""

    addRequested = Signal(str)  # "xtream" or "m3u"

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QHBoxLayout(self)
        outer.addStretch(1)
        column = QVBoxLayout()
        column.addStretch(2)
        column.setSpacing(THEME.px(10))
        self.mark = QLabel()
        brand = QHBoxLayout()
        brand.setSpacing(THEME.px(10))
        brand.addWidget(self.mark)
        brand.addWidget(QLabel(APP_NAME, objectName="Brand"))
        brand.addStretch()
        column.addLayout(brand)
        column.addSpacing(THEME.px(26))
        column.addWidget(QLabel("Add your TV provider", objectName="Hero"))
        lead = self.lead = QLabel(f"{APP_NAME} plays the subscription you already have: live channels with a TV guide "
                                  "and catch-up, movies and series. Pick how your provider gave you access.",
                                  objectName="Lead", wordWrap=True)
        column.addWidget(lead)
        column.addSpacing(THEME.px(22))
        cards = QHBoxLayout()
        cards.setSpacing(THEME.px(16))
        self.xtream = ChoiceCard("plus", "Xtream Codes account",
                                 "A server address, username and password. Movies, series and catch-up come with it.",
                                 clicked=lambda: self.addRequested.emit("xtream"))
        self.m3u = ChoiceCard("playlists", "M3U playlist",
                              "A playlist link or file, and a TV guide address if your provider gave you one.",
                              clicked=lambda: self.addRequested.emit("m3u"))
        for card in (self.xtream, self.m3u):
            cards.addWidget(card, 1)
        column.addLayout(cards)
        column.addSpacing(THEME.px(22))
        protected = f", encrypted for {system.secret_store_name()}" if vault.available() else ""
        note = self.note = QLabel(f"{APP_NAME} comes with no channels of its own. Your logins stay on this "
                                  f"computer{protected}.", objectName="Dim", wordWrap=True)
        column.addWidget(note)
        column.addStretch(3)
        self.column = QWidget()
        self.column.setLayout(column)
        self.column.setMaximumWidth(THEME.px(720))
        outer.addWidget(self.column, 3)
        outer.addStretch(1)
        self.apply_theme()

    def apply_theme(self):
        self.mark.setPixmap(brand_pixmap(THEME.px(30)))
        self.column.setMaximumWidth(THEME.px(720))
        for card in (self.xtream, self.m3u):
            card.update()


class IdlePanel(QWidget):
    """Stands in for the player while nothing plays. mpv only gets a picture to draw on once something plays,
    so this is a Qt widget in front of it rather than an mpv overlay."""

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#050505"))
        if self.width() >= 200 and self.height() >= 120:
            card = idle_card(self.width(), self.height())
            p.drawImage((self.width() - card.width()) // 2, (self.height() - card.height()) // 2, card)


def idle_card(width, height):
    """What the player shows while nothing plays: a line, and the keys that start something, as key caps."""
    scale = max(0.6, min(2.0, height / 540))
    image = QImage(int(560 * scale), int(150 * scale), QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    font = fonts.make("display", QFont.DemiBold)
    font.setPixelSize(int(24 * scale))
    p.setFont(font)
    p.setPen(QColor(236, 234, 229))
    p.drawText(QRect(0, 0, image.width(), int(40 * scale)), Qt.AlignCenter, "Nothing playing")
    hints = (("Enter", "play the channel"), ("Enter", "again for fullscreen"), ("Ctrl G", "TV guide"))
    key_font, text_font = fonts.make("num", QFont.DemiBold), fonts.make("ui")
    key_font.setPixelSize(int(13 * scale))
    text_font.setPixelSize(int(14 * scale))
    kfm, tfm = QFontMetrics(key_font), QFontMetrics(text_font)
    gap, pad = int(22 * scale), int(9 * scale)
    widths = [kfm.horizontalAdvance(k) + 2 * pad + int(8 * scale) + tfm.horizontalAdvance(t) for k, t in hints]
    x = (image.width() - sum(widths) - gap * (len(hints) - 1)) // 2
    y = int(70 * scale)
    cap_h = kfm.height() + int(8 * scale)
    for (key, text), w in zip(hints, widths):
        cap = QRectF(x, y, kfm.horizontalAdvance(key) + 2 * pad, cap_h)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        p.setBrush(QColor(255, 255, 255, 18))
        p.drawRoundedRect(cap, 6 * scale, 6 * scale)
        p.setFont(key_font)
        p.setPen(QColor(236, 234, 229))
        p.drawText(cap, Qt.AlignCenter, key)
        p.setFont(text_font)
        p.setPen(QColor(150, 146, 139))
        p.drawText(QRectF(cap.right() + 8 * scale, y, tfm.horizontalAdvance(text) + 4, cap_h),
                   Qt.AlignLeft | Qt.AlignVCenter, text)
        x += w + gap
    p.end()
    return image


# Background import

class Importer(QThread):
    progress = Signal(str)
    stage = Signal(int)   # a source's channels / movies / series were stored
    done = Signal(list)

    def __init__(self, jobs, keep_days, parent=None):
        """jobs: {source id: {parts}} (db.PARTS)."""
        super().__init__(parent)
        self.jobs = {sid: set(parts) for sid, parts in jobs.items()}
        self.keep_days = keep_days

    def run(self):
        conn = db.connect()
        messages = []
        try:
            for sid, parts in self.jobs.items():
                if self.isInterruptionRequested():
                    break
                try:
                    messages.append(sources.refresh_source(
                        conn, sid, self.progress.emit, lambda sid=sid: self.stage.emit(sid), self.keep_days,
                        self.isInterruptionRequested, parts))
                except Exception as e:
                    messages.append(f"Refresh failed: {e}")
        finally:
            conn.close()
        self.done.emit(messages)


class DayBar(QWidget):
    """Which day the schedule under the player shows:  ‹  Today · Mon 14 Dec  ›   Back to today.
    A picked program the archive still holds gets a Watch button here too."""

    changed = Signal()
    watchRequested = Signal()
    recordRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.day = 0  # calendar days from today
        self.first = self.last = 0
        row = QHBoxLayout(self)
        row.setContentsMargins(0, THEME.px(4), 0, THEME.px(4))
        row.setSpacing(THEME.px(4))
        self.earlier = QPushButton(objectName="IconButton", clicked=lambda: self.go(self.day - 1),
                                   toolTip="The day before")
        self.earlier.setAccessibleName("Earlier")
        self.label = QLabel(objectName="DayLabel", alignment=Qt.AlignCenter)
        self.later = QPushButton(objectName="IconButton", clicked=lambda: self.go(self.day + 1),
                                 toolTip="The day after")
        self.later.setAccessibleName("Later")
        self.today = QPushButton("Back to today", objectName="Ghost", clicked=lambda: self.go(0))
        self.title = SectionLabel("Schedule")
        row.addWidget(self.title)
        row.addSpacing(THEME.px(10))
        row.addWidget(self.earlier)
        row.addWidget(self.label)
        row.addWidget(self.later)
        row.addWidget(self.today)
        row.addStretch(1)
        self.watch = QPushButton(GAP + "Watch from start", objectName="TrackPill",
                                 clicked=lambda: self.watchRequested.emit())
        self.watch.setFocusPolicy(Qt.NoFocus)
        self.watch.hide()
        row.addWidget(self.watch)
        # Record the picked program (or download it from the archive): the same as right-click › Record.
        self.record = QPushButton(GAP + "Record", objectName="TrackPill", clicked=lambda: self.recordRequested.emit())
        self.record.setFocusPolicy(Qt.NoFocus)
        self.record.hide()
        row.addWidget(self.record)
        for button in (self.earlier, self.later, self.today):
            button.setFocusPolicy(Qt.NoFocus)  # the arrow keys stay on the channel list
        self.apply_theme()

    def apply_theme(self):
        for button, name in ((self.earlier, "chevron_left"), (self.later, "chevron_right")):
            button.setIcon(icons.icon(name, selected_color=None))
            button.setIconSize(icons.icon_size(16))
            button.setFixedSize(THEME.px(36), THEME.px(36))  # as tall as Watch and Record: the bar never grows
        self.watch.setIcon(icons.icon("catchup", selected_color=None))
        self.record.setIcon(icons.icon("record", RECORD_RED, selected_color=None))
        for button in (self.watch, self.record):
            button.setMinimumHeight(THEME.px(36))
        self.label.setMinimumWidth(THEME.px(150))

    def go(self, day):
        self.show_day(day)
        self.changed.emit()

    def show_day(self, day):
        self.day = day
        self._update()

    def set_range(self, first, last):
        """The stored days, from today: moves into them if the day shown has no guide for this channel."""
        self.first, self.last = min(first, 0), max(last, 0)
        self.day = max(self.first, min(self.day, self.last))
        self._update()

    def _update(self):
        start = day_bounds(self.day)[0]
        self.label.setText(f"{day_name(start)}  ·  {datetime.fromtimestamp(start):%a %d %b}"
                           if self.day in (-1, 0, 1) else f"{datetime.fromtimestamp(start):%A %d %b}")
        self.earlier.setEnabled(self.day > self.first)
        self.later.setEnabled(self.day < self.last)
        self.today.setEnabled(self.day != 0)
        self.today.setVisible(self.day != 0)


class LogoTile(QWidget):
    """A channel logo on its plate, kept up to date as logos arrive."""

    def __init__(self, logos, parent=None):
        super().__init__(parent)
        self.logos, self.url, self.name = logos, "", ""
        logos.changed.connect(self.update)
        self.apply_theme()

    def apply_theme(self):
        self.setFixedSize(THEME.px(66), THEME.px(42))

    def set_channel(self, url, name):
        self.url, self.name = url or "", name or ""
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        paint_logo(p, self.rect(), self.logos.get(self.url) if self.url else None, self.name)


class WhenBar(QWidget):
    """When a program airs:  18:30 ━━━━━━━━━━━━━━────────── 20:30    57 min left
    (no bar for one that isn't on: "Tomorrow  ·  20:30 – 21:30")."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.start = self.stop = 0
        self.day_text = ""
        self.setMinimumWidth(THEME.px(200))

    def set_times(self, start, stop, day_text=""):
        self.start, self.stop, self.day_text = start, stop, day_text
        self.updateGeometry()
        self.update()

    def clear(self):
        self.set_times(0, 0)

    def sizeHint(self):
        return QSize(THEME.px(300), QFontMetrics(THEME.font(10, QFont.Normal, "num")).height() + THEME.px(6))

    def minimumSizeHint(self):
        return QSize(THEME.px(200), self.sizeHint().height())

    def paintEvent(self, _event):
        if not self.stop:
            return
        t = THEME
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = t.font(10, QFont.Normal, "num")
        fm = QFontMetrics(font)
        p.setFont(font)
        now = time.time()
        h = self.height()
        if self.start <= now < self.stop and not self.day_text:
            a, b, left = hhmm(self.start), hhmm(self.stop), minutes_left(self.stop, now) + " left"
            aw, bw, lw = fm.horizontalAdvance(a), fm.horizontalAdvance(b), fm.horizontalAdvance(left)
            p.setPen(t.text)
            p.drawText(QRect(0, 0, aw, h), Qt.AlignLeft | Qt.AlignVCenter, a)
            right = self.width() - lw - t.px(18)
            bar = QRectF(aw + t.px(12), h / 2 - t.px(1.5), max(20, right - bw - aw - t.px(24)), t.px(3))
            paint_progress(p, bar, (now - self.start) / max(1, self.stop - self.start), t.accent)
            p.drawText(QRect(int(bar.right()) + t.px(12), 0, bw, h), Qt.AlignLeft | Qt.AlignVCenter, b)
            p.setPen(t.dim)
            p.drawText(QRect(self.width() - lw, 0, lw, h), Qt.AlignRight | Qt.AlignVCenter, left)
        else:
            text = f"{hhmm(self.start)} – {hhmm(self.stop)}"
            if self.day_text:
                text = f"{self.day_text}   {text}"
            p.setPen(t.dim)
            p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, text)


MARK_ROLE = Qt.UserRole + 1  # a schedule row's mark: "catchup" (in the archive), "bell" (a reminder) or ""


class ScheduleDelegate(QStyledItemDelegate):
    """A program in the day's schedule:   18:30   NOW   Tennis Masters Final
    The mark column after the time says what a program offers: ⟲ in the archive, 🔔 a reminder is set. The row
    picked (the open one) grows downwards to show its times, its description and what a double-click does; it
    grows down, never up, so the row stays under the mouse for the second click."""

    DESC_LINES = 4

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.open_start = None  # the start of the open program
        self.closing = set()     # rows open before it, which close once a double-click can no longer land

    def set_open(self, start):
        if start == self.open_start:
            return
        if self.open_start is not None:
            self.closing.add(self.open_start)
        self.closing.discard(start)
        self.open_start = start
        self.view.doItemsLayout()

    def close_rest(self):
        if self.closing:
            self.closing.clear()
            self.view.doItemsLayout()

    def reset(self):
        self.open_start = None
        self.closing.clear()

    def _layout(self):
        t = THEME
        lfm = QFontMetrics(t.label_font(7))
        chip_w = lfm.horizontalAdvance("NOW") + t.px(12)
        x = t.px(16)
        time_w = t.px(62)
        mark_x = x + time_w + t.px(6)
        title_x = mark_x + max(chip_w, t.px(16)) + t.px(12)
        return x, time_w, mark_x, title_x, chip_w

    @staticmethod
    def hint(prog, mark, now=None):
        """What a double-click on this program does."""
        now = time.time() if now is None else now
        if prog["stop"] <= now:
            return "Double-click to watch from the start" if mark == "catchup" else "Not in the provider's archive"
        if prog["start"] > now:
            return "Reminder set  ·  double-click to cancel it" if mark == "bell" else "Double-click for a reminder"
        return "Double-click to watch"

    def _is_open(self, prog):
        return (prog["start"] == self.open_start or prog["start"] in self.closing) and not (
            prog["start"] <= time.time() < prog["stop"])  # what's on now is described above the schedule

    @staticmethod
    def wrap(text, font, width, max_lines):
        """text broken into at most max_lines lines of width, the last one cut short with … when it runs on."""
        layout = QTextLayout(text, font)
        layout.beginLayout()
        lines = []
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            lines.append(text[line.textStart():line.textStart() + line.textLength()])
        layout.endLayout()
        if len(lines) > max_lines:
            rest = " ".join(lines[max_lines - 1:]).strip()
            lines = lines[:max_lines - 1] + [QFontMetrics(font).elidedText(rest + " …", Qt.ElideRight, width)]
        return [l.strip() for l in lines]

    def _extra(self, prog, width):
        """The open row's lines under the title: (meta, description lines, their height, the extra height)."""
        t = THEME
        meta = f"{hhmm(prog['start'])} – {hhmm(prog['stop'])}   ·   {minutes_left(prog['stop'], prog['start'])}"
        desc = " ".join((prog["descr"] or "").split())
        lines = self.wrap(desc, t.font(9.5), max(40, width), self.DESC_LINES) if desc else []
        desc_h = len(lines) * QFontMetrics(t.font(9.5)).lineSpacing() + (t.px(6) if lines else 0)
        meta_h = QFontMetrics(t.font(9, QFont.Normal, "num")).height() + t.px(4)
        hint_h = QFontMetrics(t.font(9, QFont.DemiBold)).height() + t.px(4)
        return meta, lines, desc_h, meta_h + desc_h + hint_h + t.px(12)

    def sizeHint(self, option, index):
        prog = index.data(Qt.UserRole)
        height = THEME.px(40)
        if prog and self._is_open(prog):
            width = self.view.viewport().width() - self._layout()[3] - THEME.px(20)
            height += self._extra(prog, width)[3]
        return QSize(0, height)

    def paint(self, p, option, index):
        prog = index.data(Qt.UserRole)
        if not prog:
            return
        t = THEME
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRect(option.rect).adjusted(0, 1, -t.px(4), -1)
        ink, dim, spot = row_look(p, r, option.state, False, t.px(8))
        now = time.time()
        airing = prog["start"] <= now < prog["stop"]
        past = prog["stop"] <= now
        mark = index.data(MARK_ROLE) or ""
        selected = bool(option.state & QStyle.State_Selected)
        x, time_w, mark_x, title_x, chip_w = self._layout()
        x += r.left()
        line = QRect(r.left(), r.top(), r.width(), t.px(40) - 2)
        p.setFont(t.font(10, QFont.DemiBold if airing else QFont.Normal, "num"))
        p.setPen(t.accent_text if airing else t.faint if past and mark != "catchup" and not selected else dim)
        p.drawText(QRect(x, line.top(), time_w, line.height()), Qt.AlignLeft | Qt.AlignVCenter, hhmm(prog["start"]))
        cy = line.center().y()
        if airing:
            label = t.label_font(7)
            lfm = QFontMetrics(label)
            chip = QRectF(r.left() + mark_x, cy - (lfm.height() + t.px(2)) / 2, chip_w, lfm.height() + t.px(2))
            p.setPen(Qt.NoPen)
            p.setBrush(t.accent)
            p.drawRoundedRect(chip, t.px(4), t.px(4))
            p.setPen(t.on_accent)
            p.setFont(label)
            p.drawText(chip, Qt.AlignCenter, "NOW")
        elif mark:
            size = t.px(16)
            color = t.accent if mark == "bell" else ink if selected else t.text
            p.drawPixmap(r.left() + mark_x, cy - size // 2, icons.pixmap(mark, size, color))
        tx = r.left() + title_x
        right = r.right() - t.px(12)
        font = t.font(10, QFont.DemiBold if airing or self._is_open(prog) else QFont.Normal)
        p.setFont(font)
        # A program that has gone stays readable while the archive holds it, and fades when it doesn't.
        p.setPen(ink if selected or not past else dim if mark == "catchup" else t.faint)
        p.drawText(QRect(tx, line.top(), right - tx, line.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(font).elidedText(prog["title"] or "No title", Qt.ElideRight, right - tx))
        if self._is_open(prog):
            width = right - tx - t.px(8)
            meta, lines, desc_h, _ = self._extra(prog, width)
            y = line.bottom() - t.px(6)
            meta_font = t.font(9, QFont.Normal, "num")
            p.setFont(meta_font)
            p.setPen(dim)
            mh = QFontMetrics(meta_font).height()
            p.drawText(QRect(tx, y, width, mh), Qt.AlignLeft | Qt.AlignVCenter, meta)
            y += mh + t.px(4)
            if lines:
                desc_font = t.font(9.5)
                step = QFontMetrics(desc_font).lineSpacing()
                p.setFont(desc_font)
                p.setPen(dim)
                y += t.px(2)
                for text in lines:
                    p.drawText(QRect(tx, y, width, step), Qt.AlignLeft | Qt.AlignVCenter, text)
                    y += step
                y += t.px(4)
            hint_font = t.font(9, QFont.DemiBold)
            p.setFont(hint_font)
            p.setPen(t.accent_text if mark == "catchup" or prog["start"] > now else dim)
            p.drawText(QRect(tx, y, width, QFontMetrics(hint_font).height()), Qt.AlignLeft | Qt.AlignVCenter,
                       self.hint(prog, mark, now))
        p.restore()


class ReminderToast(QWidget):
    """A small window in the corner of the screen when a program with a reminder is about to start. It stays on
    top of a fullscreen player and doesn't take the keyboard away from it."""

    watchRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("Toast")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        self.heading = QLabel("Reminder", objectName="NowTitle")
        self.bell = QLabel()
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(self.bell)
        self.text = QLabel(objectName="Title", textFormat=Qt.PlainText, wordWrap=True)
        self.detail = QLabel(objectName="Dim", textFormat=Qt.PlainText, wordWrap=True)
        head.addWidget(self.heading, 1)
        layout.addLayout(head)
        for w in (self.text, self.detail):
            layout.addWidget(w)
        row = QHBoxLayout()
        row.addStretch()
        self.watch = QPushButton(GAP + "Watch  (W)", objectName="TrackPill", clicked=self._watch)
        self.watch.setIcon(icons.icon("play", selected_color=None))
        row.addWidget(self.watch)
        row.addWidget(QPushButton("Dismiss", clicked=self.hide))
        layout.addLayout(row)
        self.setMinimumWidth(THEME.px(380))
        self.timer = QTimer(self, singleShot=True, interval=REMINDER_SHOW_MS, timeout=self.hide)

    def _watch(self):
        self.hide()
        self.watchRequested.emit()

    def show_reminder(self, title, detail, area):
        self.setStyleSheet(f"#Toast {{ border: 2px solid {THEME.colors['accent']}; }}")
        self.bell.setPixmap(icons.pixmap("bell", THEME.px(20), THEME.accent))
        self.text.setText(title)
        self.detail.setText(detail)
        self.adjustSize()
        self.move(area.right() - self.width() - 28, area.bottom() - self.height() - 28)
        self.show()
        self.raise_()
        self.timer.start()


def account_text(raw):
    """An Xtream account's state for the Playlists list: "expires 12 Mar 2027 · 1/2 connections"."""
    try:
        a = json.loads(raw) if raw else {}
    except ValueError:
        return ""
    parts = []
    status = str(a.get("status") or "")
    if status and status.lower() != "active":
        parts.append(status)
    if a.get("trial"):
        parts.append("trial")
    expires = a.get("expires") or 0
    if expires:
        days = (expires - time.time()) / 86400
        when = date_text(expires, "%d %b %Y", "an unknown date")
        parts.append(f"expired {when}" if days < 0 else f"expires {when}" + (
            f" ({int(days)} day{'s' * (int(days) != 1)} left)" if days < 30 else ""))
    if a.get("max_connections"):
        parts.append(f"{a.get('active_connections', 0)}/{a['max_connections']} connections in use")
    return " · ".join(parts)


def expiry_warning(source):
    """A warning when an Xtream account runs out within a week, else ""."""
    try:
        expires = (json.loads(source.get("account") or "{}") or {}).get("expires") or 0
    except ValueError:
        return ""
    days = (expires - time.time()) / 86400 if expires else None
    if days is None or days > 7:
        return ""
    if days < 0:
        return f"{source['name']}: the account has expired"
    return f"{source['name']}: the account expires in {max(1, round(days))} day{'s' * (round(days) > 1)}"


# Dialogs

class RecordTimeDialog(QDialog):
    """How long to record a channel that has no guide: hours (0-12) and minutes. Minutes go to 59, or to 60 when
    the hours are 0, so a full hour can also be typed as 0:60."""

    MAX_HOURS = 12

    def __init__(self, channel_name, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Record for")
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        # The channel's name comes from the provider: plain text, so markup in it shows as written.
        self.question = QLabel(f"How long should StreamPilot record {channel_name}? It starts now.", wordWrap=True,
                               textFormat=Qt.PlainText)
        layout.addWidget(self.question)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.hours = QSpinBox(minimum=0, maximum=self.MAX_HOURS, value=1, suffix="  h")
        self.mins = QSpinBox(minimum=0, maximum=59, value=0, suffix="  min")
        self.steppers = []
        for i, box in enumerate((self.hours, self.mins)):
            # Big − and + buttons instead of the spin box's own small arrows, which hardly show in the dark themes.
            # (Hidden through the style sheet: with NoButtons the style sheet also hides the number.)
            box.setStyleSheet("QSpinBox { padding: 6px 4px; }"
                              " QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }")
            box.setMinimumSize(THEME.px(96), THEME.px(40))
            box.setAlignment(Qt.AlignCenter)
            minus, plus = (QPushButton(text, objectName="Stepper") for text in ("−", "+"))
            for button, step in ((minus, -1), (plus, 1)):
                button.setFixedSize(THEME.px(40), THEME.px(40))
                button.setFocusPolicy(Qt.NoFocus)
                button.setAutoRepeat(True)  # hold to keep counting
                button.setStyleSheet(f"font-size: {THEME.px(20)}px; font-weight: 700;")
                button.clicked.connect(lambda _=False, b=box, d=step: b.stepBy(d))
                self.steppers.append(button)
            if i:
                row.addSpacing(THEME.px(18))
            row.addWidget(minus)
            row.addWidget(box)
            row.addWidget(plus)
        row.addStretch()
        layout.addLayout(row)
        self.ends = QLabel(objectName="Dim")
        layout.addWidget(self.ends)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = buttons.button(QDialogButtonBox.Ok)
        self.ok.setText("Record")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.hours.valueChanged.connect(self._update)
        self.mins.valueChanged.connect(self._update)
        self._update()
        self.hours.setFocus()
        self.hours.selectAll()

    def _update(self):
        self.mins.setMaximum(60 if self.hours.value() == 0 else 59)
        total = self.minutes()
        self.ok.setEnabled(total > 0)
        end = datetime.now().timestamp() + total * 60
        self.ends.setText(f"Records until {hhmm(end)} ({total // 60}:{total % 60:02d})" if total
                          else "Choose a time longer than 0 minutes.")

    def minutes(self):
        return self.hours.value() * 60 + self.mins.value()


def eye_button():
    """The eye next to a password box: click to see what's typed, again to hide it."""
    eye = QToolButton(checkable=True, objectName="ShowPassword")
    eye.setIconSize(QSize(THEME.px(20), THEME.px(20)))
    eye.setFixedSize(THEME.px(40), THEME.px(34))
    eye.setCursor(Qt.PointingHandCursor)
    eye.setFocusPolicy(Qt.NoFocus)  # Tab goes from box to box
    set_eye(eye, False)
    return eye


def set_eye(eye, shown):
    eye.setIcon(icons.icon("eye_off" if shown else "eye", selected_color=None))
    eye.setToolTip("Hide the password" if shown else "Show the password")


class BackupPasswordDialog(QDialog):
    """The password that protects a backup's logins: typed twice when saving, once when restoring."""

    def __init__(self, parent, saving, error=""):
        super().__init__(parent)
        self.saving = saving
        self.setWindowTitle("Back up" if saving else "Restore")
        self.setMinimumWidth(THEME.px(460))
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(QLabel(
            "Choose a password for this backup. It encrypts your logins and addresses in the file, and you'll need "
            f"it to restore. At least {backup.MIN_PASSWORD} characters." if saving
            else "Enter the password this backup was saved with.", wordWrap=True))
        form = QFormLayout()
        self.password = QLineEdit(echoMode=QLineEdit.Password)
        self.again = QLineEdit(echoMode=QLineEdit.Password)
        # The eye next to each box shows what's typed (in both boxes), and hides it again.
        self.eyes = []
        for label, box in (("Password", self.password), ("Again", self.again)):
            if box is self.again and not saving:
                continue
            row = QHBoxLayout()
            row.setSpacing(6)
            eye = eye_button()
            box.setMinimumHeight(eye.height())
            eye.toggled.connect(self._set_shown)
            row.addWidget(box, 1)
            row.addWidget(eye)
            form.addRow(label, row)
            self.eyes.append(eye)
        layout.addLayout(form)
        self.error = QLabel(error, objectName="Dim", wordWrap=True)
        self.error.setStyleSheet("color: #e5484d;")
        self.error.setVisible(bool(error))
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Back up" if saving else "Restore")
        buttons.accepted.connect(self._check)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.password.setFocus()

    def _set_shown(self, shown):
        for box in (self.password, self.again):
            box.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)
        for eye in self.eyes:  # both eyes stay in step
            eye.blockSignals(True)
            eye.setChecked(shown)
            eye.blockSignals(False)
            set_eye(eye, shown)

    def _check(self):
        text = self.password.text()
        problem = ""
        if self.saving and len(text) < backup.MIN_PASSWORD:
            problem = f"Use at least {backup.MIN_PASSWORD} characters."
        elif self.saving and text != self.again.text():
            problem = "The two passwords don't match."
        elif not text:
            problem = "Enter the password."
        if problem:
            self.error.setText(problem)
            self.error.show()
            return
        self.accept()


class SourceForm(QDialog):
    """Add a playlist or account, or edit one: `saved` is its row, and the form starts with its values."""

    def __init__(self, kind, parent=None, saved=None):
        super().__init__(parent)
        self.kind = kind
        what = "Xtream Codes account" if kind == "xtream" else "M3U playlist"
        self.setWindowTitle(f"Edit {what}" if saved else f"Add {what}")
        self.setMinimumWidth(560)
        form = QFormLayout(self)
        self.name = QLineEdit(placeholderText="My provider")
        form.addRow("Name", self.name)
        if kind == "xtream":
            self.url = QLineEdit(placeholderText="http://server:port")
            self.username = QLineEdit()
            self.password = QLineEdit(echoMode=QLineEdit.Password)
            show = eye_button()
            self.password.setMinimumHeight(show.height())
            show.toggled.connect(lambda on: (self.password.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password),
                                             set_eye(show, on)))
            secret = QHBoxLayout()
            secret.setSpacing(6)
            secret.addWidget(self.password)
            secret.addWidget(show)
            form.addRow("Server", self.url)
            form.addRow("Username", self.username)
            form.addRow("Password", secret)
        else:
            self.url = QLineEdit(placeholderText="https://…/playlist.m3u or a local file")
            browse = QPushButton("Browse…", clicked=self._browse)
            row = QHBoxLayout()
            row.addWidget(self.url)
            row.addWidget(browse)
            form.addRow("Playlist", row)
        self.epg = QLineEdit(placeholderText="Optional — detected automatically when possible")
        self.user_agent = QLineEdit(placeholderText="Optional")
        form.addRow("TV guide (XMLTV)", self.epg)
        form.addRow("User agent", self.user_agent)
        if saved:
            self.name.setText(saved["name"])
            self.url.setText(saved["url"])
            self.epg.setText(saved["epg_url"])
            self.user_agent.setText(saved["user_agent"])
            if kind == "xtream":
                self.username.setText(saved["username"])
                self.password.setText(saved["password"])
            note = QLabel("Changing the address, login, guide or user agent loads the playlist again.",
                          objectName="Dim", wordWrap=True)
            form.addRow(note)
        buttons = QDialogButtonBox((QDialogButtonBox.Save if saved else QDialogButtonBox.Ok) | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose playlist", "", "Playlists (*.m3u *.m3u8);;All files (*)")
        if path:
            self.url.setText(path)

    def _accept(self):
        missing = not self.url.text().strip()
        if self.kind == "xtream":
            missing = missing or not self.username.text().strip() or not self.password.text()
        if missing:
            QMessageBox.warning(self, APP_NAME, "Please fill in the required fields.")
            return
        self.accept()

    def values(self):
        return dict(
            name=self.name.text().strip() or ("Xtream" if self.kind == "xtream" else "Playlist"),
            kind=self.kind,
            url=self.url.text().strip(),
            username=self.username.text().strip() if self.kind == "xtream" else "",
            password=self.password.text() if self.kind == "xtream" else "",
            epg_url=self.epg.text().strip(),
            user_agent=self.user_agent.text().strip(),
        )


CARD_ROLE = Qt.UserRole + 1


class SourceCardDelegate(QStyledItemDelegate):
    """A playlist in the Playlists dialog: its name and kind, what it holds, and the account's state."""

    def sizeHint(self, option, index):
        lines = 3 if index.data(CARD_ROLE).get("account") else 2
        return QSize(0, THEME.px(28 + 22 * lines))

    def paint(self, p, option, index):
        card = index.data(CARD_ROLE)
        t = THEME
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect.adjusted(4, 4, -4, -4))
        selected = bool(option.state & QStyle.State_Selected)
        p.setPen(QPen(t.accent, 2) if selected else QPen(t.border, 1))
        p.setBrush(t.hover if selected or option.state & QStyle.State_MouseOver else t.input)
        p.drawRoundedRect(r, 10, 10)
        badge = THEME.px(40)
        circle = QRectF(r.left() + 14, r.top() + 14, badge, badge)
        p.setPen(Qt.NoPen)
        p.setBrush(t.selected)
        p.drawEllipse(circle)
        glyph = THEME.px(22)
        p.drawPixmap(int(circle.center().x() - glyph / 2), int(circle.center().y() - glyph / 2),
                     icons.pixmap("live" if card["kind"] == "xtream" else "playlists", glyph, t.accent))
        x = int(circle.right() + 14)
        y = int(r.top() + 12)
        width = int(r.right() - x - 14)
        name_font, small = t.font(11, QFont.DemiBold), t.font(9)
        line_h = THEME.px(22)
        p.setFont(name_font)
        p.setPen(t.text)
        name_w = min(QFontMetrics(name_font).horizontalAdvance(card["name"]), width - THEME.px(90))
        p.drawText(QRect(x, y, name_w, line_h), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(name_font).elidedText(card["name"], Qt.ElideRight, name_w))
        kind = "Xtream Codes" if card["kind"] == "xtream" else "M3U"
        p.setFont(t.font(7.5, QFont.Bold))
        kind_w = QFontMetrics(p.font()).horizontalAdvance(kind) + 14
        pill = QRectF(x + name_w + 10, y + 3, kind_w, line_h - 6)
        p.setPen(QPen(t.outline, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        p.setPen(t.dim)
        p.drawText(pill, Qt.AlignCenter, kind)
        p.setFont(small)
        for i, (text, color) in enumerate(((card["counts"], t.text), (card["account"], card["account_color"]))):
            if text:
                p.setPen(color)
                p.drawText(QRect(x, y + line_h * (i + 1), width, line_h), Qt.AlignLeft | Qt.AlignVCenter,
                           QFontMetrics(small).elidedText(text, Qt.ElideRight, width))
        p.restore()


class SourcesDialog(QDialog):
    updateRequested = Signal(int)  # everything in this playlist, now
    added = Signal(int)
    edited = Signal(int, bool)  # source id, whether it needs loading again
    removed = Signal(int)

    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.lib = library
        self.setWindowTitle("Playlists")
        self.setMinimumHeight(THEME.px(440))  # the width follows the buttons, so none is ever cut off
        self.resize(THEME.px(900), THEME.px(520))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(THEME.px(20), THEME.px(18), THEME.px(20), THEME.px(18))
        layout.setSpacing(THEME.px(12))
        layout.addWidget(QLabel("Your playlists and provider accounts", objectName="Title"))
        self.empty = QLabel("Nothing here yet. Add an Xtream Codes account (server, username and password from your "
                            "provider) or an M3U playlist (a web address or a file).", objectName="Dim",
                            wordWrap=True)
        layout.addWidget(self.empty)
        self.list = QListWidget(objectName="Cards")
        self.list.setItemDelegate(SourceCardDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setStyleSheet("QListWidget#Cards { background: transparent; }")
        self.list.itemDoubleClicked.connect(lambda _item: self._edit())
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        add_xtream = QPushButton(GAP + "Add Xtream Codes…", objectName="Primary", clicked=lambda: self._add("xtream"))
        add_xtream.setIcon(icons.icon("plus", THEME.spot_ink, selected_color=None))
        add_m3u = QPushButton(GAP + "Add M3U playlist…", clicked=lambda: self._add("m3u"))
        add_m3u.setIcon(icons.icon("playlists", selected_color=None))
        row.addWidget(add_xtream)
        row.addWidget(add_m3u)
        row.addStretch()
        self.edit_button = QPushButton("Edit…", clicked=self._edit)
        self.remove_button = QPushButton("Remove", clicked=self._remove)
        self.update_now = QPushButton(GAP + "Update now", clicked=self._update_now)
        self.update_now.setIcon(icons.icon("refresh", selected_color=None))
        self.update_now.setToolTip("Download this playlist's channels, TV guide, movies and series again now")
        row.addWidget(self.update_now)
        row.addWidget(self.edit_button)
        row.addWidget(self.remove_button)
        row.addWidget(QPushButton("Close", clicked=self.accept))
        layout.addLayout(row)
        self._reload()

    def _reload(self):
        self.list.clear()
        for s in self.lib.sources():
            updated = datetime.fromtimestamp(s["updated_at"]).strftime("%d %b %H:%M") if s["updated_at"] else "never"
            counts = [f"{self.lib.channel_count(s['id']):,} channels"]
            for kind, label in ((db.MOVIE, "movies"), (db.SERIES, "series")):
                n = self.lib.vod_count(s["id"], kind)
                if n:
                    counts.append(f"{n:,} {label}")
            account = account_text(s.get("account"))
            warning = expiry_warning(s)
            item = QListWidgetItem(s["name"])
            item.setData(Qt.UserRole, s["id"])
            item.setData(CARD_ROLE, {
                "name": s["name"], "kind": s["kind"], "counts": f"{', '.join(counts)}   ·   updated {updated}",
                "account": account, "account_color": QColor("#f59e0b") if warning else THEME.dim})
            item.setToolTip(rich_safe(warning or account))  # the playlist's name can come from a backup file
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        has = self.list.count() > 0
        self.edit_button.setEnabled(has)
        self.remove_button.setEnabled(has)
        self.update_now.setEnabled(has)
        self.empty.setVisible(not has)

    def _edit(self):
        item = self.list.currentItem()
        if item is None:
            return
        sid = item.data(Qt.UserRole)
        saved = self.lib.source(sid)
        form = SourceForm(saved["kind"], self, saved)
        if form.exec() == QDialog.Accepted:
            changed = self.lib.update_source(sid, **form.values())
            self._reload()
            self.list.setCurrentRow(next(i for i in range(self.list.count())
                                         if self.list.item(i).data(Qt.UserRole) == sid))
            self.edited.emit(sid, changed)

    def _add(self, kind):
        form = SourceForm(kind, self)
        if form.exec() == QDialog.Accepted:
            sid = self.lib.add_source(**form.values())
            self._reload()
            self.added.emit(sid)

    def _update_now(self):
        item = self.list.currentItem()
        if item is not None:
            self.updateRequested.emit(item.data(Qt.UserRole))
            self.update_now.setText(GAP + "Updating…")

    def _remove(self):
        item = self.list.currentItem()
        if item and QMessageBox.question(
                self, APP_NAME, rich_safe(f"Remove “{item.text()}”?\n\nIts channels, guide, favorites, folders and "
                                          "watch history on this PC go with it.")) == QMessageBox.Yes:
            sid = item.data(Qt.UserRole)
            self.lib.remove_source(sid)
            self._reload()
            self.removed.emit(sid)


# Main window

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry().size() * 0.95 if screen is not None else DEFAULT_WINDOW
        self.resize(DEFAULT_WINDOW.boundedTo(area))
        self.setFocusPolicy(Qt.StrongFocus)
        self.lib = db.Library()
        # Native format (registry) normally; tests can redirect it with QSettings.setDefaultFormat. The portable copy
        # keeps its settings in its own data folder, so nothing is left on the PC.
        if system.portable_dir() is not None:
            self.settings = QSettings(str(system.data_dir() / "settings.ini"), QSettings.IniFormat)
        else:
            self.settings = QSettings(QSettings.defaultFormat(), QSettings.UserScope, APP_NAME, APP_NAME)
        self.prefs = load_prefs(self.settings)
        self.sorts = {}  # tab -> {"items": ITEM_SORTS key, "groups": db.GROUP_SORTS key}
        for tab, _label in TABS:
            items = self.settings.value(f"sort/{tab}/items", "")
            groups = self.settings.value(f"sort/{tab}/groups", "")
            self.sorts[tab] = {"items": items if items in ITEM_SORTS[tab] else next(iter(ITEM_SORTS[tab])),
                               "groups": groups if groups in db.GROUP_SORTS else "default"}
        self.lib.show_hidden = str(self.settings.value("categories/show_hidden", False)).lower() in ("true", "1")
        self._group_names = []  # every category of the shown tab (hidden ones too), in the shown order
        THEME.apply(self.prefs["theme"], self.prefs["accent"], self.prefs["text_size"],
                    self.prefs["poster"], self.prefs["density"])
        self.logos = LogoCache(self)
        self.posters = LogoCache(self, THEME.poster, "poster-cache", max_pixmaps=200)  # ~27 MB; the disk keeps all
        self.source_id = None
        self.tab = LIVE
        self.groups = {LIVE: db.ALL, db.MOVIE: db.ALL, db.SERIES: db.ALL}
        self.vod_keep = {db.MOVIE: None, db.SERIES: None}
        self.series = None          # vod row whose episodes are open
        self.season = None
        self.playing = None         # dict with "kind": live / movie / episode
        self.play_list, self.play_index = [], 0
        self.play_source = None
        self.previous = None
        self.closing = False
        self._recordable = None  # the program picked in the info panel, for its Record button
        self._recording_kinds = {}  # recording id -> kind, for the ones running (downloads queue one at a time)
        self._restored = False  # a backup was restored: the app restarts without saving over its settings
        self.settings_dialog = None  # while open: told when a cleared guide has reloaded
        self.info_row = None         # the channel shown under the player
        self.picked = False          # a program was picked there, so the minute timer leaves the panel alone
        self.picked_programme = None  # the picked program when the archive holds it
        self.fullscreen = False
        self.importer = None
        self.queued_refresh = {}   # {source id: {parts}} asked for while an update was running
        self.digits = ""
        self._resume_ticks = 0
        self.searching = False      # the Search view is showing (self.tab stays the tab underneath)
        self._before_search = None  # (middle page, series, season) to go back to
        self._vol_drag = False      # dragging the banner's volume slider
        self._click_paused = 0.0    # when a click on the fullscreen picture last paused / resumed
        self._big_icons = None      # menu style with big icons, for fullscreen menus
        self._follow_pending = False  # playing a channel the Live TV list doesn't show (picked in the search)
        self.splitter_states = {}
        self.live_view = GUIDE if self.settings.value("live_view", "list") == GUIDE else "list"
        self._locked_names = set()   # locked categories of the shown tab
        self._pending_reminder = None  # the reminder that just went off, for W / Watch
        self._sleep_at = None        # when the sleep timer stops playback
        self._pin_failures, self._pin_wait_until = 0, 0.0
        self.lib.unlocked = not self._pin_hash()  # nothing is locked without a PIN

        self._build_ui()
        self._build_shortcuts()
        self.banner = Banner(self.video, self.posters, self._banner_content, self)
        self.banner.keep_up = self._banner_in_use
        self.fetcher = InfoFetcher(self)
        self._drag = None  # seek-bar fraction while the banner's bar is being dragged
        self._pressed = None  # banner button under the left button press (acts on release)
        self.drag_timer = QTimer(self, singleShot=True, interval=30, timeout=self.banner.render)
        self.fetcher.done.connect(self._on_info_fetched)
        self.imdb_worker = ImdbWorker(self)
        self.imdb_worker.progress.connect(lambda m: self.statusBar().showMessage(m, 10000))
        self.imdb_worker.done.connect(self._on_imdb_done)

        self.group_timer = QTimer(self, singleShot=True, interval=120, timeout=self._load_current)
        self.search_timer = QTimer(self, singleShot=True, interval=250, timeout=self._on_search_changed)
        self.digit_timer = QTimer(self, singleShot=True, interval=1500, timeout=self._jump_to_digits)
        self.info_timer = QTimer(self, singleShot=True, interval=400, timeout=self._fetch_selected_info)
        self.seek_timer = QTimer(self, singleShot=True, interval=SEEK_DELAY_MS, timeout=self._seek_catchup)
        # Skipping with the keys: the banner shows how far you've moved since you started ("[+1:20]") until the
        # presses stop for a moment.
        self._seek_run = 0.0
        self.seek_run_timer = QTimer(self, singleShot=True, interval=SEEK_RUN_MS, timeout=self.banner_rerender)
        self.now_timer = QTimer(self, interval=NOW_REFRESH_MS, timeout=self._refresh_now)
        self.now_timer.start()
        self.update_timer = QTimer(self, interval=UPDATE_CHECK_MS, timeout=self._auto_update)
        self.update_timer.start()
        self.reminder_timer = QTimer(self, interval=REMINDER_CHECK_MS, timeout=self._check_reminders)
        self.reminder_timer.start()
        # Recording: one Recorder thread per program being saved; the timer starts due ones and follows them.
        self.recorders = {}         # recording id -> Recorder
        self.keep_awake = KeepAwake()
        self.tray = None            # the system tray icon, once the window has gone to the tray
        self._quitting = False      # Quit (not "close to the tray") was chosen
        self._session_ending = False
        app = QApplication.instance()
        if hasattr(app, "commitDataRequest"):  # Windows shutting down or signing out: no questions then
            app.commitDataRequest.connect(lambda *_: setattr(self, "_session_ending", True))
        self._recover_recordings()
        # The freeze recorder: this timer is the window's heartbeat; if it stops, freeze.log says where it was stuck.
        self.watchdog = diagnostics.start_watchdog(APP_VERSION, self._freeze_context)
        self.heartbeat = QTimer(self, interval=500, timeout=self.watchdog.beat)
        self.heartbeat.start()
        self.record_timer = QTimer(self, interval=RECORD_CHECK_MS, timeout=self._tick_recordings)
        self.record_timer.start()
        QTimer.singleShot(0, self._tick_recordings)
        self.toast = ReminderToast(self)
        self.toast.watchRequested.connect(self._watch_reminder)
        self.sleep_timer = QTimer(self, singleShot=True, timeout=self._sleep_now)
        self.sleep_warn_timer = QTimer(self, singleShot=True, timeout=lambda: self._sleep_at and self.video.osd(
            "Sleep timer: stopping in 1 minute  ·  right-click › Sleep timer to change it", 5000))

        self.apply_prefs(self.prefs, initial=True)
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        for layout, key in SPLITTER_KEYS:
            state = self.settings.value(key)
            if state:
                self.splitter_states[layout] = state
        if self._layout(LIVE) in self.splitter_states:
            self.splitter.restoreState(self.splitter_states[self._layout(LIVE)])
        elif self.live_view == GUIDE:
            self._default_splitter_sizes(GUIDE)
        self.video.volume = int(self.settings.value("volume", 100))
        self.groups[LIVE] = self.settings.value("group", db.ALL)
        self.groups[db.MOVIE] = self.settings.value("movie_group", db.ALL)
        self.groups[db.SERIES] = self.settings.value("series_group", db.ALL)

        self._reload_sources(initial=True)
        tab = self.settings.value("tab", LIVE)
        if tab in (db.MOVIE, db.SERIES):
            self.set_tab(tab)
        self._check_tab_button()
        QTimer.singleShot(0, self._startup)

    # Layout
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.topbar = QWidget(objectName="TopBar")
        self.topbar.setAttribute(Qt.WA_StyledBackground)
        top = QHBoxLayout(self.topbar)
        top.setContentsMargins(THEME.px(20), THEME.px(9), THEME.px(14), THEME.px(9))
        top.setSpacing(THEME.px(6))
        self.brand = QLabel()
        top.addWidget(self.brand)
        top.addSpacing(THEME.px(4))
        top.addWidget(QLabel(APP_NAME, objectName="Brand"))
        top.addSpacing(THEME.px(26))
        self._icon_buttons = []  # (button, icon name): drawn again when the theme changes
        self.tab_buttons = {}
        self.tab_group = QButtonGroup(self)
        for key, label in TABS:
            button = QPushButton(label, objectName="Tab", checkable=True)
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
            if key == LIVE:
                button.clicked.connect(lambda: self.set_live_view("list"))
            else:
                button.clicked.connect(lambda _=False, k=key: self.set_tab(k))
            self.tab_group.addButton(button)
            self.tab_buttons[key] = button
            top.addWidget(button)
            if key == LIVE:  # the TV guide grid sits right after Live TV, like on a TV box
                self.guide_button = QPushButton("TV Guide", objectName="Tab", checkable=True)
                self.guide_button.setFocusPolicy(Qt.NoFocus)
                self.guide_button.setCursor(Qt.PointingHandCursor)
                self.guide_button.setToolTip("Every channel's programs on a timeline (Ctrl+G)")
                self.guide_button.clicked.connect(lambda: self.set_live_view(GUIDE))
                self.tab_group.addButton(self.guide_button)
                top.addWidget(self.guide_button)
        # Shown, and checked, only while the Search view is up.
        self.search_tab = QPushButton("Search", objectName="Tab", checkable=True)
        self.search_tab.setFocusPolicy(Qt.NoFocus)
        self.search_tab.clicked.connect(self._focus_search)
        self.tab_group.addButton(self.search_tab)
        self.search_tab.hide()
        top.addWidget(self.search_tab)
        self.tab_buttons[LIVE].setChecked(True)
        top.addStretch(1)
        self.source_combo = QComboBox(minimumWidth=200)
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        top.addWidget(self.source_combo)
        self.search = QLineEdit(placeholderText=SEARCH_HINT, objectName="Search")
        self.search_icon = self.search.addAction(icons.icon("search"), QLineEdit.LeadingPosition)
        # A full-size clear button (Qt's own is a 16 px target).
        self.search_clear = QToolButton(self.search, objectName="ClearButton", cursor=Qt.PointingHandCursor,
                                        toolTip="Clear the search", focusPolicy=Qt.NoFocus)
        self.search_clear.clicked.connect(self.search.clear)
        inside = QHBoxLayout(self.search)
        inside.setContentsMargins(0, 0, THEME.px(4), 0)
        inside.addStretch()
        inside.addWidget(self.search_clear, 0, Qt.AlignVCenter)
        self.search.textChanged.connect(lambda text: self.search_clear.setVisible(bool(text)))
        self.search_clear.hide()
        self.search.setMaximumWidth(THEME.px(480))
        self.search.setMinimumWidth(THEME.px(300))
        self.search.textChanged.connect(lambda: self.search_timer.start())
        self.search.setToolTip("Searches Live TV, movies, series and the TV guide at once. Click to see your recent searches; "
                               "✕ removes one")
        self.history_model = QStandardItemModel(self)
        completer = QCompleter(self.history_model, self.search)
        completer.popup().setObjectName("SearchHistory")
        self._fill_history(self._history())
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        completer.setMaxVisibleItems(10)
        completer.activated[str].connect(self._on_history_picked)
        self.search.setCompleter(completer)
        popup = completer.popup()
        popup.setItemDelegate(HistoryDelegate(popup))
        popup.viewport().setMouseTracking(True)
        popup.installEventFilter(self)
        popup.viewport().installEventFilter(self)
        top.addWidget(self.search)
        # The sort buttons sit above the lists they sort (not up here with the navigation).
        self.group_sort_button = QPushButton(clicked=self._show_group_sort_menu, objectName="ListHeader")
        self.sort_button = QPushButton(clicked=self._show_item_sort_menu, objectName="ListHeader")
        for button in (self.group_sort_button, self.sort_button):
            button.setFocusPolicy(Qt.NoFocus)
            button.setMinimumHeight(THEME.px(34))
        self._update_sort_button()
        top.addStretch(1)
        # Busy while playlists and guides load: the status bar says what's going on.
        self.busy = QProgressBar(objectName="Busy", textVisible=False, maximumWidth=THEME.px(120))
        self.busy.setRange(0, 0)
        self.busy.setFixedHeight(THEME.px(4))
        self.busy.hide()
        top.addWidget(self.busy)
        self.recordings_button = QPushButton(GAP + "Recordings", clicked=self.open_recordings, objectName="Ghost")
        self.recordings_button.setToolTip("Recordings: waiting, recording now, and done")
        self._icon_buttons.append((self.recordings_button, "record"))
        top.addWidget(self.recordings_button)
        playlists = QPushButton(GAP + "Playlists", clicked=self.open_sources, objectName="Ghost")
        playlists.setToolTip("Add, edit or remove playlists and provider accounts")
        self._icon_buttons.append((playlists, "playlists"))
        top.addWidget(playlists)
        # Updates the view on show (one part of the playlist at a time, for slow lines); the arrow has the others.
        self.update_button = QToolButton(objectName="IconButton", popupMode=QToolButton.MenuButtonPopup)
        self.update_button.setAccessibleName("Update")
        self.update_button.clicked.connect(lambda: self.refresh_part(self._current_part()))
        menu = QMenu(self.update_button)
        for part in db.PARTS:
            menu.addAction(icons.icon(PART_ICONS[part]), f"Update {PART_LABELS[part]}",
                           lambda p=part: self.refresh_part(p))
        menu.addSeparator()
        menu.addAction("Update everything  (Shift+F5)", self.refresh_all)
        menu.addAction("Update settings…", lambda: self.open_settings("Updates"))
        self.update_button.setMenu(menu)
        self._icon_buttons.append((self.update_button, "refresh"))
        top.addWidget(self.update_button)
        for name, tip, slot in (("settings", "Settings  (Ctrl+,)", self.open_settings),
                                ("help", "Shortcuts and help  (F1)", self.show_help)):
            button = QPushButton(objectName="IconButton", clicked=slot, toolTip=tip)
            button.setAccessibleName(tip.split("  ")[0])
            self._icon_buttons.append((button, name))
            top.addWidget(button)
        root.addWidget(self.topbar)

        self.categories = QListWidget()
        self.categories.setItemDelegate(CategoryDelegate(self.categories))
        self.categories.setMouseTracking(True)
        self.categories.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.categories_panel = list_panel(self.group_sort_button, self.categories, "Categories")
        self.splitter = EdgeSplitter(Qt.Horizontal, self.categories_panel)
        self.splitter.setHandleWidth(self.splitter.edge_handle_width())  # room for the show / hide tab
        self.categories_panel.setMinimumWidth(180)
        self.categories.currentItemChanged.connect(self._on_category_changed)
        self.categories.setDragDropMode(QAbstractItemView.InternalMove)
        self.categories.setDefaultDropAction(Qt.MoveAction)
        # Handled once the drop has finished, so the pinned entries can be put back on top.
        self.categories.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self._on_categories_moved))
        self.categories.setContextMenuPolicy(Qt.CustomContextMenu)
        self.categories.customContextMenuRequested.connect(self._category_menu)
        self.categories.itemDoubleClicked.connect(self._on_category_double_clicked)
        self.categories.viewport().installEventFilter(self)  # clicks on a folder's arrow open / close it
        self.splitter.addWidget(self.categories_panel)

        self.middle = QStackedWidget()
        self.model = RowModel(self)
        self.channels_view = HintListView(objectName="Content")
        self.channels_view.setModel(self.model)
        self.channels_view.setItemDelegate(ChannelDelegate(self.channels_view, self.model, self.logos))
        self.channels_view.setUniformItemSizes(True)
        self.channels_view.setMouseTracking(True)
        self.channels_view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.channels_view.setMinimumWidth(360)
        self.channels_view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.channels_view.customContextMenuRequested.connect(self._channel_menu)
        self.channels_view.activated.connect(self._on_channel_activated)
        self.channels_view.selectionModel().currentChanged.connect(self._on_channel_selected)
        self.logos.changed.connect(self.channels_view.viewport().update)
        self.middle.addWidget(self.channels_view)

        self.guide_view = GuideView(self.logos, lambda keys, start, stop: self.lib.guide_block(
            self.source_id, keys, start, stop) if self.source_id is not None else {})
        self.guide_view.marks = self.model  # favorites and the playing channel
        self.guide_view.currentChanged.connect(self._on_guide_current)
        self.guide_view.activated.connect(self._on_guide_activated)
        self.guide_view.menuRequested.connect(self._guide_menu)
        self.guide_view.leaveLeft.connect(lambda: self.categories.setFocus())
        self.model.dataChanged.connect(lambda *_: self.guide_view.viewport().update())
        self.middle.addWidget(self.guide_view)

        self.vod_model = RowModel(self, key="xid")
        self.grid = PosterGrid(objectName="Content")
        self.grid.setModel(self.vod_model)
        self.poster_delegate = PosterDelegate(self.grid, self.vod_model, self.posters)
        self.grid.setItemDelegate(self.poster_delegate)
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setWrapping(True)
        self.grid.setUniformItemSizes(True)
        self.grid.setGridSize(THEME.cell)
        self.grid.setLayoutMode(QListView.Batched)
        self.grid.setBatchSize(400)
        self.grid.setMouseTracking(True)
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.grid.verticalScrollBar().setSingleStep(48)
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._vod_menu)
        self.grid.activated.connect(self._on_vod_activated)
        self.grid.playRequested.connect(lambda index: self._play_from_card(index.data(ROW_ROLE)))
        self.grid.selectionModel().currentChanged.connect(self._on_vod_selected)
        self.posters.changed.connect(self.grid.viewport().update)
        self.middle.addWidget(self.grid)

        self.episodes_page = QWidget()
        page = QVBoxLayout(self.episodes_page)
        page.setContentsMargins(0, 8, 0, 0)
        header = QHBoxLayout()
        header.setContentsMargins(8, 0, 8, 0)
        back = self.series_back = QPushButton("Back", clicked=self._close_series, objectName="Ghost")
        back.setFocusPolicy(Qt.NoFocus)
        back.setToolTip("Back to the series  (Esc)")
        header.addWidget(back)
        self.series_title = QLabel(objectName="Title", textFormat=Qt.PlainText)
        header.addWidget(self.series_title, 1)
        self.season_combo = QComboBox(minimumWidth=150)
        self.season_combo.currentIndexChanged.connect(self._on_season_changed)
        header.addWidget(self.season_combo)
        page.addLayout(header)
        self.episodes_status = QLabel(objectName="Dim", textFormat=Qt.PlainText)
        self.episodes_status.setContentsMargins(12, 4, 12, 0)
        page.addWidget(self.episodes_status)
        self.episode_model = RowModel(self, key="xid")
        self.episodes_view = EpisodeList(objectName="Content")
        self.episodes_view.markRequested.connect(lambda index: self._toggle_episode_watched(index.data(ROW_ROLE)))
        self.episodes_view.setModel(self.episode_model)
        self.episodes_view.setItemDelegate(EpisodeDelegate(self.episodes_view, self.episode_model))
        self.episodes_view.setUniformItemSizes(True)
        self.episodes_view.setMouseTracking(True)
        self.episodes_view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.episodes_view.activated.connect(lambda index: self._play_episode(index.row()))
        self.episodes_view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.episodes_view.customContextMenuRequested.connect(self._episode_menu)
        page.addWidget(self.episodes_view, 1)
        self.middle.addWidget(self.episodes_page)

        self.welcome = WelcomePage()
        self.welcome.addRequested.connect(self._add_first_source)
        self.middle.addWidget(self.welcome)

        self.search_page = SearchPage(self.logos, self.posters, settings=self.settings)
        self.search_page.apply_theme(self.prefs["imdb"])
        self.search_page.selected.connect(self._on_search_selected)
        self.search_page.activated.connect(self._on_search_activated)
        self.search_page.menuRequested.connect(self._search_menu)
        # Back up into the box without popping up the recent searches (that reason doesn't open them).
        self.search_page.focusSearch.connect(lambda: self.search.setFocus(Qt.BacktabFocusReason))
        self.middle.addWidget(self.search_page)
        self.middle_panel = list_panel(self.sort_button, self.middle, "Channels", content=True)
        self.middle_header = self.sort_button.parentWidget()
        for model in (self.model, self.vod_model, self.episode_model):
            model.modelReset.connect(self._update_list_titles)
        # Search has a sort button on each row of its own, and the welcome page has nothing to sort.
        self.middle.currentChanged.connect(lambda _i: self.middle_header.setVisible(
            self.middle.currentWidget() not in (self.search_page, self.welcome)))
        self.middle.currentChanged.connect(lambda _i: self._update_list_titles())
        self.splitter.addWidget(self.middle_panel)

        right = self.player_panel = QWidget()
        self.right_layout = QVBoxLayout(right)
        self.right_layout.setContentsMargins(*self._player_margins())
        self.right_layout.setSpacing(THEME.px(10))
        self.video = VideoView()
        self.video.keyPressed.connect(self._on_video_key)
        self.video.status.connect(self._on_video_status)
        self.video.position.connect(self._on_position)
        self.video.finished.connect(self._on_finished)
        self.video.handedBack.connect(self._on_handed_back)
        self.video.failed.connect(self._on_catchup_failed)
        self.video.started.connect(self._on_video_started)
        self.video.volumeChanged.connect(self._on_volume_changed)
        self.video.streamInfo.connect(lambda info: self.transport.set_badges(badges_for(info)))
        self.video.tracksChanged.connect(self._on_tracks_changed)
        self.idle_panel = IdlePanel()
        self.idle_panel.setMinimumSize(320, 180)
        self.player_stack = QStackedWidget()
        self.player_stack.addWidget(self.idle_panel)
        self.player_stack.addWidget(self.video)
        self.right_layout.addWidget(self.player_stack, 3)
        self.transport = Transport()
        self.transport.seekRequested.connect(lambda f: self._seek_fraction(f))
        self.transport.pauseRequested.connect(self._toggle_pause)
        self.transport.nextRequested.connect(lambda: self.zap(1))
        self.transport.liveRequested.connect(self._go_live)
        self.transport.recordRequested.connect(self._transport_record)
        self.transport.volumeRequested.connect(self._set_volume)
        self.transport.muteRequested.connect(self._toggle_mute)
        self.transport.audioRequested.connect(lambda: self._track_menu_at_button("audio", self.transport.audio_button))
        self.transport.subsRequested.connect(lambda: self._track_menu_at_button("sub", self.transport.subs_button))
        self.transport.fullscreenRequested.connect(lambda: self.set_fullscreen(True))
        self.transport.set_tracks("", 0, "", 0)
        self.transport.hide()
        self.right_layout.addWidget(self.transport)

        self.lower = QStackedWidget()
        self.info_panel = QWidget()
        info = QVBoxLayout(self.info_panel)
        info.setContentsMargins(THEME.px(4), THEME.px(8), 0, 0)
        info.setSpacing(THEME.px(4))
        # Names and descriptions come from the provider: shown as text, never as HTML.
        head = QHBoxLayout()
        head.setSpacing(THEME.px(14))
        self.info_logo = LogoTile(self.logos)
        head.addWidget(self.info_logo, 0, Qt.AlignVCenter)
        names = QVBoxLayout()
        names.setSpacing(THEME.px(1))
        self.info_title = QLabel(objectName="InfoChannel", textFormat=Qt.RichText)
        self.info_meta = QLabel(objectName="Dim", textFormat=Qt.PlainText)
        names.addStretch()
        names.addWidget(self.info_title)
        names.addWidget(self.info_meta)
        names.addStretch()
        head.addLayout(names, 1)
        info.addLayout(head)
        # What's on now: it folds away when there is nothing to say, so the schedule moves up under the name.
        self.now_box = QWidget()
        now_layout = QVBoxLayout(self.now_box)
        now_layout.setContentsMargins(0, THEME.px(14), 0, 0)
        now_layout.setSpacing(THEME.px(4))
        self.info_kicker = SectionLabel("On now", color_key="accent_text")
        self.info_now = QLabel(objectName="NowHeadline", wordWrap=True, textFormat=Qt.PlainText)
        self.info_when = WhenBar()
        self.info_desc = QLabel(objectName="Dim", wordWrap=True, textFormat=Qt.PlainText)
        self.info_desc.setMaximumHeight(THEME.px(66))
        self.info_desc.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.day_bar = DayBar()
        self.day_bar.changed.connect(lambda: self._show_info(self.info_row))
        self.day_bar.watchRequested.connect(self._watch_picked)
        self.day_bar.recordRequested.connect(self._record_picked)
        self.schedule = QListWidget(objectName="Content")
        self.schedule_delegate = ScheduleDelegate(self.schedule)
        self.schedule.setItemDelegate(self.schedule_delegate)
        self.schedule.setResizeMode(QListView.Adjust)  # the open row's description wraps to the width
        self.schedule.setMouseTracking(True)
        self.schedule.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.schedule.setFocusPolicy(Qt.NoFocus)
        self.schedule.itemClicked.connect(lambda item: self._show_programme(item.data(Qt.UserRole)))
        self.schedule.itemDoubleClicked.connect(self._activate_schedule_item)
        self.schedule.setContextMenuPolicy(Qt.CustomContextMenu)
        self.schedule.setIconSize(icons.icon_size(15))
        self.schedule.customContextMenuRequested.connect(self._schedule_menu)
        self._close_rows_timer = QTimer(self, singleShot=True, timeout=self._close_other_rows)
        for w in (self.info_kicker, self.info_now, self.info_when, self.info_desc):
            now_layout.addWidget(w)
        info.addWidget(self.now_box)
        info.addSpacing(THEME.px(14))
        info.addWidget(self.day_bar)
        info.addWidget(self.schedule, 1)
        self.lower.addWidget(self.info_panel)
        self.detail = VodDetail(self.posters)
        self.detail.playRequested.connect(self._play_selected_movie)
        self.detail.episodesRequested.connect(lambda: self._open_series(self.series or self._current_vod()))
        self.detail.continueRequested.connect(lambda: self._continue_series(self.series or self._current_vod()))
        self.detail.favoriteRequested.connect(lambda: self._toggle_vod_favorite())
        self.detail.downloadRequested.connect(self._download_selected)
        self.lower.addWidget(self.detail)
        self.right_layout.addWidget(self.lower, 2)
        self.splitter.addWidget(right)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 2)
        self.splitter.setSizes(DEFAULT_SPLITS[LIVE])
        root.addWidget(self.splitter, 1)
        self.setCentralWidget(central)
        self.statusBar().setSizeGripEnabled(False)
        self._after_fullscreen = QTimer(self, singleShot=True, interval=60, timeout=self._catch_up_after_fullscreen)
        self._buffer_restart = QTimer(self, singleShot=True, interval=1200, timeout=self._restart_with_buffer)
        for widget in (self.search, self.categories, self.channels_view, self.guide_view, self.grid,
                       self.episodes_view, *self.search_page.views()):
            widget.installEventFilter(self)
        self.middle.setCurrentWidget(self._live_page())

    def _build_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.refresh_part(self._current_part()))
        QShortcut(QKeySequence("Shift+F5"), self, activated=self.refresh_all)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)
        for i, (key, _label) in enumerate(TABS, 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda k=key: (
                self.set_live_view("list") if k == LIVE else self.set_tab(k)))
        QShortcut(QKeySequence("Ctrl+G"), self, activated=lambda: self.set_live_view(GUIDE))

    # Tabs
    def set_tab(self, tab):
        if self.fullscreen:
            return
        if self.searching:
            self._leave_search(focus=tab == self.tab)
        if tab == self.tab:
            self._check_tab_button()
            return
        old_layout, new_layout = self._layout(), self._layout(tab)
        self.splitter_states[old_layout] = self.splitter.saveState()
        self.tab = tab
        self._check_tab_button()
        self.series = None
        self._update_sort_button()
        self.middle.setCurrentWidget(self._live_page() if tab == LIVE else self.grid)
        self.lower.setCurrentWidget(self.info_panel if tab == LIVE else self.detail)
        self._update_idle()
        if old_layout != new_layout:
            if new_layout in self.splitter_states:
                self.splitter.restoreState(self.splitter_states[new_layout])
            else:
                self._default_splitter_sizes(new_layout)
        self._reload_categories()
        self._update_welcome()
        self._follow_playing()
        self._focus_middle()

    def _layout(self, tab=None):
        """Which splitter arrangement a tab uses: the channel list, the guide grid (wider) or the posters."""
        tab = self.tab if tab is None else tab
        if tab != LIVE:
            return "vod"
        return GUIDE if self.live_view == GUIDE else LIVE

    def _live_page(self):
        return self.guide_view if self.live_view == GUIDE else self.channels_view

    def _check_tab_button(self):
        self._update_refresh_tip()
        if self.searching:
            self.search_tab.setChecked(True)
        elif self.tab == LIVE and self.live_view == GUIDE:
            self.guide_button.setChecked(True)
        else:
            self.tab_buttons[self.tab].setChecked(True)

    def set_live_view(self, view):
        """Live TV as the channel list ("list") or the TV guide grid (GUIDE)."""
        if self.fullscreen:
            self.set_fullscreen(False)
        if self.tab != LIVE:
            self.live_view = view
            self.set_tab(LIVE)
            self._sync_guide()
            return
        if self.searching:
            self._leave_search(focus=False)
        if view != self.live_view:
            self.splitter_states[self._layout()] = self.splitter.saveState()
            self.live_view = view
            if self._layout() in self.splitter_states:
                self.splitter.restoreState(self.splitter_states[self._layout()])
            else:
                self._default_splitter_sizes(self._layout())
            self.middle.setCurrentWidget(self._live_page())
            self._sync_guide()
        self.settings.setValue("live_view", self.live_view)
        self._check_tab_button()
        self._update_list_titles()
        self._focus_middle()

    def _sync_guide(self):
        """The grid shows the selected category's channels, with the list's selected channel."""
        if self.live_view != GUIDE:
            return
        current = self._current_row()
        self.guide_view.set_channels(self.model.rows, current["id"] if current else None)
        if current is not None:
            self.guide_view.select_channel(current["id"])
        self.guide_view.reminders = self.lib.reminder_keys(self.source_id) if self.source_id is not None else set()

    # Startup / sources
    def _startup(self):
        if not self.lib.sources():
            self.open_sources()
            return
        self._auto_update(opening=True)
        last = self.settings.value("channel")
        # (Not when live TV goes to another player: that would open it by itself every time StreamPilot starts.)
        if last and self.source_id is not None and self.prefs["play_last_channel"] and not self._external(live=True):
            rows = self.model.rows if self.tab == LIVE else self.lib.channels(
                self.source_id, self._group_filter(LIVE), sort=self.sorts[LIVE]["items"])
            i = next((i for i, r in enumerate(rows) if r["name"] == last), -1)
            if i >= 0:
                self.play_row(rows[i], list(rows), i)

    def _reload_sources(self, initial=False):
        wanted = self.source_id or (int(self.settings.value("source", 0) or 0) if initial else None)
        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        for s in self.lib.sources():
            self.source_combo.addItem(s["name"], s["id"])
        index = max(0, self.source_combo.findData(wanted)) if wanted else 0
        self.source_combo.setCurrentIndex(index)
        self.source_combo.blockSignals(False)
        self.source_combo.setVisible(self.source_combo.count() > 1)
        self.source_id = self.source_combo.currentData()
        self._reload_categories()
        self._update_welcome()

    def _update_welcome(self):
        """No playlist yet: the welcome page takes the place of the lists."""
        empty = self.source_combo.count() == 0
        showing = self.middle.currentWidget() is self.welcome
        if empty and not showing:
            self.middle.setCurrentWidget(self.welcome)
        elif not empty and showing:
            self.middle.setCurrentWidget(self._live_page() if self.tab == LIVE else self.grid)
        if empty or showing:
            self.categories_panel.setVisible(not empty and not self.searching)
            self.player_panel.setVisible(not empty)  # a black player and an empty schedule say nothing yet

    def _add_first_source(self, kind):
        form = SourceForm(kind, self)
        if form.exec() == QDialog.Accepted:
            sid = self.lib.add_source(**form.values())
            self._reload_sources()
            self.refresh({sid: set(db.PARTS)})  # a new playlist loads in full once

    def _on_source_changed(self):
        self.source_id = self.source_combo.currentData()
        self.groups = {LIVE: db.ALL, db.MOVIE: db.ALL, db.SERIES: db.ALL}
        self.series = None
        if self.tab != LIVE:
            self.middle.setCurrentWidget(self.grid)
        self._reload_categories()

    def _reload_categories(self, load=True):
        """Rebuild the category list; load=False keeps the middle list as it is (folder or order changes)."""
        scroll = self.categories.verticalScrollBar().value()
        self.categories.blockSignals(True)
        self.categories.clear()
        tab = self.tab
        if self.source_id is not None:
            if tab == LIVE:
                fav_count = len(self.lib.favorite_names(self.source_id))
                total, all_label = self.lib.channel_count(self.source_id), "All channels"
                groups = self.lib.groups(self.source_id)
            else:
                fav_count = len(self.lib.vod_favorites(self.source_id, tab))
                total = self.lib.vod_count(self.source_id, tab)
                all_label = "All movies" if tab == db.MOVIE else "All series"
                groups = self.lib.vod_groups(self.source_id, tab)
            entries = [("Favorites", db.FAVORITES, fav_count, "pinned"), (all_label, db.ALL, total, "pinned")]
            if tab == LIVE:
                entries.insert(1, ("Recently watched", db.RECENT, self.lib.recent_count(self.source_id), "pinned"))
            if tab != LIVE:
                entries.insert(0, ("Continue watching", db.CONTINUE,
                                   len(self.lib.continue_watching(self.source_id, tab)), "pinned"))
            order = self.sorts[tab]["groups"]
            positions = self.lib.group_positions(self.source_id, tab) if order == "custom" else None
            groups = db.sort_groups(groups, order, positions)
            hidden = self.lib.hidden_groups(self.source_id, tab)
            self._locked_names = locked = self.lib.locked_groups(self.source_id, tab)
            if self.groups[tab] in locked and not self.lib.unlocked:  # locked again since it was picked
                self.groups[tab] = db.ALL
            self._group_names = [g["grp"] for g in groups]
            shown = [g for g in groups if self.lib.show_hidden or g["grp"] not in hidden]
            folders = self.lib.folders(self.source_id, tab)
            names = {f["name"] for f in folders}
            members = {g: f for g, f in self.lib.folder_members(self.source_id, tab).items() if f in names}
            closed = {f["name"] for f in folders if not f["open"]}
            if members.get(self.groups[tab]) in closed:  # its category is tucked away: select the folder
                self.groups[tab] = db.FOLDER + members[self.groups[tab]]
            for f in folders:
                kids = [g for g in shown if members.get(g["grp"]) == f["name"]]
                entries.append((f["name"], db.FOLDER + f["name"], sum(g["n"] for g in kids),
                                "folder_open" if f["open"] else "folder"))
                if f["open"]:
                    entries += [(g["grp"], g["grp"], g["n"], "child") for g in kids]
            entries += [(g["grp"], g["grp"], g["n"], "group") for g in shown if g["grp"] not in members]
            kind_icons = {"folder": folder_icon(False), "folder_open": folder_icon(True), "child": branch_icon()}
            for label, key, count, kind in entries:
                # Isolated in a left-to-right line, so the count stays on the right of Arabic names too
                # (digits after Arabic text would otherwise join it and show on its left).
                label = f"‎⁨{label}⁩" if db.ARABIC_SCRIPT_RE.search(label) else label
                item = QListWidgetItem(f"{label}   {count:,}")
                item.setData(Qt.UserRole, key)
                item.setData(KIND_ROLE, kind)
                if kind in kind_icons:
                    item.setIcon(kind_icons[kind])
                elif kind == "pinned":
                    item.setIcon(pinned_icon(key))
                if key in locked:
                    item.setIcon(icons.list_icon("unlock" if self.lib.unlocked else "lock"))
                if kind != "group":  # only loose categories are dragged into a custom order
                    item.setFlags(item.flags() & ~Qt.ItemIsDragEnabled)
                if key in locked and kind not in FOLDER_KINDS:
                    item.setToolTip("Locked category: the PIN opens it (Settings › Parental control)")
                if kind in FOLDER_KINDS:
                    item.setToolTip("Your folder: select it to see all its categories together, click the arrow "
                                    "to open or close it, right-click to rename or delete it")
                elif key in hidden:
                    item.setText(f"{label}   {count:,}   · hidden")
                    item.setForeground(THEME.dim)
                    font = item.font()
                    font.setItalic(True)
                    item.setFont(font)
                    item.setToolTip("Hidden category: right-click to unhide it")
                self.categories.addItem(item)
                if key == self.groups[tab]:
                    self.categories.setCurrentItem(item)
            if self.categories.currentItem() is None and self.categories.count() > 1:
                self.categories.setCurrentRow(next(i for i, e in enumerate(entries) if e[1] == db.ALL))
                self.groups[tab] = db.ALL
        self.categories.blockSignals(False)
        if load:
            self._load_current()
        else:
            self.categories.verticalScrollBar().setValue(scroll)

    def _group_filter(self, tab):
        """What to list for the tab's selected category: the key itself, or a folder's (visible) categories."""
        key = self.groups[tab]
        if not isinstance(key, str) or not key.startswith(db.FOLDER) or self.source_id is None:
            return key
        name = key[len(db.FOLDER):]
        hidden = set() if self.lib.show_hidden else self.lib.hidden_groups(self.source_id, tab)
        if not self.lib.unlocked:
            hidden |= self.lib.locked_groups(self.source_id, tab)
        return [g for g, f in self.lib.folder_members(self.source_id, tab).items() if f == name and g not in hidden]

    def _on_category_changed(self, item, _previous=None):
        if item is None:
            return
        key = item.data(Qt.UserRole)
        if key in self._locked_names and not self.lib.unlocked:
            QTimer.singleShot(0, lambda: self._open_locked(key))
            return
        self.groups[self.tab] = key
        if self.series is not None:
            self._close_series(focus=False)
        self.group_timer.start()

    def _load_current(self, top=False):
        """Reload the middle list; top=True selects its first entry instead of keeping the current one."""
        if self.searching:
            self._load_search()
            if self.series is not None:  # a series opened from the results
                self._load_episodes()
        elif self.tab == LIVE:
            self._load_channels(top)
        elif self.series is not None:
            self._load_episodes()
        else:
            if self.series is not None:
                self._close_series(focus=False)
            self._load_vod(top)

    def _load_channels(self, top=False):
        current = self._current_row()
        keep = None if top else current["name"] if current else self.settings.value("channel")
        if self.source_id is None:
            rows = []
        else:
            rows = self.lib.channels(self.source_id, self._group_filter(LIVE), None, self.sorts[LIVE]["items"])
            self.model.favorites = self.lib.favorite_names(self.source_id)
        self.model.set_rows(rows)
        if rows:
            i = self.model.row_of(lambda r: r["name"] == keep) if keep else -1
            self.channels_view.setCurrentIndex(self.model.index(max(i, 0)))
            self.channels_view.scrollTo(self.model.index(max(i, 0)), QAbstractItemView.PositionAtCenter)
        else:
            self._show_info(None)
        key = self.groups[LIVE]
        self.channels_view.set_hint(*LIVE_HINTS.get(key, (
            "live", "No channels here", "This category is empty, or its channels are hidden or locked.")))
        self._sync_guide()

    def _refresh_now(self):
        if self.source_id is None or self.fullscreen or self.tab != LIVE or self.searching:
            return
        now = time.time()
        if any(r["now_stop"] and r["now_stop"] <= now for r in self.model.rows):
            # A program ended: re-query so the list shows what is on now.
            self.model.set_rows(self.lib.channels(self.source_id, self._group_filter(LIVE), None,
                                                  self.sorts[LIVE]["items"]))
            self._sync_guide()
        else:
            self.model.refresh_all()  # just advance the progress bars
        if self.day_bar.day == 0 and not self.picked:
            self._show_info(self._current_row())
        elif self.info_row is not None:
            # A program is open in the schedule, or another day shows: only what's on now moves on.
            self._show_now(self.info_row, not self.day_bar.isHidden())
            self.schedule.viewport().update()

    # Sorting
    def _update_sort_button(self):
        """The list headers: the sort buttons say how each list is ordered, the titles what it lists."""
        tab, noun = self.tab, ITEM_NOUNS[self.tab]
        self.group_sort_button.setText(GROUP_SHORT[self.sorts[tab]['groups']])
        self.group_sort_button.setToolTip("How the category list on the left is ordered. Click to change it, "
                                          "or to show hidden categories.")
        self.sort_button.setText(ITEM_SHORT[self.sorts[tab]['items']])
        self.sort_button.setToolTip(f"How the {noun} in the selected category are ordered. Click to change it.")
        self._update_list_titles()

    def _update_list_titles(self):
        panel = getattr(self, "middle_panel", None)
        if panel is None:
            return
        if self.tab == LIVE:
            noun, count = ("TV guide" if self.live_view == GUIDE else "Channels"), self.model.rowCount()
        elif self.series is not None:
            noun, count = "Episodes", self.episode_model.rowCount()
        else:
            noun, count = ("Movies" if self.tab == db.MOVIE else "Series"), self.vod_model.rowCount()
        panel.title.setText(f"{noun}   {count:,}" if count else noun)
        panel.title.updateGeometry()

    def _show_item_sort_menu(self):
        tab, menu = self.tab, self._menu()
        menu.setToolTipsVisible(True)
        self._menu_header(menu, f"Sort {ITEM_NOUNS[tab]}")
        for key, (label, _order) in ITEM_SORTS[tab].items():
            if key == "imdb" and not self.prefs["imdb"]:
                continue
            action = menu.addAction(label, lambda k=key: self._set_sort("items", k))
            action.setCheckable(True)
            action.setChecked(self.sorts[tab]["items"] == key)
            action.setToolTip(db.SORT_TIPS.get(key, ""))
        menu.exec(self.sort_button.mapToGlobal(QPoint(0, self.sort_button.height())))

    def _show_group_sort_menu(self):
        tab, menu = self.tab, self._menu()
        menu.setToolTipsVisible(True)
        self._menu_header(menu, "Sort categories")
        for key, label in db.GROUP_SORTS.items():
            action = menu.addAction(label, lambda k=key: self._set_sort("groups", k))
            action.setCheckable(True)
            action.setChecked(self.sorts[tab]["groups"] == key)
            action.setToolTip(db.SORT_TIPS.get("group_prefix" if key == "prefix" else key, ""))
        menu.addSeparator()
        self._add_hidden_actions(menu)
        menu.exec(self.group_sort_button.mapToGlobal(QPoint(0, self.group_sort_button.height())))

    def _set_sort(self, what, key):
        tab = self.tab
        if self.sorts[tab][what] == key:
            return
        self.sorts[tab][what] = key
        self.settings.setValue(f"sort/{tab}/{what}", key)
        self._update_sort_button()
        if what == "groups":
            self._reload_categories()
            if key == "custom":
                self.statusBar().showMessage(
                    "Custom order: drag categories, or right-click one and pick Move to top / up / down", 10000)
            return
        if self.series is None:
            self._load_current(top=True)
            self._focus_middle()

    # Categories: hiding and the custom order
    def _category_menu(self, pos):
        if self.source_id is None:
            return
        item = self.categories.itemAt(pos)
        key = item.data(Qt.UserRole) if item else None
        kind = item.data(KIND_ROLE) if item else None
        menu = self._menu()
        folders = [f["name"] for f in self.lib.folders(self.source_id, self.tab)]
        if kind in FOLDER_KINDS:
            name = key[len(db.FOLDER):]
            menu.addAction("Close folder" if kind == "folder_open" else "Open folder",
                           lambda: self._toggle_folder(name))
            menu.addAction("Rename folder…", lambda: self._rename_folder(name))
            menu.addAction("Delete folder", lambda: self._delete_folder(name))
            i = folders.index(name)
            menu.addAction("Move folder up", lambda: self._move_folder(name, -1)).setEnabled(i > 0)
            menu.addAction("Move folder down", lambda: self._move_folder(name, 1)).setEnabled(i < len(folders) - 1)
            menu.addSeparator()
            menu.addAction(icons.icon("folder"), "New folder…", self._new_folder)
            menu.addSeparator()
        elif kind in ("group", "child"):
            hidden = key in self.lib.hidden_groups(self.source_id, self.tab)
            menu.addAction("Unhide category" if hidden else "Hide category",
                           lambda: self._hide_groups([key], not hidden))
            locked = key in self._locked_names
            menu.addAction(icons.icon("unlock" if locked else "lock"), "Remove lock" if locked else "Lock category (PIN)",
                           lambda: self._lock_groups([key], not locked))
            menu.addSeparator()
            folder = self.lib.folder_members(self.source_id, self.tab).get(key)
            into = menu.addMenu("Move to folder")
            for name in folders:
                if name != folder:
                    into.addAction(name, lambda n=name: self._move_to_folder(key, n))
            if [n for n in folders if n != folder]:
                into.addSeparator()
            into.addAction("New folder…", lambda: self._new_folder(key))
            if kind == "child":
                menu.addAction(f"Take out of “{folder}”", lambda: self._move_to_folder(key, None))
            else:
                menu.addSeparator()
                row, first, last = self.categories.row(item), self._first_loose_row(), self.categories.count() - 1
                for label, target in (("Move to top", first), ("Move up", row - 1), ("Move down", row + 1),
                                      ("Move to bottom", last)):
                    action = menu.addAction(label, lambda t=target: self._move_category(item, t))
                    action.setEnabled(first <= target <= last and target != row)
            menu.addSeparator()
        elif key == db.RECENT:
            menu.addAction(icons.icon("recent"), "Clear recently watched", self._clear_recent)
            menu.addSeparator()
        else:
            menu.addAction(icons.icon("folder"), "New folder…", self._new_folder)
            menu.addSeparator()
        self._add_hidden_actions(menu)
        if self.lib.unlocked and self._pin_hash() and self._locked_names:
            menu.addAction(icons.icon("lock"), "Lock again now", self._lock_now)
        menu.exec(self.categories.viewport().mapToGlobal(pos))

    def _clear_recent(self):
        self.lib.clear_recent(self.source_id)
        self._reload_categories(load=self.groups[LIVE] == db.RECENT)

    # Parental control: a PIN, kept only as a salted hash, opens locked categories until the app closes
    def _pin_hash(self):
        return str(self.settings.value("parental/pin", "") or "")

    def _ask_pin(self, title, text):
        # text can hold a category or channel name from the provider: escaped, so it can't restyle the prompt
        pin, ok = QInputDialog.getText(self, title, rich_safe(text), QLineEdit.Password)
        return pin.strip() if ok else None

    def _unlock(self, why="This is locked."):
        if self.lib.unlocked:
            return True
        stored = self._pin_hash()
        if not stored:
            self.lib.unlocked = True
            return True
        wait = self._pin_wait_until - time.monotonic()
        if wait > 0:
            QMessageBox.warning(self, APP_NAME, f"Too many wrong PINs. Try again in {math.ceil(wait)} seconds.")
            return False
        pin = self._ask_pin("Parental control", f"{why}\n\nEnter the PIN:")
        if pin is None:
            return False
        if vault.check_pin(pin, stored):
            self._pin_failures = 0
            self.lib.unlocked = True
            self.statusBar().showMessage("Unlocked until StreamPilot closes (right-click a category › Lock again now)",
                                         10000)
            return True
        self._pin_failures += 1
        if self._pin_failures >= PIN_TRIES:
            self._pin_failures = 0
            self._pin_wait_until = time.monotonic() + PIN_PAUSE
        QMessageBox.warning(self, APP_NAME, "Wrong PIN.")
        return False

    def _new_pin(self):
        """Ask for a new PIN twice. Returns it, or None."""
        pin = self._ask_pin("Parental control", f"Choose a PIN of at least {PIN_MIN_DIGITS} digits:")
        if pin is None:
            return None
        if len(pin) < PIN_MIN_DIGITS or not pin.isdigit():
            QMessageBox.warning(self, APP_NAME, f"The PIN needs at least {PIN_MIN_DIGITS} digits, and only digits.")
            return None
        if self._ask_pin("Parental control", "Enter the same PIN again:") != pin:
            QMessageBox.warning(self, APP_NAME, "The two PINs weren't the same. Nothing was changed.")
            return None
        return pin

    def set_pin(self):
        """Set, or change, the parental-control PIN. Returns True when a PIN is set afterwards."""
        if self._pin_hash():
            self.lib.unlocked = False  # changing it needs the current one
            if not self._unlock("To change the PIN, enter the current one."):
                return False
        pin = self._new_pin()
        if pin is None:
            return bool(self._pin_hash())
        self.settings.setValue("parental/pin", vault.hash_pin(pin))
        self.lib.unlocked = True
        self.statusBar().showMessage("PIN saved. Right-click a category › Lock category to protect it.", 10000)
        return True

    def remove_pin(self):
        if not self._pin_hash():
            return
        self.lib.unlocked = False
        if not self._unlock("To remove the PIN, enter it."):
            self._reload_categories(load=False)
            return
        self.settings.remove("parental/pin")
        with self.lib.conn:
            self.lib.conn.execute("UPDATE group_prefs SET locked=0")
        self.statusBar().showMessage("PIN removed: no categories are locked", 8000)
        self._reload_categories()

    def _lock_groups(self, groups, lock):
        if lock and not self._pin_hash() and not self.set_pin():
            return
        if not lock and not self._unlock("Removing the lock needs the PIN."):
            return
        self.lib.set_groups_locked(self.source_id, self.tab, groups, lock)
        self._reload_categories(load=False)
        if lock:
            self.statusBar().showMessage(f"Locked “{groups[0]}”. It stays open until StreamPilot closes, or "
                                         "right-click › Lock again now", 10000)

    def _lock_now(self):
        self.lib.unlocked = False
        playing = self.playing
        if playing and playing.get("kind") in (LIVE, CATCHUP) and playing.get("grp", (playing.get("channel") or {})
                                                                               .get("grp")) in self._locked_names:
            self._stop_playback()
        self._reload_categories()
        self.statusBar().showMessage("Locked categories are locked again", 6000)

    def _open_locked(self, key):
        """A locked category was picked: open it with the PIN, or go back to what was selected."""
        if self._unlock(f"“{key}” is locked."):
            self.groups[self.tab] = key
        self._reload_categories()

    def _add_hidden_actions(self, menu):
        count = len(self.lib.hidden_groups(self.source_id, self.tab)) if self.source_id is not None else 0
        action = menu.addAction(f"Show hidden categories ({count})", self._toggle_show_hidden)
        action.setCheckable(True)
        action.setChecked(self.lib.show_hidden)
        if count:
            menu.addAction("Unhide all categories", lambda: self._hide_groups(
                self.lib.hidden_groups(self.source_id, self.tab), False))

    def _hide_groups(self, groups, hidden):
        groups = list(groups)
        self.lib.set_groups_hidden(self.source_id, self.tab, groups, hidden)
        if hidden and not self.lib.show_hidden and self.groups[self.tab] in groups:
            self.groups[self.tab] = db.ALL
        self._reload_categories()
        if hidden:
            self.statusBar().showMessage(
                f"Hidden “{groups[0]}”. Bring it back with right-click › Show hidden categories", 10000)

    def _toggle_show_hidden(self):
        self.lib.show_hidden = not self.lib.show_hidden
        self.settings.setValue("categories/show_hidden", self.lib.show_hidden)
        self._reload_categories()

    def _first_loose_row(self):
        """Row of the first category that isn't pinned or in a folder (the part with a custom order)."""
        kinds = [self.categories.item(i).data(KIND_ROLE) for i in range(self.categories.count())]
        return next((i for i, k in enumerate(kinds) if k == "group"), len(kinds))

    # Folders
    def _ask_folder_name(self, title, text=""):
        name, ok = QInputDialog.getText(self, title, "Folder name:", QLineEdit.Normal, text)
        name = " ".join(name.split())
        return name if ok and name else None

    def _new_folder(self, group=None):
        name = self._ask_folder_name("New folder")
        if name is None:
            return
        self.lib.add_folder(self.source_id, self.tab, name)
        self.lib.set_folder_open(self.source_id, self.tab, name, True)
        if group is not None:
            self.lib.move_to_folder(self.source_id, self.tab, group, name)
        self._reload_categories(load=False)
        self.statusBar().showMessage(f"Folder “{name}” created" + (f" with “{group}” in it" if group else
                                     ": right-click a category › Move to folder to add it"), 10000)

    def _rename_folder(self, name):
        new = self._ask_folder_name("Rename folder", name)
        if new is None or new == name:
            return
        if new in [f["name"] for f in self.lib.folders(self.source_id, self.tab)]:
            QMessageBox.warning(self, APP_NAME, rich_safe(f"There is already a folder called “{new}”."))
            return
        self.lib.rename_folder(self.source_id, self.tab, name, new)
        if self.groups[self.tab] == db.FOLDER + name:
            self.groups[self.tab] = db.FOLDER + new
        self._reload_categories(load=False)

    def _delete_folder(self, name):
        if QMessageBox.question(self, APP_NAME, rich_safe(f"Delete the folder “{name}”?\n\n"  # can be from a backup
                                                          "Its categories go back to the category list.")) \
                != QMessageBox.Yes:
            return
        self.lib.delete_folder(self.source_id, self.tab, name)
        selected = self.groups[self.tab] == db.FOLDER + name
        if selected:
            self.groups[self.tab] = db.ALL
        self._reload_categories(load=selected)

    def _toggle_folder(self, name):
        folder = next((f for f in self.lib.folders(self.source_id, self.tab) if f["name"] == name), None)
        if folder is None:
            return
        self.lib.set_folder_open(self.source_id, self.tab, name, not folder["open"])
        # Closing the folder of the selected category: select the folder, which lists all of its categories.
        inside = self.lib.folder_members(self.source_id, self.tab).get(self.groups[self.tab]) == name
        if folder["open"] and inside:
            self.groups[self.tab] = db.FOLDER + name
        self._reload_categories(load=bool(folder["open"] and inside))

    def _move_folder(self, name, step):
        names = [f["name"] for f in self.lib.folders(self.source_id, self.tab)]
        i = names.index(name)
        if 0 <= i + step < len(names):
            names[i], names[i + step] = names[i + step], names[i]
            self.lib.save_folder_order(self.source_id, self.tab, names)
            self._reload_categories(load=False)

    def _move_to_folder(self, group, folder):
        self.lib.move_to_folder(self.source_id, self.tab, group, folder)
        if folder is not None:
            self.lib.set_folder_open(self.source_id, self.tab, folder, True)
        # The selected folder's contents change when one of its categories moves.
        load = self.groups[self.tab].startswith(db.FOLDER)
        self._reload_categories(load=load)
        self.statusBar().showMessage(f"Moved “{group}” to “{folder}”" if folder else
                                     f"“{group}” is back in the category list", 6000)

    def _on_category_double_clicked(self, item):
        if item.data(KIND_ROLE) in FOLDER_KINDS:
            self._toggle_folder(item.data(Qt.UserRole)[len(db.FOLDER):])

    def _move_category(self, item, row):
        self.categories.blockSignals(True)
        self.categories.takeItem(self.categories.row(item))
        self.categories.insertItem(row, item)
        self.categories.setCurrentItem(item)
        self.categories.blockSignals(False)
        self._on_categories_moved()

    def _on_categories_moved(self):
        """Save the list's order as the custom order (after a drag or a Move action)."""
        if self.source_id is None:
            return
        items = [self.categories.item(i) for i in range(self.categories.count())]
        shown = [it.data(Qt.UserRole) for it in items if it.data(KIND_ROLE) == "group"]
        # Hidden categories and those in folders keep their places among the others.
        visible = set(shown)
        moved = iter(shown)
        order = [next(moved) if g in visible else g for g in self._group_names]
        order += list(moved)
        self._group_names = order
        self.lib.save_group_order(self.source_id, self.tab, order)
        ranks = [KIND_RANK[it.data(KIND_ROLE)] for it in items]
        if ranks != sorted(ranks):  # dropped above Favorites / All or among the folders: put those back on top
            self._reload_categories(load=False)
        if self.sorts[self.tab]["groups"] != "custom":
            self.sorts[self.tab]["groups"] = "custom"
            self.settings.setValue(f"sort/{self.tab}/groups", "custom")
            self._update_sort_button()
            self.statusBar().showMessage("Categories are now in your custom order (Sort › Custom order)", 10000)

    # Search history (one list for every view, newest first)
    def _history(self):
        value = self.settings.value("search_history/all")
        if value is None:  # before 1.8 each tab had its own list: start from all of them
            merged = []
            for tab, _label in TABS:
                old = self.settings.value(f"search_history/{tab}", [])
                for text in [old] if isinstance(old, str) else list(old or []):
                    if text.casefold() not in {m.casefold() for m in merged}:
                        merged.append(text)
            return merged[:SEARCH_HISTORY_MAX]
        return [value] if isinstance(value, str) else list(value or [])

    def _set_history(self, items):
        self.settings.setValue("search_history/all", items[:SEARCH_HISTORY_MAX])
        for tab, _label in TABS:
            self.settings.remove(f"search_history/{tab}")
        self._fill_history(items[:SEARCH_HISTORY_MAX])

    def _fill_history(self, items):
        icon = history_icon()
        self.history_model.clear()
        for text in items:
            self.history_model.appendRow(QStandardItem(icon, text))

    def _remember_search(self):
        text = " ".join(self.search.text().split())
        if len(text) >= 2:
            self._set_history([text] + [h for h in self._history() if h.casefold() != text.casefold()])

    def _show_history(self):
        completer = self.search.completer()
        if self.history_model.rowCount() and not completer.popup().isVisible():
            completer.setCompletionPrefix(self.search.text())
            if completer.completionCount():
                completer.complete()

    def _on_history_picked(self, _text):
        QTimer.singleShot(0, self._remember_search)  # after the popup is done with the model
        self.search_timer.stop()
        self._on_search_changed()

    def _forget_search(self, text):
        typed = self.search.completer().completionPrefix()  # arrowing through the list fills the box
        self._set_history([h for h in self._history() if h != text])
        if self.search.text() != typed:
            self.search.setText(typed)
        QTimer.singleShot(0, self._show_history)

    # The Search view: Live TV, movies and series at once
    def _on_search_changed(self):
        text = self.search.text().strip()
        if text:
            if not self.searching:
                self._enter_search()
            elif self.series is not None:  # a series opened from the results: a new search shows results again
                self.series = None
                self.middle.setCurrentWidget(self.search_page)
            self._load_search()
        elif self.searching:
            self._leave_search(focus=False)

    def _enter_search(self):
        self.searching = True
        self._before_search = (self.middle.currentWidget(), self.series, self.season)
        self.series = None
        self.search_tab.show()
        self.search_tab.setChecked(True)
        self.categories_panel.hide()
        self.middle.setCurrentWidget(self.search_page)

    def _leave_search(self, focus=True):
        """Back to the tab that was showing before the search, as it was."""
        if not self.searching:
            return
        self.day_bar.show_day(0)  # a guide result may have moved it
        self.searching = False
        self.search_timer.stop()
        if self.search.text():
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
        self.search_tab.hide()
        self._check_tab_button()
        self.categories_panel.setVisible(not self.fullscreen)
        page, self.series, self.season = self._before_search or (None, None, None)
        if page is self.episodes_page and self.series is None or page in (None, self.search_page):
            page = self._live_page() if self.tab == LIVE else self.grid
        self.middle.setCurrentWidget(page)
        self.lower.setCurrentWidget(self.info_panel if self.tab == LIVE else self.detail)
        self._load_current()
        self._follow_playing()
        if self.tab == LIVE:
            self._show_info(self._current_row())
        if focus:
            self._focus_middle()

    def _load_search(self):
        text, sid = self.search.text().strip(), self.source_id
        results, favorites = {}, {}
        if sid is not None and len(text) >= SEARCH_MIN_CHARS:
            # The Search page orders each row itself (its Sort buttons), so the lists come in provider order.
            results[LIVE] = self.lib.channels(sid, db.ALL, text, "number")
            favorites[LIVE] = self.lib.favorite_names(sid)
            for kind in (db.MOVIE, db.SERIES):
                results[kind] = self.lib.vod_items(sid, kind, db.ALL, text, "default")
                favorites[kind] = self.lib.vod_favorites(sid, kind)
            results[db.EPG] = self.lib.search_programmes(sid, text)
            results[CATCHUP] = self.lib.search_catchup(sid, text)
        self.search_page.show_results(text, results, favorites)
        self._update_search_marks()

    def _update_search_marks(self):
        kind = self._playing_kind()
        self.search_page.set_playing(self.playing["id"] if kind == LIVE else None,
                                     self.playing["xid"] if kind == db.MOVIE else None)

    def _on_search_selected(self, kind, row):
        if kind == LIVE:
            self.lower.setCurrentWidget(self.info_panel)
            self._show_info(row)
        elif kind in GUIDE_KINDS:
            self.lower.setCurrentWidget(self.info_panel)
            self.day_bar.show_day(day_offset(row["start"]))
            self._show_info(row)
            self._show_programme(row)
        else:
            self._show_vod_detail(row)
            self.info_timer.start()

    def _on_search_activated(self, kind, row, rows, index):
        self._remember_search()
        if kind == LIVE:
            if self._playing_kind() == LIVE and self.playing["id"] == row["id"]:
                self.set_fullscreen(True)
            else:
                self.play_row(row, rows, index)
        elif kind == CATCHUP:
            self._play_catchup(row, row)
        elif kind == db.EPG:
            if row["start"] > time.time():
                self._toggle_reminder(row, row)
            elif self._playing_kind() == LIVE and self.playing["id"] == row["id"]:
                self.set_fullscreen(True)
            else:
                self._play_channel_of(row)
        elif kind == db.MOVIE:
            self._play_movie(row)
        else:
            self._open_series(row)

    def _play_channel_of(self, row, sid=None):
        """Play a program's channel, zapping through the channel list when it's in there. `sid` is the playlist
        the channel belongs to when it isn't the one shown (back to live from another playlist's catch-up)."""
        i = self.model.row_of(lambda r: r["id"] == row["id"]) if sid in (None, self.source_id) else -1
        if i >= 0:
            self.play_row(self.model.rows[i], list(self.model.rows), i)
        else:
            self.play_row(row, [row], 0, sid=sid)

    def _search_menu(self, kind, row, pos):
        menu = QMenu(self)
        if kind in GUIDE_KINDS:
            if db.catchup_ok(row, row):
                menu.addAction(icons.icon("catchup"), "Watch from start", lambda: self._play_catchup(row, row))
            if row["start"] > time.time():
                reminded = (row["epg_key"], row["start"]) in self.lib.reminder_keys(self.source_id)
                menu.addAction(icons.icon("bell"), "Cancel reminder" if reminded else "Remind me", lambda: self._toggle_reminder(row, row))
            self._add_record_actions(menu, row, row)
            menu.addAction(icons.icon("play"), "Play", lambda: self._play_channel_of(row))
            menu.addAction(icons.icon("fullscreen"), "Play fullscreen", lambda: (self._play_channel_of(row), self.set_fullscreen(True)))
            fav = row["name"] in self.lib.favorite_names(self.source_id)
            menu.addAction(icons.icon("star"), "Remove from favorites" if fav else "Add to favorites",
                           lambda: self._toggle_favorite(row))
        elif kind == LIVE:
            rows = self.search_page.sections[LIVE][3].rows
            i = next((i for i, r in enumerate(rows) if r["id"] == row["id"]), 0)
            menu.addAction(icons.icon("play"), "Play", lambda: self.play_row(row, list(rows), i))
            menu.addAction(icons.icon("fullscreen"), "Play fullscreen", lambda: (self.play_row(row, list(rows), i), self.set_fullscreen(True)))
            fav = row["name"] in self.lib.favorite_names(self.source_id)
            menu.addAction(icons.icon("star"), "Remove from favorites" if fav else "Add to favorites", lambda: self._toggle_favorite(row))
            menu.addSeparator()
            self._add_channel_record_actions(menu, row)
        else:
            if kind == db.MOVIE:
                menu.addAction(icons.icon("play"), "Play", lambda: self._play_movie(row))
                menu.addAction(icons.icon("play"), "Play from the beginning", lambda: self._play_movie(row, start_over=True))
                menu.addAction(icons.icon("download"), "Download", lambda: self._download(db.MOVIE, row))
            else:
                if db.up_next(self.lib.episodes(self.source_id, row["xid"])):
                    menu.addAction(icons.icon("continue"), "Continue watching", lambda: self._continue_series(row))
                menu.addAction(icons.icon("series"), "Episodes", lambda: self._open_series(row))
            fav = row["xid"] in self.lib.vod_favorites(self.source_id, kind)
            menu.addAction(icons.icon("star"), "Remove from favorites" if fav else "Add to favorites",
                           lambda: self._toggle_vod_favorite(kind, row["xid"], row["name"]))
        menu.exec(pos)

    # IMDb ratings
    def _on_imdb_done(self, message):
        if message:
            self.statusBar().showMessage(message, 60000 if "failed" in message else 15000)
        if self.tab != LIVE and not self.fullscreen:
            self._load_current()

    # Refresh
    def _current_part(self):
        """The part of the playlist the view on show comes from: what its update button updates."""
        if self.tab == LIVE:
            return db.GUIDE if self.live_view == GUIDE else "live"
        return self.tab

    def _update_refresh_tip(self):
        name = db.PART_NAMES[self._current_part()]
        self.update_button.setToolTip(f"Update {name} now  (F5)\nThe arrow: other parts, everything (Shift+F5), "
                                      "and when updates happen by themselves")

    def _update_policies(self):
        return {part: self.prefs[f"update_{part}"] for part in db.PARTS}

    def _auto_update(self, opening=False):
        """Whatever the schedule in Settings › Updates says is due."""
        due = db.parts_due(self.lib.conn, self._update_policies(), opening)
        if due:
            self.refresh(due)

    def refresh_part(self, part):
        """Update one part (channels, guide, movies or series) of the playlist on show."""
        if self.source_id is None:
            self.open_sources()
            return
        self.statusBar().showMessage(f"Updating {db.PART_NAMES[part]}…", 5000)
        self.refresh({self.source_id: {part}})

    def refresh_all(self):
        """Everything, for every playlist."""
        self.refresh({s["id"]: set(db.PARTS) for s in self.lib.sources()})

    def refresh(self, jobs):
        """jobs: {source id: {parts}}."""
        jobs = {sid: set(parts) for sid, parts in jobs.items() if parts}
        if not jobs:
            return
        if self.importer and self.importer.isRunning():
            for sid, parts in jobs.items():
                self.queued_refresh.setdefault(sid, set()).update(parts)
            return
        self.busy.show()
        self.importer = Importer(jobs, self.prefs["guide_past_days"], self)
        self.importer.progress.connect(lambda m: self.statusBar().showMessage(m))
        self.importer.stage.connect(self._on_import_stage)
        self.importer.done.connect(self._on_import_done)
        self.importer.start()

    def _on_import_stage(self, sid):
        if sid == self.source_id:
            self._reload_categories()

    def _on_import_done(self, messages):
        if self.closing:  # this would start the IMDb worker or a queued refresh again, and exit with them running
            return
        self.busy.setVisible(bool(self.queued_refresh))
        messages += [w for w in (expiry_warning(s) for s in self.lib.sources() if s["kind"] == "xtream") if w]
        text = "   ·   ".join(messages)
        self.statusBar().showMessage(text, 60000 if "failed" in text or "expire" in text else 15000)
        self.guide_view.refresh()
        self._reload_sources()
        if self.settings_dialog:
            self.settings_dialog.set_guide_info(self._guide_summary())
            self.settings_dialog.set_update_times(self._update_times())
        if self.prefs["imdb"]:
            self.imdb_worker.request(download=False)  # match the refreshed movies and series
        if self.queued_refresh:
            pending, self.queued_refresh = self.queued_refresh, {}
            self.refresh(pending)

    def open_sources(self):
        dialog = SourcesDialog(self.lib, self)
        everything = lambda sid: self.refresh({sid: set(db.PARTS)})
        dialog.added.connect(lambda sid: (self._reload_sources(), everything(sid)))
        dialog.edited.connect(lambda sid, changed: (self._reload_sources(), changed and everything(sid)))
        dialog.updateRequested.connect(everything)
        dialog.removed.connect(self._on_source_removed)
        dialog.exec()

    def _on_source_removed(self, sid):
        if self.source_id == sid:
            self.source_id = None
            self.series = None
        if self.playing and self.play_source == sid:
            self._stop_playback()
        self._reload_sources()

    # Live selection / playback
    def _playing_kind(self):
        return self.playing["kind"] if self.playing else None

    def _playing_vod(self):
        """Something with a timeline: a movie, an episode, or a program from the archive."""
        return self._playing_kind() in (db.MOVIE, EPISODE, CATCHUP, RECORDING)

    def _current_row(self):
        index = self.channels_view.currentIndex()
        return index.data(ROW_ROLE) if index.isValid() else None

    def _on_channel_selected(self, current, _previous):
        self._show_info(current.data(ROW_ROLE) if current.isValid() else None)

    def _on_channel_activated(self, index):
        row = index.data(ROW_ROLE)
        if row is None:
            return
        if self._playing_kind() == LIVE and self.playing["id"] == row["id"]:
            self.set_fullscreen(True)
        else:
            self._play_index_in_model(index.row())

    def _play_index_in_model(self, i):
        self.play_row(self.model.rows[i], list(self.model.rows), i)

    def play_row(self, row, play_list, index, sid=None):
        """Play a channel. `sid` is the playlist it came from when that isn't the one shown: last channel and zapping
        replay rows taken before the playlist box changed, and each row's login must come from its own playlist."""
        self._save_resume()
        self.seek_timer.stop()
        if self._playing_kind() == LIVE and self.playing["id"] != row["id"]:
            self.previous = (self.playing, self.play_list, self.play_index, self.play_source)
        sid = self.source_id if sid is None else sid
        source = self.lib.source(sid)
        diagnostics.log.info("Open channel: %s", row["name"])
        chosen = self._external(live=True)
        if chosen and self._play_external(chosen, sources.stream_address(source, row["url"]), row["name"],
                                          source["user_agent"] if source else ""):
            return
        self.playing = dict(row) | {"kind": LIVE}
        self.play_list, self.play_index = play_list, index
        self.play_source = sid
        self._show_video()
        self.video.play(sources.stream_address(source, row["url"]), source["user_agent"] if source else "", live=True)
        if sid is not None:
            self.lib.add_recent(sid, row["name"])
            self._update_recent_count()
        self.transport.set_live(True)
        self._update_transport_record()
        self.transport.set_next(None)
        self.transport.set_paused(False)
        self.transport.setVisible(not self.fullscreen)
        self.episode_model.playing_id = None
        self.model.playing_id = row["id"]
        self.model.refresh_all()
        self.settings.setValue("channel", row["name"])
        self._update_search_marks()
        i = self.model.row_of(lambda r: r["id"] == row["id"])
        if i >= 0 and self.channels_view.currentIndex().row() != i:
            self.channels_view.setCurrentIndex(self.model.index(i))
        self._follow_pending = i < 0
        self._follow_playing()
        self.banner.show()
        self._update_idle()

    def _update_recent_count(self):
        if self.tab != LIVE or self.source_id is None:
            return
        for i in range(self.categories.count()):
            item = self.categories.item(i)
            if item.data(Qt.UserRole) == db.RECENT:
                item.setText(f"Recently watched   {self.lib.recent_count(self.source_id):,}")
                break

    def _follow_playing(self):
        """The Live TV list catches up with a channel it didn't show (played from the search, or zapped to through
        the results): select it, switching to its category. Waits until the list is on screen."""
        if not self._follow_pending or self.tab != LIVE or self.searching or self.fullscreen:
            return
        self._follow_pending = False
        if self._playing_kind() != LIVE or self.play_source != self.source_id:
            return
        pid = self.playing["id"]
        i = self.model.row_of(lambda r: r["id"] == pid)
        if i < 0:
            # Its category (or the folder holding it; All channels when it's hidden or gone).
            self.groups[LIVE] = self.playing.get("grp") or db.ALL
            self._reload_categories(load=False)
            if self.categories.currentItem() is not None:
                self.categories.scrollToItem(self.categories.currentItem(), QAbstractItemView.PositionAtCenter)
            self._load_channels(top=True)
            i = self.model.row_of(lambda r: r["id"] == pid)
            if i < 0 and self.groups[LIVE] != db.ALL:
                self.groups[LIVE] = db.ALL
                self._reload_categories(load=False)
                self._load_channels(top=True)
                i = self.model.row_of(lambda r: r["id"] == pid)
        if i >= 0:
            self.channels_view.setCurrentIndex(self.model.index(i))
            self.channels_view.scrollTo(self.model.index(i), QAbstractItemView.PositionAtCenter)

    def zap(self, step):
        if self._playing_kind() == CATCHUP:
            self._step_programme(step)
            return
        if not self.play_list:
            return
        i = self.play_index + step
        if self._playing_vod():
            if 0 <= i < len(self.play_list):
                self._play_vod_entry(self.play_list[i], self.play_list, i, fullscreen=self.fullscreen,
                                     sid=self.play_source)
            else:
                self.video.osd("No more episodes" if step > 0 else "First episode", 1500)
            return
        i %= len(self.play_list)
        self.play_row(self.play_list[i], self.play_list, i, sid=self.play_source)

    def last_channel(self):
        if self._playing_kind() == CATCHUP:
            self._go_live()
        elif self.previous:
            row, play_list, index, sid = self.previous
            self.play_row(row, play_list, index, sid=sid)

    def _banner_content(self):
        p = self.playing
        if not p:
            return None
        if p["kind"] == LIVE:
            now = int(time.time())
            items = self.lib.schedule(self.play_source, p["epg_key"], now, now + 12 * 3600)[:3]
            cur = next((i for i in items if i["start"] <= now < i["stop"]), None)
            later = [i for i in items if i["start"] > now]
            if cur:
                now_block, title = (cur["start"], cur["stop"]), cur["title"] or "No information"
            else:
                # No guide data: show the current hour, like a placeholder guide slot.
                hour = int(datetime.now().replace(minute=0, second=0, microsecond=0).timestamp())
                now_block, title = (hour, hour + 3600), "No information"
            if later:
                nxt = (later[0]["start"], later[0]["stop"], later[0]["title"])
            else:
                nxt = (now_block[1], now_block[1] + 3600, "No information")
            return {"live": True, "logo": p["logo"], "name": p["name"], "number": p["num"],
                    "title": title, "now": now_block, "next": nxt, "paused": self.video.paused,
                    "volume": self.video.volume, "muted": self.video.muted, **self._track_names()}
        pos, dur = p.get("pos") or 0.0, p.get("dur") or 0.0
        if self._drag is not None and dur:
            pos = self._drag * dur  # preview where the drag will land
        return {"live": False, "logo": p["poster"], "name": p["title"], "title": p["title"],
                "subtitle": p["subtitle"], "position": pos, "duration": dur, "paused": self.video.paused,
                "ends_at": time.time() + (dur - pos) if dur else None,
                "has_next": True if p["kind"] == CATCHUP else (
                    self.play_index + 1 < len(self.play_list) if p["kind"] == EPISODE else None),
                "volume": self.video.volume, "muted": self.video.muted,
                "seek_run": self._seek_run if self.seek_run_timer.isActive() else None, **self._track_names()}

    def _track_names(self):
        """Banner buttons: shown when there is a choice (2+ audio tracks, any subtitles)."""
        audio, subs = self.video.tracks("audio"), self.video.tracks("sub")
        current_audio, current_sub = self.video.current_track("audio"), self.video.current_track("sub")
        return {
            "audio": (track_name(current_audio) if current_audio else "Off") if len(audio) > 1 else None,
            "subs": (track_name(current_sub) if current_sub else "Off") if subs else None,
        }

    # Audio and subtitle tracks
    def _on_tracks_changed(self):
        audio, subs = self.video.tracks("audio"), self.video.tracks("sub")
        current_audio, current_sub = self.video.current_track("audio"), self.video.current_track("sub")
        self.transport.set_tracks(track_name(current_audio) if current_audio else "", len(audio),
                                  track_name(current_sub) if current_sub else "", len(subs))

    def _menu(self):
        """A popup menu; in fullscreen it uses TV-sized text to match the banner."""
        menu = QMenu(self)
        if self.fullscreen:
            if self._big_icons is None:
                self._big_icons = BigMenuIcons(QStyleFactory.create("Fusion"))
            menu.setStyle(self._big_icons)  # icons to match the text
            menu.setStyleSheet(f"QMenu {{ font-size: {14 * THEME.scale:.0f}pt; }}"
                               "QMenu::item { padding: 10px 28px 10px 36px; }")
        return menu

    @staticmethod
    def _menu_header(menu, text):
        """A bold, non-clickable heading (QMenu.addSection draws only a line in this style)."""
        if menu.actions():
            menu.addSeparator()
        action = menu.addAction(text)
        action.setEnabled(False)
        font = QFont(action.font())
        font.setBold(True)
        action.setFont(font)

    def _track_menu(self, kind):
        menu = self._menu()
        tracks = self.video.tracks(kind)
        self._menu_header(menu, "Audio" if kind == "audio" else "Subtitles")
        if kind == "sub":
            menu.addAction(icons.icon("settings"), "Subtitle settings…", self.open_subtitle_settings)
            menu.addAction(icons.icon("plus"), "Load subtitle file…", self._load_subtitle_file)
            menu.addSeparator()
            off = menu.addAction("Off", lambda: self._select_track("sub", None))
            off.setCheckable(True)
            off.setChecked(not any(t["selected"] for t in tracks))
        for t in tracks:
            action = menu.addAction(track_label(t), lambda tid=t["id"]: self._select_track(kind, tid))
            action.setCheckable(True)
            action.setChecked(t["selected"])
        if not tracks:
            menu.addAction("None in this stream").setEnabled(False)
        return menu

    def _track_menu_at_button(self, kind, button):
        menu = self._track_menu(kind)
        size = menu.sizeHint()
        pos = button.mapToGlobal(QPoint(button.width() - size.width(), -size.height()))
        menu.exec(pos)

    def _track_menu_on_banner(self, kind, key):
        """Open a track menu just above its banner button (fullscreen)."""
        rect = self.banner.button_rect(key)
        menu = self._track_menu(kind)
        if rect is not None:
            dpr = self.video.devicePixelRatioF()
            size = menu.sizeHint()
            anchor = QPoint(int(rect.right() / dpr) - size.width(), int(rect.top() / dpr) - size.height() - 8)
            menu.exec(self.video.mapToGlobal(anchor))
        else:
            menu.exec(self.video.mapToGlobal(self.video.rect().center()))
        self.banner.show()

    def _select_track(self, kind, track_id):
        self.video.select_track(kind, track_id)
        track = next((t for t in self.video.tracks(kind) if t["id"] == track_id), None)
        what = "Audio" if kind == "audio" else "Subtitles"
        self.video.osd(f"{what}: {track_label(track) if track else 'Off'}", 2000)

    def _cycle_track(self, kind):
        tracks = self.video.tracks(kind)
        if not self.playing or not tracks or (kind == "audio" and len(tracks) < 2):
            self.video.osd("No other audio tracks" if kind == "audio" else "No subtitles in this stream", 1500)
            return
        ids = [t["id"] for t in tracks] + ([None] if kind == "sub" else [])
        current = self.video.current_track(kind)
        i = ids.index(current["id"]) if current else len(ids) - 1
        self._select_track(kind, ids[(i + 1) % len(ids)])

    def _video_menu(self):
        if not self.playing:
            return
        menu = self._menu()
        menu.addAction("Play" if self.video.paused else "Pause", self._toggle_pause)
        audio = self._track_menu("audio")
        audio.setTitle("Audio")
        menu.addMenu(audio)
        subs = self._track_menu("sub")
        subs.setTitle("Subtitles")
        menu.addMenu(subs)
        menu.addSeparator()
        if self.fullscreen:
            menu.addAction(icons.icon("fullscreen"), "Exit fullscreen", lambda: self.set_fullscreen(False))
        else:
            menu.addAction(icons.icon("fullscreen"), "Fullscreen", lambda: self.set_fullscreen(True))
        if self._playing_vod():
            menu.addAction("Start over", lambda: self._seek(0, absolute=True))
            speed = menu.addMenu(f"Speed  ·  {speed_text(self.video.speed)}")
            for s in SPEEDS:
                action = speed.addAction(speed_text(s) + ("  (normal)" if s == 1 else ""),
                                         lambda s=s: self._set_speed(s))
                action.setCheckable(True)
                action.setChecked(abs(self.video.speed - s) < 0.01)
        picture = menu.addMenu(f"Picture  ·  {PICTURE_MODES[self.video.picture][0].split('  ')[0]}")
        for key, (label, _props) in PICTURE_MODES.items():
            action = picture.addAction(label, lambda k=key: self._set_picture(k))
            action.setCheckable(True)
            action.setChecked(self.video.picture == key)
        self._add_playing_record_actions(menu)
        if self._playing_kind() == CATCHUP:
            menu.addAction("Previous program", lambda: self.zap(-1))
            menu.addAction("Next program", lambda: self.zap(1))
            menu.addAction(icons.icon("live"), "Go live", self._go_live)
        menu.addAction(icons.icon("info"), "Playback info", lambda: self.video.osd("\n".join(self.video.playback_info()), 8000))
        self._sleep_menu(menu)
        menu.addAction(icons.icon("stop"), "Stop", lambda: (self.set_fullscreen(False), self._stop_playback()))
        menu.exec(QCursor.pos())

    # Another player (Settings › Video)
    def _external(self, live=False):
        """(key, program) of the player chosen for movies and episodes (for live TV and catch-up when that's
        ticked too), or None to play in StreamPilot."""
        key = self.prefs["external_player"]
        if not key or (live and not self.prefs["external_live"]):
            return None
        return key, self.prefs["external_player_path"] or externals.find(key)

    def _play_external(self, chosen, url, title, user_agent="", start=0.0, local=False):
        """True once the other player has it (or the address was refused: nothing plays); False (StreamPilot plays
        it) when it can't be started. local=True: a recording's file."""
        key, program = chosen
        try:
            externals.play(key, program, url, title, user_agent, start, local=local)
        except externals.BlockedAddress as e:
            self.statusBar().showMessage(str(e), 8000)
            return True
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"The other player couldn't be opened, so StreamPilot plays it.\n\n{e}")
            return False
        if self.playing:
            self._stop_playback()  # not both at once (and one provider connection)
        self.set_fullscreen(False)
        name = externals.PLAYERS[key][0] if key in externals.PLAYERS else os.path.splitext(
            os.path.basename(program or ""))[0]
        self.statusBar().showMessage(f"Opened “{title}” in {name}" + (f" from {duration_text(start)}" if start >= 1
                                                                      else ""), 8000)
        return True

    def _transport_record(self):
        """The control bar's Record button: the record choices for what's playing, as a menu above it."""
        if not self.playing:
            return
        menu = self._menu()
        self._add_playing_record_actions(menu)
        if not menu.actions():
            menu.addAction("This program can't be recorded").setEnabled(False)
        button = self.transport.record_button
        menu.exec(button.mapToGlobal(QPoint(0, -menu.sizeHint().height())))

    def _update_transport_record(self):
        p, kind = self.playing, self._playing_kind()
        if kind == LIVE and self.play_source is not None:
            self.transport.set_recording(self.lib.running_recording(self.play_source, p["name"]) is not None)

    def _add_playing_record_actions(self, menu):
        """Right-click the video: record the program on now, or download the catch-up program playing."""
        p, kind = self.playing, self._playing_kind()
        if kind == CATCHUP:
            programme = {"start": p["start"], "stop": p["stop"], "title": p["title"]}
            self._add_record_actions(menu, p["channel"], programme, sid=self.play_source)
        elif kind == LIVE:
            self._add_channel_record_actions(menu, p, sid=self.play_source)

    def _add_channel_record_actions(self, menu, channel, sid=None, with_current=True):
        """Record a channel from now: its current program when the guide has one, and always a set time
        (30 minutes to 3 hours, or a custom time), so a channel without a guide can be recorded too.
        with_current=False: the menu already offers the current program."""
        sid = self.source_id if sid is None else sid
        if sid is None or channel is None:
            return
        running = self.lib.running_recording(sid, channel["name"])
        if running is not None:
            if not any(a.text() == "Stop recording" for a in menu.actions()):  # not offered just above already
                menu.addAction(icons.icon("stop"), "Stop recording", lambda: self._stop_recording(running["id"]))
            return
        now = int(time.time())
        epg_key = field(channel, "epg_key")
        current = next((i for i in self.lib.schedule(sid, epg_key, now, now + 1) if i["start"] <= now < i["stop"]),
                       None) if epg_key else None
        if current is not None and with_current:
            self._add_record_actions(menu, channel, current, sid=sid)
        record = menu.addMenu(icons.icon("record", RECORD_RED), "Record this channel for")
        for minutes in RECORD_NOW_CHOICES:
            record.addAction(f"{minutes} minutes" if minutes < 60 else f"{minutes // 60} hour{'s' * (minutes > 60)}",
                             lambda m=minutes: self._record_for(channel, m, sid))
        record.addSeparator()
        record.addAction("Custom time…", lambda: self._record_for_custom(channel, sid))

    def _record_for_custom(self, channel, sid=None):
        if self.fullscreen:
            self.set_fullscreen(False)
        dialog = RecordTimeDialog(channel["name"], self)
        if dialog.exec() == QDialog.Accepted and dialog.minutes():
            self._record_for(channel, dialog.minutes(), sid)

    def _set_speed(self, speed):
        self.video.set_speed(speed)
        self.video.osd(f"Speed {speed_text(self.video.speed)}", 1500)

    def _step_speed(self, step):
        self.video.osd(f"Speed {speed_text(self.video.step_speed(step))}", 1500)

    def _set_picture(self, mode):
        self.video.set_picture(mode)
        self.video.osd(PICTURE_MODES[mode][0].split("  ")[0], 1500)

    def _load_subtitle_file(self):
        """Pick a subtitle file (.srt and the like) to show with what's playing."""
        if not self.playing:
            return
        folder = str(self.settings.value("subtitles/folder", "") or "")
        path, _ = QFileDialog.getOpenFileName(self, "Load subtitle file", folder, SUBTITLE_FILES)
        if not path:
            return
        self.settings.setValue("subtitles/folder", os.path.dirname(path))
        name = os.path.basename(path)
        if self.video.add_subtitle(path):
            self.video.osd(f"Subtitles: {name}", 2500)
            self.statusBar().showMessage(f"Subtitles loaded from {name}", 5000)
        else:
            self.video.osd(f"Couldn't read {name}", 3000)
            self.statusBar().showMessage(f"Couldn't read {name}: it isn't a subtitle file mpv understands", 8000)

    def _show_programme(self, p):
        """A program picked in the schedule, the guide or a search opens in the schedule under the player (its
        times, its description, what a double-click does), and Watch and Record act on it. The block above keeps
        what's on now, so nothing moves under the mouse between the two clicks of a double-click."""
        self.picked = True
        item = self._schedule_item(p["start"])
        if item is not None:
            self.schedule.setCurrentItem(item)
            self.schedule_delegate.set_open(p["start"])
            self.schedule.scrollToItem(item)
            if self.schedule_delegate.closing:
                self._close_rows_timer.start(QApplication.doubleClickInterval() + 80)
        watchable = self.info_row is not None and db.catchup_ok(self.info_row, p)
        self.picked_programme = p if watchable else None
        self.day_bar.watch.setVisible(watchable)
        self._recordable = p if self.info_row is not None else None
        self._update_record_picked()

    def _close_other_rows(self):
        """The row open before the picked one closes, the list scrolled so the picked row stays where it is."""
        item = self.schedule.currentItem()
        top = self.schedule.visualItemRect(item).top() if item is not None else None
        self.schedule_delegate.close_rest()
        if item is not None:
            bar = self.schedule.verticalScrollBar()
            bar.setValue(bar.value() + self.schedule.visualItemRect(item).top() - top)

    def _schedule_item(self, start):
        for i in range(self.schedule.count()):
            item = self.schedule.item(i)
            p = item.data(Qt.UserRole)
            if p and p["start"] == start:
                return item
        return None

    def _update_record_picked(self):
        """The info panel's Record button for the picked program: Record, Cancel / Stop, or Download."""
        p, row, button = self._recordable, self.info_row, self.day_bar.record
        label = None
        if p is not None and row is not None and self.source_id is not None:
            if p["stop"] > time.time():
                active = self.lib.find_recording(self.source_id, row["name"], p["start"])
                label = ("Record" if active is None else
                         "Stop recording" if active["status"] == "recording" else "Cancel recording")
            elif db.catchup_ok(row, p):
                label = "Download"
        button.setVisible(label is not None)
        if label:
            button.setText(GAP + label)
            button.setToolTip({"Download": "Save this program from the archive to your recordings"}.get(
                label, "Record this program  ·  Recordings at the top lists them"))

    def _resume_download(self, rec_id):
        """Carry on with a download that was stopped or cut off, after what's already saved."""
        self.lib.update_recording(rec_id, status="scheduled", error="")
        self._tick_recordings()

    def _download_selected(self):
        row = self._current_vod()
        if row is not None and row["kind"] == db.MOVIE:
            self._download(db.MOVIE, row)

    def _record_picked(self):
        p, row = self._recordable, self.info_row
        if p is None or row is None:
            return
        active = self.lib.find_recording(self.source_id, row["name"], p["start"]) if p["stop"] > time.time() else None
        if active is not None:
            self._stop_recording(active["id"])
        else:
            self._record(row, p, "live" if p["stop"] > time.time() else "catchup")
        self._update_record_picked()

    def _watch_picked(self):
        if self.picked_programme is not None:
            self._play_catchup(self.info_row, self.picked_programme)

    def _activate_schedule_item(self, item):
        """A double-click in the schedule does what Enter does in the TV guide."""
        p = item.data(Qt.UserRole) if item is not None else None
        if p is not None and self.info_row is not None:
            self._activate_programme(self.info_row, p)

    def _show_info(self, row):
        self.schedule.clear()
        self.schedule_delegate.reset()
        self._close_rows_timer.stop()
        self.info_row, self.picked, self.picked_programme = row, False, None
        self.day_bar.watch.hide()
        self._recordable = None
        self.day_bar.record.hide()
        if row is None:
            for label in (self.info_title, self.info_now, self.info_desc, self.info_meta):
                label.clear()
            self.info_when.clear()
            self.now_box.hide()
            self.info_logo.set_channel("", "")
            self.day_bar.hide()
            return
        days = row["archive_days"]
        clean, tags = name_and_tags(row["name"])
        number = (f'<span style="font-family:{css_family("num")}; color:{THEME.dim.name()}">'
                  f'{html.escape(str(row["num"]))}</span>&nbsp;&nbsp;&nbsp;')
        self.info_title.setText(number + html.escape(clean))
        meta = list(tags) + ([f"Catch-up, {days} day{'s' * (days != 1)}"] if days else [])
        self.info_meta.setText("   ·   ".join(meta))
        self.info_meta.setVisible(bool(meta))
        self.info_logo.set_channel(row["logo"], clean)
        now = int(time.time())
        first, last = self.lib.guide_range(self.source_id, row["epg_key"]) if row["epg_key"] else (None, None)
        self.day_bar.setVisible(first is not None)
        if first is not None:
            self.day_bar.set_range(day_offset(first), day_offset(last))
        start, stop = day_bounds(self.day_bar.day)
        if self.day_bar.day == 0:
            stop = now + 24 * 3600
        items = self.lib.schedule(self.source_id, row["epg_key"], start, stop)
        current = self._show_now(row, first is not None)
        current_item = None
        for p in items:
            item = QListWidgetItem(f"{hhmm(p['start'])}    {p['title']}")
            item.setData(Qt.UserRole, dict(p))
            if current and p["start"] == current["start"]:
                current_item = item
            self.schedule.addItem(item)
        self._refresh_schedule_marks()
        if current_item:
            self.schedule.scrollToItem(current_item, QAbstractItemView.PositionAtTop)

    def _show_now(self, row, has_guide=True):
        """The block above the schedule: what's on now on this channel, folded away when nothing is."""
        now = int(time.time())
        current = next((p for p in self.lib.schedule(self.source_id, row["epg_key"], now, now + 1)
                        if p["start"] <= now < p["stop"]), None) if row["epg_key"] else None
        if current:
            self.info_kicker.setText("On now")
            self.info_kicker.color_key = "accent_text"
            self.info_kicker.update()
            self.info_now.setText(current["title"] or "No title")
            self.info_when.set_times(current["start"], current["stop"])
            descr = (current["descr"] or "").strip()
            self.info_desc.setText(descr)
            for w in (self.info_kicker, self.info_now, self.info_when):
                w.show()
            self.info_desc.setVisible(bool(descr))
            self.now_box.show()
        elif not has_guide:
            for w in (self.info_kicker, self.info_now, self.info_when):
                w.hide()
            self.info_desc.setText("No guide information for this channel")
            self.info_desc.show()
            self.now_box.show()
        else:
            self.now_box.hide()
        return current

    def _refresh_schedule_marks(self):
        """The marks after the times: a reminder, or in the archive (double-click watches from the start)."""
        row = self.info_row
        if row is None:
            return
        now = time.time()
        reminded = self.lib.reminder_keys(self.source_id) if self.source_id is not None else set()
        for i in range(self.schedule.count()):
            item = self.schedule.item(i)
            p = item.data(Qt.UserRole)
            if (row["epg_key"], p["start"]) in reminded:
                mark, tip = "bell", "Reminder set: double-click to cancel it"
            elif db.catchup_ok(row, p, now):
                mark, tip = "catchup", "In the provider's archive: double-click to watch from the start"
            else:
                mark, tip = "", ""
            item.setData(MARK_ROLE, mark)
            item.setToolTip(tip)

    def _toggle_favorite(self, row=None):
        row = row or self._current_row()
        if row is None or self.source_id is None:
            return
        added = self.lib.toggle_favorite(self.source_id, row["name"])
        self.model.favorites = self.lib.favorite_names(self.source_id)
        self.model.refresh_all()
        self.search_page.set_favorites(LIVE, self.model.favorites)
        fav_item = self.categories.item(0)
        if fav_item and self.tab == LIVE:
            fav_item.setText(f"Favorites   {len(self.model.favorites):,}")
        self._favorite_message(added, row["name"])

    def _favorite_message(self, added, name):
        message = f"{'Added to' if added else 'Removed from'} favorites: {name}"
        self.statusBar().showMessage(message, 4000)
        if self.fullscreen:
            self.video.osd(message, 2000)

    def _channel_menu(self, pos):
        index = self.channels_view.indexAt(pos)
        row = index.data(ROW_ROLE) if index.isValid() else None
        if row is None:
            return
        menu = QMenu(self)
        menu.addAction(icons.icon("play"), "Play", lambda: self._play_index_in_model(index.row()))
        menu.addAction(icons.icon("fullscreen"), "Play fullscreen", lambda: (self._play_index_in_model(index.row()), self.set_fullscreen(True)))
        fav = "Remove from favorites" if row["name"] in self.model.favorites else "Add to favorites"
        menu.addAction(icons.icon("star"), fav, lambda: self._toggle_favorite(row))
        menu.addSeparator()
        self._add_channel_record_actions(menu, row)
        menu.addSeparator()
        menu.addAction("Copy stream URL", lambda: self._copy_url(row["url"]))
        menu.exec(self.channels_view.viewport().mapToGlobal(pos))

    def _copy_url(self, url):
        address = sources.stream_address(self.lib.source(self.source_id), url)
        QGuiApplication.clipboard().setText(address)
        if address != url:
            self.statusBar().showMessage("Copied. The address includes your login: share it with care.", 8000)

    # The TV guide grid
    def _on_guide_current(self, row, programme):
        if row is None:
            self._show_info(None)
            return
        i = self.model.row_of(lambda r: r["id"] == row["id"])
        if i >= 0 and self.channels_view.currentIndex().row() != i:
            selection = self.channels_view.selectionModel()
            selection.blockSignals(True)
            self.channels_view.setCurrentIndex(self.model.index(i))
            selection.blockSignals(False)
        self.day_bar.show_day(day_offset(programme["start"]) if programme else 0)
        self._show_info(row)
        if programme is not None and not programme["start"] <= time.time() < programme["stop"]:
            self._show_programme(programme)

    def _on_guide_activated(self, row, programme):
        self._activate_programme(row, programme)

    def _activate_programme(self, row, programme):
        """Enter in the guide, or a double-click in the schedule: what's on now plays (fullscreen when it already
        does), a past program plays from the archive, a later one gets a reminder."""
        now = time.time()
        if programme is not None and programme["stop"] <= now:
            if db.catchup_ok(row, programme):
                self._play_catchup(row, programme)
            else:
                self.statusBar().showMessage(f"“{programme['title']}” isn't in the provider's archive", 6000)
        elif programme is not None and programme["start"] > now:
            self._toggle_reminder(row, programme)
        elif self._playing_kind() == LIVE and self.playing["id"] == row["id"]:
            self.set_fullscreen(True)
        else:
            self._play_channel_of(row)

    def _guide_menu(self, row, programme, pos):
        if row is None:
            return
        menu = QMenu(self)
        now = time.time()
        menu.addAction(icons.icon("play"), "Play", lambda: self._play_channel_of(row))
        menu.addAction(icons.icon("fullscreen"), "Play fullscreen", lambda: (self._play_channel_of(row), self.set_fullscreen(True)))
        if programme is not None:
            menu.addSeparator()
            if db.catchup_ok(row, programme):
                menu.addAction(icons.icon("catchup"), "Watch from start", lambda: self._play_catchup(row, programme))
            if programme["start"] > now:
                reminded = (row["epg_key"], programme["start"]) in self.guide_view.reminders
                menu.addAction(icons.icon("bell"), "Cancel reminder" if reminded else "Remind me",
                               lambda: self._toggle_reminder(row, programme))
            self._add_record_actions(menu, row, programme)
        if programme is None or programme["start"] <= now < programme["stop"]:  # recording from now
            menu.addSeparator()
            self._add_channel_record_actions(menu, row, with_current=programme is None)
        menu.addSeparator()
        fav = row["name"] in self.model.favorites
        menu.addAction(icons.icon("star"), "Remove from favorites" if fav else "Add to favorites", lambda: self._toggle_favorite(row))
        menu.addAction(icons.icon("recent"), "Go to now  (Home)", self.guide_view.go_now)
        menu.exec(pos)

    def _schedule_menu(self, pos):
        item = self.schedule.itemAt(pos)
        row = self.info_row
        if item is None or row is None:
            return
        programme = item.data(Qt.UserRole)
        menu = QMenu(self)
        if db.catchup_ok(row, programme):
            menu.addAction(icons.icon("catchup"), "Watch from start", lambda: self._play_catchup(row, programme))
        if programme["start"] > time.time():
            reminded = (row["epg_key"], programme["start"]) in self.lib.reminder_keys(self.source_id)
            menu.addAction(icons.icon("bell"), "Cancel reminder" if reminded else "Remind me",
                           lambda: self._toggle_reminder(row, programme))
        self._add_record_actions(menu, row, programme)
        menu.addAction(icons.icon("play"), "Play", lambda: self._play_channel_of(row))
        menu.exec(self.schedule.viewport().mapToGlobal(pos))

    # Recording: live programs as they air, and downloads from the archive
    def _freeze_context(self):
        """For freeze.log (read from another thread while the window is stuck): what was on, and the settings."""
        p = self.playing or {}
        return {"Playing": f"{p.get('kind', 'nothing')}: {p.get('title') or p.get('name') or ''}",
                "Stream": self.video.stream_info, "Fullscreen": self.fullscreen,
                "Video settings": {k: self.prefs.get(k) for k in ("hdr_output", "smooth_motion", "picture_quality",
                                                                  "super_resolution", "decoder", "external_player")},
                "Recordings running": len(self.recorders)}

    def _recover_recordings(self):
        """At start: a recording that was running when StreamPilot closed keeps what it saved."""
        for r in self.lib.recordings():
            if r["status"] == "recording":
                size = os.path.getsize(r["path"]) if r["path"] and os.path.isfile(r["path"]) else 0
                self.lib.update_recording(r["id"], status="stopped" if size else "failed", size=size,
                                          error="StreamPilot was closed")

    def _add_record_actions(self, menu, channel, programme, sid=None):
        """Record / Cancel / Stop / Download entries for one program of a channel."""
        sid = self.source_id if sid is None else sid
        if programme is None or channel is None or sid is None:
            return
        now = time.time()
        if programme["stop"] > now:
            active = self.lib.find_recording(sid, channel["name"], programme["start"])
            if active is not None:
                label = "Stop recording" if active["status"] == "recording" else "Cancel recording"
                menu.addAction(icons.icon("stop"), label, lambda: self._stop_recording(active["id"]))
            else:
                label = "Record" if programme["start"] > now else "Record  (from now to the end)"
                menu.addAction(icons.icon("record", RECORD_RED), label, lambda: self._record(channel, programme, sid=sid))
        elif db.catchup_ok(channel, programme):
            menu.addAction(icons.icon("record", RECORD_RED), "Download from the archive",
                           lambda: self._record(channel, programme, "catchup", sid=sid))

    def _record(self, channel, programme, kind="live", sid=None):
        """Add a program to the recordings: live ones start at their time, archive downloads start now."""
        sid = self.source_id if sid is None else sid
        if sid is None:
            return
        title = field(programme, "title") or channel["name"]
        if kind == "catchup" and not db.catchup_ok(channel, programme):
            self.statusBar().showMessage(f"“{title}” isn't in the provider's archive", 6000)
            return
        if kind == "live" and programme["stop"] <= time.time():
            self.statusBar().showMessage(f"“{title}” has already ended", 6000)
            return
        prog = {"epg_key": field(channel, "epg_key") or "", "start": int(programme["start"]),
                "stop": int(programme["stop"]), "title": title}
        if self.lib.add_recording(sid, kind, channel["name"], prog) is None:
            self.statusBar().showMessage(f"“{title}” is already in the recordings", 6000)
            return
        if kind == "catchup":
            message = f"Downloading “{title}” from the archive  ·  Recordings to follow it"
        elif programme["start"] > time.time():
            message = f"Will record “{title}” on {channel['name']}, {when_text(prog['start'], prog['stop'])}"
        else:
            message = f"Recording “{title}” on {channel['name']} until {hhmm(prog['stop'])}"
        self._record_notice(message)
        self._tick_recordings()

    def _record_for(self, channel, minutes, sid=None):
        """Record a channel from now for a set time (any channel, with or without a guide)."""
        now = int(time.time())
        self._record(channel, {"start": now, "stop": now + minutes * 60,
                               "title": f"{channel['name']} {datetime.now():%d %b %H%M}"},
                     sid=self.source_id if sid is None else sid)

    def _stop_recording(self, rec_id):
        """Stop a running recording (keeping what's saved), or take a waiting one off the list."""
        rec = self.recorders.get(rec_id)
        if rec is not None:
            rec.stop()
            self._record_notice("Recording stopped; what was saved is kept")
        else:
            row = self.lib.recording(rec_id)
            if row is not None and row["status"] == "scheduled":
                self.lib.delete_recording(rec_id)
                self._record_notice(f"Recording canceled: “{row['title']}”")
        self._tick_recordings()

    def _tick_recordings(self):
        """Start the recordings that are due, and note the ones that have finished."""
        if self.closing:
            return
        now = time.time()
        downloading = any(self._recording_kinds.get(i) in DOWNLOAD_KINDS for i in self.recorders)
        for r in self.lib.scheduled_recordings():
            if r["kind"] in DOWNLOAD_KINDS:
                if downloading:  # one movie or episode at a time: each download is one of the provider's connections
                    continue
                downloading = True
            if r["kind"] == "live" and r["start"] - PAD_BEFORE > now:
                continue
            if r["kind"] == "live" and now >= r["stop"] + PAD_AFTER:
                self.lib.update_recording(r["id"], status="missed")
                continue
            self._start_recording(r)
        for rec_id, rec in list(self.recorders.items()):
            if rec.is_alive():
                continue
            del self.recorders[rec_id]
            kind = self._recording_kinds.pop(rec_id, None)
            self.lib.update_recording(rec_id, status=rec.state, size=rec.size, error=rec.error)
            row = self.lib.recording(rec_id)
            title = row["title"] if row else "Recording"
            if kind in DOWNLOAD_KINDS:
                self._record_notice({"done": f"Downloaded: “{title}”", "stopped": f"Download stopped: “{title}”"}.get(
                    rec.state, f"Download failed: “{title}”{': ' + rec.error if rec.error else ''}"))
                QTimer.singleShot(0, self._tick_recordings)  # the next one in the queue starts now
            else:
                self._record_notice({"done": f"Recorded: “{title}”", "stopped": f"Recording stopped: “{title}”"}.get(
                    rec.state, f"Recording failed: “{title}”{': ' + rec.error if rec.error else ''}"))
        waiting = bool(self.lib.scheduled_recordings())
        self.keep_awake.set(bool(self.recorders) or (waiting and self.prefs["record_keep_awake"]))
        self._update_recordings_button()
        self._update_transport_record()
        if self._recordable is not None:
            self._update_record_picked()
        keys = self.lib.recording_keys(self.source_id) if self.source_id is not None else set()
        if keys != self.guide_view.recordings:
            self.guide_view.recordings = keys
            self.guide_view.viewport().update()

    def _start_recording(self, r):
        if r["kind"] in DOWNLOAD_KINDS:
            self._start_download(r)
            return
        source = self.lib.source(r["source_id"])
        channel = self.lib.channel_by_name(r["source_id"], r["channel"]) if source else None
        if channel is None:
            self.lib.update_recording(r["id"], status="failed", error="The channel isn't in the playlist any more")
            return
        try:
            if r["kind"] == "catchup":
                begin = r["start"] // 60 * 60
                minutes = max(1, math.ceil((r["stop"] - begin) / 60))
                url = sources.catchup_url(source, channel, begin, minutes)
                until, deadline = None, time.time() + (r["stop"] - begin) + CATCHUP_SLACK
            else:
                url = sources.stream_address(source, channel["url"])
                until, deadline = r["stop"] + PAD_AFTER, None
            folder = record_folder(self.prefs)
            os.makedirs(folder, exist_ok=True)
            path = unique_path(folder, file_name(r["channel"], r["title"], r["start"]))
            rec = Recorder(url, source["user_agent"], path, until=until, deadline=deadline)
        except (sources.SourceError, RecordingError, OSError) as e:
            self.lib.update_recording(r["id"], status="failed", error=str(e))
            self._record_notice(f"Couldn't record “{r['title']}”: {e}")
            return
        rec.start()
        self.recorders[r["id"]] = rec
        self._recording_kinds[r["id"]] = r["kind"]
        self.lib.update_recording(r["id"], status="recording", path=path)
        self._record_notice(f"Downloading “{r['title']}”" if r["kind"] == "catchup"
                            else f"Recording “{r['title']}” on {r['channel']}")

    # Downloads: movies and episodes saved to the recordings folder, one at a time
    def _download(self, kind, row, sid=None, quiet=False):
        """Add a movie (a vod row) or an episode (an episodes row, with the series' name in `series`) to the
        downloads. Returns True when it was added."""
        sid = self.source_id if sid is None else sid
        if sid is None or not row["xid"]:
            return False
        done = self.lib.downloaded(sid, kind, row["xid"])
        if done is not None and done["path"] and os.path.isfile(done["path"]):
            if not quiet:
                self.statusBar().showMessage(f"Already downloaded: “{done['title']}”  ·  Recordings to play it", 8000)
            return False
        if kind == EPISODE:
            series = field(row, "series") or (self.series["name"] if self.series else "") or "Series"
            where = f"S{row['season']:02d}E{row['episode']:02d}" if row["season"] is not None else ""
            title = "  ".join(x for x in (where, row["title"]) if x) or where or "Episode"
            channel = series
        else:
            title, channel = row["name"], "Movie"
        now = int(time.time())
        added = self.lib.add_recording(sid, kind, channel, {"start": now, "stop": now, "title": title},
                                       xid=str(row["xid"]))
        if added is None:
            if not quiet:
                self.statusBar().showMessage(f"“{title}” is already in the downloads", 6000)
            return False
        if not quiet:
            waiting = sum(1 for r in self.lib.scheduled_recordings() if r["kind"] in DOWNLOAD_KINDS) - 1
            self._record_notice(f"Downloading “{title}”" + (f"  ·  after {waiting} more in the queue" if waiting > 0
                                                            else "") + "  ·  Recordings to follow it")
        self._tick_recordings()
        return True

    def _download_episodes(self, episodes, series_name, sid=None):
        added = sum(self._download(EPISODE, dict(e) | {"series": series_name}, sid=sid, quiet=True) for e in episodes)
        self._record_notice(f"Downloading {added} episode{'s' * (added != 1)} of {series_name}, one after another"
                            if added else "Those episodes are already downloaded or in the queue")

    def _start_download(self, r):
        sid = r["source_id"]
        source = self.lib.source(sid)
        item = None
        if source is not None:
            item = self.lib.vod_item(sid, db.MOVIE, r["xid"]) if r["kind"] == db.MOVIE else self.lib.episode(sid, r["xid"])
        if item is None or not item["url"]:
            self.lib.update_recording(r["id"], status="failed", error="It isn't in the playlist any more")
            return
        try:
            url = sources.stream_address(source, item["url"])
            folder = record_folder(self.prefs)
            os.makedirs(folder, exist_ok=True)
            name = f"{r['channel']} - {r['title']}" if r["kind"] == EPISODE else r["title"]
            path = (r["path"] if r["path"] and os.path.isfile(r["path"])  # resumed: the same file, carried on
                    else unique_path(folder, download_name(name, url)))
            rec = Recorder(url, source["user_agent"], path, resumable=True)
        except (RecordingError, OSError) as e:
            self.lib.update_recording(r["id"], status="failed", error=str(e))
            self._record_notice(f"Couldn't download “{r['title']}”: {e}")
            return
        rec.start()
        self.recorders[r["id"]] = rec
        self._recording_kinds[r["id"]] = r["kind"]
        self.lib.update_recording(r["id"], status="recording", path=path)

    def _record_notice(self, text):
        self.statusBar().showMessage(text, 10000)
        if self.playing and self.fullscreen:
            self.video.osd(text, 3000)
        if self.tray is not None and not self.isVisible():
            self.tray.showMessage(APP_NAME, text, QSystemTrayIcon.Information, 6000)

    def _update_recordings_button(self):
        n = len(self.recorders)
        self.recordings_button.setText(GAP + (f"Recording ({n})" if n else "Recordings"))
        self.recordings_button.setStyleSheet(f"color: {RECORD_RED.name()}; font-weight: 600;" if n else "")
        waiting = len(self.lib.scheduled_recordings())
        self.recordings_button.setToolTip(
            "Recordings: waiting, recording now, and done"
            + (f"\n{n} recording now" if n else "") + (f"\n{waiting} waiting to record" if waiting else ""))

    def open_recordings(self):
        if self.fullscreen:
            self.set_fullscreen(False)
        dialog = RecordingsDialog(self.lib, lambda: {i: (r.size, r.total) for i, r in self.recorders.items()}, self)
        dialog.playRequested.connect(self._play_recording)
        dialog.stopRequested.connect(self._stop_recording)
        dialog.cancelRequested.connect(self._stop_recording)
        dialog.resumeRequested.connect(self._resume_download)
        dialog.folderRequested.connect(lambda: open_folder(record_folder(self.prefs)))
        dialog.exec()

    def _play_recording(self, r):
        self._save_resume()
        self.seek_timer.stop()
        chosen = self._external(live=r["kind"] not in DOWNLOAD_KINDS)
        if chosen and self._play_external(chosen, r["path"], r["title"] or "Recording", local=True):
            return
        key = f"recording:{r['id']}"
        start = self.lib.resume_position(r["source_id"], key)
        when = f"{day_name(r['start'])}  {hhmm(r['start'])}"
        self.playing = {"kind": RECORDING, "id": None, "xid": None, "key": key, "source_id": r["source_id"],
                        "title": r["title"] or "Recording", "name": r["channel"], "poster": "",
                        "subtitle": (f"{r['channel']}  ·  downloaded" if r["kind"] in DOWNLOAD_KINDS else
                                     f"{r['channel']}  ·  {when}" + ("  ·  from the archive" if r["kind"] == "catchup"
                                                                     else "  ·  recorded")),
                        "pos": start, "dur": 0.0}
        self.play_list, self.play_index = [], 0
        self.play_source = r["source_id"]
        self._resume_ticks = 0
        self._show_video()
        self.video.play(r["path"], "", live=False, start=start, local=True)
        self.model.playing_id = self.vod_model.playing_id = self.episode_model.playing_id = None
        self.model.refresh_all()
        self._update_search_marks()
        self.transport.set_live(False)
        self.transport.set_next(None)
        self.transport.update_position(start, 0, False)
        self.transport.setVisible(not self.fullscreen)
        if start:
            self.video.osd(f"Resuming from {duration_text(start)}   ·   Home to start over", 3500)
        self._update_idle()

    # Closing: to the tray, or a warning when recordings would be missed
    def _ensure_tray(self):
        if self.tray is None:
            self.tray = QSystemTrayIcon(QApplication.windowIcon(), self)
            self.tray.setToolTip(APP_NAME)
            menu = QMenu(self)
            menu.addAction("Open StreamPilot", self._from_tray)
            menu.addAction(icons.icon("record", RECORD_RED), "Recordings…", lambda: (self._from_tray(),
                                                                                      self.open_recordings()))
            menu.addSeparator()
            menu.addAction("Quit StreamPilot", self._quit_from_tray)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda reason: self._from_tray() if reason in (
                QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
            QApplication.instance().setQuitOnLastWindowClosed(False)  # a dialog closing mustn't end the app
        return self.tray

    def _to_tray(self):
        if self.fullscreen:
            self.set_fullscreen(False)
        if self.playing:
            self._stop_playback()  # nothing keeps playing out of sight
        self._ensure_tray().show()
        self.hide()
        if str(self.settings.value("tray/told", "")) != "1":
            self.settings.setValue("tray/told", "1")
            self.tray.showMessage(APP_NAME, "StreamPilot is still running here, so recordings happen. Right-click "
                                  "this icon › Quit to close it.", QSystemTrayIcon.Information, 8000)

    def _from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_from_tray(self):
        if self._confirm_quit(offer_tray=False):
            self._quitting = True
            self.close()

    def _confirm_quit(self, offer_tray=True):
        """True to quit. With recordings running or waiting, the viewer is told what will be missed first.
        offer_tray: "Keep running in the tray" goes to the tray (and returns False)."""
        waiting = self.lib.scheduled_recordings()
        if not self.recorders and not waiting:
            return True
        lines = []
        if self.recorders:
            n = len(self.recorders)
            lines.append(f"{n} recording{'s are' if n != 1 else ' is'} running now. Quitting stops "
                         f"{'them' if n != 1 else 'it'}; what's saved so far is kept.")
        if waiting:
            nxt = waiting[0]
            lines.append(f"{len(waiting)} scheduled recording{'s' if len(waiting) != 1 else ''} won't happen while "
                         f"StreamPilot is closed. The next: “{nxt['title']}” on {nxt['channel']}, "
                         f"{day_name(nxt['start'])} {hhmm(nxt['start'])}.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText("Quit StreamPilot? Recordings won't happen while it's closed.")
        box.setInformativeText(rich_safe("\n\n".join(lines)))  # program and channel names from the provider
        tray = None
        if offer_tray and QSystemTrayIcon.isSystemTrayAvailable():
            tray = box.addButton("Keep running in the tray", QMessageBox.AcceptRole)
        quit_button = box.addButton("Quit anyway", QMessageBox.DestructiveRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(tray or cancel)
        box.exec()
        if tray is not None and box.clickedButton() is tray:
            self._to_tray()
            return False
        return box.clickedButton() is quit_button

    # Reminders
    def _toggle_reminder(self, channel, programme):
        if self.source_id is None or not field(channel, "epg_key"):
            return
        if programme["start"] <= time.time():
            self.statusBar().showMessage("That program has already started", 5000)
            return
        prog = {"epg_key": channel["epg_key"], "start": programme["start"], "stop": programme["stop"],
                "title": programme["title"]}
        added = self.lib.toggle_reminder(self.source_id, channel["name"], prog)
        when = when_text(prog["start"], prog["stop"])
        self.statusBar().showMessage(
            f"Reminder set: “{prog['title']}” on {channel['name']}, {when}" if added
            else f"Reminder canceled: “{prog['title']}”", 8000)
        self.guide_view.reminders = self.lib.reminder_keys(self.source_id)
        self.guide_view.viewport().update()
        if self.info_row is not None and self.info_row["epg_key"] == prog["epg_key"]:
            self._refresh_schedule_marks()
            self.schedule.viewport().update()

    def _check_reminders(self):
        due = self.lib.due_reminders()
        if not due:
            return
        r = due[-1]
        self._pending_reminder = dict(r)
        starts = "starts now" if r["start"] <= time.time() else f"starts at {hhmm(r['start'])}"
        others = f"  ·  and {len(due) - 1} more" if len(due) > 1 else ""
        screen = self.screen().availableGeometry() if self.screen() else self.frameGeometry()
        self.toast.show_reminder(r["title"] or "Program", f"{r['channel']}  ·  {starts}{others}", screen)
        if self.playing:
            self.video.osd(f"Reminder: {r['title']}  {starts} on {r['channel']}   ·   W to watch", 8000)
        self.statusBar().showMessage(f"Reminder: “{r['title']}” {starts} on {r['channel']}", 30000)
        if self.guide_view.isVisible():
            self.guide_view.reminders = self.lib.reminder_keys(self.source_id)

    def _watch_reminder(self):
        r, self._pending_reminder = self._pending_reminder, None
        self.toast.hide()
        if r is None:
            return
        sid = r["source_id"]
        if sid != self.source_id:
            i = self.source_combo.findData(sid)
            if i < 0:
                return
            self.source_combo.setCurrentIndex(i)
        channel = self.lib.channel_by_name(sid, r["channel"])
        if channel is None:
            self.statusBar().showMessage(f"{r['channel']} isn't in the playlist any more", 8000)
            return
        if channel["grp"] in self.lib.locked_groups(sid, LIVE) and not self._unlock(f"{r['channel']} is locked."):
            return
        self._play_channel_of(dict(channel))

    # Sleep timer
    def _sleep_menu(self, parent):
        left = f" ({max(1, math.ceil((self._sleep_at - time.time()) / 60))} min left)" if self._sleep_at else ""
        menu = parent.addMenu(icons.icon("moon"), f"Sleep timer{left}")
        off = menu.addAction("Off", lambda: self._set_sleep(0))
        off.setCheckable(True)
        off.setChecked(self._sleep_at is None)
        for minutes in SLEEP_CHOICES:
            label = f"{minutes} minutes" if minutes < 60 else f"{minutes / 60:g} hour{'s' * (minutes > 60)}"
            menu.addAction(label, lambda m=minutes: self._set_sleep(m))
        return menu

    def _set_sleep(self, minutes):
        self.sleep_timer.stop()
        self.sleep_warn_timer.stop()
        if not minutes:
            self._sleep_at = None
            self.video.osd("Sleep timer off", 1500)
            self.statusBar().showMessage("Sleep timer off", 4000)
            return
        self._sleep_at = time.time() + minutes * 60
        self.sleep_timer.start(minutes * 60_000)
        self.sleep_warn_timer.start((minutes - 1) * 60_000)
        message = f"Sleep timer: playback stops at {hhmm(self._sleep_at)}"
        self.video.osd(message, 2500)
        self.statusBar().showMessage(message, 8000)

    def _sleep_now(self):
        self._sleep_at = None
        self.set_fullscreen(False)
        self._stop_playback()
        self.statusBar().showMessage("Sleep timer: playback stopped", 0)

    # Movies and series
    def _source_is_xtream(self):
        source = self.lib.source(self.source_id) if self.source_id is not None else None
        return bool(source and source["kind"] == "xtream")

    def _current_vod(self):
        if self.searching:
            kind, row = self.search_page.current()
            return row if kind in (db.MOVIE, db.SERIES) else None
        index = self.grid.currentIndex()
        return index.data(ROW_ROLE) if index.isValid() else None

    def _load_vod(self, top=False):
        tab = self.tab
        current = self._current_vod()
        keep = None if top else current["xid"] if current and current["kind"] == tab else self.vod_keep[tab]
        if self.source_id is None:
            rows = []
        else:
            group, sort = self._group_filter(tab), self.sorts[tab]["items"]
            keys = [] if group == db.CONTINUE else self.lib.vod_items(self.source_id, tab, group, None, sort,
                                                                       keys_only=True)
            ids = [k[0] for k in keys]
            if group == db.CONTINUE:  # short, and its rows carry what's next ("Next: S1 E69")
                rows = self.lib.vod_items(self.source_id, tab, group, None, sort)
            elif len(ids) > LAZY_LIST_FROM:  # a long list is read a page at a time, as it's shown
                sid = self.source_id
                rows = LazyRows(ids, [k[1] for k in keys], lambda chunk: self.lib.vod_rows(sid, chunk))
            else:
                found = self.lib.vod_rows(self.source_id, ids)
                rows = [found[i] for i in ids if i in found]
            self.vod_model.favorites = self.lib.vod_favorites(self.source_id, tab)
        self.vod_model.playing_id = self.playing.get("xid") if self._playing_kind() == db.MOVIE else None
        self.grid.set_hint(*VOD_HINTS.get(self.groups[tab], (
            TAB_ICONS[tab], "Nothing here yet", "This category is empty, or the playlist is still loading.")))
        self.vod_model.set_rows(rows)
        if rows:
            i = max(0, self.vod_model.index_of_key(keep) if keep else -1)
            same = self.grid.currentIndex().row() == i
            self.grid.setCurrentIndex(self.vod_model.index(i))
            self.grid.scrollTo(self.vod_model.index(i), QAbstractItemView.PositionAtCenter)
            if same:  # no currentChanged signal, but resume/favorite state may have changed
                self._show_vod_detail(self.vod_model.rows[i])
        else:
            self.detail.clear()
            if self.source_id is not None and self.groups[tab] == db.ALL:
                what = "movies" if tab == db.MOVIE else "series"
                self.statusBar().showMessage(f"No {what} in this playlist yet", 5000)

    def _on_vod_selected(self, current, _previous):
        row = current.data(ROW_ROLE) if current.isValid() else None
        if row is None:
            self.detail.clear()
            return
        self.vod_keep[row["kind"]] = row["xid"]
        self._show_vod_detail(row)
        self.info_timer.start()

    def _show_vod_detail(self, row):
        item = self.lib.vod_item(self.source_id, row["kind"], row["xid"])
        if item is None:
            self.detail.clear()
            return
        xtream = self._source_is_xtream()
        favorite = row["xid"] in self.lib.vod_favorites(self.source_id, row["kind"])
        if self.searching:
            self.lower.setCurrentWidget(self.detail)
        if item["kind"] == db.MOVIE:
            resume = self.lib.resume_position(self.source_id, f"movie:{item['xid']}")
            self.detail.show_item(item, favorite, resume_at=resume, loading=xtream and needs_info(item))
        else:
            episodes = self.lib.episodes(self.source_id, item["xid"])
            self.detail.show_item(item, favorite, episodes=episodes,
                                  loading=xtream and needs_info(item) and not item["plot"],
                                  next_up=db.up_next(episodes))

    def _fetch_selected_info(self):
        row = self._current_vod()
        if row is None or (self.tab == LIVE and not self.searching) or not self._source_is_xtream():
            return
        item = self.lib.vod_item(self.source_id, row["kind"], row["xid"])
        if item is not None and needs_info(item):
            self.fetcher.request(self.source_id, row["kind"], row["xid"])

    def _on_info_fetched(self, sid, kind, xid, error):
        item = self.lib.vod_item(sid, kind, xid)
        name = item["name"] if item else xid
        if error:
            what = "episodes" if kind == db.SERIES else "movie details"
            self.statusBar().showMessage(f"Couldn't load {what} for {name}: {error}", 30000)
            if self.series is not None and kind == db.SERIES and self.series["xid"] == xid:
                self.episodes_status.setText(f"Couldn't load episodes: {error}")
        if sid != self.source_id:
            return
        if not error and kind == db.SERIES and self.series is not None and self.series["xid"] == xid:
            self.series = item
            self._load_episodes()
        current = self._current_vod()
        if current is not None and current["kind"] == kind and current["xid"] == xid:
            self._show_vod_detail(current)

    def _on_vod_activated(self, index):
        row = index.data(ROW_ROLE)
        if row is None:
            return
        if row["kind"] == db.MOVIE:
            self._play_movie(row)
        else:
            self._open_series(row)  # a series opens on its episodes; the play button on its card plays

    def _play_from_card(self, row):
        """The play button on a series card: carry on where you stopped, or with the next episode; a series not
        started yet starts at its first episode. One watched to the end opens on its episodes."""
        if row is None or row["kind"] != db.SERIES:
            return
        episodes = self.lib.episodes(self.source_id, row["xid"])
        if not episodes or db.up_next(episodes) is not None or any(e["watched_at"] for e in episodes):
            self._continue_series(row)
            return
        self._open_series(row)
        i = self.episode_model.row_of(lambda r: r["xid"] == episodes[0]["xid"])
        if i >= 0:
            self._play_episode(i)

    def _continue_series(self, row):
        """Play a series' next-up episode (the unfinished one, or the one after the last watched)."""
        if row is None or row["kind"] != db.SERIES:
            return
        nxt = db.up_next(self.lib.episodes(self.source_id, row["xid"]))
        self._open_series(row)
        if nxt is None:
            return
        i = self.episode_model.row_of(lambda r: r["xid"] == nxt[0]["xid"])
        if i >= 0:
            self._play_episode(i)

    def _hide_from_continue(self, row):
        self.lib.hide_from_continue(self.source_id, row["kind"], row["xid"])
        self._update_vod_counts()
        if self.groups[self.tab] == db.CONTINUE:
            self._load_vod()

    def _update_vod_counts(self):
        """Refresh the Continue watching and Favorites counts without rebuilding the category list."""
        if self.tab == LIVE or self.source_id is None:
            return
        counts = {db.CONTINUE: ("Continue watching", len(self.lib.continue_watching(self.source_id, self.tab))),
                  db.FAVORITES: ("Favorites", len(self.lib.vod_favorites(self.source_id, self.tab)))}
        for i in range(self.categories.count()):
            item = self.categories.item(i)
            if item.data(Qt.UserRole) in counts:
                label, n = counts[item.data(Qt.UserRole)]
                item.setText(f"{label}   {n:,}")

    def _play_selected_movie(self, start_over=False):
        row = self._current_vod()
        if row is not None and row["kind"] == db.MOVIE:
            self._play_movie(row, start_over)

    def _play_movie(self, row, start_over=False):
        item = self.lib.vod_item(self.source_id, db.MOVIE, row["xid"])
        if item is None:
            return
        info = json.loads(item["info"]) if item["info"] else {}
        parts = [item["year"], info.get("genre", ""), item["cat"]]
        subtitle = "   ·   ".join(dict.fromkeys(x for x in parts if x))  # genre often equals the category
        entry = {"kind": db.MOVIE, "xid": item["xid"], "url": item["url"], "title": item["name"],
                 "subtitle": subtitle, "poster": item["poster"]}
        self._play_vod_entry(entry, [entry], 0, start_over)

    def _open_series(self, row):
        if row is None or row["kind"] != db.SERIES:
            return
        self.series = self.lib.vod_item(self.source_id, db.SERIES, row["xid"])
        if self.series is None:
            return
        self.season = None
        self.series_title.setText(self.series["name"])
        self.middle.setCurrentWidget(self.episodes_page)
        self._load_episodes(initial=True)
        if self._source_is_xtream() and (needs_info(self.series) or not self.episode_model.rows):
            self.fetcher.request(self.source_id, db.SERIES, self.series["xid"])
        self.episodes_view.setFocus()

    def _close_series(self, focus=True):
        self.series = None
        self.middle.setCurrentWidget(self.search_page if self.searching else self.grid)
        if focus:
            if self.searching:
                self.search_page.focus_current()
            else:
                self.grid.setFocus()
            current = self._current_vod()
            if current is not None:
                self._show_vod_detail(current)

    def _load_episodes(self, initial=False):
        if self.series is None:
            return
        episodes = self.lib.episodes(self.source_id, self.series["xid"])
        info = json.loads(self.series["info"]) if self.series["info"] else {}
        names = info.get("seasons", {})
        seasons = sorted({e["season"] for e in episodes})
        nxt = db.up_next(episodes)
        if initial or self.season not in seasons:
            # Start where the viewer left off, else at the first episode not yet finished.
            todo = nxt[0] if nxt else next((e for e in episodes
                                            if not db.finished(e["position"] or 0, e["watched_duration"])), None)
            self.season = todo["season"] if todo else (seasons[0] if seasons else None)
        self.season_combo.blockSignals(True)
        self.season_combo.clear()
        for s in seasons:
            label = names.get(str(s)) or f"Season {s}"
            self.season_combo.addItem(label, s)
        self.season_combo.setCurrentIndex(max(0, self.season_combo.findData(self.season)))
        self.season_combo.blockSignals(False)
        # Always shown so a single-season series reads "Season 1" rather than looking broken.
        self.season_combo.setVisible(bool(seasons))
        self.season_combo.setEnabled(len(seasons) > 1)
        current = self.episodes_view.currentIndex().data(ROW_ROLE)
        keep = current["xid"] if current else None
        rows = [e for e in episodes if e["season"] == self.season]
        self.episode_model.playing_id = self.playing.get("xid") if self._playing_kind() == EPISODE else None
        self.episode_model.set_rows(rows)
        if rows:
            if keep is None or initial:
                i = next((i for i, e in enumerate(rows) if nxt and e["xid"] == nxt[0]["xid"]), -1)
                if i < 0:
                    i = next((i for i, e in enumerate(rows)
                              if not db.finished(e["position"] or 0, e["watched_duration"])), 0)
            else:
                i = max(0, self.episode_model.row_of(lambda r: r["xid"] == keep))
            self.episodes_view.setCurrentIndex(self.episode_model.index(i))
            self.episodes_view.scrollTo(self.episode_model.index(i), QAbstractItemView.PositionAtCenter)
            self.episodes_status.setText("")
        elif self._source_is_xtream():
            self.episodes_status.setText("Loading episodes…")
        else:
            self.episodes_status.setText("No episodes found")
        self._show_vod_detail(self.series)

    def _on_season_changed(self):
        self.season = self.season_combo.currentData()
        self._load_episodes()
        self.episodes_view.setFocus()

    def _play_episode(self, i):
        if self.series is None or not (0 <= i < len(self.episode_model.rows)):
            return
        show, chosen = self.series, self.episode_model.rows[i]["xid"]
        # Every season in order, so Next and autoplay carry on into the next season's first episode.
        entries = [
            {"kind": EPISODE, "xid": e["xid"], "url": e["url"], "season": e["season"], "episode": e["episode"],
             "title": f"{show['name']}  ·  S{e['season']} E{e['episode']}",
             "subtitle": e["title"], "poster": show["poster"] or e["still"], "series_xid": show["xid"]}
            for e in self.lib.episodes(self.source_id, show["xid"])
        ]
        index = next((k for k, e in enumerate(entries) if e["xid"] == chosen), None)
        if index is not None:
            self._play_vod_entry(entries[index], entries, index)

    # Catch-up. The archive is a stream per request: jumping means asking for a new one, positions come from the
    # guide (the stream's own duration can be far off), and p["base"] is where the open stream starts.
    def _play_catchup(self, channel, programme, offset=0.0):
        self._save_resume()
        start, stop = programme["start"], programme["stop"]
        chosen = self._external(live=True)
        if chosen:
            source = self.lib.source(self.source_id)
            begin = int(start + offset) // 60 * 60
            minutes = max(1, math.ceil((min(stop, time.time() - CATCHUP_LAG) - begin) / 60))
            try:
                url = sources.catchup_url(source, channel, begin, minutes)
            except sources.SourceError as e:
                self.statusBar().showMessage(f"Catch-up: {e}", 8000)
                return
            if self._play_external(chosen, url, programme["title"] or channel["name"], source["user_agent"]):
                return
        self.play_source = self.source_id
        self.playing = {
            "kind": CATCHUP, "channel": dict(channel), "id": channel["id"], "epg_key": channel["epg_key"],
            "name": channel["name"], "poster": channel["logo"],
            "title": programme["title"], "subtitle": f"{channel['name']}  ·  {day_name(start)}  {hhmm(start)}",
            "start": start, "stop": stop, "dur": float(stop - start), "pos": float(offset), "base": 0.0,
        }
        self._open_catchup(offset)
        self.model.playing_id = channel["id"]
        self.model.refresh_all()
        self.vod_model.playing_id = self.episode_model.playing_id = None
        self._update_search_marks()
        self.transport.set_live(False, catchup=True)
        self.transport.set_next(True)
        self.transport.update_position(offset, stop - start, False)
        self.transport.setVisible(not self.fullscreen)
        if self.fullscreen:
            self.banner.show()
        self.video.osd("Catch-up   ·   L for live", 2500)
        self._update_idle()

    def _open_catchup(self, offset, retries=0):
        """Ask the archive for this program from `offset` seconds in, to the minute: that's all the URL can say."""
        p = self.playing
        self.seek_timer.stop()
        begin = int(p["start"] + offset) // 60 * 60
        end = min(p["stop"], time.time() - CATCHUP_LAG)
        minutes = max(1, math.ceil((end - begin) / 60))
        source = self.lib.source(self.play_source)
        p["base"], p["pos"], p["opened_at"] = float(begin - p["start"]), float(offset), float(offset)
        self._show_video()
        self.video.play(sources.catchup_url(source, p["channel"], begin, minutes), source["user_agent"], live=False,
                        window=minutes * 60, reopen=lambda pos, tries: self._reopen_catchup(p, pos, tries),
                        retries=retries)

    def _reopen_catchup(self, p, pos, retries):
        if self.playing is p:
            self._open_catchup(max(0.0, p["base"] + pos), retries)

    def _neighbour(self, p, step):
        """The program after (step 1) or before (step -1) this one on its channel, or None."""
        sid, key = self.play_source, p["epg_key"]
        if step > 0:
            rows = self.lib.schedule(sid, key, p["stop"], p["stop"] + 12 * 3600)
            return next((r for r in rows if r["start"] > p["start"]), None)
        rows = self.lib.schedule(sid, key, p["start"] - 12 * 3600, p["start"])
        return next((r for r in reversed(rows) if r["start"] < p["start"]), None)

    def _step_programme(self, step):
        p = self.playing
        other = self._neighbour(p, step)
        if other is not None and db.catchup_ok(p["channel"], other):
            self._play_catchup(p["channel"], other)
        elif step > 0:
            self._go_live()
        else:
            self.video.osd("Nothing earlier in the archive", 2000)

    def _go_live(self):
        if self._playing_kind() == CATCHUP:
            self._play_channel_of(self.playing["channel"], sid=self.play_source)

    def _seek_catchup(self):
        if self._playing_kind() == CATCHUP:
            self._open_catchup(self.playing["pos"])

    def _catchup_ended(self, p):
        """The open stream ran out: more of this program, the next one, or live."""
        now = time.time()
        reachable = min(p["stop"], now - CATCHUP_LAG) - p["start"]
        played = p["pos"] - p.get("opened_at", 0.0)
        if reachable - p["pos"] > CATCHUP_NEAR_LIVE and played >= CATCHUP_MIN_PLAYED:
            self._open_catchup(p["pos"])  # still on air when it was opened, or the stream stopped short
        elif p["stop"] > now - CATCHUP_LAG:
            self._go_live()
        elif self.prefs["autoplay_catchup"]:
            self._step_programme(1)
        else:
            self._stop_playback()
            self.set_fullscreen(False)
            self.statusBar().showMessage(f"Finished: {p['title']}", 5000)

    def _on_catchup_failed(self):
        p = self.playing
        if self._playing_kind() == CATCHUP:
            self._stop_playback()
            self.set_fullscreen(False)
            self.statusBar().showMessage(f"Couldn't play “{p['title']}”: it may have left the provider's archive", 15000)

    def _play_vod_entry(self, entry, play_list, index, start_over=False, fullscreen=True, sid=None):
        """Play a movie or episode; fullscreen=False keeps a windowed player windowed (Next, autoplay). `sid` is the
        playlist the entry came from when that isn't the one shown (Next and autoplay after the playlist box changed)."""
        self._save_resume()
        self.seek_timer.stop()
        sid = self.source_id if sid is None else sid
        key = f"{entry['kind']}:{entry['xid']}"
        start = 0.0 if start_over else self.lib.resume_position(sid, key)
        source = self.lib.source(sid)
        diagnostics.log.info("Open %s: %s", entry["kind"], field(entry, "title") or field(entry, "name") or "")
        chosen = self._external()
        if chosen and self._play_external(chosen, sources.stream_address(source, entry["url"]),
                                          field(entry, "title") or field(entry, "name") or "",
                                          source["user_agent"] if source else "", start):
            return
        self.playing = dict(entry) | {"key": key, "source_id": sid, "pos": start, "dur": 0.0}
        self.play_list, self.play_index = play_list, index
        self.play_source = sid
        self._resume_ticks = 0
        self._show_video()
        self.video.play(sources.stream_address(source, entry["url"]), source["user_agent"] if source else "",
                        live=False, start=start)
        self.model.playing_id = None
        self.model.refresh_all()
        self.vod_model.playing_id = entry["xid"] if entry["kind"] == db.MOVIE else None
        self.episode_model.playing_id = entry["xid"] if entry["kind"] == EPISODE else None
        self.episode_model.refresh_all()
        self._update_search_marks()
        if entry["kind"] == EPISODE and self.series is not None and self.series["xid"] == entry.get("series_xid"):
            if entry.get("season") is not None and entry["season"] != self.season:
                self.season = entry["season"]  # the next episode is in the next season: show that season
                self._load_episodes()
            i = self.episode_model.row_of(lambda r: r["xid"] == entry["xid"])
            if i >= 0:
                self.episodes_view.setCurrentIndex(self.episode_model.index(i))
        self.transport.set_live(False)
        self.transport.set_next(index + 1 < len(play_list) if entry["kind"] == EPISODE else None)
        self.transport.update_position(start, 0, False)
        self.transport.setVisible(not self.fullscreen)
        if self.fullscreen:
            self.banner.show()
        elif fullscreen:
            self.set_fullscreen(True)
        if start:
            self.video.osd(f"Resuming from {duration_text(start)}   ·   Home to start over", 3500)
        self._update_idle()

    def _on_position(self, pos, dur):
        if not self._playing_vod():
            return
        p = self.playing
        if p["kind"] == CATCHUP:
            if not self.seek_timer.isActive():  # otherwise the bar stays where the viewer sent it
                p["pos"] = max(0.0, p["base"] + pos)
                self.transport.update_position(p["pos"], p["dur"], self.video.paused)
                if p["pos"] >= p["dur"]:  # the guide's end, not the stream's: the URL runs to the next minute
                    self._catchup_ended(p)
            return
        self.playing["pos"], self.playing["dur"] = pos, dur
        self.transport.update_position(pos, dur, self.video.paused)
        self._resume_ticks += 1
        if self._resume_ticks >= RESUME_SAVE_TICKS:
            self._resume_ticks = 0
            self._save_resume()

    def _save_resume(self, finished=False):
        p = self.playing
        if not p or p["kind"] == LIVE or p.get("source_id") is None:
            return
        pos, dur = p.get("pos") or 0.0, p.get("dur") or 0.0
        if finished:
            pos = dur or pos
        if pos > 0:
            self.lib.save_resume(p["source_id"], p["key"], pos, dur)

    def _on_finished(self):
        p = self.playing
        if not p or p["kind"] == LIVE:
            return
        if p["kind"] == CATCHUP:
            self._catchup_ended(p)
            return
        self._save_resume(finished=True)
        if p["kind"] == EPISODE and self.prefs["autoplay_next"] and self.play_index + 1 < len(self.play_list):
            nxt = self.play_list[self.play_index + 1]
            self._play_vod_entry(nxt, self.play_list, self.play_index + 1, start_over=True, fullscreen=self.fullscreen,
                                 sid=self.play_source)
            where = f"S{nxt['season']} E{nxt['episode']}" if nxt.get("season") is not None else ""
            self.video.osd("  ·  ".join(x for x in (f"Next: {where}".strip(), nxt["subtitle"]) if x), 3000)
            return
        self._stop_playback()
        self.set_fullscreen(False)
        self.statusBar().showMessage(f"Finished: {p['title']}", 5000)

    def _update_idle(self):
        """The idle card in place of the player while nothing plays. Browsing movies or series with nothing playing,
        there's no empty player at all: the details get the whole column."""
        self.player_stack.setCurrentWidget(self.video if self.playing else self.idle_panel)
        self.player_stack.setVisible(bool(self.playing) or self.tab == LIVE or self.fullscreen)
        self.detail.set_tall(not self.player_stack.isVisibleTo(self.player_panel))

    def _show_video(self):
        """The video in place of the idle card, and the player in view: before mpv starts drawing into it."""
        self.player_stack.show()
        self.player_stack.setCurrentWidget(self.video)
        self.detail.set_tall(False)

    def _player_margins(self):
        return THEME.px(6), THEME.px(14), THEME.px(18), THEME.px(12)  # the handle's knob is the gap on the left

    def _on_handed_back(self):
        """macOS: the Dolby Vision window was closed; the position is saved so the title can be resumed."""
        title = (self.playing or {}).get("title") or (self.playing or {}).get("name") or ""
        self._stop_playback()
        self.set_fullscreen(False)
        self.statusBar().showMessage(f"Stopped: {title}" if title else "Stopped", 5000)

    def _stop_playback(self):
        self._save_resume()
        self.video.stop()
        self.playing = None
        QTimer.singleShot(0, self._update_idle)
        self.banner.clear()
        self.transport.hide()
        self.model.playing_id = None
        self.episode_model.playing_id = None
        self.vod_model.playing_id = None
        self.model.refresh_all()
        if self.tab != LIVE or self.searching:
            self._load_current()
            self._update_vod_counts()
        self._update_search_marks()

    def _seek(self, seconds, absolute=False):
        if not self._playing_vod():
            return
        p = self.playing
        before = p.get("pos") or 0.0
        if p["kind"] == CATCHUP:
            self._seek_in_archive(p, seconds if absolute else p["pos"] + seconds)
        else:
            self.video.seek(seconds, absolute)
            target = seconds if absolute else before + seconds
            p["pos"] = max(0.0, min(target, p.get("dur") or target))
        if absolute:  # Home, the bar: not a run of skips
            self.seek_run_timer.stop()
        else:
            self._seek_run = (self._seek_run if self.seek_run_timer.isActive() else 0.0) + p["pos"] - before
            self.seek_run_timer.start()
        self.banner.render()

    def banner_rerender(self):
        self.banner.render()

    def _seek_in_archive(self, p, target):
        """What's already buffered plays at once; anything further means opening the archive there."""
        reachable = min(p["stop"], time.time() - CATCHUP_LAG) - p["start"]
        target = max(0.0, min(target, reachable - 5, p["dur"] - 5))
        p["pos"] = target
        if not self.seek_timer.isActive() and self.video.buffered(target - p["base"]):
            self.video.seek(target - p["base"], absolute=True)
        else:
            self.seek_timer.start()
        self.transport.update_position(target, p["dur"], self.video.paused)
        self.banner.render()

    def _seek_fraction(self, fraction):
        dur = self.playing.get("dur") if self._playing_vod() else 0
        if dur:
            self._seek(fraction * dur, absolute=True)

    def _start_drag(self):
        """Left button down on the video: start dragging when it lands on the banner's bar."""
        if self._playing_vod():
            fraction = self.banner.seek_fraction(*self.video.mouse_pos())
            if fraction is not None:
                self._drag = fraction
                self.banner.show()
                return True
        return False

    def _drag_move(self):
        fraction = self.banner.fraction_at_x(self.video.mouse_pos()[0])
        if fraction is not None and fraction != self._drag:
            self._drag = fraction
            if not self.drag_timer.isActive():
                self.drag_timer.start()  # repaint at most every 30 ms while dragging

    def _end_drag(self):
        if self._drag is None:
            return
        fraction, self._drag = self._drag, None
        self._seek_fraction(fraction)
        self.banner.show()


    def _toggle_vod_favorite(self, kind=None, xid=None, name=None):
        if kind is None:
            row = self._current_vod()
            if self.series is not None and self.middle.currentWidget() is self.episodes_page:
                row = self.series
            if row is None:
                return
            kind, xid, name = row["kind"], row["xid"], row["name"]
        added = self.lib.toggle_vod_favorite(self.source_id, kind, xid)
        if self.tab == kind:
            self.vod_model.favorites = self.lib.vod_favorites(self.source_id, kind)
            self.vod_model.refresh_all()
            self._update_vod_counts()
        self.search_page.set_favorites(kind, self.lib.vod_favorites(self.source_id, kind))
        current = self._current_vod()
        if (self.tab == kind or self.searching) and (self.series or current) is not None:
            self._show_vod_detail(self.series or current)
        self._favorite_message(added, name or xid)

    def _toggle_favorite_key(self):
        p = self.playing
        if self.fullscreen and p:
            if p["kind"] in (LIVE, CATCHUP):
                self._toggle_favorite(p)
            elif p["kind"] == db.MOVIE:
                self._toggle_vod_favorite(db.MOVIE, p["xid"], p["title"])
            else:
                self._toggle_vod_favorite(db.SERIES, p["series_xid"], p["title"].split("  ·  ")[0])
        elif self.searching and self.middle.currentWidget() is self.search_page:
            kind, row = self.search_page.current()
            if kind in (LIVE, *GUIDE_KINDS) and row is not None:
                self._toggle_favorite(row)
            elif row is not None:
                self._toggle_vod_favorite(kind, row["xid"], row["name"])
        elif self.tab == LIVE:
            self._toggle_favorite()
        else:
            self._toggle_vod_favorite()

    def _episode_menu(self, pos):
        index = self.episodes_view.indexAt(pos)
        row = index.data(ROW_ROLE) if index.isValid() else None
        if row is None or self.series is None:
            return
        series = self.series["name"]
        season = [e for e in self.episode_model.rows if e["season"] == row["season"]]
        everything = self.lib.episodes(self.source_id, self.series["xid"])
        menu = QMenu(self)
        menu.addAction(icons.icon("play"), "Play", lambda: self._play_episode(index.row()))
        watched = self._episode_watched(row)
        menu.addAction(icons.icon("check"), "Mark as not watched" if watched else "Mark as watched",
                       lambda: self._toggle_episode_watched(row))
        menu.addSeparator()
        menu.addAction(icons.icon("download"), "Download", lambda: self._download(EPISODE, dict(row) | {"series": series}))
        if len(season) > 1:
            menu.addAction(icons.icon("download"), f"Download season {row['season']}  ({len(season)} episodes)",
                           lambda: self._download_episodes(season, series))
        if len(everything) > len(season):
            menu.addAction(icons.icon("download"), f"Download every season  ({len(everything)} episodes)",
                           lambda: self._download_episodes(everything, series))
        menu.exec(self.episodes_view.viewport().mapToGlobal(pos))

    @staticmethod
    def _episode_watched(e):
        return db.finished(e["position"] or 0, e["watched_duration"] or e["duration"])

    def _toggle_episode_watched(self, row):
        """Mark an episode watched (it was seen somewhere else) or not. Marked watched while episodes before it
        aren't, it can mark those too: Settings › Player says whether to ask, mark them, or leave them."""
        if row is None or self.series is None:
            return
        everything = self.lib.episodes(self.source_id, self.series["xid"])
        i = next((n for n, e in enumerate(everything) if e["xid"] == row["xid"]), None)
        if i is None:
            return
        row = everything[i]  # as the library has it now
        if self._episode_watched(row):
            self.lib.set_episodes_watched(self.source_id, [row], False)
            self._after_marking(row, f"Marked as not watched: S{row['season']} E{row['episode']}")
            return
        # The ones before it, in order; specials (season 0) only count before another special.
        earlier = [e for e in everything[:i] if not self._episode_watched(e)
                   and (e["season"] != 0 or row["season"] == 0)]
        targets = [row]
        if earlier:
            choice = self.prefs.get("mark_earlier", "ask")
            if choice == "ask":
                choice = self._ask_mark_earlier(row, earlier)
                if choice is None:
                    return
            if choice == "all":
                targets = earlier + [row]
        self.lib.set_episodes_watched(self.source_id, targets, True)
        more = len(targets) - 1
        self._after_marking(row, f"Marked as watched: S{row['season']} E{row['episode']}"
                            + (f", and the {more} episode{'s' * (more != 1)} before it" if more else ""))

    def _ask_mark_earlier(self, row, earlier):
        """"all", "one", or None (canceled). "Remember my choice" saves it to Settings › Player."""
        first, last = earlier[0], earlier[-1]
        span = (f"S{first['season']} E{first['episode']}" if len(earlier) == 1 else
                f"S{first['season']} E{first['episode']} to S{last['season']} E{last['episode']}")
        box = QMessageBox(self)
        box.setWindowTitle("Mark earlier episodes too?")
        box.setText(f"{len(earlier)} episode{'s' * (len(earlier) != 1)} before S{row['season']} E{row['episode']} "
                    f"{'aren’t' if len(earlier) != 1 else 'isn’t'} marked as watched ({span}).")
        box.setInformativeText("Mark them as watched too?")
        every = box.addButton(f"Mark all {len(earlier) + 1}", QMessageBox.AcceptRole)
        only = box.addButton("Only this episode", QMessageBox.NoRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(every)
        remember = QCheckBox("Remember my choice  (Settings › Player can change it)")
        box.setCheckBox(remember)
        box.exec()
        clicked = box.clickedButton()
        choice = "all" if clicked is every else "one" if clicked is only else None
        if choice and remember.isChecked():
            self.prefs["mark_earlier"] = choice
            save_prefs(self.settings, self.prefs)
        return choice

    def _after_marking(self, row, message):
        self._load_episodes()
        self._update_vod_counts()
        self.statusBar().showMessage(message, 6000)

    def _vod_menu(self, pos):
        index = self.grid.indexAt(pos)
        row = index.data(ROW_ROLE) if index.isValid() else None
        if row is None:
            return
        menu = QMenu(self)
        if row["kind"] == db.MOVIE:
            menu.addAction(icons.icon("play"), "Play", lambda: self._play_movie(row))
            menu.addAction(icons.icon("play"), "Play from the beginning", lambda: self._play_movie(row, start_over=True))
            menu.addAction(icons.icon("download"), "Download", lambda: self._download(db.MOVIE, row))
        else:
            episodes = self.lib.episodes(self.source_id, row["xid"])
            if db.up_next(episodes):
                menu.addAction(icons.icon("continue"), "Continue watching", lambda: self._continue_series(row))
            menu.addAction(icons.icon("series"), "Episodes", lambda: self._open_series(row))
            if episodes:
                menu.addAction(icons.icon("download"), f"Download all {len(episodes)} episodes",
                               lambda: self._download_episodes(episodes, row["name"]))
        if field(row, "note"):
            menu.addAction("Remove from Continue watching", lambda: self._hide_from_continue(row))
        fav = "Remove from favorites" if row["xid"] in self.vod_model.favorites else "Add to favorites"
        menu.addAction(icons.icon("star"), fav, lambda: self._toggle_vod_favorite(row["kind"], row["xid"], row["name"]))
        if row["url"]:
            menu.addAction("Copy stream URL", lambda: self._copy_url(row["url"]))
        menu.exec(self.grid.viewport().mapToGlobal(pos))

    # Fullscreen
    def set_fullscreen(self, on):
        if on == self.fullscreen or (on and not self.playing):
            return
        self.fullscreen = on
        if on:
            self._was_maximized = self.isMaximized()
            self._splitter_state = self.splitter.saveState()
        for w in (self.topbar, self.categories_panel, self.middle_panel, self.lower, self.statusBar()):
            w.setVisible(not on)
        self.transport.setVisible(not on and bool(self.playing))
        self.banner.set_enabled(on)
        self.right_layout.setContentsMargins(*((0, 0, 0, 0) if on else self._player_margins()))
        if on:
            self.showFullScreen()
            self.setFocus()
            self.banner.show()
        else:
            self.showMaximized() if self._was_maximized else self.showNormal()
            self.categories_panel.setVisible(not self.searching)
            self.splitter.restoreState(self._splitter_state)
            self._focus_middle()
            # Windows puts the window back at its normal size and then maximizes it, and shows that in-between
            # frame (with a plain frame) until the window paints again. So the window paints first, at its real
            # size, and the lists catch up with what playing changed a moment later.
            self._after_fullscreen.start()

    def _restart_with_buffer(self):
        if self._playing_kind() == LIVE:
            n = self.video.live_buffer
            self.statusBar().showMessage(f"Live TV now plays {n} seconds behind, to ride out a slow connection"
                                         if n else "Live TV now plays as close to live as the stream allows", 8000)
            self.video.restart_live()

    def _catch_up_after_fullscreen(self):
        if self.fullscreen:
            return
        self._follow_playing()
        self._refresh_now()
        if self.tab != LIVE or self.searching:
            self._load_current()
            self._update_vod_counts()
        focus = QApplication.focusWidget()
        if focus in (None, self) or self.middle.isAncestorOf(focus):  # the lists were rebuilt: back on the pick
            self._focus_middle()

    # Input
    def handle_key(self, name):
        """Shared handler for Qt keys and keys forwarded by the video surface."""
        if name is None:
            return False
        vod = self._playing_vod()
        if name == "MBTN_LEFT_UP":
            pressed, self._pressed = self._pressed, None
            if pressed and self.banner.hit_at(*self.video.mouse_pos()) == pressed:
                self._banner_button(pressed)
            self._vol_drag = False
            self._end_drag()
            return True
        if name == "MOUSE_MOVE":
            if self._vol_drag:
                self._set_volume(self.banner.volume_at_x(self.video.mouse_pos()[0]))
                self.banner.poke()
                return True
            if self._drag is not None:
                self._drag_move()
                return True
            if self.playing and self.fullscreen:
                self.banner.poke()
                self.banner.set_hover(*self.video.mouse_pos())
            return True
        if name == "MBTN_RIGHT":
            self._video_menu()
            return True
        if name in ("MBTN_LEFT", "MBTN_LEFT_DBL") and self.fullscreen:
            hit = self.banner.hit_at(*self.video.mouse_pos())
            if hit == VOLUME:
                self._vol_drag = True
                self._set_volume(self.banner.volume_at_x(self.video.mouse_pos()[0]))
                self.banner.show()
                return True
            if hit in BUTTONS:
                self._pressed = hit  # acts on release over the same button, like a push button
                self.banner.show()
                return True
        if name.isdigit():
            if vod and self.fullscreen:
                return True
            self.digits = (self.digits + name)[-4:]
            if self.playing or self.fullscreen:
                self.video.osd(self.digits, 1500)
            self.statusBar().showMessage(f"Channel {self.digits}", 1500)
            self.digit_timer.start()
            return True
        leave = lambda: self.set_fullscreen(False)
        if self.fullscreen and vod:
            action = {
                "LEFT": lambda: self._seek(-self.prefs["seek_step"]),
                "RIGHT": lambda: self._seek(self.prefs["seek_step"]),
                "Shift+LEFT": lambda: self._seek(-60), "Shift+RIGHT": lambda: self._seek(60),
                "UP": lambda: self._change_volume(5), "DOWN": lambda: self._change_volume(-5),
                "PGUP": lambda: self.zap(-1), "PGDWN": lambda: self.zap(1),
                "HOME": lambda: self._seek(0, absolute=True),
                "ENTER": lambda: self._toggle_pause() if self.banner.visible else self.banner.show(),
                "i": self.banner.toggle,
                "MBTN_LEFT": lambda: self._start_drag() or self._click_video(),
                # A quick second click on the bar is another seek, not "leave fullscreen".
                "MBTN_LEFT_DBL": lambda: self._start_drag() or self._double_click_video(),
                "ESC": leave, "BS": leave, "f": leave,
                "g": lambda: self.set_live_view(GUIDE),
            }.get(name)
        elif self.fullscreen:
            action = {
                "UP": lambda: self.zap(-1), "PGUP": lambda: self.zap(-1),
                "DOWN": lambda: self.zap(1), "PGDWN": lambda: self.zap(1),
                "ENTER": self.banner.show, "i": self.banner.toggle, "MBTN_LEFT": self._click_video,
                "ESC": leave, "BS": leave, "f": leave, "MBTN_LEFT_DBL": self._double_click_video,
                "LEFT": lambda: self._change_volume(-5), "RIGHT": lambda: self._change_volume(5),
                "g": lambda: self.set_live_view(GUIDE),
            }.get(name)
        else:
            action = {
                "f": lambda: self.set_fullscreen(True),
                # A click pauses or resumes, as in fullscreen; a double-click undoes that and goes fullscreen.
                "MBTN_LEFT_DBL": lambda: self._start_drag() or self._double_click_windowed(),
                "MBTN_LEFT": lambda: self._start_drag() or self._click_windowed(),
                "i": lambda: self.playing and self.banner.toggle(),
                "HOME": lambda: vod and self._seek(0, absolute=True),
            }.get(name)
        action = action or {
            "SPACE": self._toggle_pause, "l": self.last_channel,
            # Letters that change the sound only work in fullscreen, so they never get in the way of typing.
            "m": self._toggle_mute if self.fullscreen else None,
            "a": (lambda: self._cycle_track("audio")) if self.playing and self.fullscreen else None,
            "s": (lambda: self._cycle_track("sub")) if self.playing and self.fullscreen else None,
            "+": lambda: self._change_volume(5), "-": lambda: self._change_volume(-5),
            "[": (lambda: self._step_speed(-1)) if vod else None, "]": (lambda: self._step_speed(1)) if vod else None,
            "WHEEL_UP": lambda: self._change_volume(5), "WHEEL_DOWN": lambda: self._change_volume(-5),
            "Ctrl+d": self._toggle_favorite_key,
            "w": self._watch_reminder if self._pending_reminder else None,
            "F1": self.show_help,
        }.get(name)
        if action:
            action()
        # Any key in fullscreen brings the banner back.
        if self.fullscreen and self.playing and name not in LEAVE_KEYS + ("i", "ENTER", "F1", "MBTN_LEFT", "g", "w"):
            self.banner.show()
        return bool(action)

    def _banner_in_use(self):
        """Not the moment to hide the banner: a bar being dragged, a menu open, or the pointer on the banner (until
        the pointer itself hides for being still)."""
        if self._drag is not None or self._vol_drag or QApplication.activePopupWidget() is not None:
            return True
        return not self.video.cursor_hidden() and self.banner.covers(*self.video.mouse_pos())

    def _click_video(self):
        """Fullscreen: a click on the picture pauses or resumes at once; on the banner it only keeps it up."""
        if self.banner.covers(*self.video.mouse_pos()):
            self.banner.show()
            return
        self._toggle_pause()
        self._click_paused = time.monotonic()

    def _click_windowed(self):
        """Not fullscreen: a click on the picture pauses or resumes; the keys stay with the lists."""
        if self.playing:
            self._click_video()
        self._focus_middle()

    def _double_click_windowed(self):
        if self._click_paused and time.monotonic() - self._click_paused < 1.5:
            self._toggle_pause()  # the double-click's first click paused or resumed: undo that
        self._click_paused = 0.0
        self.set_fullscreen(True)

    def _double_click_video(self):
        """Fullscreen: a double-click leaves fullscreen. Its first click paused or resumed: undo that."""
        if self._click_paused and time.monotonic() - self._click_paused < 1.5:
            self._toggle_pause()
        self._click_paused = 0.0
        self.set_fullscreen(False)

    def _banner_button(self, key):
        if key == PAUSE:
            self._toggle_pause()
        elif key == NEXT:
            self.zap(1)
        elif key == MUTE:
            self._toggle_mute()
        elif key == AUDIO:
            self._track_menu_on_banner("audio", AUDIO)
        elif key == SUBS:
            self._track_menu_on_banner("sub", SUBS)
        elif key == EXIT:
            self.set_fullscreen(False)

    def _on_video_key(self, name):
        if not self.handle_key(name) and not self.fullscreen and name in ("UP", "DOWN", "ENTER"):
            # Video had focus in browse mode: give navigation back to the list.
            self._focus_middle()

    def _on_video_started(self, t):
        # Start-up time split into the server's part (opening the file) and the rest (buffering, decoding).
        speed = f"  ·  {t['speed']:.1f} MB/s" if t.get("speed") else ""
        self.statusBar().showMessage(f"Started in {t['first']:.1f} s (the server took {t['opened']:.1f} s to open "
                                     f"it){speed}  ·  {t['decoder']}", 15000)

    def _on_video_status(self, message):
        self.statusBar().showMessage(message, 5000)
        self.video.osd(message, 3000)

    def _grid_first_column(self):
        index = self.grid.currentIndex()
        return not index.isValid() or self.grid.visualRect(index).left() < THEME.cell.width() // 2

    def eventFilter(self, obj, event):
        if obj is self.search:
            if event.type() == QEvent.MouseButtonPress or (event.type() == QEvent.FocusIn and event.reason() in (
                    Qt.MouseFocusReason, Qt.ShortcutFocusReason, Qt.OtherFocusReason, Qt.TabFocusReason)):
                QTimer.singleShot(0, self._show_history)
            elif event.type() == QEvent.FocusOut and event.reason() != Qt.PopupFocusReason:
                self._remember_search()
        elif obj is self.search.completer().popup():
            if event.type() == QEvent.KeyPress:
                if event.key() == Qt.Key_Delete:
                    # The highlighted row, or the one under the mouse when nothing was arrowed to.
                    index = obj.currentIndex()
                    if not index.isValid():
                        index = obj.indexAt(obj.viewport().mapFromGlobal(QCursor.pos()))
                    if index.isValid():
                        self._forget_search(index.data())
                        return True
                return False  # the completer passes typing on to the search box
        elif obj is self.search.completer().popup().viewport():
            if event.type() == QEvent.MouseMove:
                obj.update()  # the ✕ under the mouse lights up
            elif event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
                view = self.search.completer().popup()
                pos = event.position().toPoint()
                index = view.indexAt(pos)
                if index.isValid() and HistoryDelegate.remove_rect(view.visualRect(index)).contains(pos):
                    if event.type() == QEvent.MouseButtonRelease:
                        self._forget_search(index.data())
                    return True
            return False
        if obj is self.categories.viewport() and event.type() in (QEvent.MouseButtonPress,
                                                                  QEvent.MouseButtonDblClick):
            item = self.categories.itemAt(event.position().toPoint())
            if event.button() == Qt.LeftButton and item is not None and item.data(KIND_ROLE) in FOLDER_KINDS:
                # A click on the folder icon (or left of it) opens or closes the folder; on its name, selects it.
                arrow = self.categories.visualItemRect(item).left() + THEME.px(20) + self.categories.iconSize().width() + 4
                if event.position().x() <= arrow:
                    if event.type() == QEvent.MouseButtonPress:
                        name = item.data(Qt.UserRole)[len(db.FOLDER):]
                        QTimer.singleShot(0, lambda: self._toggle_folder(name))
                    return True
            return False
        if obj is self.categories and event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            # Highlight the selected category in the accent color only while the list has focus.
            self.categories.setProperty("focused", event.type() == QEvent.FocusIn)
            self.categories.style().unpolish(self.categories)
            self.categories.style().polish(self.categories)
        if event.type() == QEvent.KeyPress:
            name = key_name(event)
            if obj is self.search:
                if name == "ESC":
                    if self.searching:
                        self._leave_search()
                    else:
                        self.search.clear()
                        self._focus_middle()
                    return True
                if name in ("DOWN", "ENTER"):
                    if name == "ENTER":
                        self._remember_search()
                    if self.search_timer.isActive():  # typed just now: show the results first
                        self.search_timer.stop()
                        self._on_search_changed()
                    self._focus_middle()
                    return True
                return False
            if obj is self.channels_view and name == "LEFT":
                self.categories.setFocus()
                return True
            if obj is self.grid and name == "LEFT" and self._grid_first_column():
                self.categories.setFocus()
                return True
            if obj is self.episodes_view and name in ("ESC", "BS", "LEFT"):
                self._close_series()
                return True
            if obj is self.categories and name in ("RIGHT", "ENTER"):
                self._focus_middle()
                return True
            if name not in NAV_KEYS and self.handle_key(name):
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if not self.handle_key(key_name(event)):
            super().keyPressEvent(event)

    def _focus_middle(self):
        self.activateWindow()
        if self.middle.currentWidget() is self.search_page:
            if not self.search_page.focus_current():
                self.search.setFocus()
            return
        self.middle.currentWidget().setFocus()
        if self.middle.currentWidget() is self.episodes_page:
            self.episodes_view.setFocus()

    def _focus_search(self):
        if self.fullscreen:
            self.set_fullscreen(False)
        self.search.setFocus()
        self.search.selectAll()

    def _jump_to_digits(self):
        if not self.digits or self.source_id is None:
            return
        num, self.digits = int(self.digits), ""
        target = self.lib.channel_by_num(self.source_id, num)
        if target is not None and target["grp"] in self.lib.locked_groups(self.source_id, LIVE) \
                and not self._unlock(f"Channel {num} is in a locked category."):
            return
        i = self.model.row_of(lambda r: r["num"] == num)
        if i >= 0:
            self._play_index_in_model(i)
            return
        if self.lib.channel_by_num(self.source_id, num):
            self.groups[LIVE] = db.ALL
            if self.tab == LIVE:
                self._leave_search(focus=False)
                self._reload_categories()
                rows = self.model.rows
            else:
                rows = self.lib.channels(self.source_id, db.ALL)
            i = next((i for i, r in enumerate(rows) if r["num"] == num), -1)
            if i >= 0:
                self.play_row(rows[i], list(rows), i)
                return
        self.video.osd(f"No channel {num}", 1500)

    def _set_volume(self, value):
        """From a volume slider (0-200) or the keys; changing the volume also unmutes."""
        if value is None:
            return
        if self.video.muted:
            self.video.set_mute(False)
        self.video.volume = value

    def _change_volume(self, delta):
        self._set_volume(self.video.volume + delta)
        self.video.osd(f"Volume {self.video.volume}%", 1000)

    def _toggle_mute(self):
        self.video.osd("Muted" if self.video.toggle_mute() else "Sound on", 1000)

    def _on_volume_changed(self, volume, muted):
        self.transport.set_volume(volume, muted)
        if self.banner.visible and not self.drag_timer.isActive():
            self.drag_timer.start()  # repaint the banner's slider at most every 30 ms

    def _toggle_pause(self):
        if self.playing:
            paused = self.video.toggle_pause()
            self.video.osd("Paused" if paused else "Playing", 1000)
            self.transport.set_paused(paused)
            if self.fullscreen:
                self.banner.show()

    # Settings
    def open_subtitle_settings(self):
        """The subtitle part of the settings, in a small window that leaves the video (and fullscreen) as it is."""
        dialog = SubtitleDialog(self.prefs, self)
        dialog.changed.connect(self._apply_sub_prefs)
        if self.fullscreen:  # TV-sized, like the fullscreen menus
            dialog.setStyleSheet(f"* {{ font-size: {14 * THEME.scale:.0f}pt; }}"
                                 f"QComboBox, QPushButton {{ padding: {THEME.px(10)}px {THEME.px(16)}px; }}")
            dialog.setMinimumWidth(THEME.px(760))
        dialog.adjustSize()
        # Up in the top corner, so the subtitles at the bottom stay in view while trying settings.
        area = self.screen().availableGeometry() if self.fullscreen else self.frameGeometry()
        dialog.move(area.right() - dialog.width() - 40, area.top() + 60)
        dialog.exec()
        save_prefs(self.settings, self.prefs)
        if self.fullscreen:
            self.setFocus()
            self.banner.show()

    def _apply_sub_prefs(self, prefs):
        self.prefs.update({k: prefs[k] for k in SUB_KEYS})
        self.video.set_sub_scale(self.prefs["sub_scale"] / 100)
        self.video.set_sub_offset(self.prefs["sub_offset"])
        self.video.set_sub_background(self.prefs["sub_bg"], self.prefs["sub_bg_opacity"])

    def open_settings(self, page=None):
        if self.fullscreen:
            self.set_fullscreen(False)
        dialog = SettingsDialog(self.prefs, self)
        if isinstance(page, str):  # a button's clicked(bool) passes False
            dialog.tabs.show_page(page)
        dialog.updateNow.connect(lambda part: self.refresh_all() if part == "all" else self.refresh_part(part))
        dialog.set_update_times(self._update_times())
        dialog.changed.connect(self.apply_prefs)
        dialog.clearGuide.connect(lambda: self._clear_guide(dialog))
        dialog.setPin.connect(lambda: (self.set_pin(), dialog.set_pin_state(bool(self._pin_hash()))))
        dialog.removePin.connect(lambda: (self.remove_pin(), dialog.set_pin_state(bool(self._pin_hash()))))
        dialog.set_pin_state(bool(self._pin_hash()))
        dialog.backupRequested.connect(lambda: self.save_backup(dialog))
        dialog.restoreRequested.connect(lambda: self.restore_backup(dialog))
        dialog.set_guide_info(self._guide_summary())
        self.settings_dialog = dialog
        dialog.exec()
        self.settings_dialog = None
        if not self._restored:  # a restore wrote the backup's settings: keep them
            save_prefs(self.settings, self.prefs)

    # Backup and restore (Settings › Backup)
    def save_backup(self, parent):
        ask = BackupPasswordDialog(parent, saving=True)
        if ask.exec() != QDialog.Accepted:
            return
        name = f"StreamPilot backup {datetime.now():%Y-%m-%d}{backup.EXTENSION}"
        start = os.path.join(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation), name)
        path, _ = QFileDialog.getSaveFileName(parent, "Save backup", start,
                                              f"StreamPilot backup (*{backup.EXTENSION})")
        if not path:
            return
        if not path.lower().endswith(backup.EXTENSION):
            path += backup.EXTENSION
        self._save_resume()
        save_prefs(self.settings, self.prefs)
        self.settings.sync()
        settings = {key: self.settings.value(key) for key in self.settings.allKeys()}
        try:
            data = backup.make_backup(self.lib, settings, ask.password.text())
            backup.write(path, data)
        except (backup.BackupError, OSError) as e:
            QMessageBox.warning(parent, APP_NAME, f"The backup wasn't saved.\n\n{e}")
            return
        count = len(data["playlists"])
        QMessageBox.information(parent, APP_NAME, f"Backed up {count} playlist{'s' * (count != 1)} and your settings "
                                f"to:\n{path}\n\nKeep the password: you need it to restore.")

    def restore_backup(self, parent):
        folder = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        path, _ = QFileDialog.getOpenFileName(parent, "Restore backup", folder,
                                              f"StreamPilot backup (*{backup.EXTENSION});;All files (*)")
        if not path:
            return
        try:
            data = backup.read(path)
        except backup.BackupError as e:
            QMessageBox.warning(parent, APP_NAME, str(e))
            return
        info = backup.summary(data)
        made = date_text(info["created"], "%d %b %Y, %H:%M") if info["created"] else "an unknown date"
        names = "\n".join(f"  •  {n}" for n in info["playlists"][:12]) or "  (no playlists)"
        if len(info["playlists"]) > 12:
            names += f"\n  …and {len(info['playlists']) - 12} more"
        if QMessageBox.question(
                parent, APP_NAME, rich_safe(  # the names come from the file: shown as written
                    f"Restore this backup from {made}?\n\nPlaylists:\n{names}\n\nThey're added to the playlists "
                    "here, with their favorites, folders, resume points and the like. Your settings are replaced by "
                    "the backup's. StreamPilot then restarts.")) != QMessageBox.Yes:
            return
        error = ""
        while True:
            ask = BackupPasswordDialog(parent, saving=False, error=error)
            if ask.exec() != QDialog.Accepted:
                return
            try:
                settings, added, merged, left_out = backup.restore(self.lib, data, ask.password.text())
                break
            except backup.WrongPassword as e:
                error = str(e)
            except backup.BackupError as e:
                QMessageBox.warning(parent, APP_NAME, f"Nothing was restored.\n\n{e}")
                return
        for key, value in settings.items():
            self.settings.setValue(key, value)
        self.settings.sync()
        self._restored = True
        self.prefs = load_prefs(self.settings)
        skipped = ("\n\nNot restored, because the address points to a shared folder on another computer (add it "
                   "again in Playlists if you trust it):\n" + "\n".join(f"  •  {n}" for n in left_out[:12])
                   if left_out else "")
        QMessageBox.information(
            parent, APP_NAME, rich_safe(
                f"Restored: {added} playlist{'s' * (added != 1)} added"
                + (f", {merged} already here filled in" if merged else "") + ".\n\nStreamPilot restarts now. New "
                "playlists load their channels, movies and guide from the provider after the restart." + skipped))
        parent.reject()
        QTimer.singleShot(0, self._restart)

    def _restart(self):
        """Start a new StreamPilot, then close this one (after a restore)."""
        if getattr(sys, "frozen", False):
            program, args = sys.executable, sys.argv[1:]
        else:
            program, args = sys.executable, [os.path.abspath(sys.argv[0])] + sys.argv[1:]
        QProcess.startDetached(program, args, os.getcwd())
        self.close()

    def _guide_summary(self):
        count, oldest = self.lib.guide_stats()
        since = f", back to {date_text(oldest, '%d %b')}" if oldest and local_dt(oldest) else ""
        return f"Stored now: {count:,} programs{since}. The whole library is {db.DB_PATH.stat().st_size / 1e6:,.0f} MB."

    def _clear_guide(self, dialog):
        if QMessageBox.question(dialog, APP_NAME, "Clear the TV guide?\n\nPast programs kept on this PC are deleted "
                                "and can't be downloaded again. The current guide reloads right away.") != QMessageBox.Yes:
            return
        self.lib.clear_guide()
        self.guide_view.refresh()
        dialog.set_guide_info("TV guide cleared. Downloading the current guide…")
        self.statusBar().showMessage("TV guide cleared. Downloading the current guide…")
        self._load_current()
        self.refresh({s["id"]: {db.GUIDE} for s in self.lib.sources()})

    def _update_times(self):
        """For Settings › Updates: when each part of the playlist on show was last updated."""
        if self.source_id is None:
            return {}
        times = db.part_times(self.lib.conn, self.source_id)
        return {part: datetime.fromtimestamp(t).strftime("%a %d %b, %H:%M") if t else "not yet"
                for part, t in times.items()}

    def _default_splitter_sizes(self, layout):
        sizes = list(DEFAULT_SPLITS[layout])
        if self.prefs["player_side"] == "left":
            sizes = [sizes[2], sizes[0], sizes[1]]
        self.splitter.setSizes(sizes)

    def apply_prefs(self, prefs, initial=False):
        old, self.prefs = self.prefs, dict(prefs)
        THEME.apply(prefs["theme"], prefs["accent"], prefs["text_size"], prefs["poster"], prefs["density"])
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(THEME.stylesheet())
        banner.ACCENT = THEME.accent
        self.posters.set_size(THEME.poster)
        self.grid.setGridSize(THEME.cell)
        self.grid.fit_columns()
        self.detail.apply_theme()
        self.transport.apply_theme()
        self.search_page.apply_theme(prefs["imdb"])
        self.categories.setIconSize(QSize(THEME.px(icons.LIST_ICON_W), THEME.px(icons.LIST_ICON_H)))
        self.splitter.setHandleWidth(self.splitter.edge_handle_width())  # follows the text size
        if not initial:
            self._reload_categories(load=False)  # folder icons follow the theme
        self._fill_history(self._history())  # icon color follows the theme
        icons.clear_cache()
        self.brand.setPixmap(brand_pixmap(THEME.px(26)))
        self.welcome.apply_theme()
        for button, name in self._icon_buttons:
            button.setIcon(icons.icon(name, selected_color=None))
            button.setIconSize(icons.icon_size(17 if button.objectName() == "IconButton" else 16))
        self.search_icon.setIcon(icons.icon("search", THEME.dim, selected_color=None))
        self.series_back.setIcon(icons.icon("chevron_left", THEME.dim, selected_color=None))
        self.search_clear.setIcon(icons.icon("close", THEME.dim, selected_color=None))
        self.search_clear.setIconSize(QSize(THEME.px(14), THEME.px(14)))
        self.search_clear.setFixedSize(THEME.px(30), THEME.px(30))
        self.search.setTextMargins(0, 0, THEME.px(30), 0)
        for button, name in self._icon_buttons:
            if button.objectName() == "IconButton":
                button.setMinimumSize(THEME.px(36), THEME.px(36))
        icon = icons.icon("sort", THEME.dim, selected_color=None)
        for button in (self.group_sort_button, self.sort_button):
            button.setIcon(icon)
            button.setIconSize(QSize(THEME.px(15), THEME.px(15)))
        for label in self.findChildren(SectionLabel):
            label.updateGeometry()
        for view in (self.channels_view, self.grid, self.episodes_view):
            view.doItemsLayout()
            view.viewport().update()
        self.banner.hide_after_ms = prefs["banner_secs"] * 1000
        self.banner.show_clock = prefs["show_clock"]
        self.banner.render()
        if prefs["live_buffer"] != self.video.live_buffer:
            self.video.live_buffer = prefs["live_buffer"]
            if not initial and self._playing_kind() == LIVE:
                self._buffer_restart.start()  # once the choice settles: the playing channel takes the new buffer
        self.video.preferred_audio = prefs["audio_lang"]
        self.video.preferred_subs = prefs["subs_lang"]
        self._apply_sub_prefs(prefs)
        self.video.set_decoder(prefs["decoder"])
        self.video.seek_step = prefs["seek_step"]
        self.video.set_video_options(prefs["hdr_output"], prefs["smooth_motion"], prefs["picture_quality"],
                                     prefs["super_resolution"])
        left = prefs["player_side"] == "left"
        if left != (self.splitter.indexOf(self.player_panel) == 0):
            self.splitter.insertWidget(0 if left else 2, self.player_panel)
            if not initial:
                # Saved splitter sizes belong to the other arrangement.
                self.splitter_states.clear()
                self._default_splitter_sizes(self._layout())
        if not initial and old.get("player_side") != prefs["player_side"]:
            for _layout, key in SPLITTER_KEYS:
                self.settings.remove(key)
        self.guide_view.set_past_days(prefs["guide_past_days"])
        self.poster_delegate.show_imdb = self.detail.show_imdb = prefs["imdb"]
        if prefs["imdb"] and (initial or not old.get("imdb")):
            if initial:
                QTimer.singleShot(IMDB_START_DELAY_MS, lambda: self.imdb_worker.request(download=True))
            else:
                self.imdb_worker.request(download=True)
                self.statusBar().showMessage("IMDb: starting the download in the background…", 10000)
        if not initial and old.get("imdb") != prefs["imdb"]:
            if not prefs["imdb"]:
                self.imdb_worker.stop()
                for tab in (db.MOVIE, db.SERIES):
                    if self.sorts[tab]["items"] == "imdb":
                        self.sorts[tab]["items"] = "rating"
                        self.settings.setValue(f"sort/{tab}/items", "rating")
                self._update_sort_button()
            if self.tab != LIVE:
                self._load_current()
        if not initial:
            save_prefs(self.settings, self.prefs)

    def show_help(self):
        HelpDialog(self).exec()
        if self.fullscreen:
            self.setFocus()

    def closeEvent(self, event):
        if not self._quitting and not self._session_ending and not self._restored:
            if self.prefs["close_to_tray"] and QSystemTrayIcon.isSystemTrayAvailable():
                event.ignore()
                self._to_tray()
                return
            if not self._confirm_quit():
                event.ignore()
                return
        self.closing = True
        self.heartbeat.stop()
        self.watchdog.stop()
        diagnostics.log.info("StreamPilot closed")
        for rec_id, rec in self.recorders.items():  # what's been saved is kept
            rec.stop()
        for rec_id, rec in self.recorders.items():
            rec.join(3)
            self.lib.update_recording(rec_id, status="stopped" if rec.size else "failed", size=rec.size,
                                      error="StreamPilot was closed")
        self.recorders.clear()
        self.keep_awake.set(False)
        if self.tray is not None:
            self.tray.hide()
            QTimer.singleShot(0, QApplication.instance().quit)  # the tray kept the app alive without a window
        if self.fullscreen:
            self.set_fullscreen(False)
        self._save_resume()
        self.splitter_states[self._layout()] = self.splitter.saveState()
        self.settings.setValue("geometry", self.saveGeometry())
        if not self._restored:
            self.settings.setValue("live_view", self.live_view)
        self.toast.hide()
        for layout, key in SPLITTER_KEYS:
            if layout in self.splitter_states:
                self.settings.setValue(key, self.splitter_states[layout])
        self.settings.setValue("volume", self.video.volume)
        self.settings.setValue("source", self.source_id or 0)
        self.settings.setValue("tab", self.tab)
        self.settings.setValue("group", self.groups[LIVE])
        self.settings.setValue("movie_group", self.groups[db.MOVIE])
        self.settings.setValue("series_group", self.groups[db.SERIES])
        self.hide()
        self.banner.clear()
        self.video.shutdown()
        self.fetcher.stop()
        self.imdb_worker.stop()
        self.imdb_worker.wait()  # it checks for the stop often; at worst a stalled download times out
        if self.importer and self.importer.isRunning():
            self.importer.requestInterruption()  # filling in past programs stops here and carries on next time
            self.importer.wait()  # let an in-progress refresh finish its DB transaction
        super().closeEvent(event)

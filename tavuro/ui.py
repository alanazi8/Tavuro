import gc
import html
import json
import math
import os
import sys
import time
from datetime import datetime
from functools import lru_cache, partial

from PySide6.QtCore import (
    QAbstractEventDispatcher, QEvent, QPoint, QPointF, QProcess, QRect, QRectF, QSize, QStandardPaths, Qt, QThread, QTimer, Signal,
)
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut,
    QStandardItem, QStandardItemModel, QTextLayout,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QProgressBar, QProxyStyle, QPushButton, QScrollArea, QSpinBox, QSplitter,
    QSplitterHandle, QStackedWidget, QStyle, QStyleFactory, QStyledItemDelegate, QSystemTrayIcon, QToolButton,
    QToolTip, QVBoxLayout, QWidget,
)

from . import (APP_NAME, APP_VERSION, backup, banner, db, diagnostics, externals, fonts, i18n, icons, rtl, sources,
               system,
               vault)
from .banner import AUDIO, EXIT, MUTE, NEXT, PAUSE, SUBS, VOLUME, Banner, badges_for, duration_text
from .loader import ListLoader
from .common import (ROW_ROLE, THEME, LazyRows, RowModel, SectionLabel, css_family, date_text, draw_tags, name_and_tags,
                     tags_width, day_and_time, day_bounds, day_name, day_offset, field, hhmm, local_dt,
                     minutes_left, paint_logo, paint_playing, paint_progress, rich_safe, row_look, run, when_text)
from .guide import GuideView
from .i18n import tr, trn
from .help import NOTICE, PERSONAL, HelpDialog
from .imdb import ImdbWorker
from .logos import LogoCache
from .recorder import (
    CATCHUP_SLACK, PAD_AFTER, PAD_BEFORE, KeepAwake, Recorder, RecordingError, download_name, file_name, unique_path,
)
from .recordings import RecordingsDialog, open_folder
from .player import PICTURE_MODES, SPEEDS, SUBTITLE_FILES, VideoView, speed_text, started_text, track_label, track_name
from .search import ProgrammeTileDelegate, SearchPage
from .updates import UpdateCard, UpdateError, Updates, start_installer
from .settings import (RESTART_KEYS, SUB_KEYS, TAB_KEYS, SettingsDialog, SubtitleDialog, load_prefs, record_folder,
                       save_prefs)
from .vod import (EpisodeDelegate, HintListView, InfoFetcher, PosterDelegate, PosterGrid, Transport, VodDetail,
                  needs_info)

UPDATE_CHECK_MS = 3600_000
PART_ICONS = {"live": "live", "guide": "guide", "movie": "movie", "series": "series"}
PART_LABELS = {"live": tr("Live TV channels"), "guide": tr("TV guide"), "movie": tr("movies"), "series": tr("series")}
NOW_REFRESH_MS = 60_000
RESUME_SAVE_TICKS = 20
LIVE, EPISODE, CATCHUP = "live", "episode", db.CATCHUP
RECORDING = "recording"
DOWNLOAD_KINDS = (db.MOVIE, EPISODE)
GUIDE_KINDS = (db.EPG, CATCHUP)
CATCHUP_LAG = 120
CATCHUP_NEAR_LIVE = 120
CATCHUP_MIN_PLAYED = 5
SEEK_DELAY_MS = 400
SEEK_RUN_MS = 2000
TABS =[(LIVE, tr("Live TV")), (db.MOVIE, tr("Movies")), (db.SERIES, tr("Series"))]
SEARCH_HINT = tr("Search channels, guide, movies, series")
RECORD_RED = QColor("#ef4444")
LAZY_LIST_FROM = 2000
BIG_LIBRARY = 10_000  # from here on, long lists and searches are read in the background
# While an update runs, two threads want Python at once. The window needs it hundreds of times to draw one screen, and
# would wait up to this long (in seconds) each time; Python's own 0.005 adds up to seconds.
sys.setswitchinterval(0.0005)
# A full garbage collection looks at every object of a big library, and everything stands still meanwhile. Not by
# itself, then: _tidy does it, and leaves out what it has seen before.
gc.set_threshold(2000, 10, 1_000_000)
TIDY_MS = 300_000
PLAYERS_DELAY_MS = 3000
GAP = "  "
HIDDEN_MARK = "   · " + tr("hidden")
ITEM_SORTS = {LIVE: db.CHANNEL_SORTS, db.MOVIE: db.VOD_SORTS, db.SERIES: db.VOD_SORTS}
ITEM_NOUNS = {LIVE: tr("channels"), db.MOVIE: tr("movies"), db.SERIES: tr("series")}
ITEM_SHORT = {"number": tr("Number"), "default": tr("Provider order"), "name": tr("A–Z"), "name_desc": tr("Z–A"),
              "prefix": tr("Prefix A–Z"), "prefix_desc": tr("Prefix Z–A"), "added": tr("Recently added"),
              "rating": tr("Highest rated"), "imdb": tr("IMDb rating"), "year": tr("Newest"), "year_asc": tr("Oldest")}
GROUP_SHORT = {"default": tr("Provider order"), "name": tr("A–Z"), "name_desc": tr("Z–A"), "prefix": tr("Prefix A–Z"),
               "prefix_desc": tr("Prefix Z–A"), "count": tr("Most items"), "custom": tr("Custom")}
SEARCH_HISTORY_MAX = 15
SEARCH_MIN_CHARS = 2
PINNED = (db.CONTINUE, db.FAVORITES, db.ALL)
KIND_ROLE = Qt.UserRole + 1
FOLDER_KINDS = ("folder", "folder_open")
KIND_RANK = {"pinned": 0, "folder": 1, "folder_open": 1, "child": 1, "group": 2}
IMDB_START_DELAY_MS = 20_000
SPLITTER_KEYS = ((LIVE, "splitter"), ("vod", "splitter_vod"), ("guide", "splitter_guide"))
DEFAULT_WINDOW = QSize(2211, 1153)
DEFAULT_SPLITS = {LIVE: [449, 578, 1186], "vod": [349, 993, 871], "guide": [300, 1290, 621]}
NARROW = 2200   # below this, the columns share the window by these parts instead
NARROW_SPLITS = {LIVE: [20, 45, 35], "vod": [18, 47, 35], "guide": [17, 52, 31]}
GUIDE = "guide"
LIVE_HINTS = {
    db.FAVORITES: ("star", tr("No favorite channels yet"),
                   tr("Select a channel and press Ctrl+D, or right-click it › Add to favorites.")),
    db.RECENT: ("recent", tr("Nothing watched yet"), tr("Channels you play show up here, newest first.")),
}
VOD_HINTS = {
    db.CONTINUE: ("continue", tr("Nothing to continue"),
                  tr("Movies and series you start show up here, so you can pick up where you left off.")),
    db.FAVORITES: ("star", tr("No favorites yet"), tr("Right-click a poster › Add to favorites, or press Ctrl+D.")),
}
REMINDER_CHECK_MS = 15_000
RECORD_CHECK_MS = 5_000
RECORD_NOW_CHOICES = (30, 60, 120, 180)
REMINDER_SHOW_MS = 90_000
SLEEP_CHOICES = (15, 30, 45, 60, 90, 120)
PIN_MIN_DIGITS = 4
PIN_TRIES = 3
PIN_PAUSE = 30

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
LOOK_KEYS = ("theme", "accent", "text_scale", "poster", "density")  # as Theme.apply takes them
VIDEO_KEYS = ("hdr_output", "smooth_motion", "picture_quality", "super_resolution", "deinterlace")  # as set_video_options takes them
LEAVE_KEYS = ("ESC", "BS", "f", "MBTN_LEFT_DBL")
BUTTONS = (PAUSE, NEXT, MUTE, AUDIO, SUBS, EXIT)


# With an Arabic keyboard on, the F key reports an Arabic letter; Windows still tells which key it was.
WINDOWS_KEYS = {**{code: Qt.Key(code) for code in range(ord("A"), ord("Z") + 1)}, 0xDB: Qt.Key_BracketLeft,
                0xDD: Qt.Key_BracketRight}


def pressed_key(event):
    key = event.key()
    if system.WINDOWS and 0x0600 <= key <= 0x06FF:
        return WINDOWS_KEYS.get(event.nativeVirtualKey(), key)
    return key


def key_name(event):
    if event.modifiers() & Qt.ControlModifier:
        return "Ctrl+d" if pressed_key(event) == Qt.Key_D else None
    if event.modifiers() & Qt.AltModifier:
        return None
    if event.modifiers() & Qt.ShiftModifier and event.key() in (Qt.Key_Left, Qt.Key_Right):
        return "Shift+" + QT_KEYS[event.key()]
    return QT_KEYS.get(pressed_key(event))


class ChannelDelegate(QStyledItemDelegate):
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
        p = rtl.mirror(p, option.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRect(option.rect).adjusted(t.px(8), t.px(2), -t.px(8), -t.px(2))
        ink, dim, spot = row_look(p, r, option.state, self.view.hasFocus())
        playing = row["id"] == self.model.playing_id

        x = r.left() + t.px(8)
        num_w = t.px(34)
        p.setFont(t.font(10.5, QFont.DemiBold, "digits"))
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
        name, tags = name_and_tags(row["name"])
        favorite = row["name"] in self.model.favorites
        star_w = t.px(20) if favorite else 0
        badges = tags_width(tags)
        room = width - star_w
        if badges and badges > room // 3:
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


category_key = lru_cache(maxsize=20000)(db.search_key)


class CategoryDelegate(QStyledItemDelegate):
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
        hidden = text.endswith(HIDDEN_MARK)
        if hidden:
            text = text[: -len(HIDDEN_MARK)]
        name, _sep, count = text.rpartition("   ")
        if not _sep:
            return text, "", hidden
        return name, count, hidden

    def paint(self, p, option, index):
        t = THEME
        p = rtl.mirror(p, option.rect)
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
            mode = QIcon.Selected if spot and kind not in ("folder", "folder_open", "child") else QIcon.Normal
            painter, place = rtl.glyph(p, QRect(x, r.center().y() - icon_h // 2, icon_w, icon_h))
            icon.paint(painter, place, Qt.AlignCenter, mode)
        x += icon_w + t.px(10)
        count_font = t.font(9, QFont.Normal, "digits")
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


class SearchBox(QLineEdit):
    def __init__(self, hint, name):
        super().__init__(placeholderText=hint, objectName=name)
        self._icon = self.addAction(icons.icon("search"), QLineEdit.LeadingPosition)
        self._clear = QToolButton(self, objectName="ClearButton", cursor=Qt.PointingHandCursor,
                                  toolTip=tr("Clear the search"), focusPolicy=Qt.NoFocus)
        self._clear.clicked.connect(self.clear)
        inside = QHBoxLayout(self)
        inside.setContentsMargins(*rtl.margins(0, 0, THEME.px(4), 0))
        inside.addStretch()
        inside.addWidget(self._clear, 0, Qt.AlignVCenter)
        self.textChanged.connect(lambda text: self._clear.setVisible(bool(text)))
        self._clear.hide()

    def apply_theme(self):
        self._icon.setIcon(icons.icon("search", THEME.dim, selected_color=None))
        self._clear.setIcon(icons.icon("close", THEME.dim, selected_color=None))
        self._clear.setIconSize(QSize(THEME.px(14), THEME.px(14)))
        self._clear.setFixedSize(THEME.px(30), THEME.px(30))
        self.setTextMargins(*rtl.margins(0, 0, THEME.px(30), 0))


def list_panel(sort_button, body, title="", content=False):
    panel = QWidget()
    column = QVBoxLayout(panel)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    header = QWidget(objectName="ListHeaderRow")
    header.setProperty("content", content)
    row = QHBoxLayout(header)
    row.setContentsMargins(*rtl.margins(THEME.px(20), THEME.px(10), THEME.px(10), THEME.px(6)))
    panel.title = SectionLabel(title)
    row.addWidget(panel.title)
    row.addStretch()
    row.addWidget(sort_button)
    column.addWidget(header)
    column.addWidget(body, 1)
    return panel


class BigMenuIcons(QProxyStyle):
    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PM_SmallIconSize:
            return THEME.px(30)
        return super().pixelMetric(metric, option, widget)


class HistoryDelegate(QStyledItemDelegate):
    @staticmethod
    def remove_rect(rect):
        side = rect.height()
        return QRect(rect.left() if rtl.mirrored() else rect.right() - side + 1, rect.top(), side, side)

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
PINNED_LOOK = {db.CONTINUE: (tr("Continue watching"), "continue"), db.FAVORITES: (tr("Favorites"), "star"),
               db.RECENT: (tr("Recently watched"), "recent")}


def brand_pixmap(size):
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
    return QIcon(_folder_pixmap(is_open, FOLDER_COLOR))


def _folder_pixmap(is_open, color):
    k = 4
    pixmap = QPixmap(icons.LIST_ICON_W * k, icons.LIST_ICON_H * k)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    if rtl.mirrored():
        p.translate(pixmap.width(), 0)
        p.scale(-1, 1)
    p.scale(k, k)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(0.5, 1.5, 8, 4), 1.2, 1.2)
    p.setBrush(QColor(color).lighter(115) if is_open else color)
    p.drawRoundedRect(QRectF(0.5, 3.5, 19, 11.5), 1.8, 1.8)
    pen = QPen(QColor("#3a2a00"), 1.6)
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
    k = 4
    pixmap = QPixmap(icons.LIST_ICON_W * k, icons.LIST_ICON_H * k)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    if rtl.mirrored():
        p.translate(pixmap.width(), 0)
        p.scale(-1, 1)
    p.scale(k, k)
    pen = QPen(THEME.outline, 1.2)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawPolyline([QPointF(6, 0), QPointF(6, 8), QPointF(17, 8)])
    p.end()
    return QIcon(pixmap)


def history_icon():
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
    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self._press = None
        self._grabbed = 0
        self._hover = False
        self._over = False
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
        h = THEME.px(48)
        return QRect(0, (self.height() - h) // 2, self.width(), h)

    def _on_tab(self, pos):
        return self.has_tab() and self.tab_rect().contains(pos)

    def mousePressEvent(self, event):
        on = event.button() == Qt.LeftButton and self._on_tab(event.position().toPoint())
        self._press = event.globalPosition().toPoint() if on else None
        self._dragging = event.button() == Qt.LeftButton
        self._grabbed = event.position().toPoint().x()
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self._dragging = False
        self.update()
        press, self._press = self._press, None
        if press is not None and (event.globalPosition().toPoint() - press).manhattanLength() < 4:
            self.splitter().toggle_edge()

    def mouseMoveEvent(self, event):
        if self._dragging and rtl.mirrored():
            # Right to left, Qt counts from the wrong edge of the handle: it stayed its own width away from the mouse.
            s = self.splitter()
            left = s.mapFromGlobal(event.globalPosition().toPoint()).x() - self._grabbed
            s.moveSplitter(s.contentsRect().width() - left - self.width(), s.indexOf(self))
        else:
            super().mouseMoveEvent(event)
        hover = self._on_tab(event.position().toPoint())
        if hover != self._hover or not self._over:
            self._hover, self._over = hover, True
            self.setCursor(Qt.PointingHandCursor if hover else Qt.SplitHCursor)
            self.setToolTip(tr("Drag to resize") if not hover else tr("Show the categories")
                            if self.splitter().edge_collapsed() else tr("Hide the categories"))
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
        c, u = knob.center(), knob.width() / 24
        if tab:
            sx = 2.5 * u if collapsed != rtl.mirrored() else -2.5 * u
            p.drawPolyline([QPointF(c.x() - sx, c.y() - 5 * u), QPointF(c.x() + sx, c.y()),
                            QPointF(c.x() - sx, c.y() + 5 * u)])
        else:
            for side in (-1, 1):
                tip, back = c.x() + side * 7.5 * u, c.x() + side * 3 * u
                p.drawPolyline([QPointF(back, c.y() - 4.5 * u), QPointF(tip, c.y()), QPointF(back, c.y() + 4.5 * u)])


class EdgeSplitter(QSplitter):
    def __init__(self, orientation, edge_widget):
        super().__init__(orientation)
        self.edge_widget = edge_widget
        self._edge_width = 0
        self.splitterMoved.connect(lambda *_: [self.handle(i).update() for i in range(self.count())])

    def createHandle(self):
        return EdgeHandle(self.orientation(), self)

    def edge_handle_width(self):
        return THEME.px(28)

    def restoreState(self, state):
        # A state saved by an older version carries its thin handle: keep ours.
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


class EpisodeList(HintListView):
    markRequested = Signal(object)

    def __init__(self, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.setMouseTracking(True)
        self._mark_pressed = None

    def _mark_at(self, pos):
        index = self.indexAt(pos)
        delegate = self.itemDelegate()
        if not index.isValid() or not hasattr(delegate, "mark_rect"):
            return None
        cell = self.visualRect(index)
        hit = delegate.mark_rect(cell).adjusted(-THEME.px(6), -THEME.px(6), THEME.px(6),
                                               THEME.px(6))
        return index if hit.contains(rtl.unflip(QPointF(pos), cell)) else None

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
                QToolTip.showText(event.globalPos(), tr("Mark as not watched") if watched else tr("Mark as watched"),
                                  self)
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
            return
        super().mouseDoubleClickEvent(event)


class ChoiceCard(QPushButton):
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
        p = rtl.mirror(QPainter(self), self.rect())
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
        arrow = icons.pixmap(rtl.flip("chevron_right"), t.px(18), t.text if over else t.dim)
        p.drawPixmap(int(r.right() - pad - t.px(14)), int(disc.center().y() - t.px(9)), arrow)


class WelcomePage(QWidget):
    addRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        # Scrolls when the text is large and the window small, rather than keeping the whole window from shrinking.
        self.scroll = QScrollArea(widgetResizable=True, frameShape=QScrollArea.NoFrame)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.addWidget(self.scroll)
        content = QWidget()
        outer = QHBoxLayout(content)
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
        column.addWidget(QLabel(tr("Add your TV provider"), objectName="Hero"))
        lead = self.lead = QLabel(tr("Tavuro plays the subscription you already have: live channels with a TV "
                                     "guide "
                                     "and catch-up, movies and series. Pick how your provider gave you access."),
                                  objectName="Lead", wordWrap=True)
        column.addWidget(lead)
        column.addSpacing(THEME.px(22))
        cards = QHBoxLayout()
        cards.setSpacing(THEME.px(16))
        self.xtream = ChoiceCard("plus", tr("Xtream Codes account"),
                                 tr("A server address, username and password. Movies, series and catch-up come with it."),
                                 clicked=lambda: self.addRequested.emit("xtream"))
        self.m3u = ChoiceCard("playlists", tr("M3U playlist"),
                              tr("A playlist link or file, and a TV guide address if your provider gave you one."),
                              clicked=lambda: self.addRequested.emit("m3u"))
        for card in (self.xtream, self.m3u):
            cards.addWidget(card, 1)
        column.addLayout(cards)
        column.addSpacing(THEME.px(22))
        promise = (tr("Tavuro comes with no channels of its own. Your logins stay on this computer, encrypted for "
                      "{account}.", account=system.secret_store_name()) if vault.available() else
                   tr("Tavuro comes with no channels of its own. Your logins stay on this computer."))
        note = self.note = QLabel(f"{promise}\n\n{NOTICE}\n\n{PERSONAL}", objectName="Dim", wordWrap=True)
        column.addWidget(note)
        column.addStretch(3)
        self.column = QWidget()
        self.column.setLayout(column)
        self.column.setMaximumWidth(THEME.px(720))
        outer.addWidget(self.column, 3)
        outer.addStretch(1)
        self.scroll.setWidget(content)
        self.apply_theme()

    def apply_theme(self):
        self.mark.setPixmap(brand_pixmap(THEME.px(30)))
        self.column.setMaximumWidth(THEME.px(720))
        for card in (self.xtream, self.m3u):
            card.update()


class IdlePanel(QWidget):
    """A Qt widget in front of mpv: an mpv overlay only shows once something plays."""

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#050505"))
        if self.width() >= 200 and self.height() >= 120:
            card = idle_card(self.width(), self.height())
            p.drawImage((self.width() - card.width()) // 2, (self.height() - card.height()) // 2, card)


def idle_card(width, height):
    scale = max(0.6, min(2.0, height / 540))
    image = QImage(int(560 * scale), int(150 * scale), QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    p = rtl.mirror(QPainter(image), image.rect())
    p.setRenderHint(QPainter.Antialiasing)
    font = fonts.make("display", QFont.DemiBold)
    font.setPixelSize(int(24 * scale))
    p.setFont(font)
    p.setPen(QColor(236, 234, 229))
    p.drawText(QRect(0, 0, image.width(), int(40 * scale)), Qt.AlignCenter, tr("Nothing playing"))
    hints = (("Enter", tr("play the channel")), ("Enter", tr("again for fullscreen")), ("Ctrl G", tr("TV guide")))
    key_font, text_font = fonts.make("digits", QFont.DemiBold), fonts.make("ui")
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


class Importer(QThread):
    progress = Signal(str)
    stage = Signal(int)
    done = Signal(list)

    def __init__(self, jobs, keep_days, parent=None):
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
                    messages.append(tr("Refresh failed: {error}", error=e))
        finally:
            conn.close()
        self.done.emit(messages)


class DayBar(QWidget):
    changed = Signal()
    watchRequested = Signal()
    recordRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.day = 0
        self.first = self.last = 0
        row = QHBoxLayout(self)
        row.setContentsMargins(0, THEME.px(4), 0, THEME.px(4))
        row.setSpacing(THEME.px(4))
        self.earlier = QPushButton(objectName="IconButton", clicked=lambda: self.go(self.day - 1),
                                   toolTip=tr("The day before"))
        self.earlier.setAccessibleName(tr("Earlier"))
        self.label = QLabel(objectName="DayLabel", alignment=Qt.AlignCenter)
        self.later = QPushButton(objectName="IconButton", clicked=lambda: self.go(self.day + 1),
                                 toolTip=tr("The day after"))
        self.later.setAccessibleName(tr("Later"))
        self.today = QPushButton(tr("Back to today"), objectName="Ghost", clicked=lambda: self.go(0))
        self.title = SectionLabel(tr("Schedule"))
        row.addWidget(self.title)
        row.addSpacing(THEME.px(10))
        row.addWidget(self.earlier)
        row.addWidget(self.label)
        row.addWidget(self.later)
        row.addWidget(self.today)
        row.addStretch(1)
        self.watch = QPushButton(GAP + tr("Watch from start"), objectName="TrackPill",
                                 clicked=lambda: self.watchRequested.emit())
        self.watch.setFocusPolicy(Qt.NoFocus)
        self.watch.hide()
        row.addWidget(self.watch)
        self.record = QPushButton(GAP + tr("Record"), objectName="TrackPill",
                                  clicked=lambda: self.recordRequested.emit())
        self.record.setFocusPolicy(Qt.NoFocus)
        self.record.hide()
        row.addWidget(self.record)
        for button in (self.earlier, self.later, self.today):
            button.setFocusPolicy(Qt.NoFocus)
        self.apply_theme()

    def apply_theme(self):
        for button, name in ((self.earlier, rtl.flip("chevron_left")), (self.later, rtl.flip("chevron_right"))):
            button.setIcon(icons.icon(name, selected_color=None))
            button.setIconSize(icons.icon_size(16))
            button.setFixedSize(THEME.px(36), THEME.px(36))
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
        self.first, self.last = min(first, 0), max(last, 0)
        self.day = max(self.first, min(self.day, self.last))
        self._update()

    def _update(self):
        start = day_bounds(self.day)[0]
        self.label.setText(i18n.join([day_name(start), date_text(start, "%a %d %b")], "  ·  ")
                           if self.day in (-1, 0, 1) else date_text(start, "%A %d %b"))
        self.earlier.setEnabled(self.day > self.first)
        self.later.setEnabled(self.day < self.last)
        self.today.setEnabled(self.day != 0)
        self.today.setVisible(self.day != 0)


class LogoTile(QWidget):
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
        p = rtl.mirror(QPainter(self), self.rect())
        p.setRenderHint(QPainter.Antialiasing)
        font = t.font(10, QFont.Normal, "num")
        fm = QFontMetrics(font)
        p.setFont(font)
        now = time.time()
        h = self.height()
        if self.start <= now < self.stop and not self.day_text:
            a, b, left = hhmm(self.start), hhmm(self.stop), tr("{time} left", time=minutes_left(self.stop, now))
            aw, bw, lw = fm.horizontalAdvance(a), fm.horizontalAdvance(b), fm.horizontalAdvance(left)
            p = rtl.raw(p)  # left to right in every language, like a movie's bar
            p.setPen(t.text)
            p.drawText(QRect(0, 0, aw, h), Qt.AlignLeft | Qt.AlignVCenter | Qt.AlignAbsolute, a)
            right = self.width() - lw - t.px(18)
            bar = QRectF(aw + t.px(12), h / 2 - t.px(1.5), max(20, right - bw - aw - t.px(24)), t.px(3))
            paint_progress(p, bar, (now - self.start) / max(1, self.stop - self.start), t.accent)
            p.drawText(QRect(int(bar.right()) + t.px(12), 0, bw, h), Qt.AlignLeft | Qt.AlignVCenter | Qt.AlignAbsolute,
                       b)
            p.setPen(t.dim)
            p.drawText(QRect(self.width() - lw, 0, lw, h), Qt.AlignRight | Qt.AlignVCenter | Qt.AlignAbsolute, left)
        else:
            text = banner.time_range(self.start, self.stop)
            if self.day_text:
                text = f"{self.day_text}   {text}"
            p.setPen(t.dim)
            p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, text)


MARK_ROLE = Qt.UserRole + 1


class ScheduleDelegate(QStyledItemDelegate):
    """A program in the day's schedule:   18:30   NOW   Tennis Masters Final
    The mark column after the time says what a program offers: ⟲ in the archive, 🔔 a reminder is set. The row
    picked (the open one) grows downwards to show its times, its description and what a double-click does; it
    grows down, never up, so the row stays under the mouse for the second click."""

    DESC_LINES = 4

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.open_start = None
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
        chip_w = lfm.horizontalAdvance(tr("NOW")) + t.px(12)
        x = t.px(16)
        time_w = t.px(62)
        mark_x = x + time_w + t.px(6)
        title_x = mark_x + max(chip_w, t.px(16)) + t.px(12)
        return x, time_w, mark_x, title_x, chip_w

    @staticmethod
    def hint(prog, mark, now=None):
        now = time.time() if now is None else now
        if prog["stop"] <= now:
            return tr("Double-click to watch from the start") if mark == "catchup" else tr("Not in the provider's "
                                                                                           "archive")
        if prog["start"] > now:
            return tr("Reminder set  ·  double-click to cancel it") if mark == "bell" else tr("Double-click for a "
                                                                                              "reminder")
        return tr("Double-click to watch")

    def _is_open(self, prog):
        return (prog["start"] == self.open_start or prog["start"] in self.closing) and not (
            prog["start"] <= time.time() < prog["stop"])

    @staticmethod
    def wrap(text, font, width, max_lines):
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
        t = THEME
        meta = i18n.join([banner.time_range(prog["start"], prog["stop"]), minutes_left(prog["stop"], prog["start"])])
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
        p = rtl.mirror(p, option.rect)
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
            p.drawText(chip, Qt.AlignCenter, tr("NOW"))
        elif mark:
            size = t.px(16)
            color = t.accent if mark == "bell" else ink if selected else t.text
            p.drawPixmap(r.left() + mark_x, cy - size // 2, icons.pixmap(mark, size, color))
        tx = r.left() + title_x
        right = r.right() - t.px(12)
        font = t.font(10, QFont.DemiBold if airing or self._is_open(prog) else QFont.Normal)
        p.setFont(font)
        p.setPen(ink if selected or not past else dim if mark == "catchup" else t.faint)
        p.drawText(QRect(tx, line.top(), right - tx, line.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(font).elidedText(prog["title"] or tr("No title"), Qt.ElideRight, right - tx))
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
    watchRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)  # outside the card's round corners
        self.card = QFrame(self, objectName="Toast")
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(self.card)
        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(18, 14, 18, 14)
        self.heading = QLabel(tr("Reminder"), objectName="NowTitle")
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
        self.watch = QPushButton(GAP + tr("Watch  (W)"), clicked=self._watch)
        self.watch.setIcon(icons.icon("play", selected_color=None))
        row.addWidget(self.watch)
        row.addWidget(QPushButton(tr("Dismiss"), clicked=self.hide))
        layout.addLayout(row)
        self.setMinimumWidth(THEME.px(380))
        self.timer = QTimer(self, singleShot=True, interval=REMINDER_SHOW_MS, timeout=self.hide)

    def _watch(self):
        self.hide()
        self.watchRequested.emit()

    def show_reminder(self, title, detail, area):
        self.setStyleSheet(f"#Toast {{ border: 2px solid {THEME.colors['accent']}; }} QLabel {{ background: transparent; }}")
        self.bell.setPixmap(icons.pixmap("bell", THEME.px(20), THEME.accent))
        self.text.setText(i18n.shown(title))
        self.detail.setText(i18n.shown(detail))
        self.adjustSize()
        self.move(area.left() + 28 if rtl.mirrored() else area.right() - self.width() - 28,
                  area.bottom() - self.height() - 28)
        self.show()
        self.raise_()
        self.timer.start()


def account_text(raw):
    try:
        a = json.loads(raw) if raw else {}
    except ValueError:
        return ""
    parts = []
    status = str(a.get("status") or "")
    if status and status.lower() != "active":
        parts.append(status)
    if a.get("trial"):
        parts.append(tr("trial"))
    expires = a.get("expires") or 0
    if expires:
        days = (expires - time.time()) / 86400
        when = date_text(expires, "%d %b %Y", tr("an unknown date"))
        parts.append(tr("expired {date}", date=when) if days < 0 else tr("expires {date}", date=when) + (
            " " + trn("({n} day left)", "({n} days left)", int(days)) if days < 30 else ""))
    if a.get("max_connections"):
        parts.append(tr("{used}/{total} connections in use", used=a.get("active_connections", 0),
                        total=a["max_connections"]))
    return i18n.join(parts, " · ")


def expiry_warning(source):
    try:
        expires = (json.loads(source.get("account") or "{}") or {}).get("expires") or 0
    except ValueError:
        return ""
    days = (expires - time.time()) / 86400 if expires else None
    if days is None or days > 7:
        return ""
    if days < 0:
        return tr("{name}: the account has expired", name=source['name'])
    return trn("{name}: the account expires in {n} day", "{name}: the account expires in {n} days", max(1, round(days)),
               name=source["name"])


class RecordTimeDialog(QDialog):
    MAX_HOURS = 12

    def __init__(self, channel_name, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Record for"))
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        # The channel's name comes from the provider: plain text, so markup in it shows as written.
        self.question = QLabel(tr("How long should Tavuro record {channel}? It starts now.", channel=channel_name),
                               wordWrap=True,
                               textFormat=Qt.PlainText)
        layout.addWidget(self.question)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.hours = QSpinBox(minimum=0, maximum=self.MAX_HOURS, value=1, suffix="  " + tr("h"))
        self.mins = QSpinBox(minimum=0, maximum=59, value=0, suffix="  " + tr("min"))
        self.steppers = []
        for i, box in enumerate((self.hours, self.mins)):
            # Hidden through the style sheet: with NoButtons the style sheet also hides the number.
            box.setStyleSheet("QSpinBox { padding: 6px 4px; }"
                              " QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }")
            box.setMinimumSize(THEME.px(96), THEME.px(40))
            box.setAlignment(Qt.AlignCenter)
            minus, plus = (QPushButton(text, objectName="Stepper") for text in ("−", "+"))
            for button, step in ((minus, -1), (plus, 1)):
                button.setFixedSize(THEME.px(40), THEME.px(40))
                button.setFocusPolicy(Qt.NoFocus)
                button.setAutoRepeat(True)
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
        self.ok.setText(tr("Record"))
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
        self.ends.setText(tr("Records until {time} ({length})", time=hhmm(end),
                             length=f"{total // 60}:{total % 60:02d}") if total
                          else tr("Choose a time longer than 0 minutes."))

    def minutes(self):
        return self.hours.value() * 60 + self.mins.value()


def length_text(minutes):
    if minutes == 90:
        return tr("1.5 hours")
    return trn("{n} minute", "{n} minutes", minutes) if minutes < 60 else trn("{n} hour", "{n} hours", minutes // 60)


def season_name(name, number):
    """Providers call most seasons "Season 1" themselves, in English."""
    return tr("Season {n}", n=number) if not name or name == f"Season {number}" else i18n.shown(name)


def eye_button():
    eye = QToolButton(checkable=True, objectName="ShowPassword")
    eye.setIconSize(QSize(THEME.px(20), THEME.px(20)))
    eye.setFixedSize(THEME.px(40), THEME.px(34))
    eye.setCursor(Qt.PointingHandCursor)
    eye.setFocusPolicy(Qt.NoFocus)
    set_eye(eye, False)
    return eye


def set_eye(eye, shown):
    eye.setIcon(icons.icon("eye_off" if shown else "eye", selected_color=None))
    eye.setToolTip(tr("Hide the password") if shown else tr("Show the password"))


class BackupPasswordDialog(QDialog):
    def __init__(self, parent, saving, error=""):
        super().__init__(parent)
        self.saving = saving
        self.setWindowTitle(tr("Back up") if saving else tr("Restore"))
        self.setMinimumWidth(THEME.px(460))
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(QLabel(
            tr("Choose a password for this backup. It encrypts your logins and addresses in the file, and you'll need "
            "it to restore. At least {n} characters.", n=backup.MIN_PASSWORD) if saving
            else tr("Enter the password this backup was saved with."), wordWrap=True))
        form = QFormLayout()
        self.password = QLineEdit(echoMode=QLineEdit.Password)
        self.again = QLineEdit(echoMode=QLineEdit.Password)
        self.eyes = []
        for label, box in ((tr("Password"), self.password), (tr("Again"), self.again)):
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
        buttons.button(QDialogButtonBox.Ok).setText(tr("Back up") if saving else tr("Restore"))
        buttons.accepted.connect(self._check)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.password.setFocus()

    def _set_shown(self, shown):
        for box in (self.password, self.again):
            box.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)
        for eye in self.eyes:
            eye.blockSignals(True)
            eye.setChecked(shown)
            eye.blockSignals(False)
            set_eye(eye, shown)

    def _check(self):
        text = self.password.text()
        problem = ""
        if self.saving and len(text) < backup.MIN_PASSWORD:
            problem = tr("Use at least {n} characters.", n=backup.MIN_PASSWORD)
        elif self.saving and text != self.again.text():
            problem = tr("The two passwords don't match.")
        elif not text:
            problem = tr("Enter the password.")
        if problem:
            self.error.setText(problem)
            self.error.show()
            return
        self.accept()


class SourceForm(QDialog):
    def __init__(self, kind, parent=None, saved=None):
        super().__init__(parent)
        self.kind = kind
        self.setWindowTitle((tr("Edit Xtream Codes account") if saved else tr("Add Xtream Codes account"))
                            if kind == "xtream" else
                            (tr("Edit M3U playlist") if saved else tr("Add M3U playlist")))
        self.setMinimumWidth(560)
        form = QFormLayout(self)
        self.name = QLineEdit(placeholderText=tr("My provider"))
        form.addRow(tr("Name"), self.name)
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
            form.addRow(tr("Server"), self.url)
            form.addRow(tr("Username"), self.username)
            form.addRow(tr("Password"), secret)
        else:
            self.url = QLineEdit(placeholderText=tr("https://…/playlist.m3u or a local file"))
            browse = QPushButton(tr("Browse…"), clicked=self._browse)
            row = QHBoxLayout()
            row.addWidget(self.url)
            row.addWidget(browse)
            form.addRow(tr("Playlist"), row)
        self.epg = QLineEdit(placeholderText=tr("Optional — detected automatically when possible"))
        self.user_agent = QLineEdit(placeholderText=tr("Optional"))
        form.addRow(tr("TV guide (XMLTV)"), self.epg)
        form.addRow(tr("User agent"), self.user_agent)
        for box in (self.url, self.epg, self.user_agent, *([self.username, self.password] if kind == "xtream" else [])):
            rtl.ltr(box)
        if saved:
            self.name.setText(saved["name"])
            self.url.setText(saved["url"])
            self.epg.setText(saved["epg_url"])
            self.user_agent.setText(saved["user_agent"])
            if kind == "xtream":
                self.username.setText(saved["username"])
                self.password.setText(saved["password"])
            note = QLabel(tr("Changing the address, login, guide or user agent loads the playlist again."),
                          objectName="Dim", wordWrap=True)
            form.addRow(note)
        buttons = QDialogButtonBox((QDialogButtonBox.Save if saved else QDialogButtonBox.Ok) | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose playlist"), "",
                                              tr("Playlists (*.m3u *.m3u8);;All files (*)"))
        if path:
            self.url.setText(path)

    def _accept(self):
        missing = not self.url.text().strip()
        if self.kind == "xtream":
            missing = missing or not self.username.text().strip() or not self.password.text()
        if missing:
            QMessageBox.warning(self, APP_NAME, tr("Please fill in the required fields."))
            return
        self.accept()

    def values(self):
        return dict(
            name=self.name.text().strip() or ("Xtream" if self.kind == "xtream" else tr("Playlist")),
            kind=self.kind,
            url=self.url.text().strip(),
            username=self.username.text().strip() if self.kind == "xtream" else "",
            password=self.password.text() if self.kind == "xtream" else "",
            epg_url=self.epg.text().strip(),
            user_agent=self.user_agent.text().strip(),
        )


CARD_ROLE = Qt.UserRole + 1


class SourceCardDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        lines = 3 if index.data(CARD_ROLE).get("account") else 2
        return QSize(0, THEME.px(28 + 22 * lines))

    def paint(self, p, option, index):
        card = index.data(CARD_ROLE)
        t = THEME
        p = rtl.mirror(p, option.rect)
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
    updateRequested = Signal(int)
    added = Signal(int)
    edited = Signal(int, bool)
    removed = Signal(int)

    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.lib = library
        self.setWindowTitle(tr("Playlists"))
        self.setMinimumHeight(THEME.px(440))
        self.resize(THEME.px(900), THEME.px(520))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(THEME.px(20), THEME.px(18), THEME.px(20), THEME.px(18))
        layout.setSpacing(THEME.px(12))
        layout.addWidget(QLabel(tr("Your playlists and provider accounts"), objectName="Title"))
        self.empty = QLabel(tr("Nothing here yet. Add an Xtream Codes account (server, username and password from your "
                               "provider) or an M3U playlist (a web address or a file)."), objectName="Dim",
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
        add_xtream = QPushButton(GAP + tr("Add Xtream Codes…"), objectName="Primary",
                                 clicked=lambda: self._add("xtream"))
        add_xtream.setIcon(icons.icon("plus", THEME.spot_ink, selected_color=None))
        add_m3u = QPushButton(GAP + tr("Add M3U playlist…"), clicked=lambda: self._add("m3u"))
        add_m3u.setIcon(icons.icon("playlists", selected_color=None))
        row.addWidget(add_xtream)
        row.addWidget(add_m3u)
        row.addStretch()
        self.edit_button = QPushButton(tr("Edit…"), clicked=self._edit)
        self.remove_button = QPushButton(tr("Remove"), clicked=self._remove)
        self.update_now = QPushButton(GAP + tr("Update now"), clicked=self._update_now)
        self.update_now.setIcon(icons.icon("refresh", selected_color=None))
        self.update_now.setToolTip(tr("Download this playlist's channels, TV guide, movies and series again now"))
        row.addWidget(self.update_now)
        row.addWidget(self.edit_button)
        row.addWidget(self.remove_button)
        row.addWidget(QPushButton(tr("Close"), clicked=self.accept))
        layout.addLayout(row)
        self._reload()

    def _reload(self):
        self.list.clear()
        for s in self.lib.sources():
            updated = date_text(s["updated_at"], "%d %b %H:%M") if s["updated_at"] else tr("never")
            counts = [sources.count_text("live", self.lib.channel_count(s["id"]))]
            for kind in (db.MOVIE, db.SERIES):
                n = self.lib.vod_count(s["id"], kind)
                if n:
                    counts.append(sources.count_text(kind, n))
            account = account_text(s.get("account"))
            warning = expiry_warning(s)
            item = QListWidgetItem(s["name"])
            item.setData(Qt.UserRole, s["id"])
            item.setData(CARD_ROLE, {
                "name": s["name"], "kind": s["kind"],
                                     "counts": i18n.shown(i18n.comma().join(counts)) + "   ·   " +
                tr("updated {time}", time=updated),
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
        if run(form) == QDialog.Accepted:
            changed = self.lib.update_source(sid, **form.values())
            self._reload()
            self.list.setCurrentRow(next(i for i in range(self.list.count())
                                         if self.list.item(i).data(Qt.UserRole) == sid))
            self.edited.emit(sid, changed)

    def _add(self, kind):
        form = SourceForm(kind, self)
        if run(form) == QDialog.Accepted:
            sid = self.lib.add_source(**form.values())
            self._reload()
            self.added.emit(sid)

    def _update_now(self):
        item = self.list.currentItem()
        if item is not None:
            self.updateRequested.emit(item.data(Qt.UserRole))
            self.update_now.setText(GAP + tr("Updating…"))

    def _remove(self):
        item = self.list.currentItem()
        if item and QMessageBox.question(
                self, APP_NAME, rich_safe(tr("Remove “{text}”?\n\nIts channels, guide, favorites, folders and "
                                          "watch history on this PC go with it.",
                                             text=item.text()))) == QMessageBox.Yes:
            sid = item.data(Qt.UserRole)
            self.lib.remove_source(sid)
            self._reload()
            self.removed.emit(sid)


class PageStack(QStackedWidget):
    """As narrow as the page on show allows; Qt would keep room for the widest page, shown or not."""

    def __init__(self):
        super().__init__()
        self.currentChanged.connect(lambda _i: self.updateGeometry())

    def minimumSizeHint(self):
        page = self.currentWidget()
        return page.minimumSizeHint().expandedTo(page.minimumSize()) if page is not None else super().minimumSizeHint()


class TopBar(QWidget):
    """Gives way on a narrow window, step by step: the search box gets shorter, Recordings and Playlists keep only
    their icons, and last the app's name goes. Its full width would otherwise be the narrowest the window can get."""

    FIT_LEVELS = 4

    def __init__(self):
        super().__init__(objectName="TopBar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.search = self.name = None
        self._texts = {}

    def set_text(self, button, text, short=""):
        self._texts[button] = text, short
        self.fit()

    def _apply(self, level):
        self.search.setMinimumWidth(THEME.px(300 if level < 1 else 170))
        for button, (text, short) in self._texts.items():
            button.setText(text if level < 2 else short)
        self.name.setVisible(level < 3)
        self.layout().invalidate()
        return self.layout().minimumSize().width()

    def fit(self):
        if self.search is None:
            return
        self.setMinimumWidth(self._apply(self.FIT_LEVELS - 1))
        for level in range(self.FIT_LEVELS):
            if self._apply(level) <= self.width():
                return

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry().size() * 0.95 if screen is not None else DEFAULT_WINDOW
        self.resize(DEFAULT_WINDOW.boundedTo(area))
        self.setFocusPolicy(Qt.StrongFocus)
        self._shown = False
        self.lib = db.Library()
        self.settings = rtl.app_settings()
        self.prefs = load_prefs(self.settings)
        self.sorts = {}
        for tab, _label in TABS:
            items = self.settings.value(f"sort/{tab}/items", "")
            groups = self.settings.value(f"sort/{tab}/groups", "")
            self.sorts[tab] = {"items": items if items in ITEM_SORTS[tab] else next(iter(ITEM_SORTS[tab])),
                               "groups": groups if groups in db.GROUP_SORTS else "default"}
        self.lib.show_hidden = str(self.settings.value("categories/show_hidden", False)).lower() in ("true", "1")
        self._group_names = []
        THEME.apply(self.prefs["theme"], self.prefs["accent"], self.prefs["text_scale"],
                    self.prefs["poster"], self.prefs["density"])
        self.logos = LogoCache(self)
        self.posters = LogoCache(self, THEME.poster, "poster-cache", max_pixmaps=200)
        self.big_logos = LogoCache(self, ProgrammeTileDelegate.logo_size(), max_pixmaps=300, network=self.logos)
        self.source_id = None
        self.tab = LIVE
        self.groups = {LIVE: db.ALL, db.MOVIE: db.ALL, db.SERIES: db.ALL}
        self.vod_keep = {db.MOVIE: None, db.SERIES: None}
        self.series = None
        self.season = None
        self.playing = None
        self.play_list, self.play_index = [], 0
        self.play_source = None
        self.previous = None
        self.closing = False
        self._recordable = None
        self._recording_kinds = {}
        self._restored = False
        self.settings_dialog = None
        self.info_row = None
        self.picked = False
        self.picked_programme = None
        self.fullscreen = False
        self.importer = None
        self.queued_refresh = {}
        self.digits = ""
        self._resume_ticks = 0
        self.searching = False
        self._before_search = None
        self._vol_drag = False
        self._click_paused = 0.0
        self._big_icons = None
        self._follow_pending = False
        self.splitter_states = {}
        self.live_view = GUIDE if self.settings.value("live_view", "list") == GUIDE else "list"
        self._locked_names = set()
        self._pending_reminder = None
        self._sleep_at = None
        self._pin_failures, self._pin_wait_until = 0, 0.0
        self.lib.unlocked = not self._pin_hash()

        self._build_ui()
        self._build_shortcuts()
        self.banner = Banner(self.video, self.posters, self._banner_content, self)
        self.banner.keep_up = self._banner_in_use
        self.fetcher = InfoFetcher(self)
        self.loader = ListLoader(self)
        self._big_library = False
        self._categories_now = None
        self._group_counts = {}
        self._continue_counts = {}
        self._play_when_loaded = None
        self._vod_shown = None
        self._drag = None
        self._pressed = None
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
        self._seek_run = 0.0
        self.seek_run_timer = QTimer(self, singleShot=True, interval=SEEK_RUN_MS, timeout=self.banner_rerender)
        self.now_timer = QTimer(self, interval=NOW_REFRESH_MS, timeout=self._refresh_now)
        self.now_timer.start()
        self.update_timer = QTimer(self, interval=UPDATE_CHECK_MS, timeout=self._auto_update)
        self.update_timer.start()
        self.reminder_timer = QTimer(self, interval=REMINDER_CHECK_MS, timeout=self._check_reminders)
        self.reminder_timer.start()
        self.recorders = {}
        self.keep_awake = KeepAwake()
        self.tidy_timer = QTimer(self, interval=TIDY_MS, timeout=self._tidy)
        self.tidy_timer.start()
        QTimer.singleShot(PLAYERS_DELAY_MS, externals.look)
        gc.freeze()
        dispatcher = QAbstractEventDispatcher.instance()
        dispatcher.awake.connect(db.TURNS.window_awake)
        dispatcher.aboutToBlock.connect(db.TURNS.window_idle)
        self.tray = None
        self._quitting = False
        self._session_ending = False
        app = QApplication.instance()
        if hasattr(app, "commitDataRequest"):
            app.commitDataRequest.connect(lambda *_: setattr(self, "_session_ending", True))
        self._recover_recordings()
        self.watchdog = diagnostics.start_watchdog(APP_VERSION, self._freeze_context)
        self.heartbeat = QTimer(self, interval=500, timeout=self.watchdog.beat)
        self.heartbeat.start()
        self.record_timer = QTimer(self, interval=RECORD_CHECK_MS, timeout=self._tick_recordings)
        self.record_timer.start()
        QTimer.singleShot(0, self._tick_recordings)
        self.toast = ReminderToast(self)
        self.toast.watchRequested.connect(self._watch_reminder)
        self.updates = Updates(self.settings, self)
        self.update_card = UpdateCard(self)
        self.updates.found.connect(self._on_update_found)
        self.updates.progress.connect(self._on_update_progress)
        self.updates.ready.connect(self._on_update_ready)
        self.updates.failed.connect(lambda error: self._show_card(lambda: self.update_card.show_failed(error)))
        self.updates.status.connect(self._on_version_status)
        self.update_card.updateRequested.connect(self._download_update)
        self.update_card.installRequested.connect(self._install_update)
        self.update_card.skipRequested.connect(self.updates.skip)
        self.update_card.cancelRequested.connect(self.updates.cancel)
        self._card_later = None
        self._version_text = ""
        self.sleep_timer = QTimer(self, singleShot=True, timeout=self._sleep_now)
        self.sleep_warn_timer = QTimer(self, singleShot=True, timeout=lambda: self._sleep_at and self.video.osd(
            tr("Sleep timer: stopping in 1 minute  ·  right-click › Sleep timer to change it"), 5000))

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
            self._go_to(tab)
        self._leave_hidden_tab()
        self._check_tab_button()
        QTimer.singleShot(0, self._startup)

    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.topbar = TopBar()
        top = QHBoxLayout(self.topbar)
        top.setContentsMargins(*rtl.margins(THEME.px(20), THEME.px(9), THEME.px(14), THEME.px(9)))
        top.setSpacing(THEME.px(6))
        self.brand = QLabel()
        top.addWidget(self.brand)
        top.addSpacing(THEME.px(4))
        brand_name = QLabel(APP_NAME, objectName="Brand")
        top.addWidget(brand_name)
        top.addSpacing(THEME.px(26))
        self._icon_buttons = []
        self.tab_buttons = {}
        self.tab_group = QButtonGroup(self)
        for key, label in TABS:
            button = QPushButton(label, objectName="Tab", checkable=True)
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=key: self._go_to(k))
            self.tab_group.addButton(button)
            self.tab_buttons[key] = button
            top.addWidget(button)
            if key == LIVE:
                self.guide_button = QPushButton(tr("TV Guide"), objectName="Tab", checkable=True)
                self.guide_button.setFocusPolicy(Qt.NoFocus)
                self.guide_button.setCursor(Qt.PointingHandCursor)
                self.guide_button.setToolTip(tr("Every channel's programs on a timeline (Ctrl+G)"))
                self.guide_button.clicked.connect(lambda: self._go_to(GUIDE))
                self.tab_group.addButton(self.guide_button)
                top.addWidget(self.guide_button)
        self.search_tab = QPushButton(tr("Search"), objectName="Tab", checkable=True)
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
        self.search = SearchBox(SEARCH_HINT, "Search")
        self.search.setMaximumWidth(THEME.px(480))
        self.search.textChanged.connect(lambda: self.search_timer.start())
        self.search.setToolTip(tr("Searches Live TV, movies, series and the TV guide at once. Click to see your recent "
                                  "searches; "
                                  "✕ removes one"))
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
        self.group_sort_button = QPushButton(clicked=self._show_group_sort_menu, objectName="ListHeader")
        self.sort_button = QPushButton(clicked=self._show_item_sort_menu, objectName="ListHeader")
        for button in (self.group_sort_button, self.sort_button):
            button.setFocusPolicy(Qt.NoFocus)
            button.setMinimumHeight(THEME.px(34))
        self._update_sort_button()
        top.addStretch(1)
        self.busy = QProgressBar(objectName="Busy", textVisible=False, maximumWidth=THEME.px(120))
        self.busy.setRange(0, 0)
        self.busy.setFixedHeight(THEME.px(4))
        self.busy.hide()
        top.addWidget(self.busy)
        self.recordings_button = QPushButton(GAP + tr("Recordings"), clicked=self.open_recordings, objectName="Ghost")
        self.recordings_button.setToolTip(tr("Recordings: waiting, recording now, and done"))
        self._icon_buttons.append((self.recordings_button, "record"))
        top.addWidget(self.recordings_button)
        playlists = QPushButton(GAP + tr("Playlists"), clicked=self.open_sources, objectName="Ghost")
        playlists.setToolTip(tr("Add, edit or remove playlists and provider accounts"))
        self._icon_buttons.append((playlists, "playlists"))
        top.addWidget(playlists)
        self.update_button = QToolButton(objectName="IconButton", popupMode=QToolButton.MenuButtonPopup)
        self.update_button.setAccessibleName(tr("Update"))
        self.update_button.clicked.connect(lambda: self.refresh_part(self._current_part()))
        menu = QMenu(self.update_button)
        for part in db.PARTS:
            menu.addAction(icons.icon(PART_ICONS[part]), tr("Update {part}", part=PART_LABELS[part]),
                           lambda p=part: self.refresh_part(p))
        menu.addSeparator()
        menu.addAction(tr("Update everything  (Shift+F5)"), self.refresh_all)
        menu.addAction(tr("Update settings…"), lambda: self.open_settings(tr("Updates")))
        self.update_button.setMenu(menu)
        self._icon_buttons.append((self.update_button, "refresh"))
        top.addWidget(self.update_button)
        for name, tip, slot in (("settings", tr("Settings  (Ctrl+,)"), self.open_settings),
                                ("help", tr("Shortcuts and help  (F1)"), self.show_help)):
            button = QPushButton(objectName="IconButton", clicked=slot, toolTip=tip)
            button.setAccessibleName(tip.split("  ")[0])
            self._icon_buttons.append((button, name))
            top.addWidget(button)
        root.addWidget(self.topbar)
        self.topbar.search, self.topbar.name = self.search, brand_name
        for button in (self.recordings_button, playlists):
            button.setAccessibleName(button.text().strip())
            self.topbar.set_text(button, button.text())

        self.categories = QListWidget()
        self.categories.setItemDelegate(CategoryDelegate(self.categories))
        self.categories.setMouseTracking(True)
        self.categories.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.categories_panel = list_panel(self.group_sort_button, self.categories, tr("Categories"))
        self.category_search = SearchBox(tr("Search categories"), "ListSearch")
        self.category_search.setToolTip(tr("Type any part of a name: only the categories that have it stay in the list"))
        self.category_search.textChanged.connect(self._on_category_search)
        self.no_categories = QLabel(objectName="Dim", textFormat=Qt.PlainText, wordWrap=True)
        self.no_categories.hide()
        box = QWidget(objectName="ListHeaderRow")
        column = QVBoxLayout(box)
        column.setContentsMargins(THEME.px(12), THEME.px(2), THEME.px(12), THEME.px(8))
        column.setSpacing(THEME.px(12))
        column.addWidget(self.category_search)
        column.addWidget(self.no_categories)
        self.categories_panel.layout().insertWidget(1, box)
        self._categories_searched, self._categories_scroll = "", 0
        self.splitter = EdgeSplitter(Qt.Horizontal, self.categories_panel)
        self.splitter.setHandleWidth(self.splitter.edge_handle_width())
        self.categories_panel.setMinimumWidth(180)
        self.categories.currentItemChanged.connect(self._on_category_changed)
        self.categories.setDragDropMode(QAbstractItemView.InternalMove)
        self.categories.setDefaultDropAction(Qt.MoveAction)
        self.categories.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self._on_categories_moved))
        self.categories.setContextMenuPolicy(Qt.CustomContextMenu)
        self.categories.customContextMenuRequested.connect(self._category_menu)
        self.categories.itemDoubleClicked.connect(self._on_category_double_clicked)
        self.categories.viewport().installEventFilter(self)
        self.splitter.addWidget(self.categories_panel)

        self.middle = PageStack()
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
        self.guide_view.marks = self.model
        self.guide_view.currentChanged.connect(self._on_guide_current)
        self.guide_view.activated.connect(self._on_guide_activated)
        self.guide_view.menuRequested.connect(self._guide_menu)
        self.guide_view.leaveLeft.connect(lambda: self.categories.setFocus())
        self.model.repaint.connect(self.guide_view.viewport().update)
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
        back = self.series_back = QPushButton(tr("Back"), clicked=self._close_series, objectName="Ghost")
        back.setFocusPolicy(Qt.NoFocus)
        back.setToolTip(tr("Back to the series  (Esc)"))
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

        self.search_page = SearchPage(self.logos, self.posters, settings=self.settings, big_logos=self.big_logos)
        self.search_page.apply_theme(self.prefs["imdb"])
        self.search_page.selected.connect(self._on_search_selected)
        self.search_page.activated.connect(self._on_search_activated)
        self.search_page.menuRequested.connect(self._search_menu)
        self.search_page.playRequested.connect(self._play_from_card)
        self.search_page.focusSearch.connect(lambda: self.search.setFocus(Qt.BacktabFocusReason))
        self.middle.addWidget(self.search_page)
        self.middle_panel = list_panel(self.sort_button, self.middle, tr("Channels"), content=True)
        self.middle_header = self.sort_button.parentWidget()
        for model in (self.model, self.vod_model, self.episode_model):
            model.modelReset.connect(self._update_list_titles)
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
        self.idle_panel.setMinimumSize(320, 112)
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
        self.transport.badge_box.alertClicked.connect(self._turn_on_deinterlacing)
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
        info.setContentsMargins(*rtl.margins(THEME.px(4), THEME.px(8), 0, 0))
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
        self.now_box = QWidget()
        now_layout = QVBoxLayout(self.now_box)
        now_layout.setContentsMargins(0, THEME.px(14), 0, 0)
        now_layout.setSpacing(THEME.px(4))
        self.info_kicker = SectionLabel(tr("On now"), color_key="accent_text")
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
        self.schedule.setResizeMode(QListView.Adjust)
        self.schedule.setMinimumHeight(THEME.px(40))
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
        self._look_timer = QTimer(self, singleShot=True, interval=30, timeout=self._apply_look)
        self._after_fullscreen = QTimer(self, singleShot=True, interval=60, timeout=self._catch_up_after_fullscreen)
        self._buffer_restart = QTimer(self, singleShot=True, interval=1200, timeout=self._restart_with_buffer)
        for widget in (self.search, self.category_search, self.categories, self.channels_view, self.guide_view, self.grid,
                       self.episodes_view, *self.search_page.views()):
            widget.installEventFilter(self)
        self.middle.setCurrentWidget(self._live_page())

    def _build_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.refresh_part(self._current_part()))
        QShortcut(QKeySequence("Shift+F5"), self, activated=self.refresh_all)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)
        for i, (key, _label) in enumerate(TABS, 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda k=key: self._go_to(k))
        QShortcut(QKeySequence("Ctrl+G"), self, activated=lambda: self._go_to(GUIDE))

    def _place(self):
        """Which of the tabs at the top this is; "tab_" and this is its setting."""
        return GUIDE if self.tab == LIVE and self.live_view == GUIDE else self.tab

    def _go_to(self, place):
        if not self.prefs[f"tab_{place}"]:
            return
        if place in (LIVE, GUIDE):
            self.set_live_view(GUIDE if place == GUIDE else "list")
        else:
            self.set_tab(place)

    def _show_tabs(self):
        for place, button in (*self.tab_buttons.items(), (GUIDE, self.guide_button)):
            button.setVisible(self.prefs[f"tab_{place}"])
        self.topbar.fit()

    def _leave_hidden_tab(self):
        if self.prefs[f"tab_{self._place()}"]:
            return
        searched = self.search.text() if self.searching else ""
        self._go_to(next(k for k in TAB_KEYS if self.prefs[k]).removeprefix("tab_"))
        if searched:  # it stays open, now in front of the other tab
            self.search.setText(searched)
            self.search_timer.stop()
            self._on_search_changed()

    def set_tab(self, tab):
        if self.fullscreen:
            return
        if self.searching:
            self._leave_search(focus=tab == self.tab)
        if tab == self.tab:
            self._check_tab_button()
            return
        self.category_search.clear()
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
        else:
            (self.guide_button if self._place() == GUIDE else self.tab_buttons[self.tab]).setChecked(True)

    def set_live_view(self, view):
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
            self._update_welcome()
            self._sync_guide()
        self.settings.setValue("live_view", self.live_view)
        self._check_tab_button()
        self._update_list_titles()
        self._focus_middle()

    def _sync_guide(self):
        if self.live_view != GUIDE:
            return
        current = self._current_row()
        self.guide_view.set_channels(self.model.rows, current["id"] if current else None)
        if current is not None:
            self.guide_view.select_channel(current["id"])
        self.guide_view.reminders = self.lib.reminder_keys(self.source_id) if self.source_id is not None else set()

    def _startup(self):
        before = self.updates.note_version()
        if before:
            self.statusBar().showMessage(tr("Tavuro was updated from {old} to {new}", old=before, new=APP_VERSION), 20000)
        self.updates.start()
        if not self.lib.sources():
            self.open_sources()
            return
        self._auto_update(opening=True)
        self._read_groups()
        last = self.settings.value("channel")
        # Not when live TV goes to another player: that would open by itself at every start. Nor when it's hidden.
        if last and self.source_id is not None and self.prefs["play_last_channel"] and not self._external(live=True) \
                and (self.prefs["tab_live"] or self.prefs["tab_guide"]):
            if self.tab == LIVE and not self.loader.busy(LIVE):
                self._play_by_name(self.model.rows, last)
            else:
                self._play_when_loaded = last
                if self.tab != LIVE:
                    self._read_channels(lambda rows, _favorites: self._play_by_name(rows, last))

    def _play_by_name(self, rows, name):
        self._play_when_loaded = None
        i = next((i for i, r in enumerate(rows) if r["name"] == name), -1)
        if i >= 0 and not self.playing:
            self.play_row(rows[i], list(rows), i)

    def _reload_sources(self, initial=False, counted=False):
        if not counted:
            self._group_counts.clear()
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
        self._big_library = self.lib.size() > BIG_LIBRARY
        self._reload_categories()
        self._update_welcome()

    def _update_welcome(self):
        empty = self.source_combo.count() == 0
        showing = self.middle.currentWidget() is self.welcome
        if empty and not showing:
            self.middle.setCurrentWidget(self.welcome)
        elif not empty and showing:
            self.middle.setCurrentWidget(self._live_page() if self.tab == LIVE else self.grid)
        if empty or showing:
            self.categories_panel.setVisible(not empty and not self.searching)
            self.player_panel.setVisible(not empty)

    def _add_first_source(self, kind):
        form = SourceForm(kind, self)
        if run(form) == QDialog.Accepted:
            sid = self.lib.add_source(**form.values())
            self._reload_sources()
            self.refresh({sid: set(db.PARTS)})

    def _on_source_changed(self):
        self.category_search.clear()
        self.source_id = self.source_combo.currentData()
        self.groups = {LIVE: db.ALL, db.MOVIE: db.ALL, db.SERIES: db.ALL}
        self._continue_counts = {}
        self.series = None
        if self.tab != LIVE:
            self.middle.setCurrentWidget(self.grid)
        self._reload_categories()

    def _groups(self, tab):
        """The categories with their counts, which only an update changes."""
        key = self.source_id, tab
        if key not in self._group_counts:
            self._group_counts[key] = (self.lib.groups if tab == LIVE else partial(self.lib.vod_groups, kind=tab))(
                self.source_id)
        return self._group_counts[key]

    def _read_groups(self, then=lambda: None):
        sid = self.source_id
        if sid is None:
            then()
            return

        def show(found):
            self._group_counts = {(sid, tab): groups for tab, groups in found.items()}
            then()
        self._read("groups", self._big_library, lambda lib: {
            LIVE: lib.groups(sid), db.MOVIE: lib.vod_groups(sid, db.MOVIE), db.SERIES: lib.vod_groups(sid, db.SERIES)}, show)

    def _reload_categories(self, load=True):
        scroll = self.categories.verticalScrollBar().value()
        self.categories.blockSignals(True)
        tab = self.tab
        if self.source_id is None:
            self.categories.clear()
            self._categories_now = None
        else:
            if tab == LIVE:
                fav_count = len(self.lib.favorite_names(self.source_id))
                all_label = tr("All channels")
                groups = self._groups(tab)
            else:
                fav_count = len(self.lib.vod_favorites(self.source_id, tab))
                all_label = tr("All movies") if tab == db.MOVIE else tr("All series")
                groups = self._groups(tab)
            hidden = self.lib.hidden_groups(self.source_id, tab)
            self._locked_names = locked = self.lib.locked_groups(self.source_id, tab)
            total = sum(g["n"] for g in groups if (self.lib.show_hidden or g["grp"] not in hidden)
                        and (self.lib.unlocked or g["grp"] not in locked))
            entries = [(tr("Favorites"), db.FAVORITES, fav_count, "pinned"), (all_label, db.ALL, total, "pinned")]
            if tab == LIVE:
                entries.insert(1, (tr("Recently watched"), db.RECENT, self.lib.recent_count(self.source_id), "pinned"))
            if tab != LIVE:
                self._count_continue(tab)
                entries.insert(0, (tr("Continue watching"), db.CONTINUE, self._continue_counts.get(tab, 0), "pinned"))
            order = self.sorts[tab]["groups"]
            positions = self.lib.group_positions(self.source_id, tab) if order == "custom" else None
            groups = db.sort_groups(groups, order, positions)
            if self.groups[tab] in locked and not self.lib.unlocked:
                self.groups[tab] = db.ALL
            self._group_names = [g["grp"] for g in groups]
            shown = [g for g in groups if self.lib.show_hidden or g["grp"] not in hidden]
            folders = self.lib.folders(self.source_id, tab)
            names = {f["name"] for f in folders}
            members = {g: f for g, f in self.lib.folder_members(self.source_id, tab).items() if f in names}
            open_ = {f["name"] for f in folders if f["open"] or self._categories_searched}
            closed = names - open_
            if members.get(self.groups[tab]) in closed:
                self.groups[tab] = db.FOLDER + members[self.groups[tab]]
            for f in folders:
                kids = [g for g in shown if members.get(g["grp"]) == f["name"]]
                entries.append((f["name"], db.FOLDER + f["name"], sum(g["n"] for g in kids),
                                "folder_open" if f["name"] in open_ else "folder"))
                if f["name"] in open_:
                    entries += [(g["grp"], g["grp"], g["n"], "child") for g in kids]
            entries += [(g["grp"], g["grp"], g["n"], "group") for g in shown if g["grp"] not in members]
            entries = [(tr("Uncategorized") if label == key == "Uncategorized" else label, key, count, kind)
                       for label, key, count, kind in entries]
            looks = (tab, entries, hidden, locked, self.lib.unlocked)
            if looks == self._categories_now:  # the same list as it is on screen
                keys = [e[1] for e in entries]
                self.categories.setCurrentRow(keys.index(self.groups[tab] if self.groups[tab] in keys else db.ALL))
                self.groups[tab] = self.categories.currentItem().data(Qt.UserRole)
                self.categories.blockSignals(False)
                self._hide_categories()
                if load:
                    self._load_current()
                return
            self._categories_now = looks
            self.categories.clear()
            kind_icons = {"folder": folder_icon(False), "folder_open": folder_icon(True), "child": branch_icon()}
            for label, key, count, kind in entries:
                # Isolated left-to-right: digits after Arabic text would otherwise join it.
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
                if kind != "group":
                    item.setFlags(item.flags() & ~Qt.ItemIsDragEnabled)
                if key in locked and kind not in FOLDER_KINDS:
                    item.setToolTip(tr("Locked category: the PIN opens it (Settings › Parental control)"))
                if kind in FOLDER_KINDS:
                    item.setToolTip(tr("Your folder: select it to see all its categories together, click the arrow "
                                       "to open or close it, right-click to rename or delete it"))
                elif key in hidden:
                    item.setText(f"{label}   {count:,}{HIDDEN_MARK}")
                    item.setForeground(THEME.dim)
                    font = item.font()
                    font.setItalic(True)
                    item.setFont(font)
                    item.setToolTip(tr("Hidden category: right-click to unhide it"))
                self.categories.addItem(item)
                if key == self.groups[tab]:
                    self.categories.setCurrentItem(item)
            if self.categories.currentItem() is None and self.categories.count() > 1:
                self.categories.setCurrentRow(next(i for i, e in enumerate(entries) if e[1] == db.ALL))
                self.groups[tab] = db.ALL
        self.categories.blockSignals(False)
        self._hide_categories()
        if load:
            self._load_current()
        else:
            self.categories.verticalScrollBar().setValue(scroll)

    def _on_category_search(self, text):
        words, before = db.search_key(text), self._categories_searched
        if words == before:
            return
        self._categories_searched = words
        bar = self.categories.verticalScrollBar()
        if words and before:
            self._hide_categories()
        else:  # the first letter or the last: folders open or close
            if words:
                self._categories_scroll = bar.value()
            elif self.source_id is not None:
                folder = self.lib.folder_members(self.source_id, self.tab).get(self.groups[self.tab])
                if any(f["name"] == folder and not f["open"] for f in self.lib.folders(self.source_id, self.tab)):
                    self.lib.set_folder_open(self.source_id, self.tab, folder, True)  # what was picked in it stays
            # A place in the custom order means nothing among a few of the categories.
            self.categories.setDragDropMode(QAbstractItemView.NoDragDrop if words else QAbstractItemView.InternalMove)
            self._reload_categories(load=False)
        self.categories.doItemsLayout()
        bar.setValue(0 if words else self._categories_scroll)
        if not words and self.categories.currentItem() is not None:
            self.categories.scrollToItem(self.categories.currentItem())

    def _category_found(self, item):
        name = category_key(CategoryDelegate.split(item.text())[0])
        return all(word in name for word in self._categories_searched.split())

    def _hide_categories(self):
        """Leaves the categories that have what's typed, in the middle of a word too. The others are only hidden: the
        chosen one stays chosen, and its channels stay on screen."""
        folder, found = None, 0
        for i in range(self.categories.count()):
            item = self.categories.item(i)
            hide = not self._category_found(item)
            kind = item.data(KIND_ROLE)
            if kind in FOLDER_KINDS:
                folder = item
            elif kind == "child" and folder is not None and not hide:
                folder.setHidden(False)
            if item.isHidden() != hide:
                item.setHidden(hide)
            found += not hide
        self.no_categories.setVisible(bool(self._categories_searched) and not found)
        self.no_categories.setText(tr("No category matches “{text}”.", text=self.category_search.text().strip()))

    def _enter_categories(self):
        """From the search box into the list, on the first category that was found."""
        current = self.categories.currentItem()
        if current is None or not self._category_found(current):
            items = (self.categories.item(i) for i in range(self.categories.count()))
            first = next((item for item in items if self._category_found(item)), None)
            if first is None:
                return
            self.categories.setCurrentItem(first)
        self.categories.setFocus()

    def _group_filter(self, tab):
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
        if self.searching:
            self._load_search()
            if self.series is not None:
                self._load_episodes()
        elif self.tab == LIVE:
            self._load_channels(top)
        elif self.series is not None:
            self._load_episodes()
        else:
            if self.series is not None:
                self._close_series(focus=False)
            self._load_vod(top)

    def _read(self, slot, long, work, done):
        """done(work(library)): at once for a short list, or a moment later, with the reading in the background."""
        if long:
            self.loader.request(slot, self.lib, work, done)
        else:
            self.loader.forget(slot)
            done(work(self.lib))

    def _read_channels(self, done):
        sid, group, sort = self.source_id, self._group_filter(LIVE), self.sorts[LIVE]["items"]
        self._read(LIVE, self._big_library, lambda lib: (lib.channels(sid, group, None, sort), lib.favorite_names(sid)),
                   lambda found: done(*found))

    def _load_channels(self, top=False):
        current = self._current_row()
        keep = None if top else current["name"] if current else self.settings.value("channel")
        if self.source_id is None:
            self.loader.forget(LIVE)
            self._show_channels([], set(), keep)
        else:
            self._read_channels(lambda rows, favorites: self._show_channels(rows, favorites, keep))

    def _show_channels(self, rows, favorites, keep):
        self.model.favorites = favorites
        self.model.set_rows(rows)
        if rows:
            i = self.model.row_of(lambda r: r["name"] == keep) if keep else -1
            self.channels_view.setCurrentIndex(self.model.index(max(i, 0)))
            self.channels_view.scrollTo(self.model.index(max(i, 0)), QAbstractItemView.PositionAtCenter)
        else:
            self._show_info(None)
        key = self.groups[LIVE]
        self.channels_view.set_hint(*LIVE_HINTS.get(key, (
            "live", tr("No channels here"), tr("This category is empty, or its channels are hidden or locked."))))
        self._sync_guide()
        if self._play_when_loaded:
            self._play_by_name(rows, self._play_when_loaded)
        self._follow_playing()

    def _refresh_now(self):
        if self.source_id is None or self.fullscreen or self.tab != LIVE or self.searching:
            return
        now = time.time()
        if any(r["now_stop"] and r["now_stop"] <= now for r in self.model.rows):
            if not self.loader.busy(LIVE):
                self._read_channels(lambda rows, _favorites: (self.model.set_rows(rows), self._sync_guide()))
        else:
            self.model.refresh_all()
        if self.day_bar.day == 0 and not self.picked:
            self._show_info(self._current_row())
        elif self.info_row is not None:
            self._show_now(self.info_row, not self.day_bar.isHidden())
            self.schedule.viewport().update()

    def _update_sort_button(self):
        tab, noun = self.tab, ITEM_NOUNS[self.tab]
        self.group_sort_button.setText(GROUP_SHORT[self.sorts[tab]['groups']])
        self.group_sort_button.setToolTip(tr("How the category list on the left is ordered. Click to change it, "
                                             "or to show hidden categories."))
        self.sort_button.setText(ITEM_SHORT[self.sorts[tab]['items']])
        self.sort_button.setToolTip(tr("How the {things} in the selected category are ordered. Click to change it.",
                                       things=noun))
        self._update_list_titles()

    def _update_list_titles(self):
        panel = getattr(self, "middle_panel", None)
        if panel is None:
            return
        if self.tab == LIVE:
            noun, count = (tr("TV guide") if self.live_view == GUIDE else tr("Channels")), self.model.rowCount()
        elif self.series is not None:
            noun, count = tr("Episodes"), self.episode_model.rowCount()
        else:
            noun, count = (tr("Movies") if self.tab == db.MOVIE else tr("Series")), self.vod_model.rowCount()
        panel.title.setText(f"{noun}   {count:,}" if count else noun)
        panel.title.updateGeometry()

    def _show_item_sort_menu(self):
        tab, menu = self.tab, self._menu()
        menu.setToolTipsVisible(True)
        self._menu_header(menu, tr("Sort {things}", things=ITEM_NOUNS[tab]))
        for key, (label, _order) in ITEM_SORTS[tab].items():
            if key == "imdb" and not self.prefs["imdb"]:
                continue
            action = menu.addAction(label, lambda k=key: self._set_sort("items", k))
            action.setCheckable(True)
            action.setChecked(self.sorts[tab]["items"] == key)
            action.setToolTip(db.SORT_TIPS.get(key, ""))
        rtl.popup_below(menu, self.sort_button)

    def _show_group_sort_menu(self):
        tab, menu = self.tab, self._menu()
        menu.setToolTipsVisible(True)
        self._menu_header(menu, tr("Sort categories"))
        for key, label in db.GROUP_SORTS.items():
            action = menu.addAction(label, lambda k=key: self._set_sort("groups", k))
            action.setCheckable(True)
            action.setChecked(self.sorts[tab]["groups"] == key)
            action.setToolTip(db.SORT_TIPS.get("group_prefix" if key == "prefix" else key, ""))
        menu.addSeparator()
        self._add_hidden_actions(menu)
        rtl.popup_below(menu, self.group_sort_button)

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
                    tr("Custom order: drag categories, or right-click one and pick Move to top / up / down"), 10000)
            return
        if self.series is None:
            self._load_current(top=True)
            self._focus_middle()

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
            menu.addAction(tr("Close folder") if kind == "folder_open" else tr("Open folder"),
                           lambda: self._toggle_folder(name)).setEnabled(not self._categories_searched)
            menu.addAction(tr("Rename folder…"), lambda: self._rename_folder(name))
            menu.addAction(tr("Delete folder"), lambda: self._delete_folder(name))
            i = folders.index(name)
            menu.addAction(tr("Move folder up"), lambda: self._move_folder(name, -1)).setEnabled(i > 0)
            menu.addAction(tr("Move folder down"), lambda: self._move_folder(name, 1)).setEnabled(i < len(folders) - 1)
            menu.addSeparator()
            menu.addAction(icons.icon("folder"), tr("New folder…"), self._new_folder)
            menu.addSeparator()
        elif kind in ("group", "child"):
            hidden = key in self.lib.hidden_groups(self.source_id, self.tab)
            menu.addAction(tr("Unhide category") if hidden else tr("Hide category"),
                           lambda: self._hide_groups([key], not hidden))
            locked = key in self._locked_names
            menu.addAction(icons.icon("unlock" if locked else "lock"), tr("Remove lock") if locked
                           else tr("Lock category (PIN)"),
                           lambda: self._lock_groups([key], not locked))
            menu.addSeparator()
            folder = self.lib.folder_members(self.source_id, self.tab).get(key)
            into = menu.addMenu(tr("Move to folder"))
            for name in folders:
                if name != folder:
                    into.addAction(name, lambda n=name: self._move_to_folder(key, n))
            if [n for n in folders if n != folder]:
                into.addSeparator()
            into.addAction(tr("New folder…"), lambda: self._new_folder(key))
            if kind == "child":
                menu.addAction(tr("Take out of “{folder}”", folder=folder), lambda: self._move_to_folder(key, None))
            else:
                menu.addSeparator()
                row, first, last = self.categories.row(item), self._first_loose_row(), self.categories.count() - 1
                for label, target in ((tr("Move to top"), first), (tr("Move up"), row - 1), (tr("Move down"), row + 1),
                                      (tr("Move to bottom"), last)):
                    action = menu.addAction(label, lambda t=target: self._move_category(item, t))
                    action.setEnabled(first <= target <= last and target != row and not self._categories_searched)
            menu.addSeparator()
        elif key == db.RECENT:
            menu.addAction(icons.icon("recent"), tr("Clear recently watched"), self._clear_recent)
            menu.addSeparator()
        else:
            menu.addAction(icons.icon("folder"), tr("New folder…"), self._new_folder)
            menu.addSeparator()
        self._add_hidden_actions(menu)
        if self.lib.unlocked and self._pin_hash() and self._locked_names:
            menu.addAction(icons.icon("lock"), tr("Lock again now"), self._lock_now)
        run(menu, self.categories.viewport().mapToGlobal(pos))

    def _clear_recent(self):
        self.lib.clear_recent(self.source_id)
        self._reload_categories(load=self.groups[LIVE] == db.RECENT)

    def _pin_hash(self):
        return str(self.settings.value("parental/pin", "") or "")

    def _ask_pin(self, title, text):
        # text can hold a category or channel name from the provider: escaped, so it can't restyle the prompt
        pin, ok = QInputDialog.getText(self, title, rich_safe(text), QLineEdit.Password)
        return pin.strip() if ok else None

    def _unlock(self, why=tr("This is locked.")):
        if self.lib.unlocked:
            return True
        stored = self._pin_hash()
        if not stored:
            self.lib.unlocked = True
            return True
        wait = self._pin_wait_until - time.monotonic()
        if wait > 0:
            QMessageBox.warning(self, APP_NAME, trn("Too many wrong PINs. Try again in {n} second.",
                                                             "Too many wrong PINs. Try again in {n} seconds.",
                                                    math.ceil(wait)))
            return False
        pin = self._ask_pin(tr("Parental control"), tr("{why}\n\nEnter the PIN:", why=why))
        if pin is None:
            return False
        if vault.check_pin(pin, stored):
            self._pin_failures = 0
            self.lib.unlocked = True
            self.statusBar().showMessage(tr("Unlocked until Tavuro closes (right-click a category › Lock again "
                                            "now)"),
                                         10000)
            return True
        self._pin_failures += 1
        if self._pin_failures >= PIN_TRIES:
            self._pin_failures = 0
            self._pin_wait_until = time.monotonic() + PIN_PAUSE
        QMessageBox.warning(self, APP_NAME, tr("Wrong PIN."))
        return False

    def _new_pin(self):
        pin = self._ask_pin(tr("Parental control"), tr("Choose a PIN of at least {n} digits:", n=PIN_MIN_DIGITS))
        if pin is None:
            return None
        if len(pin) < PIN_MIN_DIGITS or not pin.isdigit():
            QMessageBox.warning(self, APP_NAME, tr("The PIN needs at least {n} digits, and only digits.",
                                                   n=PIN_MIN_DIGITS))
            return None
        if self._ask_pin(tr("Parental control"), tr("Enter the same PIN again:")) != pin:
            QMessageBox.warning(self, APP_NAME, tr("The two PINs weren't the same. Nothing was changed."))
            return None
        return pin

    def set_pin(self):
        if self._pin_hash():
            self.lib.unlocked = False
            if not self._unlock(tr("To change the PIN, enter the current one.")):
                return False
        pin = self._new_pin()
        if pin is None:
            return bool(self._pin_hash())
        self.settings.setValue("parental/pin", vault.hash_pin(pin))
        self.lib.unlocked = True
        self.statusBar().showMessage(tr("PIN saved. Right-click a category › Lock category to protect it."), 10000)
        return True

    def remove_pin(self):
        if not self._pin_hash():
            return
        self.lib.unlocked = False
        if not self._unlock(tr("To remove the PIN, enter it.")):
            self._reload_categories(load=False)
            return
        self.settings.remove("parental/pin")
        with db.TURNS.window(self.lib.conn):
            self.lib.conn.execute("UPDATE group_prefs SET locked=0")
        self.statusBar().showMessage(tr("PIN removed: no categories are locked"), 8000)
        self._reload_categories()

    def _lock_groups(self, groups, lock):
        if lock and not self._pin_hash() and not self.set_pin():
            return
        if not lock and not self._unlock(tr("Removing the lock needs the PIN.")):
            return
        self.lib.set_groups_locked(self.source_id, self.tab, groups, lock)
        self._reload_categories(load=False)
        if lock:
            self.statusBar().showMessage(tr("Locked “{name}”. It stays open until Tavuro closes, or "
                                         "right-click › Lock again now", name=groups[0]), 10000)

    def _lock_now(self):
        self.lib.unlocked = False
        playing = self.playing
        if playing and playing.get("kind") in (LIVE, CATCHUP) and playing.get("grp", (playing.get("channel") or {})
                                                                               .get("grp")) in self._locked_names:
            self._stop_playback()
        self._reload_categories()
        self.statusBar().showMessage(tr("Locked categories are locked again"), 6000)

    def _open_locked(self, key):
        if self._unlock(tr("“{name}” is locked.", name=key)):
            self.groups[self.tab] = key
        self._reload_categories()

    def _add_hidden_actions(self, menu):
        count = len(self.lib.hidden_groups(self.source_id, self.tab)) if self.source_id is not None else 0
        action = menu.addAction(tr("Show hidden categories ({n})", n=count), self._toggle_show_hidden)
        action.setCheckable(True)
        action.setChecked(self.lib.show_hidden)
        if count:
            menu.addAction(tr("Unhide all categories"), lambda: self._hide_groups(
                self.lib.hidden_groups(self.source_id, self.tab), False))

    def _hide_groups(self, groups, hidden):
        groups = list(groups)
        self.lib.set_groups_hidden(self.source_id, self.tab, groups, hidden)
        if hidden and not self.lib.show_hidden and self.groups[self.tab] in groups:
            self.groups[self.tab] = db.ALL
        self._reload_categories()
        if hidden:
            self.statusBar().showMessage(
                tr("Hidden “{name}”. Bring it back with right-click › Show hidden categories", name=groups[0]), 10000)

    def _toggle_show_hidden(self):
        self.lib.show_hidden = not self.lib.show_hidden
        self.settings.setValue("categories/show_hidden", self.lib.show_hidden)
        self._reload_categories()

    def _first_loose_row(self):
        kinds = [self.categories.item(i).data(KIND_ROLE) for i in range(self.categories.count())]
        return next((i for i, k in enumerate(kinds) if k == "group"), len(kinds))

    def _ask_folder_name(self, title, text=""):
        name, ok = QInputDialog.getText(self, title, tr("Folder name:"), QLineEdit.Normal, text)
        name = " ".join(name.split())
        return name if ok and name else None

    def _new_folder(self, group=None):
        name = self._ask_folder_name(tr("New folder"))
        if name is None:
            return
        self.lib.add_folder(self.source_id, self.tab, name)
        self.lib.set_folder_open(self.source_id, self.tab, name, True)
        if group is not None:
            self.lib.move_to_folder(self.source_id, self.tab, group, name)
        self._reload_categories(load=False)
        self.statusBar().showMessage(
            tr("Folder “{name}” created with “{group}” in it", name=name, group=group) if group else
            tr("Folder “{name}” created: right-click a category › Move to folder to add it", name=name), 10000)

    def _rename_folder(self, name):
        new = self._ask_folder_name(tr("Rename folder"), name)
        if new is None or new == name:
            return
        if new in [f["name"] for f in self.lib.folders(self.source_id, self.tab)]:
            QMessageBox.warning(self, APP_NAME, rich_safe(tr("There is already a folder called “{name}”.", name=new)))
            return
        self.lib.rename_folder(self.source_id, self.tab, name, new)
        if self.groups[self.tab] == db.FOLDER + name:
            self.groups[self.tab] = db.FOLDER + new
        self._reload_categories(load=False)

    def _delete_folder(self, name):
        if QMessageBox.question(self, APP_NAME, rich_safe(tr("Delete the folder “{name}”?\n\n"
                                                          "Its categories go back to the category list.", name=name))) \
                != QMessageBox.Yes:
            return
        self.lib.delete_folder(self.source_id, self.tab, name)
        selected = self.groups[self.tab] == db.FOLDER + name
        if selected:
            self.groups[self.tab] = db.ALL
        self._reload_categories(load=selected)

    def _toggle_folder(self, name):
        folder = next((f for f in self.lib.folders(self.source_id, self.tab) if f["name"] == name), None)
        if folder is None or self._categories_searched:  # a search has them all open
            return
        self.lib.set_folder_open(self.source_id, self.tab, name, not folder["open"])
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
        load = self.groups[self.tab].startswith(db.FOLDER)
        self._reload_categories(load=load)
        self.statusBar().showMessage(tr("Moved “{group}” to “{folder}”", group=group, folder=folder) if folder else
                                     tr("“{group}” is back in the category list", group=group), 6000)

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
        self._categories_now = None
        if self.source_id is None:
            return
        items = [self.categories.item(i) for i in range(self.categories.count())]
        shown = [it.data(Qt.UserRole) for it in items if it.data(KIND_ROLE) == "group"]
        visible = set(shown)
        moved = iter(shown)
        order = [next(moved) if g in visible else g for g in self._group_names]
        order += list(moved)
        self._group_names = order
        self.lib.save_group_order(self.source_id, self.tab, order)
        ranks = [KIND_RANK[it.data(KIND_ROLE)] for it in items]
        if ranks != sorted(ranks):
            self._reload_categories(load=False)
        if self.sorts[self.tab]["groups"] != "custom":
            self.sorts[self.tab]["groups"] = "custom"
            self.settings.setValue(f"sort/{self.tab}/groups", "custom")
            self._update_sort_button()
            self.statusBar().showMessage(tr("Categories are now in your custom order (Sort › Custom order)"), 10000)

    def _history(self):
        value = self.settings.value("search_history/all")
        if value is None:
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
        typed = self.search.completer().completionPrefix()
        self._set_history([h for h in self._history() if h != text])
        if self.search.text() != typed:
            self.search.setText(typed)
        QTimer.singleShot(0, self._show_history)

    def _on_search_changed(self):
        text = self.search.text().strip()
        if text:
            if not self.searching:
                self._enter_search()
            elif self.series is not None:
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
        self.topbar.fit()
        self.search_tab.setChecked(True)
        self.categories_panel.hide()
        self.middle.setCurrentWidget(self.search_page)

    def _leave_search(self, focus=True):
        if not self.searching:
            return
        self.day_bar.show_day(0)
        self.loader.forget("search")
        self.searching = False
        self.search_timer.stop()
        if self.search.text():
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
        self.search_page.close_all(focus=False)
        self.search_tab.hide()
        self.topbar.fit()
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
        enough = sid is not None and len(text) >= SEARCH_MIN_CHARS

        def find(lib):
            if not enough:
                return {}, {}
            results = {LIVE: lib.channels(sid, db.ALL, text, "number"),
                       **{kind: lib.vod_items(sid, kind, db.ALL, text, "default") for kind in (db.MOVIE, db.SERIES)},
                       db.EPG: lib.search_programmes(sid, text), CATCHUP: lib.search_catchup(sid, text)}
            favorites = {LIVE: lib.favorite_names(sid),
                         **{kind: lib.vod_favorites(sid, kind) for kind in (db.MOVIE, db.SERIES)}}
            return self.search_page.in_order(results), favorites

        def show(found):
            if self.searching and self.search.text().strip() == text:
                self.search_page.show_results(text, *found)
                self._update_search_marks()
        self._read("search", self._big_library and enough, find, show)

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
        i = self.model.row_of(lambda r: r["id"] == row["id"]) if sid in (None, self.source_id) else -1
        if i >= 0:
            self.play_row(self.model.rows[i], list(self.model.rows), i)
        else:
            self.play_row(row, [row], 0, sid=sid)

    def _search_menu(self, kind, row, pos):
        menu = QMenu(self)
        if kind in GUIDE_KINDS:
            if db.catchup_ok(row, row):
                menu.addAction(icons.icon("catchup"), tr("Watch from start"), lambda: self._play_catchup(row, row))
            if row["start"] > time.time():
                reminded = (row["epg_key"], row["start"]) in self.lib.reminder_keys(self.source_id)
                menu.addAction(icons.icon("bell"), tr("Cancel reminder") if reminded else tr("Remind me"),
                               lambda: self._toggle_reminder(row, row))
            self._add_record_actions(menu, row, row)
            menu.addAction(icons.icon("play"), tr("Play"), lambda: self._play_channel_of(row))
            menu.addAction(icons.icon("fullscreen"), tr("Play fullscreen"), lambda: (self._play_channel_of(row),
                                                                                     self.set_fullscreen(True)))
            fav = row["name"] in self.lib.favorite_names(self.source_id)
            menu.addAction(icons.icon("star"), tr("Remove from favorites") if fav else tr("Add to favorites"),
                           lambda: self._toggle_favorite(row))
        elif kind == LIVE:
            rows = self.search_page.shown_rows(LIVE)
            i = next((i for i, r in enumerate(rows) if r["id"] == row["id"]), 0)
            menu.addAction(icons.icon("play"), tr("Play"), lambda: self.play_row(row, list(rows), i))
            menu.addAction(icons.icon("fullscreen"), tr("Play fullscreen"), lambda: (self.play_row(row, list(rows), i),
                                                                                     self.set_fullscreen(True)))
            fav = row["name"] in self.lib.favorite_names(self.source_id)
            menu.addAction(icons.icon("star"), tr("Remove from favorites") if fav else tr("Add to favorites"),
                           lambda: self._toggle_favorite(row))
            menu.addSeparator()
            self._add_channel_record_actions(menu, row)
        else:
            if kind == db.MOVIE:
                menu.addAction(icons.icon("play"), tr("Play"), lambda: self._play_movie(row))
                menu.addAction(icons.icon("play"), tr("Play from the beginning"), lambda: self._play_movie(row,
                                                                                                           start_over=True))
                menu.addAction(icons.icon("download"), tr("Download"), lambda: self._download(db.MOVIE, row))
            else:
                if db.up_next(self.lib.episodes(self.source_id, row["xid"])):
                    menu.addAction(icons.icon("continue"), tr("Continue watching"), lambda: self._continue_series(row))
                menu.addAction(icons.icon("series"), tr("Episodes"), lambda: self._open_series(row))
            fav = row["xid"] in self.lib.vod_favorites(self.source_id, kind)
            menu.addAction(icons.icon("star"), tr("Remove from favorites") if fav else tr("Add to favorites"),
                           lambda: self._toggle_vod_favorite(kind, row["xid"], row["name"]))
        run(menu, pos)

    def _on_imdb_done(self, message):
        if message:
            self.statusBar().showMessage(message, 60000 if i18n.is_failure(message) else 15000)
        if self.tab != LIVE and not self.fullscreen:
            self._load_current()

    def _current_part(self):
        if self.tab == LIVE:
            return db.GUIDE if self.live_view == GUIDE else "live"
        return self.tab

    def _update_refresh_tip(self):
        name = db.PART_NAMES[self._current_part()]
        self.update_button.setToolTip(tr("Update {name} now  (F5)\nThe arrow: other parts, everything (Shift+F5), "
                                      "and when updates happen by themselves", name=name))

    def _update_policies(self):
        return {part: self.prefs[f"update_{part}"] for part in db.PARTS}

    def _tidy(self):
        if not (self.importer and self.importer.isRunning()) and not self.imdb_worker.isRunning():
            gc.collect()
            gc.freeze()

    def _auto_update(self, opening=False):
        due = db.parts_due(self.lib.conn, self._update_policies(), opening)
        if due:
            self.refresh(due)

    def refresh_part(self, part):
        if self.source_id is None:
            self.open_sources()
            return
        self.statusBar().showMessage(tr("Updating {part}…", part=db.PART_NAMES[part]), 5000)
        self.refresh({self.source_id: {part}})

    def refresh_all(self):
        self.refresh({s["id"]: set(db.PARTS) for s in self.lib.sources()})

    def refresh(self, jobs):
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
            self._read_groups(self._reload_categories)

    def _on_import_done(self, messages):
        if self.closing:  # this would start the IMDb worker or a queued refresh again, and exit with them running
            return
        self.busy.setVisible(bool(self.queued_refresh))
        warnings = [w for w in (expiry_warning(s) for s in self.lib.sources() if s["kind"] == "xtream") if w]
        text = "   ·   ".join(messages + warnings)
        self.statusBar().showMessage(text, 60000 if warnings or i18n.is_failure(text) else 15000)
        self.guide_view.refresh()
        self._read_groups(lambda: self._reload_sources(counted=True))
        if self.settings_dialog:
            self._show_guide_info(self.settings_dialog)
            self.settings_dialog.set_update_times(self._update_times())
        if self.prefs["imdb"]:
            self.imdb_worker.request(download=False)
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
        run(dialog)

    def _on_source_removed(self, sid):
        if self.source_id == sid:
            self.source_id = None
            self.series = None
        if self.playing and self.play_source == sid:
            self._stop_playback()
        self._reload_sources()

    def _playing_kind(self):
        return self.playing["kind"] if self.playing else None

    def _playing_vod(self):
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
        """sid: the row's own playlist when it isn't the one shown, so it gets that playlist's login."""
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
        i = self.model.index_of_key(row["id"])
        if i >= 0 and self.channels_view.currentIndex().row() != i:
            self.channels_view.setCurrentIndex(self.model.index(i))
        self._follow_pending = i < 0
        self._follow_playing()
        self.banner.show()
        self._update_idle()

    def _update_recent_count(self):
        if self.tab != LIVE or self.source_id is None:
            return
        self._set_count(db.RECENT, tr("Recently watched"), self.lib.recent_count(self.source_id))

    def _follow_playing(self):
        """The Live TV list catches up with a channel it didn't show (played from the search, or zapped to through
        the results): select it, switching to its category. Waits until the list is on screen."""
        if not self._follow_pending or self.tab != LIVE or self.searching or self.fullscreen:
            return
        tried, self._follow_pending = self._follow_pending, False
        if self._playing_kind() != LIVE or self.play_source != self.source_id:
            return
        i = self.model.index_of_key(self.playing["id"])
        if i >= 0:
            self.channels_view.setCurrentIndex(self.model.index(i))
            self.channels_view.scrollTo(self.model.index(i), QAbstractItemView.PositionAtCenter)
        elif tried != db.ALL:  # first its own category, then all channels; _show_channels comes back here
            group = db.ALL if tried == "category" else self.playing.get("grp") or db.ALL
            self._follow_pending = db.ALL if group == db.ALL else "category"
            self.category_search.clear()
            self.groups[LIVE] = group
            self._reload_categories(load=False)
            if self.categories.currentItem() is not None:
                self.categories.scrollToItem(self.categories.currentItem(), QAbstractItemView.PositionAtCenter)
            self._load_channels(top=True)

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
                self.video.osd(tr("No more episodes") if step > 0 else tr("First episode"), 1500)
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
                now_block, title = (cur["start"], cur["stop"]), cur["title"] or tr("No information")
            else:
                hour = int(datetime.now().replace(minute=0, second=0, microsecond=0).timestamp())
                now_block, title = (hour, hour + 3600), tr("No information")
            if later:
                nxt = (later[0]["start"], later[0]["stop"], later[0]["title"])
            else:
                nxt = (now_block[1], now_block[1] + 3600, tr("No information"))
            return {"live": True, "logo": p["logo"], "name": p["name"], "number": p["num"],
                    "title": title, "now": now_block, "next": nxt, "paused": self.video.paused,
                    "volume": self.video.volume, "muted": self.video.muted, **self._track_names()}
        pos, dur = p.get("pos") or 0.0, p.get("dur") or 0.0
        if self._drag is not None and dur:
            pos = self._drag * dur
        return {"live": False, "logo": p["poster"], "name": p["title"], "title": p["title"],
                "subtitle": p["subtitle"], "position": pos, "duration": dur, "paused": self.video.paused,
                "ends_at": time.time() + (dur - pos) if dur else None,
                "has_next": True if p["kind"] == CATCHUP else (
                    self.play_index + 1 < len(self.play_list) if p["kind"] == EPISODE else None),
                "volume": self.video.volume, "muted": self.video.muted,
                "seek_run": self._seek_run if self.seek_run_timer.isActive() else None, **self._track_names()}

    def _track_names(self):
        audio, subs = self.video.tracks("audio"), self.video.tracks("sub")
        current_audio, current_sub = self.video.current_track("audio"), self.video.current_track("sub")
        return {
            "audio": (track_name(current_audio) if current_audio else tr("Off")) if len(audio) > 1 else None,
            "subs": (track_name(current_sub) if current_sub else tr("Off")) if subs else None,
        }

    def _on_tracks_changed(self):
        audio, subs = self.video.tracks("audio"), self.video.tracks("sub")
        current_audio, current_sub = self.video.current_track("audio"), self.video.current_track("sub")
        self.transport.set_tracks(track_name(current_audio) if current_audio else "", len(audio),
                                  track_name(current_sub) if current_sub else "", len(subs))

    def _menu(self, parent=None):
        menu = QMenu(parent or self)
        if self.fullscreen:
            if self._big_icons is None:
                self._big_icons = BigMenuIcons(QStyleFactory.create("Fusion"))
            menu.setStyle(self._big_icons)
            menu.setStyleSheet(f"QMenu {{ font-size: {14 * THEME.scale:.0f}pt; }}"
                               "QMenu::item { padding: 10px 28px 10px 36px; }")
        return menu

    @staticmethod
    def _menu_header(menu, text):
        """QMenu.addSection draws only a line in this style."""
        if menu.actions():
            menu.addSeparator()
        action = menu.addAction(text)
        action.setEnabled(False)
        font = QFont(action.font())
        font.setBold(True)
        action.setFont(font)

    def _track_menu(self, kind, parent=None):
        menu = self._menu(parent)
        tracks = self.video.tracks(kind)
        self._menu_header(menu, tr("Audio") if kind == "audio" else tr("Subtitles"))
        if kind == "sub":
            menu.addAction(icons.icon("settings"), tr("Subtitle settings…"), self.open_subtitle_settings)
            menu.addAction(icons.icon("plus"), tr("Load subtitle file…"), self._load_subtitle_file)
            menu.addSeparator()
            off = menu.addAction(tr("Off"), lambda: self._select_track("sub", None))
            off.setCheckable(True)
            off.setChecked(not any(t["selected"] for t in tracks))
        for t in tracks:
            action = menu.addAction(track_label(t), lambda tid=t["id"]: self._select_track(kind, tid))
            action.setCheckable(True)
            action.setChecked(t["selected"])
        if not tracks:
            menu.addAction(tr("None in this stream")).setEnabled(False)
        return menu

    def _track_menu_at_button(self, kind, button):
        menu = self._track_menu(kind)
        size = menu.sizeHint()
        pos = button.mapToGlobal(QPoint(0 if rtl.mirrored() else button.width() - size.width(), -size.height()))
        run(menu, pos)

    def _track_menu_on_banner(self, kind, key):
        rect = self.banner.button_rect(key)
        menu = self._track_menu(kind)
        if rect is not None:
            dpr = self.video.devicePixelRatioF()
            size = menu.sizeHint()
            left = rect.left() / dpr if rtl.mirrored() else rect.right() / dpr - size.width()
            anchor = QPoint(int(left), int(rect.top() / dpr) - size.height() - 8)
            run(menu, self.video.mapToGlobal(anchor))
        else:
            run(menu, self.video.mapToGlobal(self.video.rect().center()))
        self.banner.show()

    def _select_track(self, kind, track_id):
        self.video.select_track(kind, track_id)
        track = next((t for t in self.video.tracks(kind) if t["id"] == track_id), None)
        what = tr("Audio") if kind == "audio" else tr("Subtitles")
        self.video.osd(i18n.join([what, track_label(track) if track else tr("Off")], ": "), 2000)

    def _cycle_track(self, kind):
        tracks = self.video.tracks(kind)
        if not self.playing or not tracks or (kind == "audio" and len(tracks) < 2):
            self.video.osd(tr("No other audio tracks") if kind == "audio" else tr("No subtitles in this stream"), 1500)
            return
        ids = [t["id"] for t in tracks] + ([None] if kind == "sub" else [])
        current = self.video.current_track(kind)
        i = ids.index(current["id"]) if current else len(ids) - 1
        self._select_track(kind, ids[(i + 1) % len(ids)])

    def _video_menu(self):
        if not self.playing:
            return
        menu = self._menu()
        menu.addAction(tr("Play") if self.video.paused else tr("Pause"), self._toggle_pause)
        audio = self._track_menu("audio", menu)
        audio.setTitle(tr("Audio"))
        menu.addMenu(audio)
        subs = self._track_menu("sub", menu)
        subs.setTitle(tr("Subtitles"))
        menu.addMenu(subs)
        menu.addSeparator()
        if self.fullscreen:
            menu.addAction(icons.icon("fullscreen"), tr("Exit fullscreen"), lambda: self.set_fullscreen(False))
        else:
            menu.addAction(icons.icon("fullscreen"), tr("Fullscreen"), lambda: self.set_fullscreen(True))
        if self._playing_vod():
            menu.addAction(tr("Start over"), lambda: self._seek(0, absolute=True))
            speed = menu.addMenu(i18n.join([tr("Speed"), speed_text(self.video.speed)], "  ·  "))
            for s in SPEEDS:
                action = speed.addAction(speed_text(s) + ("  " + tr("(normal)") if s == 1 else ""),
                                         lambda s=s: self._set_speed(s))
                action.setCheckable(True)
                action.setChecked(abs(self.video.speed - s) < 0.01)
        picture = menu.addMenu(i18n.join([tr("Picture"),
                                          i18n.plain(PICTURE_MODES[self.video.picture][0]).split("  ")[0]], "  ·  "))
        for key, (label, _props) in PICTURE_MODES.items():
            action = picture.addAction(label, lambda k=key: self._set_picture(k))
            action.setCheckable(True)
            action.setChecked(self.video.picture == key)
        self._add_playing_record_actions(menu)
        if self._playing_kind() == CATCHUP:
            menu.addAction(tr("Previous program"), lambda: self.zap(-1))
            menu.addAction(tr("Next program"), lambda: self.zap(1))
            menu.addAction(icons.icon("live"), tr("Go live"), self._go_live)
        menu.addAction(icons.icon("info"), tr("Playback info"),
                       lambda: self.video.osd("\n".join(self.video.playback_info()), 8000))
        self._sleep_menu(menu)
        menu.addAction(icons.icon("stop"), tr("Stop"), lambda: (self.set_fullscreen(False), self._stop_playback()))
        run(menu, QCursor.pos())

    def _external(self, live=False):
        key = self.prefs["external_player"]
        if not key or (live and not self.prefs["external_live"]):
            return None
        return key, self.prefs["external_player_path"] or externals.find(key)

    def _play_external(self, chosen, url, title, user_agent="", start=0.0, local=False):
        key, program = chosen
        try:
            externals.play(key, program, url, title, user_agent, start, local=local)
        except externals.BlockedAddress as e:
            self.statusBar().showMessage(str(e), 8000)
            return True
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, tr("The other player couldn't be opened, so Tavuro plays it.") +
                                f"\n\n{e}")
            return False
        if self.playing:
            self._stop_playback()  # not both at once: each is one of the provider's connections
        self.set_fullscreen(False)
        name = externals.PLAYERS[key][0] if key in externals.PLAYERS else os.path.splitext(
            os.path.basename(program or ""))[0]
        self.statusBar().showMessage(tr("Opened “{title}” in {player} from {time}", title=title, player=name,
                                        time=duration_text(start)) if start >= 1 else
                                     tr("Opened “{title}” in {player}", title=title, player=name), 8000)
        return True

    def _transport_record(self):
        if not self.playing:
            return
        menu = self._menu()
        self._add_playing_record_actions(menu)
        if not menu.actions():
            menu.addAction(tr("This program can't be recorded")).setEnabled(False)
        button = self.transport.record_button
        left = button.width() - menu.sizeHint().width() if rtl.mirrored() else 0
        run(menu, button.mapToGlobal(QPoint(left, -menu.sizeHint().height())))

    def _update_transport_record(self):
        p, kind = self.playing, self._playing_kind()
        if kind == LIVE and self.play_source is not None:
            self.transport.set_recording(self.lib.running_recording(self.play_source, p["name"]) is not None)

    def _add_playing_record_actions(self, menu):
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
            if not any(a.text() == tr("Stop recording") for a in menu.actions()):
                menu.addAction(icons.icon("stop"), tr("Stop recording"), lambda: self._stop_recording(running["id"]))
            return
        now = int(time.time())
        epg_key = field(channel, "epg_key")
        current = next((i for i in self.lib.schedule(sid, epg_key, now, now + 1) if i["start"] <= now < i["stop"]),
                       None) if epg_key else None
        if current is not None and with_current:
            self._add_record_actions(menu, channel, current, sid=sid)
        record = menu.addMenu(icons.icon("record", RECORD_RED), tr("Record this channel for"))
        for minutes in RECORD_NOW_CHOICES:
            record.addAction(length_text(minutes),
                             lambda m=minutes: self._record_for(channel, m, sid))
        record.addSeparator()
        record.addAction(tr("Custom time…"), lambda: self._record_for_custom(channel, sid))

    def _record_for_custom(self, channel, sid=None):
        if self.fullscreen:
            self.set_fullscreen(False)
        dialog = RecordTimeDialog(channel["name"], self)
        if run(dialog) == QDialog.Accepted and dialog.minutes():
            self._record_for(channel, dialog.minutes(), sid)

    def _set_speed(self, speed):
        self.video.set_speed(speed)
        self.video.osd(tr("Speed {speed}", speed=speed_text(self.video.speed)), 1500)

    def _step_speed(self, step):
        self.video.osd(tr("Speed {speed}", speed=speed_text(self.video.step_speed(step))), 1500)

    def _set_picture(self, mode):
        self.video.set_picture(mode)
        self.video.osd(PICTURE_MODES[mode][0].split("  ")[0], 1500)

    def _load_subtitle_file(self):
        if not self.playing:
            return
        folder = str(self.settings.value("subtitles/folder", "") or "")
        path, _ = QFileDialog.getOpenFileName(self, tr("Load subtitle file"), folder, SUBTITLE_FILES)
        if not path:
            return
        self.settings.setValue("subtitles/folder", os.path.dirname(path))
        name = os.path.basename(path)
        if self.video.add_subtitle(path):
            self.video.osd(tr("Subtitles: {name}", name=name), 2500)
            self.statusBar().showMessage(tr("Subtitles loaded from {name}", name=name), 5000)
        else:
            self.video.osd(tr("Couldn't read {name}", name=name), 3000)
            self.statusBar().showMessage(tr("Couldn't read {name}: it isn't a subtitle file mpv understands",
                                            name=name), 8000)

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
        p, row, button = self._recordable, self.info_row, self.day_bar.record
        label = None
        if p is not None and row is not None and self.source_id is not None:
            if p["stop"] > time.time():
                active = self.lib.find_recording(self.source_id, row["name"], p["start"])
                label = (tr("Record") if active is None else
                         tr("Stop recording") if active["status"] == "recording" else tr("Cancel recording"))
            elif db.catchup_ok(row, p):
                label = tr("Download")
        button.setVisible(label is not None)
        if label:
            button.setText(GAP + label)
            button.setToolTip(tr("Save this program from the archive to your recordings") if label == tr("Download")
                              else
                              tr("Record this program  ·  Recordings at the top lists them"))

    def _resume_download(self, rec_id):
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
        number = (f'<span dir="ltr" style="font-family:{css_family("digits")}; color:{THEME.dim.name()}">'
                  f'{html.escape(str(row["num"]))}</span>&nbsp;&nbsp;&nbsp;')
        self.info_title.setText(i18n.rich(number + i18n.iso(html.escape(clean))))
        meta = list(tags) + ([trn("Catch-up, {n} day", "Catch-up, {n} days", days)] if days else [])
        self.info_meta.setText(i18n.join(meta))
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
        now = int(time.time())
        current = next((p for p in self.lib.schedule(self.source_id, row["epg_key"], now, now + 1)
                        if p["start"] <= now < p["stop"]), None) if row["epg_key"] else None
        if current:
            self.info_kicker.setText(tr("On now"))
            self.info_kicker.color_key = "accent_text"
            self.info_kicker.update()
            self.info_now.setText(i18n.shown(current["title"]) or tr("No title"))
            self.info_when.set_times(current["start"], current["stop"])
            descr = (current["descr"] or "").strip()
            self.info_desc.setText(i18n.shown(descr))
            for w in (self.info_kicker, self.info_now, self.info_when):
                w.show()
            self.info_desc.setVisible(bool(descr))
            self.now_box.show()
        elif not has_guide:
            for w in (self.info_kicker, self.info_now, self.info_when):
                w.hide()
            self.info_desc.setText(tr("No guide information for this channel"))
            self.info_desc.show()
            self.now_box.show()
        else:
            self.now_box.hide()
        return current

    def _refresh_schedule_marks(self):
        row = self.info_row
        if row is None:
            return
        now = time.time()
        reminded = self.lib.reminder_keys(self.source_id) if self.source_id is not None else set()
        for i in range(self.schedule.count()):
            item = self.schedule.item(i)
            p = item.data(Qt.UserRole)
            if (row["epg_key"], p["start"]) in reminded:
                mark, tip = "bell", tr("Reminder set: double-click to cancel it")
            elif db.catchup_ok(row, p, now):
                mark, tip = "catchup", tr("In the provider's archive: double-click to watch from the start")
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
            fav_item.setText(tr("Favorites") + f"   {len(self.model.favorites):,}")
        self._favorite_message(added, row["name"])

    def _favorite_message(self, added, name):
        message = (tr("Added to favorites: {name}", name=name) if added else
                   tr("Removed from favorites: {name}", name=name))
        self.statusBar().showMessage(message, 4000)
        if self.fullscreen:
            self.video.osd(message, 2000)

    def _channel_menu(self, pos):
        index = self.channels_view.indexAt(pos)
        row = index.data(ROW_ROLE) if index.isValid() else None
        if row is None:
            return
        menu = QMenu(self)
        menu.addAction(icons.icon("play"), tr("Play"), lambda: self._play_index_in_model(index.row()))
        menu.addAction(icons.icon("fullscreen"), tr("Play fullscreen"), lambda: (self._play_index_in_model(index.row()),
                                                                                 self.set_fullscreen(True)))
        fav = tr("Remove from favorites") if row["name"] in self.model.favorites else tr("Add to favorites")
        menu.addAction(icons.icon("star"), fav, lambda: self._toggle_favorite(row))
        menu.addSeparator()
        self._add_channel_record_actions(menu, row)
        menu.addSeparator()
        menu.addAction(tr("Copy stream URL"), lambda: self._copy_url(row["url"]))
        run(menu, self.channels_view.viewport().mapToGlobal(pos))

    def _copy_url(self, url):
        address = sources.stream_address(self.lib.source(self.source_id), url)
        QGuiApplication.clipboard().setText(address)
        if address != url:
            self.statusBar().showMessage(tr("Copied. The address includes your login: share it with care."), 8000)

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
        now = time.time()
        if programme is not None and programme["stop"] <= now:
            if db.catchup_ok(row, programme):
                self._play_catchup(row, programme)
            else:
                self.statusBar().showMessage(tr("“{title}” isn't in the provider's archive", title=programme['title']),
                                             6000)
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
        menu.addAction(icons.icon("play"), tr("Play"), lambda: self._play_channel_of(row))
        menu.addAction(icons.icon("fullscreen"), tr("Play fullscreen"), lambda: (self._play_channel_of(row),
                                                                                 self.set_fullscreen(True)))
        if programme is not None:
            menu.addSeparator()
            if db.catchup_ok(row, programme):
                menu.addAction(icons.icon("catchup"), tr("Watch from start"), lambda: self._play_catchup(row,
                                                                                                         programme))
            if programme["start"] > now:
                reminded = (row["epg_key"], programme["start"]) in self.guide_view.reminders
                menu.addAction(icons.icon("bell"), tr("Cancel reminder") if reminded else tr("Remind me"),
                               lambda: self._toggle_reminder(row, programme))
            self._add_record_actions(menu, row, programme)
        if programme is None or programme["start"] <= now < programme["stop"]:
            menu.addSeparator()
            self._add_channel_record_actions(menu, row, with_current=programme is None)
        menu.addSeparator()
        fav = row["name"] in self.model.favorites
        menu.addAction(icons.icon("star"), tr("Remove from favorites") if fav else tr("Add to favorites"),
                       lambda: self._toggle_favorite(row))
        menu.addAction(icons.icon("recent"), tr("Go to now  (Home)"), self.guide_view.go_now)
        run(menu, pos)

    def _schedule_menu(self, pos):
        item = self.schedule.itemAt(pos)
        row = self.info_row
        if item is None or row is None:
            return
        programme = item.data(Qt.UserRole)
        menu = QMenu(self)
        if db.catchup_ok(row, programme):
            menu.addAction(icons.icon("catchup"), tr("Watch from start"), lambda: self._play_catchup(row, programme))
        if programme["start"] > time.time():
            reminded = (row["epg_key"], programme["start"]) in self.lib.reminder_keys(self.source_id)
            menu.addAction(icons.icon("bell"), tr("Cancel reminder") if reminded else tr("Remind me"),
                           lambda: self._toggle_reminder(row, programme))
        self._add_record_actions(menu, row, programme)
        menu.addAction(icons.icon("play"), tr("Play"), lambda: self._play_channel_of(row))
        run(menu, self.schedule.viewport().mapToGlobal(pos))

    def _freeze_context(self):
        p = self.playing or {}
        return {"Playing": f"{p.get('kind', 'nothing')}: {p.get('title') or p.get('name') or ''}",
                "Stream": self.video.stream_info, "Fullscreen": self.fullscreen,
                "Video settings": {k: self.prefs.get(k) for k in ("hdr_output", "smooth_motion", "picture_quality",
                                                                  "super_resolution", "decoder", "external_player")},
                "Recordings running": len(self.recorders)}

    def _recover_recordings(self):
        for r in self.lib.recordings():
            if r["status"] == "recording":
                size = os.path.getsize(r["path"]) if r["path"] and os.path.isfile(r["path"]) else 0
                self.lib.update_recording(r["id"], status="stopped" if size else "failed", size=size,
                                          error=tr("Tavuro was closed"))

    def _add_record_actions(self, menu, channel, programme, sid=None):
        sid = self.source_id if sid is None else sid
        if programme is None or channel is None or sid is None:
            return
        now = time.time()
        if programme["stop"] > now:
            active = self.lib.find_recording(sid, channel["name"], programme["start"])
            if active is not None:
                label = tr("Stop recording") if active["status"] == "recording" else tr("Cancel recording")
                menu.addAction(icons.icon("stop"), label, lambda: self._stop_recording(active["id"]))
            else:
                label = tr("Record") if programme["start"] > now else tr("Record  (from now to the end)")
                menu.addAction(icons.icon("record", RECORD_RED), label, lambda: self._record(channel, programme, sid=sid))
        elif db.catchup_ok(channel, programme):
            menu.addAction(icons.icon("record", RECORD_RED), tr("Download from the archive"),
                           lambda: self._record(channel, programme, "catchup", sid=sid))

    def _record(self, channel, programme, kind="live", sid=None):
        sid = self.source_id if sid is None else sid
        if sid is None:
            return
        title = field(programme, "title") or channel["name"]
        if kind == "catchup" and not db.catchup_ok(channel, programme):
            self.statusBar().showMessage(tr("“{title}” isn't in the provider's archive", title=title), 6000)
            return
        if kind == "live" and programme["stop"] <= time.time():
            self.statusBar().showMessage(tr("“{title}” has already ended", title=title), 6000)
            return
        prog = {"epg_key": field(channel, "epg_key") or "", "start": int(programme["start"]),
                "stop": int(programme["stop"]), "title": title}
        if self.lib.add_recording(sid, kind, channel["name"], prog) is None:
            self.statusBar().showMessage(tr("“{title}” is already in the recordings", title=title), 6000)
            return
        if kind == "catchup":
            message = tr("Downloading “{title}” from the archive  ·  Recordings to follow it", title=title)
        elif programme["start"] > time.time():
            message = tr("Will record “{title}” on {channel}, {when}", title=title, channel=channel["name"],
                         when=when_text(prog["start"], prog["stop"]))
        else:
            message = tr("Recording “{title}” on {name} until {time}",
                         title=title, name=channel['name'], time=hhmm(prog['stop']))
        self._record_notice(message)
        self._tick_recordings()

    def _record_for(self, channel, minutes, sid=None):
        now = int(time.time())
        self._record(channel, {"start": now, "stop": now + minutes * 60,
                               "title": f"{channel['name']} {i18n.plain(i18n.date(datetime.now(), '%d %b %H%M'))}"},
                     sid=self.source_id if sid is None else sid)

    def _stop_recording(self, rec_id):
        rec = self.recorders.get(rec_id)
        if rec is not None:
            rec.stop()
            self._record_notice(tr("Recording stopped; what was saved is kept"))
        else:
            row = self.lib.recording(rec_id)
            if row is not None and row["status"] == "scheduled":
                self.lib.delete_recording(rec_id)
                self._record_notice(tr("Recording canceled: “{title}”", title=row['title']))
        self._tick_recordings()

    def _tick_recordings(self):
        """Start the recordings that are due, and note the ones that have finished."""
        if self.closing:
            return
        now = time.time()
        downloading = any(self._recording_kinds.get(i) in DOWNLOAD_KINDS for i in self.recorders)
        for r in self.lib.scheduled_recordings():
            if r["kind"] in DOWNLOAD_KINDS:
                if downloading:  # one at a time: each download is one of the provider's connections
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
            title = row["title"] if row else tr("Recording")
            if kind in DOWNLOAD_KINDS:
                self._record_notice({
                    "done": tr("Downloaded: “{title}”", title=title),
                    "stopped": tr("Download stopped: “{title}”", title=title),
                }.get(rec.state, tr("Download failed: “{title}”", title=title) + (f": {rec.error}" if rec.error
                                                                                  else "")))
                QTimer.singleShot(0, self._tick_recordings)
            else:
                self._record_notice({
                    "done": tr("Recorded: “{title}”", title=title),
                    "stopped": tr("Recording stopped: “{title}”", title=title),
                }.get(rec.state, tr("Recording failed: “{title}”", title=title) + (f": {rec.error}" if rec.error
                                                                                   else "")))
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
            self.lib.update_recording(r["id"], status="failed", error=tr("The channel isn't in the playlist any more"))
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
            self._record_notice(tr("Couldn't record “{title}”: {error}", title=r['title'], error=e))
            return
        rec.start()
        self.recorders[r["id"]] = rec
        self._recording_kinds[r["id"]] = r["kind"]
        self.lib.update_recording(r["id"], status="recording", path=path)
        self._record_notice(tr("Downloading “{title}”", title=r['title']) if r["kind"] == "catchup"
                            else tr("Recording “{title}” on {channel}", title=r['title'], channel=r['channel']))

    def _download(self, kind, row, sid=None, quiet=False):
        sid = self.source_id if sid is None else sid
        if sid is None or not row["xid"]:
            return False
        done = self.lib.downloaded(sid, kind, row["xid"])
        if done is not None and done["path"] and os.path.isfile(done["path"]):
            if not quiet:
                self.statusBar().showMessage(tr("Already downloaded: “{title}”  ·  Recordings to play it",
                                                title=done['title']), 8000)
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
                self.statusBar().showMessage(tr("“{title}” is already in the downloads", title=title), 6000)
            return False
        if not quiet:
            waiting = sum(1 for r in self.lib.scheduled_recordings() if r["kind"] in DOWNLOAD_KINDS) - 1
            self._record_notice("  ·  ".join(x for x in (
                tr("Downloading “{title}”", title=title),
                tr("after {n} more in the queue", n=waiting) if waiting > 0 else "", tr("Recordings to follow it"))
                                             if x))
        self._tick_recordings()
        return True

    def _download_episodes(self, episodes, series_name, sid=None):
        added = sum(self._download(EPISODE, dict(e) | {"series": series_name}, sid=sid, quiet=True) for e in episodes)
        self._record_notice(trn("Downloading {n} episode of {series}, one after another",
                                "Downloading {n} episodes of {series}, one after another", added, series=series_name)
                            if added else tr("Those episodes are already downloaded or in the queue"))

    def _start_download(self, r):
        sid = r["source_id"]
        source = self.lib.source(sid)
        item = None
        if source is not None:
            item = self.lib.vod_item(sid, db.MOVIE, r["xid"]) if r["kind"] == db.MOVIE else self.lib.episode(sid, r["xid"])
        if item is None or not item["url"]:
            self.lib.update_recording(r["id"], status="failed", error=tr("It isn't in the playlist any more"))
            return
        try:
            url = sources.stream_address(source, item["url"])
            folder = record_folder(self.prefs)
            os.makedirs(folder, exist_ok=True)
            name = f"{r['channel']} - {r['title']}" if r["kind"] == EPISODE else r["title"]
            path = (r["path"] if r["path"] and os.path.isfile(r["path"])
                    else unique_path(folder, download_name(name, url)))
            rec = Recorder(url, source["user_agent"], path, resumable=True)
        except (RecordingError, OSError) as e:
            self.lib.update_recording(r["id"], status="failed", error=str(e))
            self._record_notice(tr("Couldn't download “{title}”: {error}", title=r['title'], error=e))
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
        self.topbar.set_text(self.recordings_button, GAP + (tr("Recording ({n})", n=n) if n else tr("Recordings")),
                             f" {n}" if n else "")
        self.recordings_button.setStyleSheet(f"color: {RECORD_RED.name()}; font-weight: 600;" if n else "")
        waiting = len(self.lib.scheduled_recordings())
        self.recordings_button.setToolTip(
            tr("Recordings: waiting, recording now, and done")
            + (("\n" + tr("{n} recording now", n=n)) if n else "") + (("\n" + tr("{n} waiting to record", n=waiting))
                                                                      if waiting else ""))

    def open_recordings(self):
        if self.fullscreen:
            self.set_fullscreen(False)
        dialog = RecordingsDialog(self.lib, lambda: {i: (r.size, r.total) for i, r in self.recorders.items()}, self)
        dialog.playRequested.connect(self._play_recording)
        dialog.stopRequested.connect(self._stop_recording)
        dialog.cancelRequested.connect(self._stop_recording)
        dialog.resumeRequested.connect(self._resume_download)
        dialog.folderRequested.connect(lambda: open_folder(record_folder(self.prefs)))
        run(dialog)

    def _play_recording(self, r):
        self._save_resume()
        self.seek_timer.stop()
        chosen = self._external(live=r["kind"] not in DOWNLOAD_KINDS)
        if chosen and self._play_external(chosen, r["path"], r["title"] or tr("Recording"), local=True):
            return
        key = f"recording:{r['id']}"
        start = self.lib.resume_position(r["source_id"], key)
        when = day_and_time(r["start"])
        self.playing = {"kind": RECORDING, "id": None, "xid": None, "key": key, "source_id": r["source_id"],
                        "title": r["title"] or tr("Recording"), "name": r["channel"], "poster": "",
                        "subtitle": i18n.join(
                            [tr("Movie") if r["kind"] == db.MOVIE else r["channel"], tr("downloaded")]
                            if r["kind"] in DOWNLOAD_KINDS else
                            [r["channel"], when, tr("from the archive") if r["kind"] == "catchup" else tr("recorded")],
                            "  ·  "),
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
            self.video.osd(tr("Resuming from {time}   ·   Home to start over", time=duration_text(start)), 3500)
        self._update_idle()

    def _ensure_tray(self):
        if self.tray is None:
            self.tray = QSystemTrayIcon(QApplication.windowIcon(), self)
            self.tray.setToolTip(APP_NAME)
            menu = QMenu(self)
            menu.addAction(tr("Open Tavuro"), self._from_tray)
            menu.addAction(icons.icon("record", RECORD_RED), tr("Recordings…"), lambda: (self._from_tray(),
                                                                                      self.open_recordings()))
            menu.addSeparator()
            menu.addAction(tr("Quit Tavuro"), self._quit_from_tray)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda reason: self._from_tray() if reason in (
                QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
            QApplication.instance().setQuitOnLastWindowClosed(False)  # a dialog closing mustn't end the app
        return self.tray

    def _to_tray(self):
        if self.fullscreen:
            self.set_fullscreen(False)
        if self.playing:
            self._stop_playback()
        self._ensure_tray().show()
        self.hide()
        if str(self.settings.value("tray/told", "")) != "1":
            self.settings.setValue("tray/told", "1")
            self.tray.showMessage(APP_NAME, tr("Tavuro is still running here, so recordings happen. Right-click "
                                     "this icon › Quit to close it."), QSystemTrayIcon.Information, 8000)

    def _from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _show_card(self, show):
        """Not over a film: the card waits until fullscreen ends."""
        if self.fullscreen:
            self._card_later = show
        else:
            show()

    def _on_update_found(self, info):
        self._show_card(lambda: self.update_card.show_found(info))

    def _download_update(self, info):
        self.update_card.show_progress(0)
        self.updates.download(info)

    def _on_update_progress(self, percent):
        if not self.fullscreen and self.update_card.isVisible():
            self.update_card.show_progress(percent)

    def _on_update_ready(self, path, info):
        if self.playing or self.recorders or self.fullscreen:
            self._show_card(lambda: self.update_card.show_ready(path, info))
        else:
            self._install_update(path, info)

    def _install_update(self, path, info):
        soon = time.time() + 15 * 60
        if self.recorders or any(r["start"] < soon for r in self.lib.scheduled_recordings()):
            self.update_card.show_ready(path, info, tr("A recording is running or about to start. Update after it."))
            return
        try:
            start_installer(path, info)
        except (OSError, UpdateError) as e:
            self.update_card.show_failed(str(e))
            return
        diagnostics.log.info("Updating to %s", info["version"])
        self._quitting = True
        self.close()

    def _on_version_status(self, text):
        self._version_text = text
        if self.settings_dialog is not None:
            self.settings_dialog.set_version_status(self._version_summary())

    def _version_summary(self):
        checked = self.updates.last_check()
        lines = [tr("You have Tavuro {version}.", version=APP_VERSION), self._version_text or (
            tr("Last checked: {time}", time=date_text(checked, "%a %d %b, %H:%M")) if checked else "")]
        return "\n".join(line for line in lines if line)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.update_card.isVisible():
            self.update_card.place()

    def _quit_from_tray(self):
        if self._confirm_quit(offer_tray=False):
            self._quitting = True
            self.close()

    def _confirm_quit(self, offer_tray=True):
        waiting = self.lib.scheduled_recordings()
        if not self.recorders and not waiting:
            return True
        lines = []
        if self.recorders:
            n = len(self.recorders)
            lines.append(trn("{n} recording is running now. Quitting stops it; what's saved so far is kept.",
                             "{n} recordings are running now. Quitting stops them; what's saved so far is kept.", n))
        if waiting:
            nxt = waiting[0]
            lines.append(trn("{n} scheduled recording won't happen while Tavuro is closed.",
                             "{n} scheduled recordings won't happen while Tavuro is closed.", len(waiting)) + " " +
                         tr("The next: “{title}” on {channel}, {when}.", title=nxt["title"], channel=nxt["channel"],
                            when=day_and_time(nxt["start"])))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText(tr("Quit Tavuro? Recordings won't happen while it's closed."))
        box.setInformativeText(rich_safe("\n\n".join(lines)))
        tray = None
        if offer_tray and QSystemTrayIcon.isSystemTrayAvailable():
            tray = box.addButton(tr("Keep running in the tray"), QMessageBox.AcceptRole)
        quit_button = box.addButton(tr("Quit anyway"), QMessageBox.DestructiveRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(tray or cancel)
        run(box)
        if tray is not None and box.clickedButton() is tray:
            self._to_tray()
            return False
        return box.clickedButton() is quit_button

    def _toggle_reminder(self, channel, programme):
        if self.source_id is None or not field(channel, "epg_key"):
            return
        if programme["start"] <= time.time():
            self.statusBar().showMessage(tr("That program has already started"), 5000)
            return
        prog = {"epg_key": channel["epg_key"], "start": programme["start"], "stop": programme["stop"],
                "title": programme["title"]}
        added = self.lib.toggle_reminder(self.source_id, channel["name"], prog)
        when = when_text(prog["start"], prog["stop"])
        self.statusBar().showMessage(
            tr("Reminder set: “{title}” on {name}, {when}", title=prog['title'], name=channel['name'], when=when)
                                     if added
            else tr("Reminder canceled: “{title}”", title=prog['title']), 8000)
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
        starts = tr("starts now") if r["start"] <= time.time() else tr("starts at {time}", time=hhmm(r['start']))
        others = tr("and {n} more", n=len(due) - 1) if len(due) > 1 else ""
        screen = self.screen().availableGeometry() if self.screen() else self.frameGeometry()
        self.toast.show_reminder(r["title"] or tr("Program"), i18n.join([r["channel"], starts, others], "  ·  "),
                                 screen)
        if self.playing:
            self.video.osd(tr("Reminder: {title}  {starts} on {channel}   ·   W to watch",
                              title=r['title'], starts=starts, channel=r['channel']), 8000)
        self.statusBar().showMessage(tr("Reminder: “{title}” {starts} on {channel}",
                                        title=r['title'], starts=starts, channel=r['channel']), 30000)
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
            self.statusBar().showMessage(tr("{channel} isn't in the playlist any more", channel=r['channel']), 8000)
            return
        if channel["grp"] in self.lib.locked_groups(sid, LIVE) and not self._unlock(tr("{channel} is locked.",
                                                                                       channel=r['channel'])):
            return
        self._play_channel_of(dict(channel))

    def _sleep_menu(self, parent):
        title = (tr("Sleep timer ({n} min left)", n=max(1, math.ceil((self._sleep_at - time.time()) / 60)))
                 if self._sleep_at else tr("Sleep timer"))
        menu = parent.addMenu(icons.icon("moon"), title)
        off = menu.addAction(tr("Off"), lambda: self._set_sleep(0))
        off.setCheckable(True)
        off.setChecked(self._sleep_at is None)
        for minutes in SLEEP_CHOICES:
            menu.addAction(length_text(minutes), lambda m=minutes: self._set_sleep(m))
        return menu

    def _set_sleep(self, minutes):
        self.sleep_timer.stop()
        self.sleep_warn_timer.stop()
        if not minutes:
            self._sleep_at = None
            self.video.osd(tr("Sleep timer off"), 1500)
            self.statusBar().showMessage(tr("Sleep timer off"), 4000)
            return
        self._sleep_at = time.time() + minutes * 60
        self.sleep_timer.start(minutes * 60_000)
        self.sleep_warn_timer.start((minutes - 1) * 60_000)
        message = tr("Sleep timer: playback stops at {time}", time=hhmm(self._sleep_at))
        self.video.osd(message, 2500)
        self.statusBar().showMessage(message, 8000)

    def _sleep_now(self):
        self._sleep_at = None
        self.set_fullscreen(False)
        self._stop_playback()
        self.statusBar().showMessage(tr("Sleep timer: playback stopped"), 0)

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
        if self._vod_shown != tab:  # films and series share the grid
            self.vod_model.set_rows([])
            self.detail.clear()
        self._vod_shown = tab
        if self.source_id is None:
            self.loader.forget("vod")
            self._show_vod([], set(), keep)
            return
        sid, group, sort = self.source_id, self._group_filter(tab), self.sorts[tab]["items"]

        def read(lib):
            favorites = lib.vod_favorites(sid, tab)
            if group == db.CONTINUE:
                return lib.vod_items(sid, tab, group, None, sort), favorites
            keys = lib.vod_items(sid, tab, group, None, sort, keys_only=True)
            ids = [k[0] for k in keys]
            if len(ids) > LAZY_LIST_FROM:
                return LazyRows(ids, [k[1] for k in keys], lambda chunk: self.lib.vod_rows(sid, chunk)), favorites
            found = lib.vod_rows(sid, ids)
            return [found[i] for i in ids if i in found], favorites

        if self._big_library and not self.vod_model.rows:
            self.grid.set_hint(TAB_ICONS[tab], tr("Loading…"))
        self._read("vod", self._big_library, read, lambda found: self._show_vod(*found, keep))

    def _show_vod(self, rows, favorites, keep):
        tab = self._vod_shown
        if tab != self.tab:
            return
        self.vod_model.favorites = favorites
        self.vod_model.playing_id = self.playing.get("xid") if self._playing_kind() == db.MOVIE else None
        self.grid.set_hint(*VOD_HINTS.get(self.groups[tab], (
            TAB_ICONS[tab], tr("Nothing here yet"), tr("This category is empty, or the playlist is still loading."))))
        self.vod_model.set_rows(rows)
        if rows:
            i = max(0, self.vod_model.index_of_key(keep) if keep else -1)
            same = self.grid.currentIndex().row() == i
            self.grid.setCurrentIndex(self.vod_model.index(i))
            self.grid.scrollTo(self.vod_model.index(i), QAbstractItemView.PositionAtCenter)
            if same:
                self._show_vod_detail(self.vod_model.rows[i])
        else:
            self.detail.clear()
            if self.source_id is not None and self.groups[tab] == db.ALL:
                self.statusBar().showMessage(tr("No movies in this playlist yet") if tab == db.MOVIE else
                                             tr("No series in this playlist yet"), 5000)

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
            self.statusBar().showMessage(tr("Couldn't load episodes for {name}: {error}", name=name, error=error)
                                         if kind == db.SERIES else
                                         tr("Couldn't load movie details for {name}: {error}", name=name, error=error),
                                         30000)
            if self.series is not None and kind == db.SERIES and self.series["xid"] == xid:
                self.episodes_status.setText(tr("Couldn't load episodes: {error}", error=error))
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
            self._open_series(row)

    def _play_from_card(self, row):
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
        if self.tab == LIVE or self.source_id is None:
            return
        self._count_continue(self.tab)
        self._set_count(db.FAVORITES, tr("Favorites"), len(self.lib.vod_favorites(self.source_id, self.tab)))

    def _set_count(self, key, label, n):
        for i in range(self.categories.count()):
            item = self.categories.item(i)
            if item.data(Qt.UserRole) == key:
                item.setText(f"{label}   {n:,}")
                break

    def _count_continue(self, tab):
        sid = self.source_id

        def show(n):
            self._continue_counts[tab] = n
            if tab == self.tab and sid == self.source_id:
                self._set_count(db.CONTINUE, tr("Continue watching"), n)
        self._read("continue", self._big_library, lambda lib: len(lib.continue_watching(sid, tab)), show)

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
        subtitle = i18n.join(dict.fromkeys(x for x in parts if x))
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
        self.series_title.setText(i18n.shown(self.series["name"]))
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
            todo = nxt[0] if nxt else next((e for e in episodes
                                            if not db.finished(e["position"] or 0, e["watched_duration"])), None)
            self.season = todo["season"] if todo else (seasons[0] if seasons else None)
        self.season_combo.blockSignals(True)
        self.season_combo.clear()
        for s in seasons:
            self.season_combo.addItem(season_name(names.get(str(s)), s), s)
        self.season_combo.setCurrentIndex(max(0, self.season_combo.findData(self.season)))
        self.season_combo.blockSignals(False)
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
            self.episodes_status.setText(tr("Loading episodes…"))
        else:
            self.episodes_status.setText(tr("No episodes found"))
        self._show_vod_detail(self.series)

    def _on_season_changed(self):
        self.season = self.season_combo.currentData()
        self._load_episodes()
        self.episodes_view.setFocus()

    def _play_episode(self, i):
        if self.series is None or not (0 <= i < len(self.episode_model.rows)):
            return
        show, chosen = self.series, self.episode_model.rows[i]["xid"]
        entries = [
            {"kind": EPISODE, "xid": e["xid"], "url": e["url"], "season": e["season"], "episode": e["episode"],
             "title": i18n.join([show["name"], i18n.episode_code(e["season"], e["episode"])], "  ·  "),
             "subtitle": e["title"], "poster": show["poster"] or e["still"], "series_xid": show["xid"]}
            for e in self.lib.episodes(self.source_id, show["xid"])
        ]
        index = next((k for k, e in enumerate(entries) if e["xid"] == chosen), None)
        if index is not None:
            self._play_vod_entry(entries[index], entries, index)

    # The archive is a stream per request: a jump opens a new one. Positions come from the guide (the stream's own
    # duration can be far off), and p["base"] is where the open stream starts.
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
                self.statusBar().showMessage(tr("Catch-up: {error}", error=e), 8000)
                return
            if self._play_external(chosen, url, programme["title"] or channel["name"], source["user_agent"]):
                return
        self.play_source = self.source_id
        self.playing = {
            "kind": CATCHUP, "channel": dict(channel), "id": channel["id"], "epg_key": channel["epg_key"],
            "name": channel["name"], "poster": channel["logo"],
            "title": programme["title"], "subtitle": i18n.join([channel["name"], day_and_time(start)],
                                                               "  ·  "),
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
        self.video.osd(tr("Catch-up   ·   L for live"), 2500)
        self._update_idle()

    def _open_catchup(self, offset, retries=0):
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
            self.video.osd(tr("Nothing earlier in the archive"), 2000)

    def _go_live(self):
        if self._playing_kind() == CATCHUP:
            self._play_channel_of(self.playing["channel"], sid=self.play_source)

    def _seek_catchup(self):
        if self._playing_kind() == CATCHUP:
            self._open_catchup(self.playing["pos"])

    def _catchup_ended(self, p):
        now = time.time()
        reachable = min(p["stop"], now - CATCHUP_LAG) - p["start"]
        played = p["pos"] - p.get("opened_at", 0.0)
        if reachable - p["pos"] > CATCHUP_NEAR_LIVE and played >= CATCHUP_MIN_PLAYED:
            self._open_catchup(p["pos"])
        elif p["stop"] > now - CATCHUP_LAG:
            self._go_live()
        elif self.prefs["autoplay_catchup"]:
            self._step_programme(1)
        else:
            self._stop_playback()
            self.set_fullscreen(False)
            self.statusBar().showMessage(tr("Finished: {title}", title=p['title']), 5000)

    def _on_catchup_failed(self):
        p = self.playing
        if self._playing_kind() == CATCHUP:
            self._stop_playback()
            self.set_fullscreen(False)
            self.statusBar().showMessage(tr("Couldn't play “{title}”: it may have left the provider's archive",
                                            title=p['title']), 15000)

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
                self.season = entry["season"]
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
            self.video.osd(tr("Resuming from {time}   ·   Home to start over", time=duration_text(start)), 3500)
        self._update_idle()

    def _on_position(self, pos, dur):
        if not self._playing_vod():
            return
        p = self.playing
        if p["kind"] == CATCHUP:
            if not self.seek_timer.isActive():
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
            where = i18n.episode_code(nxt["season"], nxt["episode"]) if nxt.get("season") is not None else ""
            self.video.osd(i18n.join([tr("Next: {episode}", episode=where).strip(), nxt["subtitle"]], "  ·  "), 3000)
            return
        self._stop_playback()
        self.set_fullscreen(False)
        self.statusBar().showMessage(tr("Finished: {title}", title=p['title']), 5000)

    def _update_idle(self):
        self.player_stack.setCurrentWidget(self.video if self.playing else self.idle_panel)
        self.player_stack.setVisible(bool(self.playing) or self.tab == LIVE or self.fullscreen)
        self.detail.set_tall(not self.player_stack.isVisibleTo(self.player_panel))

    def _show_video(self):
        self.player_stack.show()
        self.player_stack.setCurrentWidget(self.video)
        self.detail.set_tall(False)

    def _player_margins(self):
        return rtl.margins(THEME.px(6), THEME.px(14), THEME.px(18), THEME.px(12))

    def _on_handed_back(self):
        title = (self.playing or {}).get("title") or (self.playing or {}).get("name") or ""
        self._stop_playback()
        self.set_fullscreen(False)
        self.statusBar().showMessage(tr("Stopped: {title}", title=title) if title else tr("Stopped"), 5000)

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
        if absolute:
            self.seek_run_timer.stop()
        else:
            self._seek_run = (self._seek_run if self.seek_run_timer.isActive() else 0.0) + p["pos"] - before
            self.seek_run_timer.start()
        self.banner.render()

    def banner_rerender(self):
        self.banner.render()

    def _seek_in_archive(self, p, target):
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
                self.drag_timer.start()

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
                self._toggle_vod_favorite(db.SERIES, p["series_xid"], i18n.plain(p["title"].split("  ·  ")[0]))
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
        menu.addAction(icons.icon("play"), tr("Play"), lambda: self._play_episode(index.row()))
        watched = self._episode_watched(row)
        menu.addAction(icons.icon("check"), tr("Mark as not watched") if watched else tr("Mark as watched"),
                       lambda: self._toggle_episode_watched(row))
        menu.addSeparator()
        menu.addAction(icons.icon("download"), tr("Download"), lambda: self._download(EPISODE,
                                                                                      dict(row) | {"series": series}))
        if len(season) > 1:
            menu.addAction(icons.icon("download"), tr("Download season {season}  ({n} episodes)", season=row["season"],
                                                      n=len(season)),
                           lambda: self._download_episodes(season, series))
        if len(everything) > len(season):
            menu.addAction(icons.icon("download"), tr("Download every season  ({n} episodes)", n=len(everything)),
                           lambda: self._download_episodes(everything, series))
        run(menu, self.episodes_view.viewport().mapToGlobal(pos))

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
        row = everything[i]
        code = lambda e: i18n.episode_code(e["season"], e["episode"])
        if self._episode_watched(row):
            self.lib.set_episodes_watched(self.source_id, [row], False)
            self._after_marking(row, tr("Marked as not watched: {episode}", episode=code(row)))
            return
        # Specials (season 0) only count before another special.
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
        self._after_marking(row, trn("Marked as watched: {episode}, and the {n} episode before it",
                                     "Marked as watched: {episode}, and the {n} episodes before it", more,
                                     episode=code(row)) if more else
                            tr("Marked as watched: {episode}", episode=code(row)))

    def _ask_mark_earlier(self, row, earlier):
        first, last = earlier[0], earlier[-1]
        code = lambda e: i18n.episode_code(e["season"], e["episode"])
        span = code(first) if len(earlier) == 1 else tr("{first} to {last}", first=code(first), last=code(last))
        box = QMessageBox(self)
        box.setWindowTitle(tr("Mark earlier episodes too?"))
        box.setText(trn("{n} episode before {episode} isn’t marked as watched ({span}).",
                        "{n} episodes before {episode} aren’t marked as watched ({span}).", len(earlier),
                        episode=code(row), span=span))
        box.setInformativeText(tr("Mark them as watched too?"))
        every = box.addButton(tr("Mark all {n}", n=len(earlier) + 1), QMessageBox.AcceptRole)
        only = box.addButton(tr("Only this episode"), QMessageBox.NoRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(every)
        remember = QCheckBox(tr("Remember my choice  (Settings › Player can change it)"))
        box.setCheckBox(remember)
        run(box)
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
            menu.addAction(icons.icon("play"), tr("Play"), lambda: self._play_movie(row))
            menu.addAction(icons.icon("play"), tr("Play from the beginning"), lambda: self._play_movie(row,
                                                                                                       start_over=True))
            menu.addAction(icons.icon("download"), tr("Download"), lambda: self._download(db.MOVIE, row))
        else:
            episodes = self.lib.episodes(self.source_id, row["xid"])
            if db.up_next(episodes):
                menu.addAction(icons.icon("continue"), tr("Continue watching"), lambda: self._continue_series(row))
            menu.addAction(icons.icon("series"), tr("Episodes"), lambda: self._open_series(row))
            if episodes:
                menu.addAction(icons.icon("download"), tr("Download all {n} episodes", n=len(episodes)),
                               lambda: self._download_episodes(episodes, row["name"]))
        if field(row, "note"):
            menu.addAction(tr("Remove from Continue watching"), lambda: self._hide_from_continue(row))
        fav = tr("Remove from favorites") if row["xid"] in self.vod_model.favorites else tr("Add to favorites")
        menu.addAction(icons.icon("star"), fav, lambda: self._toggle_vod_favorite(row["kind"], row["xid"], row["name"]))
        if row["url"]:
            menu.addAction(tr("Copy stream URL"), lambda: self._copy_url(row["url"]))
        run(menu, self.grid.viewport().mapToGlobal(pos))

    def set_fullscreen(self, on):
        if on == self.fullscreen or (on and not self.playing):
            return
        self.fullscreen = on
        if on:
            if self.update_card.isVisible():
                self.update_card.hide()
                self._card_later = self.update_card.show_again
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
            # Windows shows an in-between frame until the window paints: paint first, refresh the lists after.
            self._after_fullscreen.start()

    def _restart_with_buffer(self):
        if self._playing_kind() == LIVE:
            n = self.video.live_buffer
            self.statusBar().showMessage(trn("Live TV now plays {n} second behind, to ride out a slow connection",
                                             "Live TV now plays {n} seconds behind, to ride out a slow connection", n)
                                         if n else tr("Live TV now plays as close to live as the stream allows"), 8000)
            self.video.restart_live()

    def _catch_up_after_fullscreen(self):
        if self.fullscreen:
            return
        if self._card_later is not None:
            show, self._card_later = self._card_later, None
            show()
        self._follow_playing()
        self._refresh_now()
        if self.tab != LIVE or self.searching:
            self._load_current()
            self._update_vod_counts()
        focus = QApplication.focusWidget()
        if focus in (None, self) or self.middle.isAncestorOf(focus):
            self._focus_middle()

    def handle_key(self, name):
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
                self._pressed = hit
                self.banner.show()
                return True
        if name.isdigit():
            if vod and self.fullscreen:
                return True
            self.digits = (self.digits + name)[-4:]
            if self.playing or self.fullscreen:
                self.video.osd(self.digits, 1500)
            self.statusBar().showMessage(tr("Channel {number}", number=self.digits), 1500)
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
                "g": lambda: self._go_to(GUIDE),
            }.get(name)
        elif self.fullscreen:
            action = {
                "UP": lambda: self.zap(-1), "PGUP": lambda: self.zap(-1),
                "DOWN": lambda: self.zap(1), "PGDWN": lambda: self.zap(1),
                "ENTER": self.banner.show, "i": self.banner.toggle, "MBTN_LEFT": self._click_video,
                "ESC": leave, "BS": leave, "f": leave, "MBTN_LEFT_DBL": self._double_click_video,
                "LEFT": lambda: self._change_volume(-5), "RIGHT": lambda: self._change_volume(5),
                "g": lambda: self._go_to(GUIDE),
            }.get(name)
        else:
            action = {
                "f": lambda: self.set_fullscreen(True),
                "MBTN_LEFT_DBL": lambda: self._start_drag() or self._double_click_windowed(),
                "MBTN_LEFT": lambda: self._start_drag() or self._click_windowed(),
                "i": lambda: self.playing and self.banner.toggle(),
                "HOME": lambda: vod and self._seek(0, absolute=True),
            }.get(name)
        action = action or {
            "SPACE": self._toggle_pause, "l": self.last_channel,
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
        if self.fullscreen and self.playing and name not in LEAVE_KEYS + ("i", "ENTER", "F1", "MBTN_LEFT", "g", "w"):
            self.banner.show()
        return bool(action)

    def _banner_in_use(self):
        if self._drag is not None or self._vol_drag or QApplication.activePopupWidget() is not None:
            return True
        return not self.video.cursor_hidden() and self.banner.covers(*self.video.mouse_pos())

    def _click_video(self):
        if self.banner.covers(*self.video.mouse_pos()):
            self.banner.show()
            return
        self._toggle_pause()
        self._click_paused = time.monotonic()

    def _click_windowed(self):
        if self.playing:
            self._click_video()
        self._focus_middle()

    def _double_click_windowed(self):
        if self._click_paused and time.monotonic() - self._click_paused < 1.5:
            self._toggle_pause()
        self._click_paused = 0.0
        self.set_fullscreen(True)

    def _double_click_video(self):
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
            self._focus_middle()

    def _on_video_started(self, t):
        speed = tr("{n:.1f} MB/s", n=t["speed"]) if t.get("speed") else ""
        self.statusBar().showMessage("  ·  ".join(x for x in (started_text(t), speed, t["decoder"]) if x), 15000)

    def _on_video_status(self, message):
        self.statusBar().showMessage(message, 5000)
        self.video.osd(message, 3000)

    def _grid_first_column(self):
        index = self.grid.currentIndex()
        if not index.isValid():
            return True
        cell = self.grid.visualRect(index)
        edge = self.grid.viewport().width() - cell.right() if rtl.mirrored() else cell.left()
        return edge < THEME.cell.width() // 2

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
                    index = obj.currentIndex()
                    if not index.isValid():
                        index = obj.indexAt(obj.viewport().mapFromGlobal(QCursor.pos()))
                    if index.isValid():
                        self._forget_search(index.data())
                        return True
                return False
        elif obj is self.search.completer().popup().viewport():
            if event.type() == QEvent.MouseMove:
                obj.update()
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
                cell = self.categories.visualItemRect(item)
                arrow = cell.left() + THEME.px(20) + self.categories.iconSize().width() + 4
                if rtl.unflip(event.position(), cell).x() <= arrow:
                    if event.type() == QEvent.MouseButtonPress:
                        name = item.data(Qt.UserRole)[len(db.FOLDER):]
                        QTimer.singleShot(0, lambda: self._toggle_folder(name))
                    return True
            return False
        if obj is self.categories and event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self.categories.setProperty("focused", event.type() == QEvent.FocusIn)
            self.categories.style().unpolish(self.categories)
            self.categories.style().polish(self.categories)
        if event.type() == QEvent.KeyPress:
            name = key_name(event)
            if obj is self.search:
                if name == "ESC":
                    if self.search_page.close_all():
                        pass
                    elif self.searching:
                        self._leave_search()
                    else:
                        self.search.clear()
                        self._focus_middle()
                    return True
                if name in ("DOWN", "ENTER"):
                    if name == "ENTER":
                        self._remember_search()
                    if self.search_timer.isActive():
                        self.search_timer.stop()
                        self._on_search_changed()
                    self._focus_middle()
                    return True
                return False
            if obj is self.category_search:
                if name == "ESC":
                    self.category_search.clear() if self.category_search.text() else self._focus_middle()
                    return True
                if name in ("DOWN", "ENTER"):
                    self._enter_categories()
                    return True
                return False
            if obj is self.categories and name == "ESC" and self.category_search.text():
                self.category_search.clear()
                return True
            if obj is self.channels_view and name == rtl.flip("LEFT"):
                self.categories.setFocus()
                return True
            if obj is self.grid and name == rtl.flip("LEFT") and self._grid_first_column():
                self.categories.setFocus()
                return True
            if obj is self.episodes_view and name in ("ESC", "BS", rtl.flip("LEFT")):
                self._close_series()
                return True
            if obj is self.categories and name in (rtl.flip("RIGHT"), "ENTER"):
                self._focus_middle()
                return True
            if name not in NAV_KEYS and self.handle_key(name):
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if not self.handle_key(key_name(event)):
            super().keyPressEvent(event)

    def _focus_middle(self):
        if self.settings_dialog is None:  # a tab hidden in Settings changes the page behind it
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
                and not self._unlock(tr("Channel {n} is in a locked category.", n=num)):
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
        self.video.osd(tr("No channel {n}", n=num), 1500)

    def _set_volume(self, value):
        if value is None:
            return
        if self.video.muted:
            self.video.set_mute(False)
        self.video.volume = value

    def _change_volume(self, delta):
        self._set_volume(self.video.volume + delta)
        self.video.osd(tr("Volume {volume}%", volume=self.video.volume), 1000)

    def _toggle_mute(self):
        self.video.osd(tr("Muted") if self.video.toggle_mute() else tr("Sound on"), 1000)

    def _on_volume_changed(self, volume, muted):
        self.transport.set_volume(volume, muted)
        if self.banner.visible and not self.drag_timer.isActive():
            self.drag_timer.start()

    def _toggle_pause(self):
        if self.playing:
            paused = self.video.toggle_pause()
            self.video.osd(tr("Paused") if paused else tr("Playing"), 1000)
            self.transport.set_paused(paused)
            if self.fullscreen:
                self.banner.show()

    def open_subtitle_settings(self):
        dialog = SubtitleDialog(self.prefs, self)
        dialog.changed.connect(self._apply_sub_prefs)
        if self.fullscreen:
            dialog.setStyleSheet(f"* {{ font-size: {14 * THEME.scale:.0f}pt; }}"
                                 f"QComboBox, QPushButton {{ padding: {THEME.px(10)}px {THEME.px(16)}px; }}")
            dialog.setMinimumWidth(THEME.px(760))
        dialog.adjustSize()
        area = self.screen().availableGeometry() if self.fullscreen else self.frameGeometry()
        dialog.move(area.right() - dialog.width() - 40, area.top() + 60)
        run(dialog)
        save_prefs(self.settings, self.prefs)
        if self.fullscreen:
            self.setFocus()
            self.banner.show()

    def _turn_on_deinterlacing(self):
        self.apply_prefs(dict(self.prefs, deinterlace=True))
        self.statusBar().showMessage(tr("Comb lines are removed now. You can change it in Settings › Video."), 8000)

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
        dialog.checkVersion.connect(self.updates.check)
        dialog.set_version_status(self._version_summary())
        dialog.set_update_times(self._update_times())
        dialog.changed.connect(self.apply_prefs)
        dialog.clearGuide.connect(lambda: self._clear_guide(dialog))
        dialog.setPin.connect(lambda: (self.set_pin(), dialog.set_pin_state(bool(self._pin_hash()))))
        dialog.removePin.connect(lambda: (self.remove_pin(), dialog.set_pin_state(bool(self._pin_hash()))))
        dialog.set_pin_state(bool(self._pin_hash()))
        dialog.backupRequested.connect(lambda: self.save_backup(dialog))
        dialog.restoreRequested.connect(lambda: self.restore_backup(dialog))
        self.settings_dialog = dialog
        self._show_guide_info(dialog)
        restart = False

        def apply():
            nonlocal restart
            save_prefs(self.settings, self.prefs)
            restart = rtl.would_change(*(self.prefs[k] for k in RESTART_KEYS)) and self._offer_restart(dialog)
            if restart:
                dialog.accept()

        dialog.applyRequested.connect(apply)
        run(dialog)
        self.settings_dialog = None
        if not self._restored:  # a restore wrote the backup's settings: keep them
            save_prefs(self.settings, self.prefs)
            if restart:
                self._quitting = True
                self._restart()

    def _offer_restart(self, parent):
        if self.recorders:
            QMessageBox.information(parent, APP_NAME,
                                    tr("The change shows the next time Tavuro starts. A recording "
                                       "is running, so it isn't restarted now."))
            return False
        return QMessageBox.question(parent, APP_NAME,
                                    tr("Restart Tavuro now to show the change?")) == QMessageBox.Yes

    def save_backup(self, parent):
        ask = BackupPasswordDialog(parent, saving=True)
        if run(ask) != QDialog.Accepted:
            return
        name = f"Tavuro backup {datetime.now():%Y-%m-%d}{backup.EXTENSION}"
        start = os.path.join(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation), name)
        path, _ = QFileDialog.getSaveFileName(parent, tr("Save backup"), start,
                                              tr("Tavuro backup") + f" (*{backup.EXTENSION})")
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
            QMessageBox.warning(parent, APP_NAME, tr("The backup wasn't saved.\n\n{error}", error=e))
            return
        count = len(data["playlists"])
        QMessageBox.information(parent, APP_NAME, trn(
            "Backed up {n} playlist and your settings to:\n{path}\n\nKeep the password: you need it to restore.",
            "Backed up {n} playlists and your settings to:\n{path}\n\nKeep the password: you need it to restore.",
            count, path=path))

    def restore_backup(self, parent):
        folder = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        path, _ = QFileDialog.getOpenFileName(parent, tr("Restore backup"), folder,
                                              tr("Tavuro backup") + f" (*{backup.EXTENSION} *{backup.OLD_EXTENSION});;" +
                                              tr("All files (*)"))
        if not path:
            return
        try:
            data = backup.read(path)
        except backup.BackupError as e:
            QMessageBox.warning(parent, APP_NAME, str(e))
            return
        info = backup.summary(data)
        made = date_text(info["created"], "%d %b %Y, %H:%M") if info["created"] else tr("an unknown date")
        names = "\n".join(f"  •  {i18n.iso(n)}" for n in info["playlists"][:12]) or (GAP + tr("(no playlists)"))
        if len(info["playlists"]) > 12:
            names += ("\n  " + tr("…and {n} more", n=len(info['playlists']) - 12))
        if QMessageBox.question(
                parent, APP_NAME, rich_safe(
                    tr("Restore this backup from {made}?\n\nPlaylists:\n{names}\n\nThey're added to the playlists "
                    "here, with their favorites, folders, resume points and the like. Your settings are replaced by "
                    "the backup's. Tavuro then restarts.", made=made, names=names))) != QMessageBox.Yes:
            return
        error = ""
        while True:
            ask = BackupPasswordDialog(parent, saving=False, error=error)
            if run(ask) != QDialog.Accepted:
                return
            try:
                settings, added, merged, left_out = backup.restore(self.lib, data, ask.password.text())
                break
            except backup.WrongPassword as e:
                error = str(e)
            except backup.BackupError as e:
                QMessageBox.warning(parent, APP_NAME, tr("Nothing was restored.\n\n{error}", error=e))
                return
        for key, value in settings.items():
            self.settings.setValue(key, value)
        self.settings.sync()
        self._restored = True
        self.prefs = load_prefs(self.settings)
        skipped = (("\n\n" +
                    tr("Not restored, because the address points to a shared folder on another computer (add it again "
                       "in Playlists if you trust it):") + "\n") + "\n".join(f"  •  {n}" for n in left_out[:12])
                   if left_out else "")
        QMessageBox.information(
            parent, APP_NAME, rich_safe(
                trn("Restored: {n} playlist added", "Restored: {n} playlists added", added)
                + (tr(", {n} already here filled in", n=merged) if merged else "") + ".\n\n" + tr(
                    "Tavuro restarts now. New playlists load their channels, movies and guide from the provider "
                    "after the restart.") + skipped))
        parent.reject()
        QTimer.singleShot(0, self._restart)

    def _restart(self):
        if getattr(sys, "frozen", False):
            program, args = sys.executable, sys.argv[1:]
        else:
            program, args = sys.executable, [os.path.abspath(sys.argv[0])] + sys.argv[1:]
        QProcess.startDetached(program, args, os.getcwd())
        self.close()

    def _show_guide_info(self, dialog):
        externals.look()  # for the next time
        self._read("guide info", self._big_library, lambda lib: lib.guide_stats(), lambda found:
                   self.settings_dialog is dialog and dialog.set_guide_info(self._guide_summary(*found)))

    def _guide_summary(self, count, oldest):
        stored = (tr("Stored now: {programs}, back to {date}.", programs=sources.count_text(db.GUIDE, count),
                     date=date_text(oldest, "%d %b")) if oldest and local_dt(oldest) else
                  tr("Stored now: {programs}.", programs=sources.count_text(db.GUIDE, count)))
        return stored + " " + tr("The whole library is {n:,.0f} MB.", n=db.DB_PATH.stat().st_size / 1e6)

    def _clear_guide(self, dialog):
        if QMessageBox.question(dialog, APP_NAME, tr("Clear the TV guide?\n\nPast programs kept on this PC are deleted "
                                   "and can't be downloaded again. The current guide reloads right away.")) != QMessageBox.Yes:
            return
        self.lib.clear_guide()
        self.guide_view.refresh()
        dialog.set_guide_info(tr("TV guide cleared. Downloading the current guide…"))
        self.statusBar().showMessage(tr("TV guide cleared. Downloading the current guide…"))
        self._load_current()
        self.refresh({s["id"]: {db.GUIDE} for s in self.lib.sources()})

    def _update_times(self):
        if self.source_id is None:
            return {}
        times = db.part_times(self.lib.conn, self.source_id)
        return {part: date_text(t, "%a %d %b, %H:%M") if t else tr("not yet")
                for part, t in times.items()}

    def showEvent(self, event):
        super().showEvent(event)
        if not self._shown:  # only now is the window's real width known
            self._shown = True
            if self.splitter.width() < NARROW and self._layout() not in self.splitter_states:
                self._default_splitter_sizes(self._layout())

    def _default_splitter_sizes(self, layout):
        width = self.splitter.width()
        sizes = ([part * width // 100 for part in NARROW_SPLITS[layout]] if self.isVisible() and width < NARROW else
                 list(DEFAULT_SPLITS[layout]))
        if self.prefs["player_side"] == "left":
            sizes = [sizes[2], sizes[0], sizes[1]]
        self.splitter.setSizes(sizes)

    def _apply_look(self, initial=False):
        prefs = self.prefs
        THEME.apply(*(prefs[k] for k in LOOK_KEYS))
        app, sheet = QApplication.instance(), THEME.stylesheet()
        if app is not None and app.styleSheet() != sheet:  # by far the slowest part
            app.setStyleSheet(sheet)
        banner.ACCENT = THEME.accent
        self.posters.set_size(THEME.poster)
        self.big_logos.set_size(ProgrammeTileDelegate.logo_size())
        self.grid.setGridSize(THEME.cell)
        self.grid.fit_columns()
        self.detail.apply_theme()
        self.transport.apply_theme()
        self.search_page.apply_theme(prefs["imdb"])
        self.categories.setIconSize(QSize(THEME.px(icons.LIST_ICON_W), THEME.px(icons.LIST_ICON_H)))
        self.splitter.setHandleWidth(self.splitter.edge_handle_width())
        self._categories_now = None  # its icons and colors belong to the old theme
        if not initial:
            self._reload_categories(load=False)
        self._fill_history(self._history())
        icons.clear_cache()
        self.brand.setPixmap(brand_pixmap(THEME.px(26)))
        self.welcome.apply_theme()
        for button, name in self._icon_buttons:
            button.setIcon(icons.icon(name, selected_color=None))
            button.setIconSize(icons.icon_size(17 if button.objectName() == "IconButton" else 16))
        self.search.apply_theme()
        self.category_search.apply_theme()
        self.series_back.setIcon(icons.icon(rtl.flip("chevron_left"), THEME.dim, selected_color=None))
        for button, name in self._icon_buttons:
            if button.objectName() == "IconButton":
                button.setMinimumSize(THEME.px(36), THEME.px(36))
        icon = icons.icon("sort", THEME.dim, selected_color=None)
        for button in (self.group_sort_button, self.sort_button):
            button.setIcon(icon)
            button.setIconSize(QSize(THEME.px(15), THEME.px(15)))
        self.topbar.fit()
        for label in self.findChildren(SectionLabel):
            label.updateGeometry()
        for view in (self.channels_view, self.grid, self.episodes_view):
            view.doItemsLayout()
            view.viewport().update()
        self.banner.render()

    def apply_prefs(self, prefs, initial=False):
        old, self.prefs = self.prefs, dict(prefs)
        changed = lambda *keys: initial or any(old.get(k) != prefs[k] for k in keys)
        if initial:
            self._apply_look(initial=True)
        elif changed(*LOOK_KEYS):
            self._look_timer.start()  # the choice itself shows first
        self.banner.hide_after_ms = prefs["banner_secs"] * 1000
        self.updates.every = prefs["app_update"]
        if changed("show_clock"):
            self.banner.show_clock = prefs["show_clock"]
            self.banner.render()
        if prefs["live_buffer"] != self.video.live_buffer:
            self.video.live_buffer = prefs["live_buffer"]
            if not initial and self._playing_kind() == LIVE:
                self._buffer_restart.start()
        self.video.preferred_audio = prefs["audio_lang"]
        self.video.preferred_subs = prefs["subs_lang"]
        if changed(*SUB_KEYS):
            self._apply_sub_prefs(prefs)
        if changed("decoder"):
            self.video.set_decoder(prefs["decoder"])
        self.video.seek_step = prefs["seek_step"]
        if changed(*VIDEO_KEYS):
            self.video.set_video_options(*(prefs[k] for k in VIDEO_KEYS))
        left = prefs["player_side"] == "left"
        if left != (self.splitter.indexOf(self.player_panel) == 0):
            self.splitter.insertWidget(0 if left else 2, self.player_panel)
            if not initial:
                self.splitter_states.clear()
                self._default_splitter_sizes(self._layout())
        if not initial and old.get("player_side") != prefs["player_side"]:
            for _layout, key in SPLITTER_KEYS:
                self.settings.remove(key)
        if changed(*TAB_KEYS):
            self._show_tabs()
            if not initial:
                self._leave_hidden_tab()
        self.guide_view.set_past_days(prefs["guide_past_days"])
        self.poster_delegate.show_imdb = self.detail.show_imdb = prefs["imdb"]
        if not initial and changed("imdb"):
            self.search_page.apply_theme(prefs["imdb"])
            self.grid.viewport().update()
        if prefs["imdb"] and (initial or not old.get("imdb")):
            if initial:
                QTimer.singleShot(IMDB_START_DELAY_MS, lambda: self.imdb_worker.request(download=True))
            else:
                self.imdb_worker.request(download=True)
                self.statusBar().showMessage(tr("IMDb: starting the download in the background…"), 10000)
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
        run(HelpDialog(self))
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
        diagnostics.log.info("Tavuro closed")
        for rec_id, rec in self.recorders.items():
            rec.stop()
        for rec_id, rec in self.recorders.items():
            rec.join(3)
            self.lib.update_recording(rec_id, status="stopped" if rec.size else "failed", size=rec.size,
                                      error=tr("Tavuro was closed"))
        self.recorders.clear()
        self.keep_awake.set(False)
        if self.tray is not None:
            self.tray.hide()
            QTimer.singleShot(0, QApplication.instance().quit)
        if self.fullscreen:
            self.set_fullscreen(False)
        self._save_resume()
        self.splitter_states[self._layout()] = self.splitter.saveState()
        self.settings.setValue("geometry", self.saveGeometry())
        if not self._restored:
            self.settings.setValue("live_view", self.live_view)
        self.updates.stop()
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
        self.loader.stop()
        self.fetcher.stop()
        self.imdb_worker.stop()
        self.imdb_worker.wait()
        if self.importer and self.importer.isRunning():
            self.importer.requestInterruption()
            self.importer.wait()  # let an in-progress refresh finish its DB transaction
        super().closeEvent(event)

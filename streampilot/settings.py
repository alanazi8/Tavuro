"""Preferences: stored under "prefs/" in the app settings and applied live from the Settings dialog."""
import os

from PySide6.QtCore import QRect, QSize, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QSizePolicy, QStackedWidget, QStyle, QStyleOptionButton, QStyleOptionFocusRect, QStylePainter,
    QVBoxLayout, QWidget,
)

from . import externals, icons
from .common import ACCENTS, DENSITIES, POSTER_SIZES, THEME, TEXT_SIZES, THEMES
from .db import DEFAULT_PAST_DAYS, DEFAULT_UPDATE_DAYS, GUIDE_PAST_DAYS, PART_NAMES, PARTS, UPDATE_CHOICES

DEFAULTS = dict(
    theme="dark", accent="amber", text_size=100, poster="medium", density="comfortable", player_side="right",
    hdr_output="auto", smooth_motion=False, picture_quality="standard", super_resolution=False,
    external_player="", external_player_path="", external_live=False,
    banner_secs=5, seek_step=10, show_clock=True, record_folder="", record_keep_awake=True, close_to_tray=False, autoplay_next=True, audio_lang="", subs_lang="", sub_scale=100, sub_offset=0, sub_bg="none", sub_bg_opacity=75, imdb=True,
    live_buffer=0, mark_earlier="ask",
    decoder="hardware", guide_past_days=DEFAULT_PAST_DAYS, autoplay_catchup=True, play_last_channel=True,
    # Settings › Updates: each part on its own schedule (UPDATE_CHOICES), so a slow line isn't asked for everything
    update_live=DEFAULT_UPDATE_DAYS, update_guide=DEFAULT_UPDATE_DAYS, update_movie=DEFAULT_UPDATE_DAYS,
    update_series=DEFAULT_UPDATE_DAYS,
)
BANNER_SECS = [0, 1, 2, 3, 5, 8, 12, 20]  # 0: as soon as the mouse stops
SEEK_STEPS = [3, 5, 6, 7, 8, 9, 10, 15, 20, 25, 30]  # seconds per press of ← or → in movies and episodes
LIVE_BUFFERS = [0, 2, 3, 5, 8, 10, 15, 20, 30, 45, 60]  # seconds live TV plays behind (0: as near live as it can)
# Marking an episode watched when earlier ones aren't: ask, mark them too, or only that one.
MARK_EARLIER = [("Ask about the episodes before it  (default)", "ask"), ("Mark the episodes before it too", "all"),
                ("Mark only that episode", "one")]
SUB_SCALES = [75, 90, 100, 115, 130, 150, 175, 200]
SUB_OFFSETS = [-4, -2, 0, 3, 6, 10, 15, 20, 30]  # % of the picture height, up from the usual place
SUB_BACKGROUNDS = [("None  (default)", "none"), ("Black box, white text", "black"), ("White box, black text", "white")]
SUB_BG_OPACITIES = [25, 50, 75, 90, 100]
SUB_KEYS = ("sub_scale", "sub_offset", "sub_bg", "sub_bg_opacity")  # what the Subtitle settings window changes
# mpv matches these against the stream's language tags; both ISO 639-1 and 639-2 codes are listed.
LANGUAGES = [
    ("Arabic", "ar,ara"), ("English", "en,eng"), ("French", "fr,fre,fra"), ("Spanish", "es,spa"),
    ("German", "de,ger,deu"), ("Italian", "it,ita"), ("Portuguese", "pt,por"), ("Turkish", "tr,tur"),
    ("Persian", "fa,per,fas"), ("Urdu", "ur,urd"), ("Hindi", "hi,hin"), ("Russian", "ru,rus"),
    ("Dutch", "nl,dut,nld"), ("Japanese", "ja,jpn"), ("Korean", "ko,kor"), ("Chinese", "zh,chi,zho"),
]
SUBS_OFF = "off"


def load_prefs(settings):
    prefs = {}
    for key, default in DEFAULTS.items():
        value = settings.value(f"prefs/{key}", default)
        if isinstance(default, bool):
            value = value if isinstance(value, bool) else str(value).lower() in ("true", "1")
        elif isinstance(default, int):
            try:
                value = int(value)
            except (TypeError, ValueError):
                value = default
        prefs[key] = value
    return prefs


def default_record_folder():
    """Videos\\StreamPilot Recordings (Movies/StreamPilot Recordings on a Mac)."""
    videos = QStandardPaths.writableLocation(QStandardPaths.MoviesLocation) or os.path.expanduser("~")
    return os.path.normpath(os.path.join(videos, "StreamPilot Recordings"))


def record_folder(prefs):
    return prefs.get("record_folder") or default_record_folder()


def offset_label(n):
    if n == 0:
        return "Standard  (default)"
    return f"{abs(n)}% {'higher' if n > 0 else 'lower'}"


def save_prefs(settings, prefs):
    for key, value in prefs.items():
        settings.setValue(f"prefs/{key}", value)


def _swatch(color):
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(color))
    return QIcon(pixmap)


PAGE_ICONS = {"Video": "fullscreen", "Appearance": "all", "Layout": "guide", "Player": "play", "Updates": "refresh", "TV guide": "recent",
              "Ratings": "star", "Parental control": "lock", "Recording": "record", "Backup": "folder"}
PART_ICONS = {"live": "live", "guide": "guide", "movie": "movie", "series": "series"}


class SideTabs(QWidget):
    """Settings pages listed down the side with icons (tabs across the top ran out of room)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        self.nav = QListWidget(objectName="SettingsNav")
        self.nav.setFixedWidth(THEME.px(200))
        self.nav.setIconSize(QSize(THEME.px(18), THEME.px(18)))
        self.pages = QStackedWidget()
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        row.addWidget(self.nav)
        row.addWidget(self.pages, 1)

    def addTab(self, widget, label):
        title = QLabel(label, objectName="Title")
        title.setContentsMargins(16, 10, 16, 0)
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(title)
        column.addWidget(widget)
        column.addStretch()
        scroll = QScrollArea(widgetResizable=True, frameShape=QScrollArea.NoFrame)
        scroll.setWidget(holder)
        self.pages.addWidget(scroll)
        QListWidgetItem(icons.icon(PAGE_ICONS.get(label, "settings")), label, self.nav)
        if self.nav.count() == 1:
            self.nav.setCurrentRow(0)

    def count(self):
        return self.nav.count()

    def show_page(self, label):
        for i in range(self.nav.count()):
            if self.nav.item(i).text() == label:
                self.nav.setCurrentRow(i)


class WrapCheckBox(QCheckBox):
    """A checkbox whose text wraps to the width it gets, like the notes around it. Qt's own never wraps, so one
    long line pushed the whole page sideways."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _metrics(self):
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        style = self.style()
        return (style.pixelMetric(QStyle.PM_IndicatorWidth, opt, self),
                style.pixelMetric(QStyle.PM_IndicatorHeight, opt, self),
                style.pixelMetric(QStyle.PM_CheckBoxLabelSpacing, opt, self))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        iw, ih, spacing = self._metrics()
        text = self.fontMetrics().boundingRect(QRect(0, 0, max(1, width - iw - spacing), 100000),
                                               Qt.TextWordWrap, self.text())
        return max(ih, text.height()) + 2

    def sizeHint(self):
        iw, _ih, spacing = self._metrics()
        width = iw + spacing + min(self.fontMetrics().horizontalAdvance(self.text()) + 2, THEME.px(460))
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self):
        iw, ih, spacing = self._metrics()
        return QSize(iw + spacing + THEME.px(140), ih + 2)

    def hitButton(self, pos):
        return self.rect().contains(pos)  # the text toggles it too, every line of it

    def paintEvent(self, _event):
        p = QStylePainter(self)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        iw, ih, spacing = self._metrics()
        line = self.fontMetrics().height()
        box = QStyleOptionButton(opt)
        box.rect = QRect(0, max(0, (line - ih) // 2) + 1, iw, ih)  # beside the first line
        p.drawPrimitive(QStyle.PE_IndicatorCheckBox, box)
        text = QRect(iw + spacing, max(0, (ih - line) // 2) + 1, self.width() - iw - spacing, self.height())
        p.drawItemText(text, Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, opt.palette, self.isEnabled(), self.text(),
                       QPalette.WindowText)
        if opt.state & QStyle.State_HasFocus:
            focus = QStyleOptionFocusRect()
            focus.initFrom(self)
            focus.rect = self.fontMetrics().boundingRect(text, Qt.TextWordWrap, self.text()).adjusted(-3, -1, 3, 1)
            p.drawPrimitive(QStyle.PE_FrameFocusRect, focus)


def hint(form, text):
    """One short line right under the setting just added, saying what it does: instead of a block of notes at
    the bottom of the page. It shares the setting's row, so it sits close to it."""
    label = QLabel(text, objectName="Hint", wordWrap=True)
    row = form.rowCount() - 1
    item = form.itemAt(row, QFormLayout.FieldRole) if row >= 0 else None
    widget = item.widget() if item is not None else None
    if widget is None:
        form.addRow("", label)
        return label
    form.removeWidget(widget)
    box = QWidget()
    column = QVBoxLayout(box)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(THEME.px(5))
    if isinstance(widget, WrapCheckBox):  # no more height than its lines take, so the hint sits right under it
        policy = widget.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Maximum)
        widget.setSizePolicy(policy)
    column.addWidget(widget)
    column.addWidget(label)
    column.addStretch(1)
    form.setWidget(row, QFormLayout.FieldRole, box)
    return label


def page():
    w = QWidget()
    form = QFormLayout(w)
    form.setContentsMargins(16, 16, 16, 16)
    form.setVerticalSpacing(12)
    form.setHorizontalSpacing(18)
    return w, form


class PrefsDialog(QDialog):
    """Every change is applied immediately (`changed`), so the result is visible behind the dialog."""

    changed = Signal(dict)

    def __init__(self, prefs, parent=None):
        super().__init__(parent)
        self.prefs = dict(prefs)
        self._loading = False
        self.combos = {}

    def combo(self, form, label, key, items):
        box = QComboBox()
        box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)  # shrinks with the window
        box.setMinimumContentsLength(14)
        for item in items:
            text, value = item[0], item[1]
            if len(item) > 2:
                box.addItem(item[2], text, value)
            else:
                box.addItem(text, value)
        box.currentIndexChanged.connect(lambda _i, k=key, b=box: self._set(k, b.currentData()))
        form.addRow(label, box)
        self.combos[key] = box

    def subtitle_rows(self, form):
        self.combo(form, "Subtitle size", "sub_scale",
                   [(f"{n}%" + ("  (default)" if n == 100 else ""), n) for n in SUB_SCALES])
        self.combo(form, "Subtitle position", "sub_offset", [(offset_label(n), n) for n in SUB_OFFSETS])
        self.combo(form, "Subtitle background", "sub_bg", SUB_BACKGROUNDS)
        self.combo(form, "Background opacity", "sub_bg_opacity",
                   [(f"{n}%" + ("  (default)" if n == 75 else ""), n) for n in SUB_BG_OPACITIES])

    def _load_combos(self, prefs):
        for key, box in self.combos.items():
            i = box.findData(prefs[key])
            box.setCurrentIndex(max(0, i))
        self._update_enabled()

    def _update_enabled(self):
        if "sub_bg_opacity" in self.combos:  # opacity only means something with a background
            self.combos["sub_bg_opacity"].setEnabled(self.prefs["sub_bg"] != "none")

    def _set(self, key, value):
        if self._loading or self.prefs.get(key) == value:
            return
        self.prefs[key] = value
        self._update_enabled()
        self.changed.emit(dict(self.prefs))


class SubtitleDialog(PrefsDialog):
    """Subtitle size, position and background, opened from the Subtitles menu while watching."""

    def __init__(self, prefs, parent=None):
        super().__init__(prefs, parent)
        self.setWindowTitle("Subtitle settings")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        body, form = page()
        self.subtitle_rows(form)
        form.addRow(QLabel("Changes show on the video right away. Subtitles that come with their own styling keep "
                           "their look.", objectName="Dim", wordWrap=True))
        layout.addWidget(body)
        buttons = QHBoxLayout()
        buttons.addWidget(QPushButton("Restore defaults", clicked=self._restore))
        buttons.addStretch()
        close = QPushButton("Close", clicked=self.accept)
        close.setDefault(True)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self._loading = True
        self._load_combos(self.prefs)
        self._loading = False

    def _restore(self):
        self.prefs.update({k: DEFAULTS[k] for k in SUB_KEYS})
        self._loading = True
        self._load_combos(self.prefs)
        self._loading = False
        self.changed.emit(dict(self.prefs))


class SettingsDialog(PrefsDialog):

    clearGuide = Signal()
    updateNow = Signal(str)   # a part (db.PARTS), or "all"
    setPin = Signal()
    removePin = Signal()
    backupRequested = Signal()
    restoreRequested = Signal()

    def __init__(self, prefs, parent=None):
        super().__init__(prefs, parent)
        self.setWindowTitle("Settings")
        self.setMinimumSize(THEME.px(820), THEME.px(560))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        tabs = self.tabs = SideTabs()
        layout.addWidget(tabs)
        combo = self.combo

        appearance, form = page()
        combo(form, "Theme", "theme", [(t["label"], k) for k, t in THEMES.items()])
        combo(form, "Accent color", "accent", [(label, k, _swatch(color)) for k, (label, color) in ACCENTS.items()])
        combo(form, "Text size", "text_size", [(f"{n}%" + ("  (default)" if n == 100 else ""), n) for n in TEXT_SIZES])
        tabs.addTab(appearance, "Appearance")

        layout_page, form = page()
        combo(form, "Player position", "player_side", [("Right of the lists", "right"), ("Left of the lists", "left")])
        combo(form, "Poster size", "poster", [(label, k) for k, (label, _size) in POSTER_SIZES.items()])
        combo(form, "Channel list", "density", [(label, k) for k, label in DENSITIES.items()])
        tabs.addTab(layout_page, "Layout")

        player, form = page()
        combo(form, "Hide fullscreen info", "banner_secs",
              [("Instantly when the mouse stops" if n == 0 else f"After {n} second{'s' * (n != 1)}"
                + ("  (default)" if n == DEFAULTS["banner_secs"] else ""), n) for n in BANNER_SECS])
        combo(form, "← → skip by", "seek_step",
              [(f"{n} seconds" + ("  (default)" if n == DEFAULTS["seek_step"] else ""), n) for n in SEEK_STEPS])
        self.combos["seek_step"].setToolTip("How far one press of the left or right arrow jumps in a movie, episode "
                                            "or catch-up programme. Shift + arrow jumps a minute.")
        combo(form, "Live TV buffer", "live_buffer",
              [("Off: as close to live as the stream allows  (default)" if n == 0 else f"{n} seconds behind live", n)
               for n in LIVE_BUFFERS])
        self.combos["live_buffer"].setToolTip("Plays live channels this far behind, so a slow or uneven connection "
                                              "has time to catch up before the picture stops.")
        self.clock = WrapCheckBox("Show date and time in fullscreen")
        self.clock.toggled.connect(lambda on: self._set("show_clock", on))
        form.addRow("", self.clock)
        self.autoplay = WrapCheckBox("Play the next episode automatically")
        self.autoplay.toggled.connect(lambda on: self._set("autoplay_next", on))
        form.addRow("", self.autoplay)
        combo(form, "Marking an episode watched", "mark_earlier", MARK_EARLIER)
        self.autoplay_catchup = WrapCheckBox("Play the next catch-up programme automatically")
        self.autoplay_catchup.toggled.connect(lambda on: self._set("autoplay_catchup", on))
        form.addRow("", self.autoplay_catchup)
        self.play_last = WrapCheckBox("Play the last channel when StreamPilot starts")
        self.play_last.toggled.connect(lambda on: self._set("play_last_channel", on))
        form.addRow("", self.play_last)
        combo(form, "Preferred audio", "audio_lang", [("Stream default", "")] + LANGUAGES)
        combo(form, "Preferred subtitles", "subs_lang",
              [("Stream default", ""), ("Off", SUBS_OFF)] + LANGUAGES)
        self.subtitle_rows(form)
        combo(form, "Video decoding", "decoder",
              [("Hardware (graphics card)  (recommended)", "hardware"), ("Software (processor)", "software")])
        note = QLabel("Live TV buffer plays live channels a few seconds behind, so a slow or uneven connection has "
                      "time to catch up before the picture stops, at a goal as much as anywhere. A channel takes "
                      "that much longer to start, and plays that far behind the live broadcast. A new buffer applies "
                      "to the channel playing straight away. Movies, episodes and catch-up aren't affected.\n\n"
                      "Marking an episode watched (right-click it, or click its circle) can mark the episodes before "
                      "it too, when you watched those somewhere else.\n\n"
                      "Subtitle position moves the subtitles up or down from their usual place. A background puts "
                      "a box behind the text (white text on black, or black text on white). Changes show on the "
                      "playing video right away; the Subtitles menu while watching has these too.\n\n"
                      "A track picked from the Audio or Subtitles menu while watching is kept "
                      "for the next episode or channel until the app is closed.\n\n"
                      "Hardware decoding uses the video decoder built into the graphics card: smooth 4K with "
                      "little CPU use. If a codec isn't supported it switches to software by itself. Choose "
                      "Software only if a stream shows green or broken frames. Right-click the video › "
                      "Playback info shows which one is in use.", objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(player, "Player")

        video, form = page()
        combo(form, "HDR on HDR screens", "hdr_output",
              [("Automatic  (default)", "auto"), ("Always send HDR", "on"), ("Off: convert to normal", "off")])
        hint(form, "With Windows\u2019 \u201cUse HDR\u201d on, HDR films play as HDR. Off shows them at normal "
                   "brightness.")
        self.smooth = WrapCheckBox("Smooth motion")
        self.smooth.toggled.connect(lambda on: self._set("smooth_motion", on))
        form.addRow("", self.smooth)
        hint(form, "Blends frames to fit your screen\u2019s refresh rate, so 24 fps films and slow pans don\u2019t "
                   "judder. A little more work for the graphics card.")
        combo(form, "Picture quality", "picture_quality",
              [("Standard  (default)", "standard"), ("High: crisper scaling, less banding", "high")])
        hint(form, "How the picture is resized to the window. High keeps detail crisper when a video is enlarged or "
                   "shrunk, and smooths the steps in skies and shadows. More work for the graphics card.")
        self.vsr = WrapCheckBox("NVIDIA RTX Video Super Resolution")
        self.vsr.toggled.connect(lambda on: self._set("super_resolution", on))
        form.addRow("", self.vsr)
        hint(form, "Sharpens video smaller than your screen (1080p on a 4K screen). Needs an RTX card with RTX Video "
                   "Enhancement on in the NVIDIA app, and hardware decoding.")
        self.external = QComboBox()
        self.external.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.external.setMinimumContentsLength(14)
        self.external.addItem("StreamPilot  (built in, default)", "")
        for key, path in externals.installed().items():
            self.external.addItem(externals.PLAYERS[key][0], key)
        self.external.addItem("Another program…", externals.CUSTOM)
        self.external.currentIndexChanged.connect(self._external_changed)
        form.addRow("Play movies and episodes in", self.external)
        self.external_path = QLabel(objectName="Dim", wordWrap=True)
        choose = QPushButton("Choose the program…", clicked=self._choose_player)
        choose.setMinimumHeight(THEME.px(34))
        self.external_row = QWidget()
        row = QHBoxLayout(self.external_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.external_path, 1)
        row.addWidget(choose)
        form.addRow("", self.external_row)
        self.external_live = WrapCheckBox("Live TV and catch-up too")
        self.external_live.toggled.connect(lambda on: self._set("external_live", on))
        form.addRow("", self.external_live)
        hint(form, "Another player starts where you stopped, but doesn\u2019t report back: Continue watching won\u2019t "
                   "follow what you watch there.")
        form.addRow(QLabel("\u26a0  Windows only for now: HDR output, Super Resolution, MPC-HC and MPC-BE.",
                           objectName="Dim", wordWrap=True))
        tabs.addTab(video, "Video")

        updates, form = page()
        self.update_times = {}
        intro = QLabel("Each part of your playlists updates on its own, so a slow connection never has to download "
                       "everything at once. Choose how often each one updates by itself, or update it now.",
                       objectName="Dim", wordWrap=True)
        form.addRow(intro)
        for part in PARTS:
            combo(form, PART_NAMES[part], f"update_{part}", UPDATE_CHOICES)
            row = QHBoxLayout()
            when = self.update_times[part] = QLabel(objectName="Dim")
            now = QPushButton("  Update now", clicked=lambda _=False, p=part: self.updateNow.emit(p))
            now.setIcon(icons.icon(PART_ICONS[part], selected_color=None))
            row.addWidget(when, 1)
            row.addWidget(now)
            form.addRow("", row)
        everything = QPushButton("  Update everything now", clicked=lambda: self.updateNow.emit("all"))
        everything.setIcon(icons.icon("refresh", selected_color=None))
        form.addRow(everything)
        note = QLabel("\"Every time the app opens\" updates that part at each start. \"Never\" leaves it to you: "
                      "the update button in the top bar (F5) updates what's on show, and its arrow has the other "
                      "parts and Update everything (Shift+F5). A new playlist always loads in full once.\n\n"
                      "For M3U playlists, channels, movies and series come in one file, so updating any of them "
                      "updates all three.", objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(updates, "Updates")

        guide, form = page()
        combo(form, "Keep past programmes", "guide_past_days",
              [(f"{n} day{'s' * (n != 1)}" + ("  (default)" if n == DEFAULT_PAST_DAYS else ""), n)
               for n in GUIDE_PAST_DAYS])
        self.guide_info = QLabel(objectName="Dim", wordWrap=True)
        form.addRow(self.guide_info)
        form.addRow(QPushButton("Clear TV guide…", clicked=lambda: self.clearGuide.emit()))
        note = QLabel("Providers' guides usually reach only about a day back, so past programmes build up here day "
                      "by day. After a longer break, catch-up channels on Xtream accounts are filled in from the "
                      "provider as far as it can; other channels keep a gap, and choosing more days keeps more from "
                      "now on rather than filling in the past.\n\n"
                      "With fewer days, older programmes go at the next guide update. Clearing deletes everything "
                      "kept so far and reloads the current guide.", objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(guide, "TV guide")

        ratings, form = page()
        self.imdb = WrapCheckBox("Show IMDb ratings on movies and series")
        self.imdb.toggled.connect(lambda on: self._set("imdb", on))
        form.addRow(self.imdb)
        note = QLabel("Ratings come from IMDb's free datasets (information courtesy of IMDb, www.imdb.com, "
                      "for personal and non-commercial use). It downloads about 240 MB once, in the "
                      "background, then about 9 MB a week for new scores and the title list once a month. "
                      "Titles are matched by name and year, so some can't be found.\n\n"
                      "Movies and series get a yellow IMDb badge next to the provider's ★ rating, and the Movies and "
                      "Series sort buttons get \"Highest rated (IMDb)\".", objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(ratings, "Ratings")

        parental, form = page()
        self.pin_state = QLabel(wordWrap=True)
        form.addRow(self.pin_state)
        pin_buttons = QHBoxLayout()
        self.pin_button = QPushButton("Set PIN…", clicked=lambda: self.setPin.emit())
        self.pin_button.setIcon(icons.icon("lock", selected_color=None))
        self.remove_pin_button = QPushButton("Remove PIN…", clicked=lambda: self.removePin.emit())
        pin_buttons.addWidget(self.pin_button)
        pin_buttons.addWidget(self.remove_pin_button)
        pin_buttons.addStretch()
        form.addRow(pin_buttons)
        note = QLabel("With a PIN set, right-click a category › Lock category. Locked categories show a lock and need "
                      "the PIN to open; until it's entered, their channels, movies and series are left out of All, "
                      "Favorites, Recently watched, Continue watching, search and channel numbers. Once entered, "
                      "they stay open until StreamPilot closes (right-click a category › Lock again now).\n\n"
                      "Only a salted hash of the PIN is stored. Removing the PIN unlocks every category.",
                      objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(parental, "Parental control")

        recording, form = page()
        self.folder_label = QLabel(wordWrap=True, objectName="NowTitle")
        folder_row = QHBoxLayout()
        change = QPushButton("  Change folder…", clicked=self._choose_folder)
        change.setIcon(icons.icon("folder", selected_color=None))
        reset = QPushButton("Use the standard folder", clicked=lambda: self._set_folder(""))
        for b in (change, reset):
            b.setMinimumHeight(THEME.px(36))
            folder_row.addWidget(b)
        folder_row.addStretch()
        form.addRow("Save recordings in", self.folder_label)
        form.addRow("", folder_row)
        self.keep_awake = WrapCheckBox("Keep the computer awake while recordings are waiting or recording")
        self.keep_awake.toggled.connect(lambda on: self._set("record_keep_awake", on))
        form.addRow("", self.keep_awake)
        self.to_tray = WrapCheckBox("Closing the window keeps StreamPilot running in the system tray")
        self.to_tray.toggled.connect(lambda on: self._set("close_to_tray", on))
        form.addRow("", self.to_tray)
        form.addRow(QLabel(
            "Record a programme from the TV guide, a channel's schedule or search (right-click › Record), or what "
            "you're watching (right-click the video). A programme from the archive can be downloaded the same way. "
            "The Recordings button at the top lists them, to play, stop or delete.\n\n"
            "StreamPilot has to be running for a recording to happen; minimized or in the tray is fine, and the "
            "screen may be off. With the first box ticked, the computer doesn't go to sleep by itself while "
            "something is waiting to record. Recordings start a minute early and run three minutes past the "
            "guide's end.\n\n"
            "A recording uses one of your provider's connections: with a one-connection account, watching another "
            "channel at the same time may not work.", objectName="Dim", wordWrap=True))
        tabs.addTab(recording, "Recording")

        backup_page, form = page()
        form.addRow(QLabel("Save your playlists, their logins and your own things to one file, to keep it safe or "
                           "to move StreamPilot to another computer.", wordWrap=True))
        backup_buttons = QHBoxLayout()
        save = QPushButton("  Back up to a file…", clicked=lambda: self.backupRequested.emit())
        save.setIcon(icons.icon("folder", selected_color=None))
        load = QPushButton("  Restore from a file…", clicked=lambda: self.restoreRequested.emit())
        load.setIcon(icons.icon("refresh", selected_color=None))
        for b in (save, load):
            b.setMinimumHeight(THEME.px(38))
            backup_buttons.addWidget(b)
        backup_buttons.addStretch()
        form.addRow(backup_buttons)
        form.addRow(QLabel(
            "In the backup: your playlists with their addresses and logins, favorites, folders, hidden and locked "
            "categories and their order, resume points and Continue watching, recently watched channels, reminders, "
            "recent searches, and these settings (the parental PIN too).\n\n"
            "Not in it: channels, movies, series and the TV guide. They load again from your provider after a "
            "restore.\n\n"
            "Logins and addresses are encrypted with a password you choose; you need it to restore. Restoring adds "
            "the backup's playlists to the ones here (a playlist that's already here gets the backup's favorites "
            "and the like added to it), replaces these settings, and restarts StreamPilot.",
            objectName="Dim", wordWrap=True))
        tabs.addTab(backup_page, "Backup")

        buttons = QHBoxLayout()
        buttons.addWidget(QPushButton("Restore defaults", clicked=self._restore))
        buttons.addStretch()
        close = QPushButton("Close", clicked=self.accept)
        close.setDefault(True)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self._load(self.prefs)

    def set_pin_state(self, has_pin):
        self.pin_state.setText("A PIN is set." if has_pin else "No PIN is set: nothing is locked.")
        self.pin_button.setText("Change PIN…" if has_pin else "Set PIN…")
        self.remove_pin_button.setEnabled(has_pin)

    def set_update_times(self, times):
        """{part: "Thu 05 Nov, 07:43" or "not yet"} for the playlist on show."""
        for part, label in self.update_times.items():
            label.setText(f"Last updated: {times.get(part, '–')}")

    def set_guide_info(self, text):
        self.guide_info.setText(text)

    def _load(self, prefs):
        self._loading = True
        self._load_combos(prefs)
        self.clock.setChecked(prefs["show_clock"])
        self.autoplay.setChecked(prefs["autoplay_next"])
        self.autoplay_catchup.setChecked(prefs["autoplay_catchup"])
        self.play_last.setChecked(prefs["play_last_channel"])
        self.imdb.setChecked(prefs["imdb"])
        self.keep_awake.setChecked(prefs["record_keep_awake"])
        self.smooth.setChecked(prefs["smooth_motion"])
        self.vsr.setChecked(prefs["super_resolution"])
        self.external_live.setChecked(prefs["external_live"])
        i = self.external.findData(prefs["external_player"])
        self.external.setCurrentIndex(max(0, i))
        self._show_external()
        self.to_tray.setChecked(prefs["close_to_tray"])
        self.folder_label.setText(record_folder(prefs))
        self._loading = False

    def _external_changed(self):
        if self._loading:
            return
        key = self.external.currentData()
        self._set("external_player", key)
        if key and key != externals.CUSTOM:
            self._set("external_player_path", externals.find(key) or "")
        elif key == externals.CUSTOM and not self.prefs.get("external_player_path"):
            self._choose_player()
        self._show_external()

    def _choose_player(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose the player program", os.environ.get("ProgramFiles", ""),
                                              "Programs (*.exe);;All files (*)" if os.name == "nt" else "All files (*)")
        if path:
            self._set("external_player", externals.CUSTOM)
            self._set("external_player_path", os.path.normpath(path))
            self._loading = True
            self.external.setCurrentIndex(self.external.findData(externals.CUSTOM))
            self._loading = False
        self._show_external()

    def _show_external(self):
        key = self.prefs.get("external_player") or ""
        self.external_row.setVisible(bool(key))
        self.external_live.setVisible(bool(key))
        self.external_path.setText(self.prefs.get("external_player_path") or "No program chosen yet")

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Save recordings in", record_folder(self.prefs))
        if folder:
            self._set_folder(os.path.normpath(folder))

    def _set_folder(self, folder):
        self._set("record_folder", folder)
        self.folder_label.setText(record_folder(self.prefs))

    def _restore(self):
        self.prefs = dict(DEFAULTS)
        self._load(self.prefs)
        self.changed.emit(dict(self.prefs))

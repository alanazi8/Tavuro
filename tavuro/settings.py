import html
import os

from PySide6.QtCore import QRect, QSize, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QSizePolicy, QStackedWidget, QStyle, QStyleOptionButton, QStyleOptionFocusRect, QStylePainter,
    QVBoxLayout, QWidget,
)

from . import APP_VERSION, externals, i18n, icons, rtl
from .i18n import tr, trn
from .common import ACCENTS, DENSITIES, POSTER_SIZES, THEME, TEXT_SIZES, THEMES, open_repository
from .db import DEFAULT_PAST_DAYS, DEFAULT_UPDATE_DAYS, GUIDE_PAST_DAYS, PART_NAMES, PARTS, UPDATE_CHOICES

DEFAULTS = dict(
    language="", layout_direction="", theme="dark", accent="amber", text_scale=100, poster="medium",
    density="comfortable", player_side="right", tab_live=True, tab_guide=True, tab_movie=True, tab_series=True,
    hdr_output="auto", smooth_motion=False, picture_quality="standard", super_resolution=False, deinterlace=True,
    external_player="", external_player_path="", external_live=False,
    banner_secs=3, seek_step=10, show_clock=True, record_folder="", record_keep_awake=True, close_to_tray=False,
                autoplay_next=True, audio_lang="", subs_lang="", sub_scale=100, sub_offset=0, sub_bg="none",
                sub_bg_opacity=75, imdb=True,
    live_buffer=0, mark_earlier="ask",
    decoder="hardware", guide_past_days=DEFAULT_PAST_DAYS, autoplay_catchup=True, play_last_channel=True,
    update_live=DEFAULT_UPDATE_DAYS, update_guide=DEFAULT_UPDATE_DAYS, update_movie=DEFAULT_UPDATE_DAYS,
    update_series=DEFAULT_UPDATE_DAYS, app_update="daily",
)
OLD_TEXT_SIZES = {"85": 85, "100": 100, "115": 100, "130": 115, "150": 130}
BANNER_SECS = [0, 1, 2, 3, 5, 8, 12, 20]
SEEK_STEPS = [3, 5, 6, 7, 8, 9, 10, 15, 20, 25, 30]
LIVE_BUFFERS = [0, 2, 3, 5, 8, 10, 15, 20, 30, 45, 60]
MARK_EARLIER = [(tr("Ask about the episodes before it  (default)"), "ask"), (tr("Mark the episodes before it too"),
                                                                             "all"),
                (tr("Mark only that episode"), "one")]
SUB_SCALES = [75, 90, 100, 115, 130, 150, 175, 200]
SUB_OFFSETS = [-4, -2, 0, 3, 6, 10, 15, 20, 30]
SUB_BACKGROUNDS = [(tr("None  (default)"), "none"), (tr("Black box, white text"), "black"),
                   (tr("White box, black text"), "white")]
SUB_BG_OPACITIES = [25, 50, 75, 90, 100]
SUB_KEYS = ("sub_scale", "sub_offset", "sub_bg", "sub_bg_opacity")
RESTART_KEYS = ("language", "layout_direction")  # as rtl.would_change takes them
TAB_KEYS = ("tab_live", "tab_guide", "tab_movie", "tab_series")  # in their order at the top
# mpv matches these against the stream's tags, which use either ISO 639-1 or 639-2 codes.
LANGUAGES = [
    (tr("Arabic"), "ar,ara"), (tr("English"), "en,eng"), (tr("French"), "fr,fre,fra"), (tr("Spanish"), "es,spa"),
    (tr("German"), "de,ger,deu"), (tr("Italian"), "it,ita"), (tr("Portuguese"), "pt,por"), (tr("Turkish"), "tr,tur"),
    (tr("Persian"), "fa,per,fas"), (tr("Urdu"), "ur,urd"), (tr("Hindi"), "hi,hin"), (tr("Russian"), "ru,rus"),
    (tr("Dutch"), "nl,dut,nld"), (tr("Japanese"), "ja,jpn"), (tr("Korean"), "ko,kor"), (tr("Chinese"), "zh,chi,zho"),
]
SUBS_OFF = "off"


def load_prefs(settings):
    old = settings.value("prefs/text_size")   # up to 2.0.1, and in its backups: percent of a smaller 100%
    if old is not None:
        settings.setValue("prefs/text_scale", OLD_TEXT_SIZES.get(str(old), 100))
        settings.remove("prefs/text_size")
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
    if not any(prefs[k] for k in TAB_KEYS):  # Settings always leaves one
        prefs.update(dict.fromkeys(TAB_KEYS, True))
    return prefs


def default_record_folder():
    videos = QStandardPaths.writableLocation(QStandardPaths.MoviesLocation) or os.path.expanduser("~")
    return os.path.normpath(os.path.join(videos, "Tavuro Recordings"))


def record_folder(prefs):
    return prefs.get("record_folder") or default_record_folder()


def offset_label(n):
    if n == 0:
        return tr("Standard  (default)")
    return tr("{n}% higher", n=n) if n > 0 else tr("{n}% lower", n=-n)


def save_prefs(settings, prefs):
    for key, value in prefs.items():
        settings.setValue(f"prefs/{key}", value)


def _swatch(color):
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(color))
    return QIcon(pixmap)


PAGE_ICONS = {tr("Video"): "fullscreen", tr("Appearance"): "all", tr("Layout"): "guide", tr("Player"): "play",
              tr("Updates"): "refresh", tr("TV guide"): "recent", tr("Ratings"): "star",
              tr("Parental control"): "lock", tr("Recording"): "record", tr("Backup"): "folder"}
DEFAULT_MARK = "  " + tr("(default)")
PART_ICONS = {"live": "live", "guide": "guide", "movie": "movie", "series": "series"}


class SideTabs(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        self.nav = QListWidget(objectName="SettingsNav")
        self.nav.setFixedWidth(THEME.px(200))
        self.nav.setIconSize(QSize(THEME.px(18), THEME.px(18)))
        self.pages = QStackedWidget()
        self.nav.currentRowChanged.connect(self._show)
        self._unfilled = {}
        side = QWidget(objectName="SettingsSide")
        side.setAttribute(Qt.WA_StyledBackground)
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(0, 0, 0, 0)
        self.side.setSpacing(0)
        self.side.addWidget(self.nav, 1)
        row.addWidget(side)
        row.addWidget(self.pages, 1)

    def addTab(self, widget, label):
        title = QLabel(label, objectName="Title")
        title.setContentsMargins(16, 10, 16, 0)
        holder = QWidget(self)
        holder.hide()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(title)
        column.addWidget(widget)
        column.addStretch()
        # A page is laid out when it's first shown: all of them at once would slow down opening the window, and every
        # change of the theme or the text size.
        self._unfilled[self.pages.addWidget(QScrollArea(widgetResizable=True, frameShape=QScrollArea.NoFrame))] = holder
        QListWidgetItem(icons.icon(PAGE_ICONS.get(label, "settings")), label, self.nav)
        if self.nav.count() == 1:
            self.nav.setCurrentRow(0)

    def _show(self, i):
        if i in self._unfilled:
            holder = self._unfilled.pop(i)
            self.pages.widget(i).setWidget(holder)
            holder.show()
        self.pages.setCurrentIndex(i)

    def add_below(self, widget):
        """At the bottom of the side panel, under the names of the pages."""
        self.side.addWidget(widget, 0, Qt.AlignHCenter)
        self.side.addSpacing(THEME.px(6))

    def count(self):
        return self.nav.count()

    def show_page(self, label):
        for i in range(self.nav.count()):
            if self.nav.item(i).text() == label:
                self.nav.setCurrentRow(i)


class WrapCheckBox(QCheckBox):
    """Qt's own checkbox never wraps, so one long line pushed the whole page sideways."""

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
        return self.rect().contains(pos)

    def paintEvent(self, _event):
        p = QStylePainter(self)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        iw, ih, spacing = self._metrics()
        line = self.fontMetrics().height()
        box = QStyleOptionButton(opt)
        side = lambda r: QRect(self.width() - r.x() - r.width(), r.y(), r.width(), r.height()) if rtl.mirrored() else r
        box.rect = side(QRect(0, max(0, (line - ih) // 2) + 1, iw, ih))
        p.drawPrimitive(QStyle.PE_IndicatorCheckBox, box)
        text = side(QRect(iw + spacing, max(0, (ih - line) // 2) + 1, self.width() - iw - spacing, self.height()))
        p.drawItemText(text, Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, opt.palette, self.isEnabled(), self.text(),
                       QPalette.WindowText)
        if opt.state & QStyle.State_HasFocus:
            focus = QStyleOptionFocusRect()
            focus.initFrom(self)
            focus.rect = self.fontMetrics().boundingRect(text, Qt.TextWordWrap, self.text()).adjusted(-3, -1, 3, 1)
            p.drawPrimitive(QStyle.PE_FrameFocusRect, focus)


def hint(form, text, good_for=""):
    if good_for:
        text = (f'<span style="color:{THEME.accent_text.name()}">{html.escape(good_for)}</span><br>{html.escape(text)}')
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
    if isinstance(widget, WrapCheckBox):
        policy = widget.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Maximum)
        widget.setSizePolicy(policy)
    column.addWidget(widget)
    column.addWidget(label)
    column.addStretch(1)
    form.setWidget(row, QFormLayout.FieldRole, box)
    return label


class Choice(QComboBox):
    """The wheel scrolls the page: over a closed box it used to change the setting without a word."""

    def wheelEvent(self, event):
        event.ignore()


def page():
    w = QWidget()
    form = QFormLayout(w)
    form.setContentsMargins(16, 16, 16, 16)
    form.setVerticalSpacing(12)
    form.setHorizontalSpacing(18)
    return w, form


class PrefsDialog(QDialog):
    changed = Signal(dict)

    def __init__(self, prefs, parent=None):
        super().__init__(parent)
        self.prefs = dict(prefs)
        self._loading = False
        self.combos = {}

    def combo(self, form, label, key, items):
        box = Choice()
        box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(14)
        for item in items:
            text, value = i18n.shown(item[0]), item[1]
            if len(item) > 2:
                box.addItem(item[2], text, value)
            else:
                box.addItem(text, value)
        box.currentIndexChanged.connect(lambda _i, k=key, b=box: self._set(k, b.currentData()))
        form.addRow(label, box)
        self.combos[key] = box

    def subtitle_rows(self, form):
        self.combo(form, tr("Subtitle size"), "sub_scale",
                   [(f"{n}%" + (DEFAULT_MARK if n == 100 else ""), n) for n in SUB_SCALES])
        self.combo(form, tr("Subtitle position"), "sub_offset", [(offset_label(n), n) for n in SUB_OFFSETS])
        self.combo(form, tr("Subtitle background"), "sub_bg", SUB_BACKGROUNDS)
        self.combo(form, tr("Background opacity"), "sub_bg_opacity",
                   [(f"{n}%" + (DEFAULT_MARK if n == 75 else ""), n) for n in SUB_BG_OPACITIES])

    def _load_combos(self, prefs):
        for key, box in self.combos.items():
            i = box.findData(prefs[key])
            box.setCurrentIndex(max(0, i))
        self._update_enabled()

    def _update_enabled(self):
        if "sub_bg_opacity" in self.combos:
            self.combos["sub_bg_opacity"].setEnabled(self.prefs["sub_bg"] != "none")

    def _set(self, key, value):
        if self._loading or self.prefs.get(key) == value:
            return
        self.prefs[key] = value
        self._update_enabled()
        self.changed.emit(dict(self.prefs))


class SubtitleDialog(PrefsDialog):
    def __init__(self, prefs, parent=None):
        super().__init__(prefs, parent)
        self.setWindowTitle(tr("Subtitle settings"))
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        body, form = page()
        self.subtitle_rows(form)
        form.addRow(QLabel(tr("Changes show on the video right away. Subtitles that come with their own styling keep "
                              "their look."), objectName="Dim", wordWrap=True))
        layout.addWidget(body)
        buttons = QHBoxLayout()
        buttons.addWidget(QPushButton(tr("Restore defaults"), clicked=self._restore))
        buttons.addStretch()
        close = QPushButton(tr("Close"), clicked=self.accept)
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
    """What needs a restart (RESTART_KEYS) waits in `picked` until Apply, and closing drops it. Everything else applies
    as it's changed."""
    applyRequested = Signal()
    clearGuide = Signal()
    updateNow = Signal(str)
    checkVersion = Signal()
    setPin = Signal()
    removePin = Signal()
    backupRequested = Signal()
    restoreRequested = Signal()

    def __init__(self, prefs, parent=None):
        super().__init__(prefs, parent)
        self.picked = {k: prefs[k] for k in RESTART_KEYS}
        self.apply_button = QPushButton(tr("Apply"), objectName="Apply", clicked=self._apply)
        self.apply_button.setToolTip(tr("For the language and the layout direction, which need a restart. Everything "
                                        "else applies right away."))
        self.setWindowTitle(tr("Settings"))
        self.setMinimumSize(THEME.px(820), THEME.px(560))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        tabs = self.tabs = SideTabs()
        layout.addWidget(tabs)
        version = QPushButton(f"v{APP_VERSION}", objectName="Link", autoDefault=False, clicked=lambda: open_repository())
        version.setFocusPolicy(Qt.TabFocus)
        version.setCursor(Qt.PointingHandCursor)
        version.setToolTip(tr("Open Tavuro's page on GitHub"))
        tabs.add_below(version)
        combo = self.combo

        appearance, form = page()
        combo(form, tr("Language"), "language", [(tr("Same as the computer"), "")] + [
            (name, code) for code, name in i18n.LANGUAGES.items()])
        combo(form, tr("Layout direction"), "layout_direction", [
            (tr("Follow the language"), ""), (tr("Always left to right"), "ltr")])
        hint(form, tr("Arabic runs the screens from right to left. Always left to right keeps them as they are in "
                      "English, with "
                      "Arabic text. To see a change, press Apply: Tavuro has to restart."))
        combo(form, tr("Theme"), "theme", [(t["label"], k) for k, t in THEMES.items()])
        combo(form, tr("Accent color"), "accent", [(label, k, _swatch(color)) for k, (label, color) in ACCENTS.items()])
        combo(form, tr("Text size"), "text_scale", [(f"{n}%" + (DEFAULT_MARK if n == 100 else ""), n)
                                                   for n in TEXT_SIZES])
        tabs.addTab(appearance, tr("Appearance"))

        layout_page, form = page()
        combo(form, tr("Player position"), "player_side", [
            (tr("Left of the lists"), "right"), (tr("Right of the lists"), "left")] if rtl.mirrored() else [
            (tr("Right of the lists"), "right"), (tr("Left of the lists"), "left")])
        combo(form, tr("Poster size"), "poster", [(label, k) for k, (label, _size) in POSTER_SIZES.items()])
        combo(form, tr("Channel list"), "density", [(label, k) for k, label in DENSITIES.items()])
        self.tab_boxes = {}
        for key, label in zip(TAB_KEYS, (tr("Live TV"), tr("TV Guide"), tr("Movies"), tr("Series"))):
            box = WrapCheckBox(label)
            box.toggled.connect(lambda on, k=key: self._set(k, on))
            form.addRow("" if self.tab_boxes else tr("Tabs at the top"), box)
            self.tab_boxes[key] = box
        hint(form, tr("Uncheck what you don't use. Search still finds everything, in the hidden tabs too. One tab always "
                      "stays."))
        tabs.addTab(layout_page, tr("Layout"))

        player, form = page()
        combo(form, tr("Hide fullscreen info"), "banner_secs",
              [(tr("Instantly when the mouse stops") if n == 0 else trn("After {n} second", "After {n} seconds", n)
                + (DEFAULT_MARK if n == DEFAULTS["banner_secs"] else ""), n) for n in BANNER_SECS])
        combo(form, tr("← → skip by"), "seek_step",
              [(trn("{n} second", "{n} seconds", n) + (DEFAULT_MARK if n == DEFAULTS["seek_step"] else ""), n)
               for n in SEEK_STEPS])
        self.combos["seek_step"].setToolTip(tr("How far one press of the left or right arrow jumps in a movie, episode "
                                               "or catch-up program. Shift + arrow jumps a minute."))
        combo(form, tr("Live TV buffer"), "live_buffer",
              [(tr("Off: as close to live as the stream allows  (default)") if n == 0 else
                trn("{n} second behind live", "{n} seconds behind live", n), n)
               for n in LIVE_BUFFERS])
        self.combos["live_buffer"].setToolTip(tr("Plays live channels this far behind, so a slow or uneven connection "
                                                 "has time to catch up before the picture stops."))
        self.clock = WrapCheckBox(tr("Show date and time in fullscreen"))
        self.clock.toggled.connect(lambda on: self._set("show_clock", on))
        form.addRow("", self.clock)
        self.autoplay = WrapCheckBox(tr("Play the next episode automatically"))
        self.autoplay.toggled.connect(lambda on: self._set("autoplay_next", on))
        form.addRow("", self.autoplay)
        combo(form, tr("Marking an episode watched"), "mark_earlier", MARK_EARLIER)
        self.autoplay_catchup = WrapCheckBox(tr("Play the next catch-up program automatically"))
        self.autoplay_catchup.toggled.connect(lambda on: self._set("autoplay_catchup", on))
        form.addRow("", self.autoplay_catchup)
        self.play_last = WrapCheckBox(tr("Play the last channel when Tavuro starts"))
        self.play_last.toggled.connect(lambda on: self._set("play_last_channel", on))
        form.addRow("", self.play_last)
        combo(form, tr("Preferred audio"), "audio_lang", [(tr("Stream default"), "")] + LANGUAGES)
        combo(form, tr("Preferred subtitles"), "subs_lang",
              [(tr("Stream default"), ""), (tr("Off"), SUBS_OFF)] + LANGUAGES)
        self.subtitle_rows(form)
        combo(form, tr("Video decoding"), "decoder",
              [(tr("Hardware (graphics card)  (recommended)"), "hardware"), (tr("Software (processor)"), "software")])
        note = QLabel(tr("Live TV buffer plays live channels a few seconds behind, so a slow or uneven connection has "
                         "time to catch up before the picture stops, at a goal as much as anywhere. A channel takes "
                         "that much longer to start, and plays that far behind the live broadcast. A new buffer "
                         "applies "
                         "to the channel playing straight away. Movies, episodes and catch-up aren't affected.\n\n"
                         "Marking an episode watched (right-click it, or click its circle) can mark the episodes "
                         "before "
                         "it too, when you watched those somewhere else.\n\n"
                         "Subtitle position moves the subtitles up or down from their usual place. A background puts "
                         "a box behind the text (white text on black, or black text on white). Changes show on the "
                         "playing video right away; the Subtitles menu while watching has these too.\n\n"
                         "A track picked from the Audio or Subtitles menu while watching is kept "
                         "for the next episode or channel until the app is closed.\n\n"
                         "Hardware decoding uses the video decoder built into the graphics card: smooth 4K with "
                         "little CPU use. If a codec isn't supported it switches to software by itself. Choose "
                         "Software only if a stream shows green or broken frames. Right-click the video › "
                         "Playback info shows which one is in use."), objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(player, tr("Player"))

        video, form = page()
        combo(form, tr("HDR on HDR screens"), "hdr_output",
              [(tr("Automatic  (default)"), "auto"), (tr("Always send HDR"), "on"), (tr("Off: convert to normal"),
                                                                                     "off")])
        hint(form, tr("With Windows\u2019 \u201cUse HDR\u201d on, HDR films play as HDR. Off shows them at normal "
                      "brightness."), tr("Good for: HDR movies, on an HDR screen"))
        self.smooth = WrapCheckBox(tr("Smooth motion"))
        self.smooth.toggled.connect(lambda on: self._set("smooth_motion", on))
        form.addRow("", self.smooth)
        hint(form, tr("Blends frames to fit your screen\u2019s refresh rate, so 24 fps films and slow pans don\u2019t "
                      "judder. Turn it off if the picture stutters while a game or another program uses the graphics "
                      "card."), tr("Good for: movies and 50 fps sports, on a 60 Hz screen"))
        self.deinterlace = WrapCheckBox(tr("Remove comb lines (1080i channels)"))
        self.deinterlace.toggled.connect(lambda on: self._set("deinterlace", on))
        form.addRow("", self.deinterlace)
        hint(form, tr("Some channels, often sports, send half a picture at a time. This joins the halves, so fast "
                      "movement is smooth and has no thin lines. Other channels stay as they are."),
             tr("Good for: fast sports, like soccer and racing. Best left on"))
        combo(form, tr("Picture quality"), "picture_quality",
              [(tr("Standard  (default)"), "standard"), (tr("High: crisper scaling, less banding"), "high")])
        hint(form, tr("How the picture is resized to the window. High keeps detail crisper when a video is enlarged or "
                      "shrunk, and smooths the steps in skies and shadows. More work for the graphics card."),
             tr("High is good for: dark scenes and skies that show stripes of color"))
        self.vsr = WrapCheckBox(tr("NVIDIA RTX Video Super Resolution"))
        self.vsr.toggled.connect(lambda on: self._set("super_resolution", on))
        form.addRow("", self.vsr)
        hint(form, tr("Sharpens video smaller than your screen (1080p on a 4K screen). Needs an RTX card with RTX "
                      "Video "
                      "Enhancement on in the NVIDIA app, and hardware decoding."),
             tr("Good for: old shows and low-quality channels (SD and 720p)"))
        self.external = Choice()
        self.external.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.external.setMinimumContentsLength(14)
        self.external.addItem(tr("Tavuro  (built in, default)"), "")
        for key, path in externals.known().items():
            self.external.addItem(externals.PLAYERS[key][0], key)
        self.external.addItem(tr("Another program…"), externals.CUSTOM)
        self.external.currentIndexChanged.connect(self._external_changed)
        form.addRow(tr("Play movies and episodes in"), self.external)
        self.external_path = QLabel(objectName="Dim", wordWrap=True)
        choose = QPushButton(tr("Choose the program…"), clicked=self._choose_player)
        choose.setMinimumHeight(THEME.px(34))
        self.external_row = QWidget()
        row = QHBoxLayout(self.external_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.external_path, 1)
        row.addWidget(choose)
        form.addRow("", self.external_row)
        self.external_live = WrapCheckBox(tr("Live TV and catch-up too"))
        self.external_live.toggled.connect(lambda on: self._set("external_live", on))
        form.addRow("", self.external_live)
        hint(form, tr("Another player starts where you stopped, but doesn\u2019t report back: Continue watching "
                      "won\u2019t "
                      "follow what you watch there."))
        form.addRow(QLabel(tr("\u26a0  Windows only for now: HDR output, Super Resolution, MPC-HC and MPC-BE."),
                           objectName="Dim", wordWrap=True))
        tabs.addTab(video, tr("Video"))

        updates, form = page()
        self.update_times = {}
        form.addRow(QLabel(tr("New versions of Tavuro"), objectName="NowTitle"))
        combo(form, tr("Look for one"), "app_update", [
            (tr("Once a day  (default)"), "daily"), (tr("Once a week"), "weekly"), (tr("Never"), "never")])
        row = QHBoxLayout()
        self.version_status = QLabel(objectName="Dim", wordWrap=True)
        look = QPushButton("  " + tr("Check now"), clicked=lambda: self.checkVersion.emit())
        look.setIcon(icons.icon("download", selected_color=None))
        row.addWidget(self.version_status, 1)
        row.addWidget(look, 0, Qt.AlignTop)
        form.addRow("", row)
        hint(form, tr("Tavuro asks GitHub for its newest version and sends nothing about you. A small card tells you "
                      "when there is one, and nothing installs by itself."))
        form.addRow(QLabel(tr("Your playlists"), objectName="NowTitle"))
        intro = QLabel(tr("Each part of your playlists updates on its own, so a slow connection never has to download "
                          "everything at once. Choose how often each one updates by itself, or update it now."),
                       objectName="Dim", wordWrap=True)
        form.addRow(intro)
        for part in PARTS:
            combo(form, PART_NAMES[part], f"update_{part}", UPDATE_CHOICES)
            row = QHBoxLayout()
            when = self.update_times[part] = QLabel(objectName="Dim")
            now = QPushButton("  " + tr("Update now"), clicked=lambda _=False, p=part: self.updateNow.emit(p))
            now.setIcon(icons.icon(PART_ICONS[part], selected_color=None))
            row.addWidget(when, 1)
            row.addWidget(now)
            form.addRow("", row)
        everything = QPushButton("  " + tr("Update everything now"), clicked=lambda: self.updateNow.emit("all"))
        everything.setIcon(icons.icon("refresh", selected_color=None))
        form.addRow(everything)
        note = QLabel(tr("\"Every time the app opens\" updates that part at each start. \"Never\" leaves it to you: "
                         "the update button in the top bar (F5) updates what's on show, and its arrow has the other "
                         "parts and Update everything (Shift+F5). A new playlist always loads in full once.\n\n"
                         "For M3U playlists, channels, movies and series come in one file, so updating any of them "
                         "updates all three."), objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(updates, tr("Updates"))

        guide, form = page()
        combo(form, tr("Keep past programs"), "guide_past_days",
              [(trn("{n} day", "{n} days", n) + (DEFAULT_MARK if n == DEFAULT_PAST_DAYS else ""), n)
               for n in GUIDE_PAST_DAYS])
        self.guide_info = QLabel(objectName="Dim", wordWrap=True)
        form.addRow(self.guide_info)
        form.addRow(QPushButton(tr("Clear TV guide…"), clicked=lambda: self.clearGuide.emit()))
        note = QLabel(tr("Providers' guides usually reach only about a day back, so past programs build up here day "
                         "by day. After a longer break, catch-up channels on Xtream accounts are filled in from the "
                         "provider as far as it can; other channels keep a gap, and choosing more days keeps more from "
                         "now on rather than filling in the past.\n\n"
                         "With fewer days, older programs go at the next guide update. Clearing deletes everything "
                         "kept so far and reloads the current guide."), objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(guide, tr("TV guide"))

        ratings, form = page()
        self.imdb = WrapCheckBox(tr("Show IMDb ratings on movies and series"))
        self.imdb.toggled.connect(lambda on: self._set("imdb", on))
        form.addRow(self.imdb)
        # IMDb asks for its first two sentences word for word, so a translation keeps them in English too.
        note = QLabel(tr("Information courtesy of IMDb (https://www.imdb.com). Used with permission.\n\n"
                         "Ratings come from IMDb's free datasets, for personal and non-commercial use. The app "
                         "downloads about 240 MB once, in the background, then about 9 MB a week for new scores and "
                         "the title list once a month. Titles are matched by name and year, so some can't be found.\n\n"
                         "Movies and series get a yellow IMDb badge next to the provider's ★ rating, and the Movies "
                         "and Series sort buttons get \"Highest rated (IMDb)\"."), objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(ratings, tr("Ratings"))

        parental, form = page()
        self.pin_state = QLabel(wordWrap=True)
        form.addRow(self.pin_state)
        pin_buttons = QHBoxLayout()
        self.pin_button = QPushButton(tr("Set PIN…"), clicked=lambda: self.setPin.emit())
        self.pin_button.setIcon(icons.icon("lock", selected_color=None))
        self.remove_pin_button = QPushButton(tr("Remove PIN…"), clicked=lambda: self.removePin.emit())
        pin_buttons.addWidget(self.pin_button)
        pin_buttons.addWidget(self.remove_pin_button)
        pin_buttons.addStretch()
        form.addRow(pin_buttons)
        note = QLabel(tr("With a PIN set, right-click a category › Lock category. Locked categories show a lock and "
                         "need "
                         "the PIN to open; until it's entered, their channels, movies and series are left out of All, "
                         "Favorites, Recently watched, Continue watching, search and channel numbers. Once entered, "
                         "they stay open until Tavuro closes (right-click a category › Lock again now).\n\n"
                         "Only a salted hash of the PIN is stored. Removing the PIN unlocks every category."),
                      objectName="Dim", wordWrap=True)
        form.addRow(note)
        tabs.addTab(parental, tr("Parental control"))

        recording, form = page()
        self.folder_label = QLabel(wordWrap=True, objectName="NowTitle")
        folder_row = QHBoxLayout()
        change = QPushButton("  " + tr("Change folder…"), clicked=self._choose_folder)
        change.setIcon(icons.icon("folder", selected_color=None))
        reset = QPushButton(tr("Use the standard folder"), clicked=lambda: self._set_folder(""))
        for b in (change, reset):
            b.setMinimumHeight(THEME.px(36))
            folder_row.addWidget(b)
        folder_row.addStretch()
        form.addRow(tr("Save recordings in"), self.folder_label)
        form.addRow("", folder_row)
        self.keep_awake = WrapCheckBox(tr("Keep the computer awake while recordings are waiting or recording"))
        self.keep_awake.toggled.connect(lambda on: self._set("record_keep_awake", on))
        form.addRow("", self.keep_awake)
        self.to_tray = WrapCheckBox(tr("Closing the window keeps Tavuro running in the system tray"))
        self.to_tray.toggled.connect(lambda on: self._set("close_to_tray", on))
        form.addRow("", self.to_tray)
        form.addRow(QLabel(
            tr("Record a program from the TV guide, a channel's schedule or search (right-click › Record), or what "
               "you're watching (right-click the video). A program from the archive can be downloaded the same way. "
               "The Recordings button at the top lists them, to play, stop or delete.\n\n"
               "Tavuro has to be running for a recording to happen; minimized or in the tray is fine, and the "
               "screen may be off. With the first box ticked, the computer doesn't go to sleep by itself while "
               "something is waiting to record. Recordings start a minute early and run three minutes past the "
               "guide's end.\n\n"
               "A recording uses one of your provider's connections: with a one-connection account, watching another "
               "channel at the same time may not work."), objectName="Dim", wordWrap=True))
        tabs.addTab(recording, tr("Recording"))

        backup_page, form = page()
        form.addRow(QLabel(tr("Save your playlists, their logins and your own things to one file, to keep it safe or "
                              "to move Tavuro to another computer."), wordWrap=True))
        backup_buttons = QHBoxLayout()
        save = QPushButton("  " + tr("Back up to a file…"), clicked=lambda: self.backupRequested.emit())
        save.setIcon(icons.icon("folder", selected_color=None))
        load = QPushButton("  " + tr("Restore from a file…"), clicked=lambda: self.restoreRequested.emit())
        load.setIcon(icons.icon("refresh", selected_color=None))
        for b in (save, load):
            b.setMinimumHeight(THEME.px(38))
            backup_buttons.addWidget(b)
        backup_buttons.addStretch()
        form.addRow(backup_buttons)
        form.addRow(QLabel(
            tr("In the backup: your playlists with their addresses and logins, favorites, folders, hidden and locked "
               "categories and their order, resume points and Continue watching, recently watched channels, reminders, "
               "recent searches, and these settings (the parental PIN too).\n\n"
               "Not in it: channels, movies, series and the TV guide. They load again from your provider after a "
               "restore.\n\n"
               "Logins and addresses are encrypted with a password you choose; you need it to restore. Restoring adds "
               "the backup's playlists to the ones here (a playlist that's already here gets the backup's favorites "
               "and the like added to it), replaces these settings, and restarts Tavuro."),
            objectName="Dim", wordWrap=True))
        tabs.addTab(backup_page, tr("Backup"))

        buttons = QHBoxLayout()
        buttons.addWidget(QPushButton(tr("Restore defaults"), clicked=self._restore))
        buttons.addStretch()
        close = QPushButton(tr("Close"), clicked=self.accept)
        close.setDefault(True)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self._load(self.prefs)

    def _set(self, key, value):
        if key not in RESTART_KEYS:
            super()._set(key, value)
        elif not self._loading:
            self.picked[key] = value
            self._update_enabled()

    def _update_enabled(self):
        super()._update_enabled()
        self.apply_button.setEnabled(any(self.prefs[k] != v for k, v in self.picked.items())
                                     or rtl.would_change(*(self.picked[k] for k in RESTART_KEYS)))
        on = [k for k in TAB_KEYS if self.prefs[k]]
        for key, box in self.tab_boxes.items():
            box.setEnabled(on != [key])

    def _apply(self):
        self.prefs.update(self.picked)
        self._update_enabled()
        self.changed.emit(dict(self.prefs))
        self.applyRequested.emit()

    def set_pin_state(self, has_pin):
        self.pin_state.setText(tr("A PIN is set.") if has_pin else tr("No PIN is set: nothing is locked."))
        self.pin_button.setText(tr("Change PIN…") if has_pin else tr("Set PIN…"))
        self.remove_pin_button.setEnabled(has_pin)

    def set_version_status(self, text):
        self.version_status.setText(i18n.shown(text))

    def set_update_times(self, times):
        for part, label in self.update_times.items():
            label.setText(tr("Last updated: {time}", time=times.get(part, "–")))

    def set_guide_info(self, text):
        self.guide_info.setText(text)

    def _load(self, prefs):
        self._loading = True
        self._load_combos(prefs)
        for key, box in self.tab_boxes.items():
            box.setChecked(prefs[key])
        self.clock.setChecked(prefs["show_clock"])
        self.autoplay.setChecked(prefs["autoplay_next"])
        self.autoplay_catchup.setChecked(prefs["autoplay_catchup"])
        self.play_last.setChecked(prefs["play_last_channel"])
        self.imdb.setChecked(prefs["imdb"])
        self.keep_awake.setChecked(prefs["record_keep_awake"])
        self.smooth.setChecked(prefs["smooth_motion"])
        self.vsr.setChecked(prefs["super_resolution"])
        self.deinterlace.setChecked(prefs["deinterlace"])
        self.external_live.setChecked(prefs["external_live"])
        i = self.external.findData(prefs["external_player"])
        self.external.setCurrentIndex(max(0, i))
        self._show_external()
        self.to_tray.setChecked(prefs["close_to_tray"])
        self.folder_label.setText(i18n.shown(record_folder(prefs)))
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
                                              tr("Programs (*.exe);;All files (*)") if os.name == "nt"
                                              else tr("All files (*)"))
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
        self.external_path.setText(i18n.shown(self.prefs.get("external_player_path")) or tr("No program chosen yet"))

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Save recordings in"), record_folder(self.prefs))
        if folder:
            self._set_folder(os.path.normpath(folder))

    def _set_folder(self, folder):
        self._set("record_folder", folder)
        self.folder_label.setText(i18n.shown(record_folder(self.prefs)))

    def _restore(self):
        self.prefs = {**DEFAULTS, **{k: self.prefs[k] for k in RESTART_KEYS}}
        self.picked = {k: DEFAULTS[k] for k in RESTART_KEYS}
        self._load({**self.prefs, **self.picked})
        self.changed.emit(dict(self.prefs))

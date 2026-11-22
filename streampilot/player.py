"""Video surface: libmpv (FFmpeg + GPU decoding) embedded in a native Qt widget.

Live-TV hardening: generous demuxer cache, FFmpeg auto-reconnect, a stall
watchdog and automatic retry with backoff when a stream drops. Movies and
episodes (VOD) end normally at EOF and reconnect from the last position.
"""
import ctypes
import os
import queue
import re
import threading
import time
from functools import partial

import mpv
from PySide6.QtCore import QCoreApplication, QEventLoop, QLocale, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QImage
from PySide6.QtWidgets import QWidget

from .banner import VOLUME_MAX
from .system import MACOS, MPV_FONT, MPV_GPU_API, MPV_VO

# How the picture reaches the screen. Windows and Linux hand mpv a native window to draw into (wid). macOS mpv
# no longer embeds into another app's window, so there mpv renders each frame through its render API into a Qt
# OpenGL widget. That path only has mpv's older "gpu" renderer (its "gpu-next" needs Vulkan, which the render API
# doesn't offer), which can't show Dolby Vision profile 5: such a title moves to mpv's own window (see
# VideoView._hand_off_dolby_vision). docs/MACOS-DOLBY-VISION.md has the background and the option left to try.
if MACOS:
    from PySide6.QtOpenGLWidgets import QOpenGLWidget as _Surface
else:
    _Surface = QWidget
_GL_LIB = None


def _gl_proc_address(_ctx, name):
    """OpenGL function addresses for mpv's renderer, from macOS's OpenGL framework."""
    global _GL_LIB
    if _GL_LIB is None:
        _GL_LIB = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
    try:
        return ctypes.cast(getattr(_GL_LIB, name.decode()), ctypes.c_void_p).value
    except AttributeError:
        return None

STREAM_SCHEMES = ("http://", "https://")  # anything else from a playlist never reaches mpv
ALLOWED_PROTOCOLS = "protocol_whitelist=[http,https,tcp,tls,crypto,data]"
LANG_CODE_RE = re.compile(r"[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{1,8})*")


def safe_lang(code):
    """A track's language as the stream states it, kept only when it looks like a language code ('en', 'eng',
    'pt-BR'). The value goes into mpv's options, so anything else a stream claims (commas, '=') is dropped."""
    code = (code or "").strip()
    return code if LANG_CODE_RE.fullmatch(code) else ""

MPV_OPTIONS = dict(
    # Nothing on disk changes how the player behaves.
    config="no",
    load_scripts="no",
    vo=MPV_VO,
    gpu_api=MPV_GPU_API,
    hwdec="auto-safe",
    idle="yes",
    force_window="yes",
    keep_open="no",
    # Buffering tuned for live IPTV: start fast, then keep a deep cushion.
    cache="yes",
    cache_pause_initial="no",
    cache_pause_wait=1.5,
    demuxer_max_bytes="96MiB",
    demuxer_max_back_bytes="16MiB",
    demuxer_readahead_secs=20,
    demuxer_lavf_analyzeduration=1.5,
    network_timeout=20,
    stream_lavf_o="reconnect=1,reconnect_streamed=1,reconnect_on_network_error=1,reconnect_delay_max=4,"
                  + ALLOWED_PROTOCOLS,
    demuxer_lavf_o=ALLOWED_PROTOCOLS,
    hls_bitrate="max",
    ytdl="no",
    # The app owns all input; mpv only forwards keys/mouse to us.
    osc="no",
    input_default_bindings="no",
    input_vo_keyboard="yes",
    # Mouse input reaches the Qt widget, not mpv; VideoView handles it (and hides the cursor).
    input_cursor="no",
    cursor_autohide="no",
    audio_display="no",
    sub_auto="no",
    sub_font=MPV_FONT,
    sub_border_size=2.5,
    volume_max=VOLUME_MAX,  # above 100% mpv amplifies
    osd_font=MPV_FONT,
    osd_font_size=36,
    osd_border_size=2,
    osd_margin_x=48,
    osd_margin_y=40,
)
# Settings › Video decoding. "auto-safe" uses the graphics card's decoder (D3D11VA/NVDEC) and falls back to
# software for codecs it can't handle.
HWDEC = {"hardware": "auto-safe", "software": "no"}
# Per-file options for movies/episodes: keep more behind the playhead for seeking back.
VOD_FILE_OPTIONS = dict(demuxer_max_back_bytes="64MiB")

FORWARDED_KEYS = [
    "UP", "DOWN", "LEFT", "RIGHT", "PGUP", "PGDWN", "HOME", "ENTER", "KP_ENTER", "ESC", "BS",
    "SPACE", "F1", "F11", "f", "g", "w", "m", "l", "i", "a", "s", "+", "-", "=", "Ctrl+d",
    *"0123456789",
]
KEY_ALIASES = {"KP_ENTER": "ENTER", "F11": "f", "=": "+"}

CODEC_NAMES = {
    "aac": "AAC", "ac3": "AC3", "eac3": "E-AC3", "dts": "DTS", "truehd": "TrueHD", "mp3": "MP3", "mp2": "MP2",
    "opus": "Opus", "vorbis": "Vorbis", "flac": "FLAC", "subrip": "SRT", "ass": "ASS", "ssa": "SSA",
    "webvtt": "WebVTT", "mov_text": "Text", "hdmv_pgs_subtitle": "PGS", "dvd_subtitle": "VobSub",
    "dvb_subtitle": "DVB", "dvb_teletext": "Teletext", "eia_608": "CC",
}
CHANNEL_NAMES = {1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}

CURSOR_HIDE_MS = 2000
SPEED_SAMPLE_MS = 2000  # after the first picture, while the cache is still filling
MAX_RETRY_DELAY_MS = 10_000
STALL_TIMEOUT_MS = 12_000
POSITION_POLL_MS = 500
MAX_REOPENS = 4  # catch-up: tries before giving up on a stream that keeps failing


def language_name(code):
    """'ara' / 'ar' -> 'Arabic'; unknown codes come back upper-cased, missing ones as ''."""
    code = (code or "").strip()
    if not code or code.lower() in ("und", "unk", "mis", "zxx"):
        return ""
    language = QLocale.codeToLanguage(code.split("-")[0].split("_")[0])
    if language in (QLocale.AnyLanguage, QLocale.C):
        return code.upper()
    return QLocale.languageToString(language)


def track_name(track):
    """Short name for a track: its language, else its title, else 'Track N'."""
    return language_name(track.get("lang")) or track.get("title") or f"Track {track['id']}"


def track_label(track):
    """Menu text, e.g. 'Arabic · AC3 5.1', 'English (SDH) · SRT · Forced'."""
    name = track_name(track)
    title = track.get("title") or ""
    if title and title.lower() not in name.lower():
        language = language_name(track.get("lang"))
        # "Arabic dub" already says Arabic; "SDH" alone becomes "English (SDH)".
        name = f"{language} ({title})" if language and language.lower() not in title.lower() else title
    codec = CODEC_NAMES.get(track.get("codec") or "", (track.get("codec") or "").upper())
    if track["type"] == "audio":
        channels = CHANNEL_NAMES.get(track.get("channels") or 0, "")
        codec = " ".join(x for x in (codec, channels) if x)
    parts = [name, codec]
    if track.get("forced"):
        parts.append("Forced")
    if track.get("external"):
        parts.append("External")
    return "  ·  ".join(p for p in parts if p)


# What the subtitle background changes (put back to mpv's own values for "no background").
SUB_STYLE_KEYS = ("sub-border-style", "sub-outline-color", "sub-outline-size", "sub-shadow-offset", "sub-color")
SUB_BOX_PADDING = 8  # in mpv's subtitle units (scaled with the picture)
# mpv's own subtitle look with MPV_OPTIONS, for when its current values haven't been reported yet (macOS)
SUB_STYLE_DEFAULTS = {"sub-border-style": "outline-and-shadow", "sub-outline-color": "#000000",
                      "sub-outline-size": 2.5, "sub-shadow-offset": 0, "sub-color": "#FFFFFF"}


class _MacMpv:
    """macOS: libmpv on a thread of its own, so the GUI thread never waits for it. Used for the Dolby Vision
    player, which shows in mpv's own window.

    mpv's own macOS window (its Vulkan output, which handles HDR and Dolby Vision the way Windows does) has to run
    steps on the application's main thread, for example when a video starts. A main thread sitting in a libmpv call
    at that moment waits for ever (the app hangs). So every call is handed to a worker thread and returns at once,
    and what VideoView reads is the latest value mpv reported (observed properties). Calls keep their order; one
    that fails (nothing loaded yet, ...) is dropped, as VideoView ignores those anyway."""
    CACHED = ("pause", "volume", "mute", "time-pos", "duration", "osd-dimensions", "demuxer-cache-state",
              "demuxer-cache-duration", "video-params", "audio-params", "container-fps", "estimated-vf-fps",
              "hwdec-current", "video-format", *SUB_STYLE_KEYS)

    def __init__(self, register, **options):
        self._calls = queue.Queue()
        self._values = {}
        self._thread = threading.Thread(target=self._run, args=(register, options), name="mpv-macos", daemon=True)
        self._thread.start()

    def _run(self, register, options):
        player = mpv.MPV(**options)
        for name in self.CACHED:
            player.observe_property(name, self._observed)
        register(player)  # key bindings, event callbacks, observed properties: VideoView's own
        while (call := self._calls.get()) is not None:
            try:
                call(player)
            except Exception:
                pass
        player.terminate()

    def _observed(self, name, value):
        self._values[name] = value

    # What VideoView uses of mpv.MPV
    def command(self, *args):
        self._calls.put(lambda p: p.command(*args))

    def loadfile(self, url, **options):
        self._calls.put(lambda p: p.loadfile(url, **options))

    def seek(self, *args):
        self._calls.put(lambda p: p.seek(*args))

    def __getitem__(self, name):
        return self._values.get(name)

    def __setitem__(self, name, value):
        self._values[name] = value  # read back at once (toggle_pause), before mpv confirms it
        self._calls.put(lambda p: p.__setitem__(name, value))

    def __getattr__(self, attr):  # time_pos, duration, ...: the latest value mpv reported
        if attr.startswith("_"):
            raise AttributeError(attr)
        return self._values.get(attr.replace("_", "-"))

    def __setattr__(self, attr, value):
        if attr.startswith("_"):
            object.__setattr__(self, attr, value)
        else:
            self[attr.replace("_", "-")] = value

    def terminate(self):
        """Stop mpv, keeping the main thread's events running: closing its video output needs them too."""
        self._calls.put(None)
        deadline = time.monotonic() + 5
        while self._thread.is_alive() and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.AllEvents, 50)
            self._thread.join(0.02)


class VideoView(_Surface):
    keyPressed = Signal(str)
    status = Signal(str)
    finished = Signal()                 # a movie/episode reached its end
    failed = Signal()                   # catch-up: the stream kept failing, so playback stopped
    position = Signal(float, float)     # VOD time-pos, duration (seconds)
    streamInfo = Signal(dict)           # w, h, fps, channels of the playing stream
    tracksChanged = Signal()            # audio/subtitle tracks appeared or the selection changed
    osdResized = Signal()
    started = Signal(dict)              # a new stream is showing: start-up timings, download speed, decoder
    volumeChanged = Signal(int, bool)   # volume (0-200), muted
    _ended = Signal(int)
    _loaded = Signal(float)
    _restarted = Signal(float)
    _stalled = Signal(bool)
    _params = Signal()
    _tracks = Signal(object)
    _volume = Signal()
    handedBack = Signal()               # macOS: the Dolby Vision window was closed before the end
    _frame = Signal()                   # macOS: mpv has a new frame to draw
    _dv_shutdown = Signal()             # macOS: the Dolby Vision window's player stopped, or Q was pressed
    _dv_ended = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        if not MACOS:
            self.setAttribute(Qt.WA_DontCreateNativeAncestors)
            self.setAttribute(Qt.WA_NativeWindow)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setStyleSheet("background: #000;")
        self.setMinimumSize(320, 180)
        self.setMouseTracking(True)
        self._last_press, self._last_press_pos = 0.0, QPointF()
        self._cursor_timer = QTimer(self, singleShot=True, interval=CURSOR_HIDE_MS, timeout=self._hide_cursor)

        self._url = None
        self._user_agent = ""
        self._live = True
        self._last_pos = 0.0
        self._window = 0.0     # catch-up: seconds this URL covers; the stream's own duration can be far off
        self._reopen = None    # catch-up: called with the position to reconnect, as the URL has to be rebuilt
        self._retries = 0
        self._info = {}
        self._tracks_list = []
        self._overlay_buffers = {}
        # Track choice. Preferred languages come from the settings; picking a track
        # in a menu carries its language over to the next episode/channel this session.
        self.preferred_audio, self.preferred_subs = "", ""
        self._session_audio = self._session_subs = None   # language code, or "" for subtitles off
        self._sub_offset = 0   # % of the picture height the viewer moved subtitles up (negative: down)
        self._sub_lift = 0.0   # fraction of the picture covered by the fullscreen banner
        self._sub_style_defaults = None
        self._chosen = {}                                  # aid/sid picked for the current URL
        self._retry_timer = QTimer(self, singleShot=True, timeout=self._reload)
        self._stall_timer = QTimer(self, singleShot=True, interval=STALL_TIMEOUT_MS, timeout=self._on_stall_timeout)
        self._pos_timer = QTimer(self, interval=POSITION_POLL_MS, timeout=self._poll_position)
        # container-fps is missing on some streams; the decoder's estimate needs a moment.
        self._fps_timer = QTimer(self, singleShot=True, interval=1500, timeout=self._read_stream_info)
        # Start-up timing for the status bar and Playback info.
        self._load_t0 = self._opened_t = None
        self._timing = {}
        self._speed_timer = QTimer(self, singleShot=True, interval=SPEED_SAMPLE_MS, timeout=self._report_start)

        # mpv callbacks arrive on its event thread; re-emit to the GUI thread.
        self._ended.connect(self._on_end_file)
        self._loaded.connect(self._on_file_loaded)
        self._restarted.connect(self._on_restart)
        self._stalled.connect(self._on_stalled)
        self._params.connect(self._read_stream_info)
        self._tracks.connect(self._on_tracks)
        self._volume.connect(lambda: self.volumeChanged.emit(self.volume, self.muted))

        self._render = None          # macOS: mpv's OpenGL render context, made once the widget has a GL context
        self._pending_load = False   # macOS: a file to open once that exists
        self._dv = None              # macOS: the Dolby Vision player in mpv's own window, while it's open
        self._dv_eof = False
        self._dv_shutdown.connect(self._on_dv_shutdown)
        self._dv_ended.connect(lambda reason: setattr(self, "_dv_eof", reason == mpv.MpvEventEndFile.EOF))
        options = dict(MPV_OPTIONS)
        if os.environ.get("STREAMPILOT_MPV_LOG"):  # troubleshooting: mpv's own log, e.g. to see which renderer runs
            options.update(log_file=os.environ["STREAMPILOT_MPV_LOG"], msg_level="all=v")
        if MACOS:
            options.pop("gpu_api", None)
            self._mpv = mpv.MPV(**dict(options, vo="libmpv"))
            self._frame.connect(self.update)
        else:
            self._mpv = mpv.MPV(wid=str(int(self.winId())), **options)
        self._register(self._mpv)

    def _register(self, player):
        """Key bindings, events and watched properties (on macOS this runs on mpv's own thread)."""
        for key in FORWARDED_KEYS:
            player.register_key_binding(key, partial(self._on_mpv_key, KEY_ALIASES.get(key, key)))
        player.event_callback("end-file")(lambda ev: self._ended.emit(ev.data.reason))
        player.event_callback("file-loaded")(lambda ev: self._loaded.emit(time.monotonic()))
        player.event_callback("playback-restart")(lambda ev: self._restarted.emit(time.monotonic()))
        player.observe_property("paused-for-cache", lambda _n, v: self._stalled.emit(bool(v)))
        for prop in ("video-params", "container-fps", "audio-params"):
            player.observe_property(prop, lambda _n, _v: self._params.emit())
        player.observe_property("osd-dimensions", lambda _n, _v: self.osdResized.emit())
        player.observe_property("track-list", lambda _n, v: self._tracks.emit(v or []))
        for prop in ("volume", "mute"):
            player.observe_property(prop, lambda _n, _v: self._volume.emit())

    # Public API
    def play(self, url, user_agent="", live=True, start=0.0, window=0.0, reopen=None, retries=0):
        if not url.lower().startswith(STREAM_SCHEMES):
            self.stop()
            self.status.emit("Blocked: this stream's address isn't http or https")
            return
        self._close_dolby_vision()
        self._url, self._user_agent, self._live = url, user_agent, live
        self._last_pos = float(start or 0)
        self._window, self._reopen, self._retries = window, reopen, retries
        self._chosen = {}
        self._retry_timer.stop()
        self._stall_timer.stop()
        self._set_info({})
        self._timing = {}
        self._speed_timer.stop()
        self._load()
        self._load_t0, self._opened_t = time.monotonic(), None
        self._pos_timer.stop()  # restarts with the first picture: until then mpv may still report the old stream

    def stop(self):
        self._close_dolby_vision()
        self._url = None
        self._retry_timer.stop()
        self._stall_timer.stop()
        self._pos_timer.stop()
        self._mpv.command("stop")
        self._set_info({})

    @property
    def is_live(self):
        return self._live

    @property
    def stream_info(self):
        return dict(self._info)

    def tracks(self, kind):
        """'audio' or 'sub' tracks of the current stream: dicts with id, lang, title, codec, selected..."""
        return [t for t in self._tracks_list if t["type"] == kind]

    def current_track(self, kind):
        return next((t for t in self.tracks(kind) if t["selected"]), None)

    def select_track(self, kind, track_id):
        """Switch audio ('audio') or subtitles ('sub', None = off) and remember the language."""
        prop = "aid" if kind == "audio" else "sid"
        value = track_id if track_id is not None else "no"
        try:
            self._mpv[prop] = value
        except (SystemError, TypeError):
            return
        self._chosen[prop] = value
        track = next((t for t in self.tracks(kind) if t["id"] == track_id), None)
        lang = safe_lang(track.get("lang")) if track else ""
        if kind == "audio":
            if lang:
                self._session_audio = lang
        else:
            self._session_subs = lang if track else ""

    def lift_subtitles(self, fraction):
        """Raise subtitles above the bottom `fraction` of the picture (the banner), 0 to put them back."""
        self._sub_lift = fraction
        self._apply_sub_pos()

    def set_sub_offset(self, percent):
        """The viewer's subtitle height: % of the picture above (positive) or below (negative) the usual place."""
        self._sub_offset = percent
        self._apply_sub_pos()

    def set_sub_background(self, style, opacity):
        """style: 'none' (mpv's usual outlined text), 'black' (white text on a black box) or 'white' (black text on
        a white box); opacity: the box's, in %. Styled (ASS) subtitles keep their own look."""
        if self._sub_style_defaults is None:  # mpv's own look, to go back to
            try:
                current = {k: self._mpv[k] for k in SUB_STYLE_KEYS}
            except (AttributeError, SystemError):
                return
            # macOS reads reported values, which may not have arrived yet: mpv's defaults stand in
            self._sub_style_defaults = {k: SUB_STYLE_DEFAULTS[k] if v is None else v for k, v in current.items()}
        values = dict(self._sub_style_defaults)
        if style in ("black", "white"):
            # An opaque box is drawn in the outline color, the outline size being its padding (no text outline).
            shade = 0 if style == "black" else 1
            values["sub-border-style"] = "opaque-box"
            values["sub-outline-color"] = f"{shade}/{shade}/{shade}/{max(0, min(100, opacity)) / 100:.2f}"
            values["sub-outline-size"] = SUB_BOX_PADDING
            values["sub-shadow-offset"] = 0
            values["sub-color"] = "#FFFFFFFF" if style == "black" else "#FF000000"
        try:
            for key, value in values.items():
                self._mpv[key] = value
        except (AttributeError, SystemError):
            pass

    def _apply_sub_pos(self):
        # mpv's sub-pos: 100 is the usual place, lower numbers are higher up, up to 150 below it.
        lift = 100 * self._sub_lift
        pos = 100 - (max(self._sub_offset, lift) if lift else self._sub_offset)
        try:
            self._mpv["sub-pos"] = max(0, min(150, int(round(pos))))
        except SystemError:
            pass

    def set_decoder(self, mode):
        """'hardware' or 'software'; mpv switches the running stream over too."""
        self._mpv["hwdec"] = HWDEC.get(mode, HWDEC["hardware"])

    def decoder_text(self):
        try:
            current = self._mpv.hwdec_current
        except (AttributeError, SystemError):
            current = None
        if not current or current == "no":
            return "Software (processor)"
        return f"Hardware (graphics card, {current.replace('-copy', '').upper()})"

    def download_speed(self):
        """Recent input rate in MB/s, or None when unknown."""
        try:
            rate = (self._mpv.demuxer_cache_state or {}).get("raw-input-rate")
        except (AttributeError, SystemError):
            return None
        return rate / 1e6 if rate is not None else None

    def playback_info(self):
        """Lines for right-click › Playback info."""
        lines = [f"Decoding: {self.decoder_text()}"]
        try:
            codec = (self._mpv.video_format or "").upper()
            buffered = self._mpv.demuxer_cache_duration
        except (AttributeError, SystemError):
            codec, buffered = "", None
        info = self._info
        video = " ".join(x for x in (codec, f"{info['w']}×{info['h']}" if info.get("h") else "",
                                     f"{info['fps']:.3g} fps" if info.get("fps") else "") if x)
        if video:
            lines.append(f"Video: {video}")
        speed = self.download_speed()
        parts = [f"{speed:.1f} MB/s now" if speed is not None else "",
                 f"{buffered:.0f} s buffered" if buffered is not None else ""]
        if any(parts):
            lines.append("Download: " + " · ".join(x for x in parts if x))
        t = self._timing
        if t.get("first"):
            lines.append(f"Started in {t['first']:.1f} s (the server took {t['opened']:.1f} s to open it)")
        return lines

    def set_sub_scale(self, scale):
        self._mpv["sub-scale"] = float(scale)

    def osd(self, text, duration_ms=4000):
        self._mpv.command("show-text", text, str(duration_ms))

    def time_pos(self):
        return self._mpv.time_pos or 0.0

    def duration(self):
        return self._mpv.duration or 0.0

    def seek(self, seconds, absolute=False):
        if self._url and not self._live:
            try:
                self._mpv.seek(seconds, "absolute" if absolute else "relative", "keyframes")
            except SystemError:  # nothing seekable loaded yet
                pass

    @property
    def volume(self):
        return int(self._mpv.volume or 0)

    @volume.setter
    def volume(self, value):
        self._mpv.volume = max(0, min(VOLUME_MAX, int(value)))

    @property
    def muted(self):
        return bool(self._mpv.mute)

    def buffered(self, pos):
        """True when this position is in memory, so jumping to it needs nothing from the server."""
        try:
            ranges = (self._mpv.demuxer_cache_state or {}).get("seekable-ranges") or []
        except (AttributeError, SystemError):
            return False
        return any(r["start"] <= pos <= r["end"] for r in ranges)

    def set_mute(self, on):
        self._mpv.mute = bool(on)

    def toggle_mute(self):
        self._mpv.mute = not self._mpv.mute
        return self._mpv.mute

    def toggle_pause(self):
        self._mpv.pause = not self._mpv.pause
        return self._mpv.pause

    @property
    def paused(self):
        return bool(self._mpv.pause)

    def osd_size(self):
        dims = self._mpv.osd_dimensions or {}
        return int(dims.get("w") or self.width()), int(dims.get("h") or self.height())

    def mouse_pos(self):
        """Pointer position in OSD pixels (the overlay coordinate space)."""
        pos = self.mapFromGlobal(QCursor.pos())
        dpr = self.devicePixelRatioF()
        return int(pos.x() * dpr), int(pos.y() * dpr)

    def set_overlay(self, overlay_id, image, x, y):
        """Show a premultiplied-ARGB QImage on top of the video at OSD pixel (x, y)."""
        image = image.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        bits = image.constBits()
        buf = (ctypes.c_char * image.sizeInBytes()).from_buffer_copy(bits)
        self._mpv.command("overlay-add", overlay_id, int(x), int(y), f"&{ctypes.addressof(buf)}", 0,
                          "bgra", image.width(), image.height(), image.bytesPerLine())
        self._overlay_buffers[overlay_id] = buf  # keep alive while mpv may reference it

    def remove_overlay(self, overlay_id):
        if self._overlay_buffers.pop(overlay_id, None) is not None:
            self._mpv.command("overlay-remove", overlay_id)

    def shutdown(self):
        self._retry_timer.stop()
        self._stall_timer.stop()
        self._pos_timer.stop()
        self._fps_timer.stop()
        self._close_dolby_vision()
        self._free_render()
        self._mpv.terminate()

    # macOS drawing (QOpenGLWidget); never called on Windows and Linux, where mpv draws into the window itself
    def initializeGL(self):
        self._free_render()
        self._gl_proc = mpv.MpvGlGetProcAddressFn(_gl_proc_address)  # kept: mpv calls it later
        self._render = mpv.MpvRenderContext(self._mpv, "opengl",
                                            opengl_init_params={"get_proc_address": self._gl_proc})
        self._render.update_cb = self._frame.emit  # from mpv's thread: the signal hands it to the GUI thread
        self.context().aboutToBeDestroyed.connect(self._free_render)
        if self._pending_load:
            self._pending_load = False
            self._load()

    def paintGL(self):
        if self._render is None:
            return
        dpr = self.devicePixelRatioF()
        self._render.render(flip_y=True, opengl_fbo={"w": round(self.width() * dpr), "h": round(self.height() * dpr),
                                                     "fbo": self.defaultFramebufferObject()})

    def _free_render(self):
        if self._render is None:
            return
        self.makeCurrent()
        self._render.update_cb = None
        self._render.free()
        self._render = None
        self.doneCurrent()

    # macOS: Dolby Vision profile 5 in mpv's own window
    def _hand_off_dolby_vision(self):
        """The in-app picture (OpenGL) can't convert Dolby Vision's colors, so the title continues in mpv's own
        window, which can (gpu-next on Vulkan): fullscreen, from where it is, with mpv's own controls. Closing that
        window comes back here (handedBack), with the position kept for resuming."""
        start = self._mpv.time_pos or self._last_pos
        self._mpv.command("stop")
        self._pos_timer.stop()
        self._stall_timer.stop()
        self._retry_timer.stop()
        options = dict(MPV_OPTIONS)
        options.pop("gpu_api", None)
        options.update(
            vo="gpu-next", gpu_context="macvk", fullscreen="yes", idle="no", force_window="yes",
            osc="yes", input_default_bindings="yes", input_cursor="yes", cursor_autohide=1000,
            user_agent=self._user_agent or "Mozilla/5.0", title="StreamPilot · Dolby Vision",
        )
        if not self._live:
            options["start"] = f"{start:.1f}"
        self._dv_eof = False
        url, file_options = self._url, self._track_options()

        def register(player):
            player.event_callback("end-file")(lambda ev: self._dv_ended.emit(ev.data.reason))
            player.event_callback("shutdown")(lambda _ev: self._dv_shutdown.emit())
            # mpv's own Q (quit) doesn't close a libmpv window, so Q comes back here like closing the window does.
            for key in ("q", "Q"):
                player.register_key_binding(key, lambda state, *_: state[:1] == "d" and self._dv_shutdown.emit())

        self._dv = _MacMpv(register, **options)
        self._dv.loadfile(url, **(file_options if self._live else dict(VOD_FILE_OPTIONS, **file_options)))
        if not self._live:
            self._pos_timer.start()  # follows the Dolby Vision player, so resuming stays right
        self.status.emit("Dolby Vision: playing in mpv's window (Q or closing it comes back here)")

    def _close_dolby_vision(self):
        if self._dv is not None:
            dv, self._dv = self._dv, None
            dv.terminate()

    def _on_dv_shutdown(self):
        if self._dv is None:  # closed by the app itself (another title, quitting)
            return
        pos, duration = self._dv.time_pos, self._dv.duration
        self._close_dolby_vision()
        self._pos_timer.stop()
        if pos is not None:
            self._last_pos = pos
            self.position.emit(pos, duration or 0.0)
        self._url = None
        if self._dv_eof:
            self.finished.emit()  # the end of the episode: autoplay goes on as usual
        else:
            self.handedBack.emit()

    # Internals
    def _track_options(self):
        """Per-file track selection: a reconnect keeps the picked tracks, a new file follows the languages."""
        audio = ",".join(x for x in (safe_lang(self._session_audio), safe_lang(self.preferred_audio)) if x)
        subs = self._session_subs if self._session_subs is not None else self.preferred_subs
        # The "Off" preference means no language; a picked language this session wins over it.
        subs = "" if subs == "off" else safe_lang(subs)
        # python-mpv joins per-file options as "k=v,k=v" without escaping, so each list value is bracket-quoted:
        # its commas then separate languages instead of starting another option.
        options = {"alang": f"[{audio}]" if audio else "", "slang": f"[{subs}]" if subs else ""}
        if self._session_subs == "" or (self._session_subs is None and self.preferred_subs == "off"):
            options["sid"] = "no"
        for prop, value in self._chosen.items():
            options[prop] = str(value)
        return options

    def _load(self):
        if MACOS and self._render is None:  # the picture has nowhere to go yet: open it once the widget is set up
            self._pending_load = True
            return
        self._mpv["user-agent"] = self._user_agent or "Mozilla/5.0"
        self._mpv.pause = False
        if self._live:
            self._mpv.loadfile(self._url, **self._track_options())
        else:
            self._mpv.loadfile(self._url, start=f"{self._last_pos:.1f}", **VOD_FILE_OPTIONS, **self._track_options())

    def _reload(self):
        if not self._url:
            return
        if self._reopen:
            self._reopen(self._last_pos, self._retries)
        else:
            self._load()

    def _on_mpv_key(self, name, state, *_):
        if state[:1] in ("d", "r", "p"):
            self.keyPressed.emit(name)

    # Mouse: the native widget receives it, so translate to the same names as keys.
    def mousePressEvent(self, event):
        self._show_cursor()
        if event.button() == Qt.LeftButton:
            # Double-clicks are recognised here: the native window does not always get one.
            now = time.monotonic()
            interval = QGuiApplication.styleHints().mouseDoubleClickInterval() / 1000
            double = (now - self._last_press < interval
                      and (event.position() - self._last_press_pos).manhattanLength() < 8)
            self._last_press = 0.0 if double else now
            self._last_press_pos = event.position()
            self.keyPressed.emit("MBTN_LEFT_DBL" if double else "MBTN_LEFT")
        elif event.button() == Qt.RightButton:
            self.keyPressed.emit("MBTN_RIGHT")

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.keyPressed.emit("MBTN_LEFT_UP")

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)  # Qt sends this in place of the second press

    def mouseMoveEvent(self, event):
        self._show_cursor()
        self.keyPressed.emit("MOUSE_MOVE")

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.keyPressed.emit("WHEEL_UP" if delta > 0 else "WHEEL_DOWN")

    def _show_cursor(self):
        self.unsetCursor()
        self._cursor_timer.start()

    def cursor_hidden(self):
        return self.cursor().shape() == Qt.BlankCursor

    def _hide_cursor(self):
        if not QGuiApplication.mouseButtons():  # never mid-drag
            self.setCursor(Qt.BlankCursor)

    def _poll_position(self):
        source = self._dv or self._mpv  # macOS: the Dolby Vision window while it's open
        pos = source.time_pos
        if pos is not None:
            self._last_pos = pos
            self.position.emit(pos, source.duration or 0.0)

    def _on_end_file(self, reason):
        if not self._url:
            return
        if not self._live and reason == mpv.MpvEventEndFile.EOF:
            duration = self._window or self._mpv.duration or 0.0
            if not duration or self._last_pos >= duration - 30 or self._last_pos == 0:
                self._pos_timer.stop()
                self._url = None
                self.finished.emit()
                return
            # EOF long before the end: the connection dropped mid-file.
        if reason in (mpv.MpvEventEndFile.EOF, mpv.MpvEventEndFile.ERROR):
            if self._reopen and self._retries >= MAX_REOPENS:
                self._url = None
                self._pos_timer.stop()
                self.failed.emit()
                return
            delay = min(MAX_RETRY_DELAY_MS, 1000 * 2 ** self._retries)
            self._retries += 1
            self.status.emit(f"Connection lost, retrying in {delay // 1000}s…")
            self._retry_timer.start(delay)

    def _on_file_loaded(self, when):
        if self._load_t0 is not None and self._opened_t is None:
            self._opened_t = when

    def _on_restart(self, when):
        self._retries = 0
        self._stall_timer.stop()
        if self._url and not self._live and not self._pos_timer.isActive():
            self._pos_timer.start()
        if self._load_t0 is not None and self._opened_t is not None:  # first picture of a new stream
            self._timing = {"opened": self._opened_t - self._load_t0, "first": when - self._load_t0}
            self._load_t0 = None
            self._speed_timer.start()

    def _report_start(self):
        if self._url and self._timing:
            self.started.emit(dict(self._timing, speed=self.download_speed(), decoder=self.decoder_text()))

    def _on_stalled(self, stalled):
        if stalled and self._url:
            self._stall_timer.start()
        else:
            self._stall_timer.stop()

    def _on_stall_timeout(self):
        if self._url:
            self.status.emit("Stream stalled, reconnecting…")
            self._reload()

    def _read_stream_info(self):
        if not self._url:
            return
        try:
            video = self._mpv.video_params or {}
            audio = self._mpv.audio_params or {}
            fps = self._mpv.container_fps or self._mpv.estimated_vf_fps
        except (AttributeError, SystemError):
            return
        info = {
            "w": int(video.get("w") or 0),
            "h": int(video.get("h") or 0),
            "fps": float(fps or 0),
            "channels": int(audio.get("channel-count") or 0),
        }
        if info["h"] and not info["fps"]:
            self._fps_timer.start()
        self._set_info(info)
        if MACOS and self._dv is None and str(video.get("colormatrix", "")).lower() == "dolbyvision":
            self._hand_off_dolby_vision()

    def _on_tracks(self, raw):
        tracks = []
        for t in raw:
            if t.get("type") not in ("audio", "sub"):
                continue
            tracks.append({
                "id": t.get("id"), "type": t["type"], "lang": t.get("lang") or "", "title": t.get("title") or "",
                "codec": t.get("codec") or "", "selected": bool(t.get("selected")),
                "default": bool(t.get("default")), "forced": bool(t.get("forced")),
                "external": bool(t.get("external")),
                "channels": int(t.get("demux-channel-count") or t.get("audio-channels") or 0),
            })
        if tracks != self._tracks_list:
            self._tracks_list = tracks
            self.tracksChanged.emit()

    def _set_info(self, info):
        if info != self._info:
            self._info = info
            self.streamInfo.emit(dict(info))

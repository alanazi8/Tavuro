"""Video surface: libmpv (FFmpeg + GPU decoding) embedded in a native Qt widget.

Live-TV hardening: generous demuxer cache, FFmpeg auto-reconnect, a stall
watchdog and automatic retry with backoff when a stream drops. Movies and
episodes (VOD) end normally at EOF and reconnect from the last position.
"""
import ctypes
import json
import os
import re
import shutil
import tempfile
import time
from functools import partial

import mpv
from PySide6.QtCore import QLocale, QObject, QPointF, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QImage
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QWidget

from . import diagnostics
from .banner import BUFFER_ID, VOLUME_MAX, render_buffering
from .system import MACOS, MPV_FONT, MPV_GPU_API, MPV_VO, WINDOWS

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
    "SPACE", "F1", "F11", "f", "g", "w", "m", "l", "i", "a", "s", "+", "-", "=", "Ctrl+d", "Shift+LEFT", "Shift+RIGHT", "[", "]",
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
BUFFER_POLL_MS = 250           # how often the buffering card updates
BUFFER_CARD_AFTER = 0.6        # seconds a stall lasts before the card shows (a live buffer filling shows at once)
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
MPV_APP_PATHS = ("/opt/homebrew/bin/mpv", "/usr/local/bin/mpv")  # Homebrew on Apple Silicon, on Intel Macs


SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0)  # movies, episodes and catch-up; live TV always plays at 1×
# Picture shape: key -> (menu label, mpv properties). Fit keeps the video's own shape inside the window.
PICTURE_MODES = {
    "fit": ("Fit  (original shape)", {"keepaspect": True, "panscan": 0.0, "video-aspect-override": "-1"}),
    "fill": ("Fill  (crop the edges)", {"keepaspect": True, "panscan": 1.0, "video-aspect-override": "-1"}),
    "stretch": ("Stretch to the window", {"keepaspect": False, "panscan": 0.0, "video-aspect-override": "-1"}),
    "16:9": ("Force 16:9", {"keepaspect": True, "panscan": 0.0, "video-aspect-override": "16:9"}),
    "4:3": ("Force 4:3", {"keepaspect": True, "panscan": 0.0, "video-aspect-override": "4:3"}),
}
# Settings › Video. Each is a group of mpv options; "standard" / off puts back what mpv started with.
HDR_HINT = {"auto": "auto", "on": "yes", "off": "no"}  # target-colorspace-hint: HDR to an HDR screen
SMOOTH_MOTION = {"video-sync": "display-resample", "interpolation": True, "tscale": "oversample"}
HIGH_QUALITY = {"scale": "ewa_lanczossharp", "cscale": "ewa_lanczossharp", "dscale": "mitchell", "deband": True}
VSR_MIN_GAIN = 1.1  # NVIDIA RTX Video Super Resolution only when the screen is at least this much taller
SUBTITLE_FILES = "Subtitles (*.srt *.ass *.ssa *.vtt *.sub *.smi *.sup);;All files (*)"


def speed_text(speed):
    return f"{speed:g}×"


def mpv_app():
    """The mpv player program (not libmpv) on macOS, or None."""
    return shutil.which("mpv") or next((p for p in MPV_APP_PATHS if os.access(p, os.X_OK)), None)


def dolby_vision_keys(live, seek_step):
    """input.conf for the Dolby Vision window: the arrows, wheel and + / − work as in StreamPilot's own fullscreen.
    Movies and episodes: ← → skip seek_step seconds, Shift+← → a minute, ↑ ↓ volume. Live TV: the arrows are
    volume (there are no channels to change in that window). mpv's own keys (Space, M, F, Q …) stay as they are."""
    lines = ["UP add volume 5", "DOWN add volume -5", "WHEEL_UP add volume 5", "WHEEL_DOWN add volume -5",
             "+ add volume 5", "= add volume 5", "- add volume -5", "KP_ADD add volume 5", "KP_SUBTRACT add volume -5"]
    if live:
        lines += ["LEFT add volume -5", "RIGHT add volume 5"]
    else:
        step = int(seek_step)
        lines += [f"LEFT seek -{step}", f"RIGHT seek {step}", "Shift+LEFT seek -60", "Shift+RIGHT seek 60"]
    return "\n".join(lines) + "\n"


def dolby_vision_args(program, ipc_path, user_agent, input_conf=None, volume=None, muted=False):
    """mpv's command line for the Dolby Vision window. The stream address (which can hold a provider login) is
    sent over the private control socket instead: another account on the Mac can read any program's arguments."""
    extra = [f"--volume-max={VOLUME_MAX}", f"--mute={'yes' if muted else 'no'}"]  # up to 200%, as in the app
    if input_conf:
        extra.append(f"--input-conf={input_conf}")
    if volume is not None:
        extra.append(f"--volume={max(0, min(VOLUME_MAX, int(volume)))}")
    return [program] + extra + [
        program, "--no-config", "--idle=once", "--force-window=yes", "--fs", "--keep-open=no",
        "--vo=gpu-next", "--gpu-context=macvk", "--hwdec=auto-safe", "--ytdl=no", "--load-scripts=no",
        "--osc=yes", "--sub-auto=no", f"--sub-font={MPV_FONT}", "--cache=yes", "--demuxer-max-bytes=96MiB",
        "--network-timeout=20", f"--stream-lavf-o={MPV_OPTIONS['stream_lavf_o']}",
        f"--demuxer-lavf-o={ALLOWED_PROTOCOLS}", f"--user-agent={user_agent or 'Mozilla/5.0'}",
        "--title=StreamPilot · Dolby Vision", f"--input-ipc-server={ipc_path}",
    ]


class _DolbyVisionWindow(QObject):
    """macOS: one title in the mpv app's own window, fullscreen, with mpv's own keys and controls.

    It's the mpv program, not libmpv in our process: only as an app of its own does mpv on macOS get the keyboard,
    and its Vulkan output (gpu-next) converts Dolby Vision's colors, which the in-app OpenGL picture can't.
    StreamPilot talks to it over mpv's JSON control socket, in a folder only this account can open: it sends the
    address and start position, reads the position back for resuming, and learns whether the title reached its end."""
    position = Signal(float, float)   # seconds, duration
    closed = Signal(bool)             # True when the title played to its end

    def __init__(self, program, url, user_agent, file_options, parent=None, live=False, seek_step=10, volume=None,
                 muted=False):
        super().__init__(parent)
        self._dir = tempfile.mkdtemp(prefix="streampilot-")  # private to this account (0700)
        self._ipc = os.path.join(self._dir, "mpv.sock")
        keys = os.path.join(self._dir, "input.conf")
        with open(keys, "w", encoding="utf-8") as f:
            f.write(dolby_vision_keys(live, seek_step))
        self._load = {"command": ["loadfile", url, "replace", -1,
                                  ",".join(f"{k}={v}" for k, v in file_options.items() if v != "")]}
        self._pos = self._dur = None
        self.volume = None  # the window's volume, as last read
        self._eof = False
        self._buf = b""
        self._socket = QLocalSocket(self)
        self._socket.connected.connect(lambda: self._send(self._load))
        self._socket.readyRead.connect(self._read)
        self._timer = QTimer(self, interval=500, timeout=self._tick)
        self._process = QProcess(self)
        self._process.finished.connect(self._on_exit)
        self._process.start(program, dolby_vision_args(program, self._ipc, user_agent, keys, volume, muted)[1:])
        self._timer.start()

    def _send(self, message):
        self._socket.write((json.dumps(message) + "\n").encode())

    def _tick(self):
        if self._socket.state() == QLocalSocket.UnconnectedState:
            if os.path.exists(self._ipc):
                self._socket.connectToServer(self._ipc)
            return
        if self._socket.state() == QLocalSocket.ConnectedState:
            self._send({"command": ["get_property", "time-pos"], "request_id": 1})
            self._send({"command": ["get_property", "duration"], "request_id": 2})
        self._send({"command": ["get_property", "volume"], "request_id": 3})

    def _read(self):
        self._buf += bytes(self._socket.readAll())
        *lines, self._buf = self._buf.split(b"\n")
        for line in lines:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("event") == "end-file" and msg.get("reason") == "eof":
                self._eof = True
            elif msg.get("error") == "success" and isinstance(msg.get("data"), (int, float)):
                if msg.get("request_id") == 1:
                    self._pos = float(msg["data"])
                elif msg.get("request_id") == 2:
                    self._dur = float(msg["data"])
                elif msg.get("request_id") == 3:
                    self.volume = float(msg["data"])  # kept when the window closes
                    continue
                if self._pos is not None:
                    self.position.emit(self._pos, self._dur or 0.0)

    def _on_exit(self, *_):
        self._timer.stop()
        shutil.rmtree(self._dir, ignore_errors=True)
        self.closed.emit(self._eof)

    def close(self):
        """Close the window from the app (another title, quitting): no closed signal."""
        self.closed.disconnect()
        self._timer.stop()
        if self._process.state() != QProcess.NotRunning:
            if self._socket.state() == QLocalSocket.ConnectedState:
                self._send({"command": ["quit"]})
                self._socket.flush()
            if not self._process.waitForFinished(2000):
                self._process.kill()
                self._process.waitForFinished(1000)
        shutil.rmtree(self._dir, ignore_errors=True)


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
        self.hdr_output = "auto"  # Settings › Video (see set_video_options)
        self.smooth_motion = False
        self.picture_quality = "standard"
        self.super_resolution = False
        self._mpv_defaults = {}
        self._vsr = None          # the upscale factor in use, or None
        self.speed = 1.0          # kept while the app runs; applies to everything but live TV
        self.picture = "fit"      # PICTURE_MODES key, kept while the app runs
        self._extra_subs = []     # subtitle files loaded for the current title (added again after a reconnect)
        self.seek_step = 10  # seconds per ← →: Settings › Player (also used by the macOS Dolby Vision window)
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
        self.live_buffer = 0  # Settings › Player › Live TV buffer: seconds live TV plays behind, to ride out dips
        self._session_audio = self._session_subs = None   # language code, or "" for subtitles off
        self._sub_offset = 0   # % of the picture height the viewer moved subtitles up (negative: down)
        self._sub_lift = 0.0   # fraction of the picture covered by the fullscreen banner
        self._sub_style_defaults = None
        self._chosen = {}                                  # aid/sid picked for the current URL
        self._retry_timer = QTimer(self, singleShot=True, timeout=self._reload)
        self._stall_timer = QTimer(self, singleShot=True, interval=STALL_TIMEOUT_MS, timeout=self._on_stall_timeout)
        # While mpv waits for its cache: a "Buffering  3 of 5 s" card over the picture (after a moment, so a short
        # hiccup doesn't flash it; at once while a live buffer fills).
        self._buffer_timer = QTimer(self, interval=BUFFER_POLL_MS, timeout=self._show_buffering)
        self._buffer_since = None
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
        self._dv = None              # macOS: the Dolby Vision window (the mpv app), while it's open
        options = dict(MPV_OPTIONS)
        if os.environ.get("STREAMPILOT_MPV_LOG"):  # troubleshooting: mpv's own log, e.g. to see which renderer runs
            options.update(log_file=os.environ["STREAMPILOT_MPV_LOG"], msg_level="all=v")
        if MACOS:
            options.pop("gpu_api", None)
            self._mpv = mpv.MPV(log_handler=diagnostics.mpv_log, loglevel="v", **dict(options, vo="libmpv"))
            self._frame.connect(self.update)
        else:
            self._mpv = mpv.MPV(wid=str(int(self.winId())), log_handler=diagnostics.mpv_log, loglevel="v", **options)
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
    def play(self, url, user_agent="", live=True, start=0.0, window=0.0, reopen=None, retries=0, local=False):
        """local=True: a file on this computer (a recording); anything else must be an http(s) stream."""
        if local:
            if not os.path.isfile(url):
                self.stop()
                self.status.emit("That recording's file isn't there any more")
                return
        elif not url.lower().startswith(STREAM_SCHEMES):
            self.stop()
            self.status.emit("Blocked: this stream's address isn't http or https")
            return
        self._close_dolby_vision()
        if url != self._url:
            self._extra_subs = []  # another title: its own subtitles only
        if self._vsr:  # the upscaler is set again once the new stream's size is known
            try:
                self._mpv.command_async("vf", "clr", "")  # not waited for: the window never stalls on it
            except Exception:  # noqa: BLE001
                pass
            self._vsr = None
        diagnostics.log.info("Play %s%s", "live" if live else "file" if local else "on demand",
                             f" from {start:.0f} s" if start else "")
        self._url, self._user_agent, self._live = url, user_agent, live
        self._last_pos = float(start or 0)
        self._window, self._reopen, self._retries = window, reopen, retries
        self._chosen = {}
        self._retry_timer.stop()
        self._stall_timer.stop()
        self._hide_buffering()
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
        self._hide_buffering()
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

    # Speed, picture shape and subtitle files
    def set_speed(self, speed):
        """Playback speed for movies, episodes and catch-up (live TV stays at 1×)."""
        self.speed = min(max(float(speed), SPEEDS[0]), SPEEDS[-1])
        self._apply_speed()

    def step_speed(self, step):
        """One step faster (+1) or slower (-1) through SPEEDS; returns the new speed."""
        i = min(range(len(SPEEDS)), key=lambda k: abs(SPEEDS[k] - self.speed))
        self.set_speed(SPEEDS[max(0, min(len(SPEEDS) - 1, i + step))])
        return self.speed

    def _apply_speed(self):
        try:
            self._mpv.speed = 1.0 if self._live else self.speed
        except (SystemError, TypeError, AttributeError):
            pass

    def set_picture(self, mode):
        if mode in PICTURE_MODES:
            self.picture = mode
            self._apply_picture()

    def _apply_picture(self):
        for prop, value in PICTURE_MODES[self.picture][1].items():
            try:
                self._mpv[prop] = value
            except (SystemError, TypeError, AttributeError):
                pass

    def add_subtitle(self, path):
        """Show a subtitle file with the current title. False when mpv couldn't read it."""
        if not self._url or not os.path.isfile(path):
            return False
        try:
            self._mpv.command("sub-add", path, "select")
        except Exception:  # noqa: BLE001 - mpv reports a file it can't parse as a failed command
            return False
        if path not in self._extra_subs:
            self._extra_subs.append(path)
        self._chosen.pop("sid", None)  # the file is the choice now, not a track number from before
        return True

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
                self._sub_style_defaults = {k: self._mpv[k] for k in SUB_STYLE_KEYS}
            except (AttributeError, SystemError):
                return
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

    def set_video_options(self, hdr_output="auto", smooth_motion=False, picture_quality="standard",
                          super_resolution=False):
        """Settings › Video, applied to what's playing as well."""
        self.hdr_output, self.smooth_motion = hdr_output, smooth_motion
        self.picture_quality, self.super_resolution = picture_quality, super_resolution
        diagnostics.log.info("Video settings: HDR %s, smooth motion %s, quality %s, super resolution %s",
                             hdr_output, smooth_motion, picture_quality, super_resolution)
        for key in ("target-colorspace-hint", *SMOOTH_MOTION, *HIGH_QUALITY):  # mpv's own, to put back
            if key not in self._mpv_defaults:
                try:  # as text: python-mpv reads cscale's default ("", the same scaler as scale) as 0, which mpv refuses
                    self._mpv_defaults[key] = self._mpv.command("expand-text", "${" + key + "}")
                except Exception:  # noqa: BLE001 - an option this mpv doesn't have
                    pass
        wanted = {"target-colorspace-hint": HDR_HINT.get(hdr_output, "auto")}
        for group, on in ((SMOOTH_MOTION, smooth_motion), (HIGH_QUALITY, picture_quality == "high")):
            for key, value in group.items():
                wanted[key] = value if on else self._mpv_defaults.get(key)
        for key, value in wanted.items():
            if value is None:
                continue
            text = ("yes" if value else "no") if isinstance(value, bool) else str(value)
            try:
                self._mpv.command("set", key, text)
            except Exception:  # noqa: BLE001 - not every mpv build or platform takes every option
                pass
        self._apply_super_resolution()

    def _apply_super_resolution(self):
        """NVIDIA RTX Video Super Resolution (Windows): the graphics card upscales the picture to the screen's
        height through Direct3D 11's video processor. Only for hardware-decoded video smaller than the screen."""
        factor = None
        if self.super_resolution and WINDOWS and self._url:
            height = self._info.get("h") or 0
            screen = self.screen()
            try:
                decoding = str(self._mpv.hwdec_current or "")
            except Exception:  # noqa: BLE001
                decoding = ""
            if height and screen is not None and decoding.startswith("d3d11va") and not decoding.endswith("copy"):
                screen_h = screen.size().height() * screen.devicePixelRatio()
                if screen_h / height >= VSR_MIN_GAIN:
                    factor = round(min(4.0, screen_h / height), 2)
        if factor == self._vsr:
            return
        try:  # async: rebuilding mpv's video pipeline must never keep the window waiting
            if factor:
                self._mpv.command_async("vf", "set", f"d3d11vpp=scale={factor}:scaling-mode=nvidia")
            else:
                self._mpv.command_async("vf", "clr", "")
            self._vsr = factor
            diagnostics.log.info("RTX Super Resolution %s", f"x{factor}" if factor else "off")
        except Exception:  # noqa: BLE001 - an older driver or another graphics card: play without it
            self._vsr = None

    def super_resolution_text(self):
        return f"RTX Super Resolution ×{self._vsr:g}" if self._vsr else ""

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
        picture = [x for x in (self.super_resolution_text(),
                               "smooth motion" if self.smooth_motion else "",
                               "high quality" if self.picture_quality == "high" else "") if x]
        if picture:
            lines.append("Picture: " + " · ".join(picture))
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
        self._buffer_timer.stop()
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
        """The in-app picture (OpenGL) can't convert Dolby Vision's colors, so the title continues in the mpv app's
        own window, which can (gpu-next on Vulkan): fullscreen, from where it is, with mpv's own keys and controls.
        Closing that window or pressing Q comes back here (handedBack), with the position kept for resuming."""
        program = mpv_app()
        if program is None:  # keep playing here (colors off) rather than stop
            self.status.emit("This title is Dolby Vision: install mpv (brew install mpv) to see its colors right")
            return
        start = self._mpv.time_pos or self._last_pos
        self._mpv.command("stop")
        self._pos_timer.stop()
        self._stall_timer.stop()
        self._retry_timer.stop()
        file_options = dict(self._track_options())
        if not self._live:
            file_options.update(VOD_FILE_OPTIONS, start=f"{start:.1f}", speed=f"{self.speed:g}")
        for prop, value in PICTURE_MODES[self.picture][1].items():  # the same picture shape in mpv's window
            file_options[prop] = ("yes" if value else "no") if isinstance(value, bool) else str(value)
        self._dv = _DolbyVisionWindow(program, self._url, self._user_agent, file_options, self, live=self._live,
                                      seek_step=self.seek_step, volume=self.volume, muted=self.muted)
        self._dv.position.connect(self._on_dv_position)
        self._dv.closed.connect(self._on_dv_closed)
        self.status.emit("Dolby Vision: playing in mpv's window (Q or closing it comes back here)")

    def _close_dolby_vision(self):
        if self._dv is not None:
            dv, self._dv = self._dv, None
            dv.close()
            dv.deleteLater()

    def _on_dv_position(self, pos, duration):
        self._last_pos = pos
        if not self._live:
            self.position.emit(pos, duration)

    def _on_dv_closed(self, reached_end):
        dv, self._dv = self._dv, None
        if dv is not None:
            if dv.volume is not None:
                self.volume = dv.volume  # a change made in mpv's window carries on here
            dv.deleteLater()
        self._url = None
        if reached_end and not self._live:
            self.finished.emit()  # the end of the episode: autoplay goes on as usual
        else:
            self.handedBack.emit()

    # Internals
    def _live_options(self):
        """Live TV with a buffer: wait until that many seconds are in hand before the first picture (and after a
        stall), so playback runs that far behind the live edge and a slow patch eats the buffer, not the picture.
        The cache gets room for it: 96 MiB holds about a minute at 13 Mbit/s, short of a long buffer in 4K."""
        if not self.live_buffer:
            return {}
        return {"cache_pause_initial": "yes", "cache_pause_wait": str(self.live_buffer),
                "demuxer_max_bytes": f"{max(96, 32 + self.live_buffer * 5)}MiB"}

    def restart_live(self):
        """Open the live channel again (a new buffer applies straight away)."""
        if self._url and self._live:
            self._load()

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
        self._apply_speed()
        self._apply_picture()
        if self._live:
            self._stall_timer.setInterval(STALL_TIMEOUT_MS + self.live_buffer * 1000)  # filling it isn't a stall
            self._mpv.loadfile(self._url, **self._live_options(), **self._track_options())
        else:
            self._stall_timer.setInterval(STALL_TIMEOUT_MS)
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
            # Double-clicks are recognized here: the native window does not always get one.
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
        pos = self._mpv.time_pos
        if pos is not None:
            self._last_pos = pos
            self.position.emit(pos, self._mpv.duration or 0.0)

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
        for i, path in enumerate(self._extra_subs):  # reopened after a dropout: the loaded files come back
            try:
                self._mpv.command("sub-add", path, "select" if i == len(self._extra_subs) - 1 else "auto")
            except Exception:  # noqa: BLE001 - the file moved or went away since
                pass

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
            self._buffer_since = time.monotonic()
            self._buffer_timer.start()
            self._show_buffering()
        else:
            self._stall_timer.stop()
            self._hide_buffering()

    def _show_buffering(self):
        """The buffering card: how much is in hand of what mpv waits for (the live buffer, or its usual 1.5 s)."""
        if not self._url or self._buffer_since is None:
            self._hide_buffering()
            return
        try:
            need = float(self._mpv.cache_pause_wait or 0)
            have = float(self._mpv.demuxer_cache_duration or 0)
        except (AttributeError, SystemError, TypeError, ValueError):
            return
        live_buffer = self._live and self.live_buffer > 0
        if not live_buffer and time.monotonic() - self._buffer_since < BUFFER_CARD_AFTER:
            return
        w, h = self.osd_size()
        card = render_buffering(w, h, have, need or 1.0, live_buffer)
        self.set_overlay(BUFFER_ID, card, (w - card.width()) // 2, (h - card.height()) // 2)

    def _hide_buffering(self):
        self._buffer_timer.stop()
        self._buffer_since = None
        self.remove_overlay(BUFFER_ID)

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
        self._apply_super_resolution()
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
            if info.get("h") and (info.get("h"), info.get("w")) != (self._info.get("h"), self._info.get("w")):
                diagnostics.log.info("Stream %sx%s %.3g fps, %s channels, decoding %s", info.get("w"), info["h"],
                                     info.get("fps") or 0, info.get("channels") or "?", self.decoder_text())
            self._info = info
            self.streamInfo.emit(dict(info))

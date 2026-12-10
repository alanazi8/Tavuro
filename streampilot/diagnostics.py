"""Logs for finding problems later, kept in the data folder's "logs" folder (Help › Open logs folder):

- streampilot.log   what happened: what played, stream details, warnings and errors (rotated, about 1 MB each).
- freeze.log        written when the window stops responding for FREEZE_SECONDS: what every thread was doing then,
                    with the recent app and mpv messages. The next freeze says where it was stuck.
- crash.log         a hard crash (inside mpv, Qt or the graphics driver): the stack of every thread.

Stream addresses can carry a provider login, so web addresses are cut down to their server in everything written.
No Qt here: the window calls beat() from a timer, and a thread of this module watches the beats.
"""
import collections
import faulthandler
import logging
import logging.handlers
import os
import platform
import re
import sys
import threading
import time
import traceback

FREEZE_SECONDS = 8       # the window not answering this long counts as a freeze
LOG_BYTES, LOG_COPIES = 1_000_000, 3
URL_RE = re.compile(r"\b((?:https?|rtmp|rtsp|udp|ftp)s?://[^/\s'\"]+)[^\s'\"]*", re.I)
CREDENTIALS_RE = re.compile(r"(?i)(password|passwd|pass|username|user|token)=[^&\s'\"]+")

log = logging.getLogger("streampilot")
_mpv_lines = collections.deque(maxlen=400)   # recent mpv messages, in memory only
_app_lines = collections.deque(maxlen=300)   # recent app messages, for a freeze report
_folder = None
_crash_file = None
_watchdog = None
_freeze_file = None


def redact(text):
    """Web addresses down to their server, and login-looking parameters blanked: nothing written holds a login."""
    text = URL_RE.sub(lambda m: m.group(1) + "/…", str(text))
    return CREDENTIALS_RE.sub(lambda m: m.group(1) + "=…", text)


class _Redacting(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))


class _Recent(logging.Handler):
    def emit(self, record):
        _app_lines.append(self.format(record))


def folder():
    return _folder


def setup(data_dir, version):
    """Start logging into data_dir/logs. Never stops the app starting."""
    global _folder, _crash_file
    try:
        _folder = os.path.join(str(data_dir), "logs")
        os.makedirs(_folder, exist_ok=True)
        fmt = _Redacting("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
        file_handler = logging.handlers.RotatingFileHandler(os.path.join(_folder, "streampilot.log"),
                                                            maxBytes=LOG_BYTES, backupCount=LOG_COPIES,
                                                            encoding="utf-8")
        file_handler.setFormatter(fmt)
        recent = _Recent()
        recent.setFormatter(fmt)
        log.addHandler(file_handler)
        log.addHandler(recent)
        log.setLevel(logging.INFO)
        log.propagate = False
        # A crash in native code (mpv, Qt, a driver) leaves Python no chance to log: faulthandler writes the stacks.
        _crash_file = open(os.path.join(_folder, "crash.log"), "a", encoding="utf-8")
        _crash_file.write(f"\n--- StreamPilot {version} started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        _crash_file.flush()
        faulthandler.enable(file=_crash_file, all_threads=True)
        sys.excepthook = _excepthook
        threading.excepthook = lambda args: log.error("Error in a background thread:\n%s", "".join(
            traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        log.info("StreamPilot %s started on %s (%s), Python %s", version, platform.platform(), platform.machine(),
                 platform.python_version())
    except OSError:
        pass


def _excepthook(kind, value, tb):
    log.error("Unexpected error:\n%s", "".join(traceback.format_exception(kind, value, tb)))
    sys.__excepthook__(kind, value, tb)


def mpv_log(level, prefix, text):
    """python-mpv's log_handler (called on mpv's threads): kept in memory; warnings and errors also go to the log."""
    line = f"{time.strftime('%H:%M:%S')} [{prefix}] {level}: {text.rstrip()}"
    _mpv_lines.append(redact(line))
    if level in ("error", "fatal", "warn"):
        log.warning("mpv [%s] %s", prefix, text.rstrip())


class Watchdog(threading.Thread):
    """Watches the window's heartbeat. When it stops for FREEZE_SECONDS, freeze.log gets every thread's stack, so
    the place the window is stuck shows up; when the window answers again, the log says how long it was."""

    def __init__(self, version, context=lambda: {}):
        super().__init__(daemon=True, name="freeze-watchdog")
        self.version, self.context = version, context
        self._last = time.monotonic()
        self._reported = False
        self._stop = threading.Event()

    def beat(self):
        # Also armed in faulthandler, which needs no Python to run: even if the window is stuck somewhere that
        # holds Python's lock (so this thread can't run either), the stacks still reach freeze.log.
        if _freeze_file is not None:
            faulthandler.dump_traceback_later(FREEZE_SECONDS + 2, repeat=False, file=_freeze_file)
        now = time.monotonic()
        if self._reported:
            log.warning("The window answered again after %.0f seconds", now - self._last)
            self._reported = False
        self._last = now

    def stop(self):
        self._stop.set()
        faulthandler.cancel_dump_traceback_later()

    def run(self):
        while not self._stop.wait(1.0):
            stuck = time.monotonic() - self._last
            if stuck >= FREEZE_SECONDS and not self._reported:
                self._reported = True
                self._write(stuck)

    def _write(self, stuck):
        if not _folder:
            return
        try:
            context = self.context() or {}
        except Exception:  # noqa: BLE001 - the window is stuck: what it would say may not be readable now
            context = {}
        path = os.path.join(_folder, "freeze.log")
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"\n{'=' * 78}\nFreeze at {time.strftime('%Y-%m-%d %H:%M:%S')}: the window hasn't answered "
                        f"for {stuck:.0f} s.  StreamPilot {self.version}, {platform.platform()}\n")
                for key, value in context.items():
                    f.write(f"{key}: {redact(value)}\n")
                f.write("\n--- What each thread is doing (the main thread is the window) ---\n")
                f.flush()
                faulthandler.dump_traceback(file=f, all_threads=True)
                f.write("\n--- Recent app messages ---\n")
                f.write("\n".join(list(_app_lines)[-120:]) + "\n")
                f.write("\n--- Recent mpv messages ---\n")
                f.write("\n".join(list(_mpv_lines)[-250:]) + "\n")
            log.error("The window stopped answering for %.0f s: details in freeze.log", stuck)
        except OSError:
            pass


def start_watchdog(version, context=lambda: {}):
    global _watchdog, _freeze_file
    if _folder and _freeze_file is None:
        try:
            _freeze_file = open(os.path.join(_folder, "freeze.log"), "a", encoding="utf-8")
        except OSError:
            _freeze_file = None
    _watchdog = Watchdog(version, context)
    _watchdog.start()
    return _watchdog

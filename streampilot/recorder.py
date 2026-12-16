"""Recording: a live program saved as it airs, or a catch-up program downloaded from the archive.

The stream is saved as the provider sends it, with nothing decoded or converted: an MPEG-TS stream is written to the
file as it arrives; an HLS stream (.m3u8) has its segments fetched in turn and joined. That uses next to no CPU and
keeps the full quality. The result is a .ts file that StreamPilot, mpv, VLC and most players open.

Each recording runs in a thread of its own. The window reads its progress (state, size, error) on a timer, so
nothing here touches Qt.
"""
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_UA = "Mozilla/5.0"
CHUNK = 1 << 16
READ_TIMEOUT = 15            # seconds with no data before the connection counts as dropped
RETRY_PAUSE = 3              # seconds between reconnects
MAX_SILENT = 120             # a live recording with no data at all for this long has failed
MIN_FREE = 1 << 30           # stop before the disk is this close to full
HLS_MAX_PLAYLIST = 4 << 20
PAD_BEFORE = 60              # a live recording starts this many seconds early (guides are often a little off)
PAD_AFTER = 180              # and runs on this long after the guide's end
CATCHUP_SLACK = 180          # a download from the archive never runs longer than the program plus this
UNSAFE_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def file_name(channel, title, start):
    """'Channel - Title - 2026-11-26 2030.ts', with nothing Windows or macOS refuses in a file name."""
    when = time.strftime("%Y-%m-%d %H%M", time.localtime(start))
    name = " - ".join(p for p in (channel, title) if p)
    name = UNSAFE_NAME_RE.sub(" ", name).strip(" .") or "Recording"
    return f"{name[:150]} - {when}.ts"


VIDEO_EXTENSIONS = (".mp4", ".mkv", ".avi", ".mov", ".m4v", ".wmv", ".mpg", ".mpeg", ".webm", ".ts", ".flv")


def download_name(title, url):
    """'Title.mkv' for a movie or episode, keeping the provider's file type (.ts for HLS or when it's unknown)."""
    ext = os.path.splitext(urllib.parse.urlsplit(url).path)[1].lower()
    name = UNSAFE_NAME_RE.sub(" ", title).strip(" .") or "Download"
    return f"{name[:180]}{ext if ext in VIDEO_EXTENSIONS else '.ts'}"


def unique_path(folder, name):
    base, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({n}){ext}")
        n += 1
    return path


class _WebOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects to http and https only: a provider can't send the recorder to a file or an ftp server."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith(("http://", "https://")):
            raise urllib.error.HTTPError(newurl, code, "redirect to a non-web address", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _web_opener():
    """An opener with the http and https handlers only: urllib's default one also opens file:, ftp: and data:
    addresses (on Windows a file: address can name a network share), and a provider writes the addresses here."""
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler(), urllib.request.UnknownHandler(), urllib.request.HTTPHandler(),
                    urllib.request.HTTPSHandler(), urllib.request.HTTPDefaultErrorHandler(), _WebOnlyRedirects(),
                    urllib.request.HTTPErrorProcessor()):
        opener.add_handler(handler)
    return opener


_opener = _web_opener()
WEB_SCHEMES = ("http://", "https://")


class RecordingError(Exception):
    pass


class Recorder(threading.Thread):
    """Save `url` into `path` until `until` (epoch) for a live program, or to the stream's end for an archive
    download (until=None, with `deadline` as a safety net). Read state, size, error from the window."""

    def __init__(self, url, user_agent, path, until=None, deadline=None, resumable=False):
        super().__init__(daemon=True)
        if not url.lower().startswith(("http://", "https://")):
            raise RecordingError("This stream's address isn't http or https")
        self.url, self.user_agent, self.path = url, user_agent or DEFAULT_UA, path
        self.until, self.deadline = until, deadline
        self.live = until is not None
        self.resumable = resumable  # a movie or episode: a dropped download carries on where it stopped
        self.state = "recording"   # → done, stopped, failed
        self.size = 0
        self.total = 0             # the file's full size when the server says (downloads), for a percentage
        if resumable and os.path.isfile(path):  # a stopped download, resumed: carry on after what's saved
            self.size = os.path.getsize(path)
        self.error = ""
        self._stop = threading.Event()
        self._last_data = time.monotonic()
        self._done = set()  # HLS segments saved (by address), so a reconnect doesn't save one twice

    # The window's side
    def stop(self):
        """Stop now and keep what's saved (state 'stopped')."""
        self._stop.set()

    # The thread's side
    def _over(self):
        if self._stop.is_set():
            return True
        now = time.time()
        return (self.until is not None and now >= self.until) or (self.deadline is not None and now >= self.deadline)

    def _open(self, url, start=0):
        # Every address goes through here: the stream's own, a quality playlist named by a master playlist, each
        # segment. All of them come from the provider, so each one has to be a web address.
        if not url.lower().startswith(WEB_SCHEMES):
            raise RecordingError("The stream's playlist points somewhere that isn't a web address")
        headers = {"User-Agent": self.user_agent}
        if start:
            headers["Range"] = f"bytes={start}-"
        req = urllib.request.Request(url, headers=headers)
        return _opener.open(req, timeout=READ_TIMEOUT)

    @staticmethod
    def _size_from(resp, start):
        """The whole file's size from the answer's headers (0 when it doesn't say)."""
        whole = re.search(r"/(\d+)\s*$", resp.headers.get("Content-Range") or "")
        if whole:
            return int(whole.group(1))
        length = resp.headers.get("Content-Length") or ""
        return start + int(length) if length.isdigit() else 0

    def _write(self, out, data):
        out.write(data)
        self.size += len(data)
        self._last_data = time.monotonic()
        if self.size % (64 << 20) < len(data) and shutil.disk_usage(os.path.dirname(self.path)).free < MIN_FREE:
            raise RecordingError("The disk is almost full")

    def run(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "ab") as out:
                self._record(out)
            if self._stop.is_set():
                self.state = "stopped"
            elif self.size == 0:
                self.state, self.error = "failed", self.error or "The provider sent nothing"
            else:
                self.state = "done"
        except RecordingError as e:
            self.error = str(e)
            self.state = "stopped" if self.size else "failed"
        except OSError as e:  # the folder can't be written, and the like
            self.error = f"Couldn't save the file: {e.strerror or e}"
            self.state = "stopped" if self.size else "failed"
        if self.state == "failed" and self.size == 0:
            try:
                os.remove(self.path)
            except OSError:
                pass

    def _record(self, out):
        failures = 0
        while not self._over():
            try:
                start = self.size if self.resumable else 0
                with self._open(self.url, start) as resp:
                    if start and getattr(resp, "status", 200) != 206:  # the server can't continue: start again
                        out.truncate(0)
                        self.size = start = 0
                    if self.resumable:
                        self.total = self._size_from(resp, start) or self.total
                    kind = (resp.headers.get("Content-Type") or "").lower()
                    first = resp.read(CHUNK)
                    hls = "mpegurl" in kind or first.lstrip().startswith(b"#EXTM3U")
                    if hls:
                        self.resumable = False
                        self._hls(resp.geturl(), first + resp.read(HLS_MAX_PLAYLIST), out)
                    else:
                        if first:
                            self._write(out, first)
                        self._copy(resp, out)
                failures = 0
                if not self.live:
                    if self.resumable and self.total and self.size < self.total:
                        raise ConnectionError("the download ended early")  # carry on from where it stopped
                    return  # the file's end
            except RecordingError:
                raise
            except (OSError, urllib.error.URLError, ValueError) as e:  # dropped, refused, timed out
                failures += 1
                self.error = f"Reconnecting: {getattr(e, 'reason', None) or e}"
                if not self.live:
                    if failures >= (8 if self.resumable else 4):
                        raise RecordingError(f"The server stopped sending: {getattr(e, 'reason', None) or e}")
                    if not self.resumable:
                        out.truncate(0)  # an archive download starts again from its beginning: no repeated part
                        self.size = 0
                        self._done.clear()
            if self.live and time.monotonic() - self._last_data > MAX_SILENT:
                raise RecordingError("The channel sent nothing for two minutes")
            self._stop.wait(RETRY_PAUSE)
        self.error = "" if self.size else self.error

    def _copy(self, resp, out):
        read = resp.read1 if hasattr(resp, "read1") else resp.read
        while not self._over():
            data = read(CHUNK)
            if not data:
                return
            self._write(out, data)

    # HLS: a playlist of short segments, fetched one after another
    def _hls(self, url, text, out):
        lines = text.decode("utf-8", "replace").splitlines()
        if any(line.startswith("#EXT-X-STREAM-INF") for line in lines):  # a list of qualities: take the best
            best, bandwidth = None, -1
            for i, line in enumerate(lines):
                if line.startswith("#EXT-X-STREAM-INF"):
                    m = re.search(r"BANDWIDTH=(\d+)", line)
                    nxt = next((x.strip() for x in lines[i + 1:] if x.strip() and not x.startswith("#")), None)
                    if nxt and (int(m.group(1)) if m else 0) > bandwidth:
                        best, bandwidth = urllib.parse.urljoin(url, nxt), int(m.group(1)) if m else 0
            if not best:
                raise RecordingError("The stream's playlist lists no video")
            url, lines = best, None
        done = self._done
        while not self._over():
            if lines is None:
                with self._open(url) as resp:
                    lines = resp.read(HLS_MAX_PLAYLIST).decode("utf-8", "replace").splitlines()
            target, ended, segments = 6.0, False, []
            for line in lines:
                line = line.strip()
                if line.startswith("#EXT-X-TARGETDURATION:"):
                    target = float(line.split(":", 1)[1] or 6)
                elif line.startswith("#EXT-X-KEY") and "METHOD=NONE" not in line:
                    raise RecordingError("This stream is encrypted, so it can't be recorded")
                elif line.startswith("#EXT-X-ENDLIST"):
                    ended = True
                elif line and not line.startswith("#"):
                    segments.append(urllib.parse.urljoin(url, line))
            for segment in segments:
                if segment in done or self._over():
                    continue
                with self._open(segment) as resp:  # _open refuses anything but http and https
                    self._copy(resp, out)
                done.add(segment)
            if ended:
                self.live = False
                return
            lines = None
            self._stop.wait(max(1.0, target / 2))


class KeepAwake:
    """Keep the computer from going to sleep while something records (the screen may still turn off)."""

    def __init__(self):
        self._on = False
        self._process = None

    def set(self, on):
        if on == self._on:
            return
        self._on = on
        import sys
        if sys.platform == "win32":
            import ctypes
            ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
        elif sys.platform == "darwin":
            import subprocess
            if on:
                try:  # -i: no idle sleep, -w: only while StreamPilot runs
                    self._process = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])
                except OSError:
                    self._process = None
            elif self._process is not None:
                self._process.terminate()
                self._process = None

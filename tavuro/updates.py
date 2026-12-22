"""New versions of Tavuro itself: the check, the card that tells about one, and the update by one click.

Each release carries update.json: its version and its installer's size and SHA-256, signed with a private key that never
leaves the maintainer's computer (tools/release_key.py). Nothing unsigned is trusted, so whoever took over the GitHub
account still couldn't send anyone a fake update. Only the installed Windows app updates itself; every other copy opens
the download page.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from . import APP_NAME, APP_VERSION, diagnostics, i18n, icons, rtl, system
from .common import THEME
from .i18n import tr
from .web import ssl_context

RELEASES = "https://github.com/alanazi8/Tavuro/releases"
# A second key can stand here while an old one is being replaced.
PUBLIC_KEYS = ("uvuGZBNMlj1k6N3GNPaNU59ry+R0SiHMAldrg9Ba4xE=",)
SIGNED_AS = b"Tavuro update 1\n"
VERSION_RE = re.compile(r"\d{1,4}(\.\d{1,4}){1,3}")
MAX_INFO = 64 << 10
MAX_SETUP = 600 << 20
DAY = 86400
EVERY = {"daily": DAY, "weekly": 7 * DAY}
FIRST_CHECK_MS, LOOK_MS = 20_000, 30 * 60_000
RETRY = 6 * 3600


class UpdateError(Exception):
    pass


def version_key(text):
    if not isinstance(text, str) or not VERSION_RE.fullmatch(text):
        raise UpdateError(tr("the update information isn't valid"))
    parts = [int(p) for p in text.split(".")]
    return tuple(parts + [0] * (4 - len(parts)))


def read_info(raw, keys=None):
    """{"version", "size", "sha256"} from update.json, once its signature is right."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    invalid = UpdateError(tr("the update information isn't valid"))
    try:
        outer = json.loads(raw)
        signed, signature = outer["signed"].encode(), base64.b64decode(outer["signature"], validate=True)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise invalid from None
    for key in PUBLIC_KEYS if keys is None else keys:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(signature, SIGNED_AS + signed)
            break
        except (InvalidSignature, ValueError):
            continue
    else:
        raise UpdateError(tr("the update isn't signed by Tavuro's maker"))
    try:
        info = json.loads(signed)
        app, version, size, digest = info["app"], info["version"], info["size"], info["sha256"]
    except (ValueError, KeyError, TypeError):
        raise invalid from None
    version_key(version)
    if app != "Tavuro" or type(size) is not int or not 0 < size <= MAX_SETUP or not re.fullmatch(
            r"[0-9a-f]{64}", str(digest)):
        raise invalid
    return {"version": version, "size": size, "sha256": digest}


def is_newer(version, than=APP_VERSION):
    return version_key(version) > version_key(than)


def _open(url):
    request = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    return urllib.request.urlopen(request, timeout=30, context=ssl_context())


def _reason(error):
    if isinstance(error, UpdateError):
        return str(error)
    if isinstance(error, urllib.error.HTTPError):
        return tr("GitHub has no update information") if error.code == 404 else f"HTTP {error.code}"
    return str(getattr(error, "reason", None) or error)


def fetch_info():
    with _open(f"{RELEASES}/latest/download/update.json") as response:
        raw = response.read(MAX_INFO + 1)
    if len(raw) > MAX_INFO:
        raise UpdateError(tr("the update information isn't valid"))
    return read_info(raw)


SETUP_NAME = "Tavuro-Setup.exe"   # the same in every release, so the README can link to the newest one


def release_page(version=""):
    return f"{RELEASES}/tag/v{version}" if version else f"{RELEASES}/latest"


def updates_dir():
    return system.data_dir() / "updates"


def matches(path, info):
    try:
        if path.stat().st_size != info["size"]:
            return False
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == info["sha256"]
    except OSError:
        return False


def download(info, progress=lambda _percent: None, stopped=lambda: False):
    """The installer's path, checked against the signed information; None when stopped."""
    folder = updates_dir()
    path = folder / SETUP_NAME
    if matches(path, info):
        return path
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    part, done, digest = path.with_suffix(".part"), 0, hashlib.sha256()
    with _open(f"{RELEASES}/download/v{info['version']}/{path.name}") as response, open(part, "wb") as out:
        while chunk := response.read(1 << 18):
            if stopped():
                break
            done += len(chunk)
            if done > info["size"]:
                break
            out.write(chunk)
            digest.update(chunk)
            progress(100 * done // info["size"])
    if stopped():
        shutil.rmtree(folder, ignore_errors=True)
        return None
    if done != info["size"] or digest.hexdigest() != info["sha256"]:
        shutil.rmtree(folder, ignore_errors=True)
        raise UpdateError(tr("the download is damaged or isn't the published file"))
    os.replace(part, path)
    return path


def app_folder():
    return Path(sys.executable).resolve().parent


def can_install():
    """Only a copy the installer made: it leaves its uninstaller next to the app."""
    return (system.WINDOWS and getattr(sys, "frozen", False) and system.portable_dir() is None
            and (app_folder() / "unins000.exe").is_file())


def start_installer(path, info):
    """Runs the installer, which waits for this app to close, replaces it and opens it again."""
    if not matches(path, info):  # anything could have touched the file since the download
        raise UpdateError(tr("the download is damaged or isn't the published file"))
    import ctypes
    ctypes.windll.kernel32.SetDllDirectoryW(None)  # PyInstaller's; the installer would look for DLLs in our folder
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))}
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if str(app_folder()) not in p)
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=1", f"/DIR={app_folder()}",
                      f"/LOG={path.parent / 'install.log'}"], cwd=str(path.parent), env=env, close_fds=True)


class _Check(QThread):
    done = Signal(object, str)

    def run(self):
        try:
            self.done.emit(fetch_info(), "")
        except (OSError, ValueError, UpdateError) as e:
            self.done.emit(None, _reason(e))


class _Download(QThread):
    progress = Signal(int)
    done = Signal(object, str)

    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.info = info

    def run(self):
        last = [-1]

        def progress(percent):
            if percent != last[0]:
                last[0] = percent
                self.progress.emit(percent)
        try:
            self.done.emit(download(self.info, progress, self.isInterruptionRequested), "")
        except (OSError, ValueError, UpdateError) as e:
            self.done.emit(None, _reason(e))


class Updates(QObject):
    """When to look, and what to do about what's found. `settings` keeps the last check and the skipped version."""
    found = Signal(dict)
    status = Signal(str)       # for Settings › Updates
    progress = Signal(int)
    ready = Signal(object, dict)
    failed = Signal(str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.every = "daily"
        self.asked = False
        self._check = self._download = None
        self._tried = None
        self._timer = QTimer(self, interval=LOOK_MS, timeout=self.look)

    def start(self):
        self._timer.start()
        QTimer.singleShot(FIRST_CHECK_MS, self.look)

    def note_version(self):
        """The version before this one, if this is the first start after an update."""
        before = str(self.settings.value("update/version") or "")
        self.settings.setValue("update/version", APP_VERSION)
        if before == APP_VERSION:
            return ""
        shutil.rmtree(updates_dir(), ignore_errors=True)
        try:
            return before if before and is_newer(APP_VERSION, before) else ""
        except UpdateError:
            return ""

    def last_check(self):
        try:
            return float(self.settings.value("update/last_check", 0) or 0)
        except (TypeError, ValueError):
            return 0.0

    def due(self, now=None):
        now = time.time() if now is None else now
        every = EVERY.get(self.every)
        return every is not None and not 0 <= now - self.last_check() < every

    def look(self):
        if self.due() and (self._tried is None or time.monotonic() - self._tried > RETRY):
            self.check(asked=False)

    def check(self, asked=True):
        self.asked = self.asked or asked
        if self._check is not None:
            return
        self._tried = time.monotonic()
        self.status.emit(tr("Checking…"))
        self._check = _Check(self)
        self._check.done.connect(self._on_checked)
        self._check.start()

    def _on_checked(self, info, error):
        asked, self.asked = self.asked, False
        self._check.wait()
        self._check.deleteLater()
        self._check = None
        if info is None:
            diagnostics.log.info("Update check failed: %s", error)
            self.status.emit(tr("Couldn't check: {error}", error=error))
            return
        self.settings.setValue("update/last_check", time.time())
        if not is_newer(info["version"]):
            self.status.emit(tr("You have the newest version."))
            return
        self.status.emit(tr("Version {version} is available.", version=info["version"]))
        if asked or str(self.settings.value("update/skip") or "") != info["version"]:
            self.found.emit(info)

    def skip(self, info):
        self.settings.setValue("update/skip", info["version"])

    def download(self, info):
        if self._download is not None:
            return
        self._download = _Download(info, self)
        self._download.progress.connect(self.progress)
        self._download.done.connect(self._on_downloaded)
        self._download.start()

    def _on_downloaded(self, path, error):
        info = self._download.info
        self._download.wait()
        self._download.deleteLater()
        self._download = None
        if path is not None:
            self.ready.emit(path, info)
        elif error:
            diagnostics.log.info("Update download failed: %s", error)
            self.failed.emit(error)

    def cancel(self):
        if self._download is not None:
            self._download.requestInterruption()

    def stop(self):
        self._timer.stop()
        for thread in (self._check, self._download):
            if thread is not None:
                thread.requestInterruption()
                thread.wait(5000)


class UpdateCard(QFrame):
    """In the window's corner, over whatever is there, and only in the window: never over the picture in fullscreen."""
    updateRequested = Signal(dict)
    installRequested = Signal(object, dict)
    skipRequested = Signal(dict)
    cancelRequested = Signal()

    def __init__(self, parent):
        super().__init__(parent, objectName="Toast")
        self.info, self.path = None, None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*[THEME.px(n) for n in (18, 14, 18, 14)])
        layout.setSpacing(THEME.px(8))
        head = QHBoxLayout()
        head.setSpacing(THEME.px(8))
        self.mark = QLabel()
        self.title = QLabel(objectName="Title", textFormat=Qt.PlainText, wordWrap=True)
        head.addWidget(self.mark, 0, Qt.AlignTop)
        head.addWidget(self.title, 1)
        layout.addLayout(head)
        self.detail = QLabel(objectName="Dim", textFormat=Qt.PlainText, wordWrap=True)
        layout.addWidget(self.detail)
        self.bar = QProgressBar(textVisible=False)
        self.bar.setFixedHeight(THEME.px(6))
        layout.addWidget(self.bar)
        self.rows = [QHBoxLayout(), QHBoxLayout()]
        for row in self.rows:
            row.setSpacing(THEME.px(8))
            layout.addLayout(row)
        self.setFixedWidth(THEME.px(400))
        self.hide()

    def _show(self, title, detail, buttons, more=(), percent=None):
        self.setStyleSheet(f"#Toast {{ border: 2px solid {THEME.colors['accent']}; }} QLabel {{ background: transparent; }}")
        self.mark.setPixmap(icons.pixmap("download", THEME.px(20), THEME.accent))
        self.title.setText(i18n.shown(title))
        self.detail.setText(i18n.shown(detail))
        self.bar.setVisible(percent is not None)
        self.bar.setValue(percent or 0)
        for row, items in zip(self.rows, (buttons, more)):
            while row.count():
                item = row.takeAt(0)
                if item.widget() is not None:
                    item.widget().hide()
                    item.widget().deleteLater()
            for i, (text, slot) in enumerate(items):
                button = QPushButton(text, objectName="Primary" if row is self.rows[0] and i == 0 else "Flat",
                                     clicked=lambda _=False, run=slot: run())
                button.setFocusPolicy(Qt.NoFocus)  # the arrow keys and Enter stay with the lists
                row.addWidget(button)
                button.ensurePolished()  # its font and padding, before the card's height is worked out
                button.setMinimumHeight(max(THEME.px(36), button.sizeHint().height()))
                button.show()  # in a card that's already open, the height leaves out what isn't shown yet
            row.addStretch()
        self.show_again()

    def show_again(self):
        self.place()
        self.show()
        self.raise_()

    def place(self):
        self.layout().invalidate()
        self.setFixedHeight(self.layout().totalHeightForWidth(self.width()))
        area, gap = self.parentWidget().rect(), THEME.px(24)
        x = area.left() + gap if rtl.mirrored() else area.right() - self.width() - gap
        self.move(x, area.bottom() - self.height() - gap - THEME.px(28))

    def show_found(self, info):
        self.info = info
        more = [(tr("What's new"), self._open_page), (tr("Skip this version"), self._skip)]
        title = tr("Tavuro {version} is here", version=info["version"])
        if can_install():
            self._show(title, tr("You have {version}. The update downloads {size:.0f} MB, then Tavuro closes and "
                                 "opens again by itself. Your playlists and settings stay.", version=APP_VERSION,
                                 size=info["size"] / 1e6),
                       [(tr("Update"), lambda: self.updateRequested.emit(info)), (tr("Not now"), self.hide)], more)
        else:
            self._show(title, tr("You have {version}. Get the new one from the download page.", version=APP_VERSION),
                       [(tr("Open the download page"), self._open_page), (tr("Not now"), self.hide)], more[1:])

    def show_progress(self, percent):
        if self.bar.isVisible() and percent:
            self.bar.setValue(percent)
            return
        self._show(tr("Downloading Tavuro {version}…", version=self.info["version"]),
                   tr("You can keep watching meanwhile."), [(tr("Cancel"), self._cancel)], percent=percent)

    def show_ready(self, path, info, why=""):
        self.path, self.info = path, info
        self._show(tr("Tavuro {version} is ready", version=info["version"]),
                   why or tr("Tavuro closes for a moment, then opens again."),
                   [(tr("Restart and update"), lambda: self.installRequested.emit(path, info)),
                    (tr("Not now"), self.hide)])

    def show_failed(self, error):
        self._show(tr("The update didn't work"), tr("{error}. You can get it from the download page instead.",
                                                    error=error[:1].upper() + error[1:].rstrip(".")),
                   [(tr("Open the download page"), self._open_page), (tr("Close"), self.hide)])

    def _open_page(self):
        QDesktopServices.openUrl(QUrl(release_page(self.info["version"] if self.info else "")))

    def _skip(self):
        self.hide()
        self.skipRequested.emit(self.info)

    def _cancel(self):
        self.hide()
        self.cancelRequested.emit()

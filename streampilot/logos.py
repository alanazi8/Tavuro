"""Asynchronous channel-logo loader with a disk cache and an in-memory LRU.

Requests are served newest-first so the rows currently on screen load before
rows the user already scrolled past.
"""
from collections import OrderedDict, deque

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkDiskCache, QNetworkReply, QNetworkRequest

from .db import data_dir

MAX_ACTIVE = 8
MAX_QUEUED = 200
MAX_PIXMAPS = 3000
MAX_IMAGE_BYTES = 10 << 20


def image_format(head):
    """Qt's name for the image format these first bytes start, or None: anything else is never decoded."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if head.startswith(b"\xff\xd8\xff"):
        return "JPG"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "GIF"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"
    return None


class LogoCache(QObject):
    changed = Signal()

    def __init__(self, parent=None, size=QSize(64, 40), cache_name="logo-cache", max_pixmaps=MAX_PIXMAPS):
        super().__init__(parent)
        self._size = size
        self._max_pixmaps = max_pixmaps
        self._nam = QNetworkAccessManager(self)
        disk = QNetworkDiskCache(self)
        disk.setCacheDirectory(str(data_dir() / cache_name))
        disk.setMaximumCacheSize(200 * 1024 * 1024)
        self._nam.setCache(disk)
        self._pixmaps = OrderedDict()
        self._queue = deque()
        self._waiting = set()   # queued or in flight
        self._failed = set()
        self._active = 0
        # Coalesce repaint notifications so a burst of logos causes one repaint.
        self._notify = QTimer(self, singleShot=True, interval=60, timeout=self.changed.emit)

    def set_size(self, size):
        """Change the size images are scaled to; they reload from the disk cache."""
        if size != self._size:
            self._size = size
            self._pixmaps.clear()
            self._failed.clear()
            self._notify.start()

    def get(self, url):
        if not url:
            return None
        pixmap = self._pixmaps.get(url)
        if pixmap is not None:
            self._pixmaps.move_to_end(url)
            return pixmap
        if url not in self._waiting and url not in self._failed and url.startswith(("http://", "https://")):
            self._waiting.add(url)
            self._queue.append(url)
            while len(self._queue) > MAX_QUEUED:
                self._waiting.discard(self._queue.popleft())
            self._pump()
        return None

    def _pump(self):
        while self._active < MAX_ACTIVE and self._queue:
            url = self._queue.pop()
            req = QNetworkRequest(QUrl(url))
            req.setAttribute(QNetworkRequest.CacheLoadControlAttribute, QNetworkRequest.PreferCache)
            req.setTransferTimeout(15000)
            reply = self._nam.get(req)
            reply.downloadProgress.connect(lambda got, _total, r=reply: got > MAX_IMAGE_BYTES and r.abort())
            reply.finished.connect(lambda r=reply, u=url: self._finished(r, u))
            self._active += 1

    def _finished(self, reply, url):
        self._active -= 1
        self._waiting.discard(url)
        image = QImage()
        if reply.error() == QNetworkReply.NoError:
            data = reply.readAll()
            kind = image_format(data.left(12).data())
            if kind:
                image.loadFromData(data, kind)
        reply.deleteLater()
        if image.isNull():
            self._failed.add(url)
        else:
            scaled = image.scaled(self._size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._pixmaps[url] = QPixmap.fromImage(scaled)
            if len(self._pixmaps) > self._max_pixmaps:
                self._pixmaps.popitem(last=False)
            self._notify.start()
        self._pump()

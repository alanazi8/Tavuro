import os

from PySide6.QtCore import QFile, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from . import APP_NAME, i18n, icons
from .i18n import tr
from .banner import time_range
from .common import THEME, day_and_time, day_name, rich_safe

STATUS = {
    "scheduled": tr("Waiting"), "recording": tr("● Recording"), "done": tr("Done"), "stopped": tr("Stopped early"),
    "failed": tr("Failed"), "missed": tr("Missed (StreamPilot was closed)"),
}
DOWNLOAD_STATUS = dict(STATUS, scheduled=tr("Waiting (one download at a time)"), recording=tr("↓ Downloading"),
                       stopped=tr("Stopped early"), missed=tr("Missed"))
RED = QColor("#ef4444")


def size_text(size):
    if size >= 1e9:
        return tr("{n:.2f} GB", n=size / 1e9)
    return tr("{n:.0f} MB", n=size / 1e6) if size else ""


class RecordingsDialog(QDialog):
    playRequested = Signal(object)
    stopRequested = Signal(int)
    cancelRequested = Signal(int)
    resumeRequested = Signal(int)
    folderRequested = Signal()

    def __init__(self, lib, live_sizes, parent=None):
        super().__init__(parent)
        self.lib, self.live_sizes = lib, live_sizes
        self.setWindowTitle(tr("Recordings"))
        self.resize(THEME.px(980), THEME.px(520))
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        self.empty = QLabel(tr("Nothing recorded yet. Right-click a program in the TV guide, a schedule or search › "
                               "Record, or right-click the video while watching."), objectName="Dim", wordWrap=True)
        layout.addWidget(self.empty)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([tr("Program"), tr("Channel / series"), tr("When"), tr("Status"),
                                              tr("Size")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(THEME.px(34))
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in (1, 2, 3, 4):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemDoubleClicked.connect(lambda _item: self._play())
        layout.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        self.play_button = QPushButton("  " + tr("Play"), clicked=self._play)
        self.play_button.setIcon(icons.icon("play", selected_color=None))
        self.stop_button = QPushButton("  " + tr("Stop recording"), clicked=self._stop)
        self.stop_button.setIcon(icons.icon("stop", selected_color=None))
        self.delete_button = QPushButton(tr("Delete…"), clicked=self._delete)
        folder = QPushButton("  " + tr("Open folder"), clicked=lambda: self.folderRequested.emit())
        folder.setIcon(icons.icon("folder", selected_color=None))
        close = QPushButton(tr("Close"), clicked=self.accept)
        for b in (self.play_button, self.stop_button, self.delete_button, folder):
            b.setMinimumHeight(THEME.px(36))
            buttons.addWidget(b)
        buttons.addStretch()
        close.setMinimumHeight(THEME.px(36))
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self._rows = []
        self.refresh()
        self._timer = QTimer(self, interval=2000, timeout=self.refresh)
        self._timer.start()

    def _selected(self):
        i = self.table.currentRow()
        return self._rows[i] if 0 <= i < len(self._rows) and self.table.selectionModel().hasSelection() else None

    def refresh(self):
        keep = self._selected()
        keep_id = keep["id"] if keep else None
        self._rows = list(self.lib.recordings())
        sizes = self.live_sizes()
        self.table.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            download = r["kind"] in ("movie", "episode")
            kind = ("  " + tr("(from the archive)")) if r["kind"] == "catchup" else ""
            when = (tr("Added {when}", when=day_and_time(r["start"])) if download
                    else i18n.shown(f"{day_name(r['start'])}  {time_range(r['start'], r['stop'])}"))
            status = (DOWNLOAD_STATUS if download else STATUS).get(r["status"], r["status"])
            if r["error"] and r["status"] in ("failed", "stopped", "recording"):
                status += f": {r['error']}"
            size, total = sizes.get(r["id"], (r["size"], 0))
            size_cell = size_text(size)
            if r["status"] == "recording" and total:
                size_cell = tr("{size} of {total}  ({percent}%)", size=size_text(size), total=size_text(total),
                               percent=100 * size // total)
            channel = tr("Movie") if r["kind"] == "movie" else r["channel"]
            cells = [i18n.shown(i18n.iso(r["title"]) or tr("Recording")) + kind, i18n.shown(channel), when, status,
                     size_cell]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                # Titles and channel names come from the provider: escaped, as tooltips render HTML
                item.setToolTip(rich_safe(r["path"] if col == 0 and r["path"] else text))
                if col == 3 and r["status"] == "recording":
                    item.setForeground(RED)
                if col == 0 and r["status"] in ("done", "stopped", "recording"):
                    item.setIcon(icons.icon("play", selected_color=None))
                self.table.setItem(i, col, item)
            if r["id"] == keep_id:
                self.table.selectRow(i)
        self.empty.setVisible(not self._rows)
        self._update_buttons()

    def _update_buttons(self):
        r = self._selected()
        has_file = bool(r and r["path"] and os.path.exists(r["path"]))
        self.play_button.setEnabled(has_file)
        download = bool(r and r["kind"] in ("movie", "episode"))
        resumable = download and r["status"] in ("stopped", "failed")
        self.stop_button.setEnabled(bool(r and r["status"] in ("scheduled", "recording")) or resumable)
        self.stop_button.setText("  " + (tr("Resume download") if resumable else
                                         tr("Cancel") if r and r["status"] == "scheduled" else
                                         tr("Stop download") if download else tr("Stop recording")))
        self.delete_button.setEnabled(bool(r) and r["status"] != "recording")

    def _play(self):
        r = self._selected()
        if r and r["path"] and os.path.exists(r["path"]):
            self.playRequested.emit(r)
            self.accept()

    def _stop(self):
        r = self._selected()
        if r is None:
            return
        if r["kind"] in ("movie", "episode") and r["status"] in ("stopped", "failed"):
            self.resumeRequested.emit(r["id"])
        elif r["status"] == "scheduled":
            self.cancelRequested.emit(r["id"])
        elif r["status"] == "recording":
            self.stopRequested.emit(r["id"])
        self.refresh()

    def _delete(self):
        r = self._selected()
        if r is None:
            return
        has_file = bool(r["path"] and os.path.exists(r["path"]))
        title = r["title"] or tr("Recording")
        text = (tr("Delete “{title}”?\n\nThe file goes to the Recycle Bin / Trash.", title=title)
                if has_file else tr("Take “{title}” off the list?", title=title))
        if QMessageBox.question(self, APP_NAME, rich_safe(text)) != QMessageBox.Yes:
            return
        if has_file and not QFile.moveToTrash(r["path"]):
            QMessageBox.warning(self, APP_NAME, tr("The file couldn't be moved to the Recycle Bin / Trash. It may be "
                                   "open in another program."))
            return
        self.lib.delete_recording(r["id"])
        self.refresh()


def open_folder(folder):
    os.makedirs(folder, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

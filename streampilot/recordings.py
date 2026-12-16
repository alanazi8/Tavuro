"""The Recordings window: what's waiting to record, recording now, and done, with Play, Stop, Delete and the folder."""
import os

from PySide6.QtCore import QFile, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from . import APP_NAME, icons
from .common import THEME, day_name, hhmm, rich_safe

STATUS = {
    "scheduled": "Waiting", "recording": "● Recording", "done": "Done", "stopped": "Stopped early",
    "failed": "Failed", "missed": "Missed (StreamPilot was closed)",
}
DOWNLOAD_STATUS = dict(STATUS, scheduled="Waiting (one download at a time)", recording="↓ Downloading",
                       stopped="Stopped early", missed="Missed")
RED = QColor("#ef4444")


def size_text(size):
    return f"{size / 1e9:.2f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB" if size else ""


class RecordingsDialog(QDialog):
    """Opened from the Recordings button; it refreshes itself while open."""

    playRequested = Signal(object)    # a recordings row
    stopRequested = Signal(int)       # recording id: stop now, keep what's saved
    cancelRequested = Signal(int)     # recording id: a waiting one, taken off the list
    resumeRequested = Signal(int)     # recording id: a stopped or failed download, carried on
    folderRequested = Signal()

    def __init__(self, lib, live_sizes, parent=None):
        """live_sizes(): {recording id: (bytes so far, whole size or 0)} for the ones recording now."""
        super().__init__(parent)
        self.lib, self.live_sizes = lib, live_sizes
        self.setWindowTitle("Recordings")
        self.resize(THEME.px(980), THEME.px(520))
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        self.empty = QLabel("Nothing recorded yet. Right-click a program in the TV guide, a schedule or search › "
                            "Record, or right-click the video while watching.", objectName="Dim", wordWrap=True)
        layout.addWidget(self.empty)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Program", "Channel / series", "When", "Status", "Size"])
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
        self.play_button = QPushButton("  Play", clicked=self._play)
        self.play_button.setIcon(icons.icon("play", selected_color=None))
        self.stop_button = QPushButton("  Stop recording", clicked=self._stop)
        self.stop_button.setIcon(icons.icon("stop", selected_color=None))
        self.delete_button = QPushButton("Delete…", clicked=self._delete)
        folder = QPushButton("  Open folder", clicked=lambda: self.folderRequested.emit())
        folder.setIcon(icons.icon("folder", selected_color=None))
        close = QPushButton("Close", clicked=self.accept)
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
            kind = "  (from the archive)" if r["kind"] == "catchup" else ""
            when = (f"Added {day_name(r['start'])}  {hhmm(r['start'])}" if download
                    else f"{day_name(r['start'])}  {hhmm(r['start'])} – {hhmm(r['stop'])}")
            status = (DOWNLOAD_STATUS if download else STATUS).get(r["status"], r["status"])
            if r["error"] and r["status"] in ("failed", "stopped", "recording"):
                status += f": {r['error']}"
            size, total = sizes.get(r["id"], (r["size"], 0))
            size_cell = size_text(size)
            if r["status"] == "recording" and total:
                size_cell = f"{size_text(size)} of {size_text(total)}  ({100 * size // total}%)"
            cells = [(r["title"] or "Recording") + kind, r["channel"], when, status, size_cell]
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
        self.stop_button.setText("  Resume download" if resumable else "  Cancel" if r and r["status"] == "scheduled"
                                 else "  Stop download" if download else "  Stop recording")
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
        text = (f"Delete “{r['title'] or 'this recording'}”?\n\nThe file goes to the Recycle Bin / Trash."
                if has_file else f"Take “{r['title'] or 'this recording'}” off the list?")
        if QMessageBox.question(self, APP_NAME, rich_safe(text)) != QMessageBox.Yes:
            return
        if has_file and not QFile.moveToTrash(r["path"]):
            QMessageBox.warning(self, APP_NAME, "The file couldn't be moved to the Recycle Bin / Trash. It may be "
                                "open in another program.")
            return
        self.lib.delete_recording(r["id"])
        self.refresh()


def open_folder(folder):
    os.makedirs(folder, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

"""Shortcuts and help (F1): the keys grouped by what you're doing, in cards across a wide, short window."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from . import APP_NAME, APP_VERSION, icons
from .common import THEME

# (title, icon, [(keys, what they do)]). Keys separated by " / " show as separate key caps.
SECTIONS = [
    ("Getting around", "all", [
        ("Ctrl+1 / Ctrl+2 / Ctrl+3", "Live TV, Movies, Series"),
        ("Ctrl+G", "TV Guide"),
        ("Ctrl+F", "Search everything"),
        ("↑ ↓ ← →", "Move around (← to categories)"),
        ("Enter", "Play, again for fullscreen"),
        ("Esc / Backspace", "Go back"),
        ("Ctrl+D", "Favorite on or off"),
        ("F5", "Update what's on show"),
        ("Shift+F5", "Update everything"),
        ("Ctrl+,", "Settings"),
    ]),
    ("Live TV", "live", [
        ("0 – 9", "Jump to a channel number"),
        ("L", "Last channel"),
        ("PgUp / PgDn", "Previous / next channel"),
        ("← →", "Volume (fullscreen)"),
        ("I", "Info banner"),
        ("G", "TV guide (from fullscreen)"),
    ]),
    ("TV Guide", "guide", [
        ("↑ ↓", "Channels"),
        ("← →", "Programmes"),
        ("Home", "Back to now"),
        ("Enter", "Play now, watch past, or remind me"),
        ("Shift+Wheel", "Scroll through time"),
        ("W", "Watch a reminded programme"),
        ("Right-click", "Record, or download from the archive"),
    ]),
    ("Movies, episodes and catch-up", "movie", [
        ("← →", "Back / forward 10 seconds (Settings › Player)"),
        ("Shift+← / Shift+→", "Back / forward 1 minute"),
        ("↑ ↓", "Volume (fullscreen)"),
        ("[ / ]", "Slower / faster (0.5× – 2×)"),
        ("Home", "Start over"),
        ("PgUp / PgDn", "Previous / next episode"),
        ("Enter", "Banner, again to pause"),
        ("L", "Catch-up: back to live"),
    ]),
    ("Player", "play", [
        ("Space", "Pause or play"),
        ("F / F11", "Fullscreen on or off"),
        ("+ / − / Wheel", "Volume, up to 200%"),
        ("M", "Mute (fullscreen)"),
        ("A / S", "Audio / subtitle track (fullscreen)"),
        ("Right-click", "Tracks, speed, picture shape, sleep timer, info"),
        ("Subtitles menu", "Load a subtitle file (.srt …)"),
    ]),
    ("Lists and categories", "folder", [
        ("Right-click", "Hide, lock or move a category"),
        ("Drag", "Your own category order"),
        ("Click search", "Recent searches"),
        ("Edge tab", "Hide or show the categories"),
        ("Sort buttons", "Order categories and lists"),
    ]),
]
COLUMNS = 3


def key_chips(keys):
    """Keys as small key caps, right-aligned: "PgUp / PgDn" → [PgUp] [PgDn]."""
    row = QHBoxLayout()
    row.setSpacing(4)
    row.setContentsMargins(0, 0, 0, 0)
    row.addStretch()
    for key in keys.split(" / "):
        row.addWidget(QLabel(key, objectName="Key", textFormat=Qt.PlainText))
    return row


class HelpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — shortcuts and help")
        screen = parent.screen().availableGeometry() if parent is not None and parent.screen() else None
        width = min(THEME.px(1320), int(screen.width() * 0.92)) if screen else THEME.px(1320)
        self.resize(width, min(THEME.px(680), int(screen.height() * 0.9)) if screen else THEME.px(680))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        head = QHBoxLayout()
        head.addWidget(QLabel("Shortcuts and help", objectName="Title"))
        head.addStretch()
        self.filter = QLineEdit(placeholderText="Find a shortcut…  (for example: volume, subtitles, guide)",
                                clearButtonEnabled=True)
        self.filter.addAction(icons.icon("search", THEME.dim, selected_color=None), QLineEdit.LeadingPosition)
        self.filter.setMinimumWidth(THEME.px(380))
        self.filter.textChanged.connect(self._apply_filter)
        head.addWidget(self.filter)
        layout.addLayout(head)

        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        self.cards, self.rows = [], []  # rows: (card, widgets, searchable text)
        for i, (title, icon_name, entries) in enumerate(SECTIONS):
            card = QFrame(objectName="Card")
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 14, 16, 14)
            box.setSpacing(8)
            heading = QHBoxLayout()
            mark = QLabel()
            mark.setPixmap(icons.pixmap(icon_name, THEME.px(18), THEME.accent))
            heading.addWidget(mark)
            heading.addWidget(QLabel(title, objectName="NowTitle"), 1)
            box.addLayout(heading)
            table = QGridLayout()
            table.setHorizontalSpacing(12)
            table.setVerticalSpacing(5)
            table.setColumnStretch(0, 1)
            for r, (keys, text) in enumerate(entries):
                chips = QWidget()
                chips.setLayout(key_chips(keys))
                what = QLabel(text, wordWrap=True, textFormat=Qt.PlainText)
                table.addWidget(what, r, 0, Qt.AlignVCenter)  # what it does first, then the keys
                table.addWidget(chips, r, 1, Qt.AlignVCenter | Qt.AlignRight)
                self.rows.append((card, (chips, what), f"{title} {keys} {text}".casefold()))
            box.addLayout(table)
            box.addStretch()
            grid.addWidget(card, i // COLUMNS, i % COLUMNS)
            self.cards.append(card)
        for c in range(COLUMNS):
            grid.setColumnStretch(c, 1)
        self.nothing = QLabel("No shortcut matches. Try another word.", objectName="Dim", alignment=Qt.AlignCenter)
        self.nothing.hide()
        grid.addWidget(self.nothing, grid.rowCount(), 0, 1, COLUMNS)
        grid.setRowStretch(grid.rowCount(), 1)
        scroll = QScrollArea(widgetResizable=True, frameShape=QScrollArea.NoFrame)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        foot = QHBoxLayout()
        foot.addWidget(QLabel(f"{APP_NAME} {APP_VERSION}  ·  Free software (GNU GPL v3 or later), no warranty: see "
                              "LICENSE next to the app  ·  A player only: it comes with no channels",
                              objectName="Dim", wordWrap=True), 1)
        logs = QPushButton("Open logs folder", clicked=self._open_logs)
        logs.setToolTip("streampilot.log, and freeze.log or crash.log if StreamPilot ever froze or crashed. "
                        "Logins and stream addresses are left out.")
        foot.addWidget(logs)
        close = QPushButton("Close", clicked=self.accept)
        close.setDefault(True)
        foot.addWidget(close)
        layout.addLayout(foot)

    @staticmethod
    def _open_logs():
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from . import diagnostics
        if diagnostics.folder():
            QDesktopServices.openUrl(QUrl.fromLocalFile(diagnostics.folder()))

    def _apply_filter(self, text):
        words = text.casefold().split()
        shown = set()
        for card, widgets, haystack in self.rows:
            visible = all(w in haystack for w in words)
            for widget in widgets:
                widget.setVisible(visible)
            if visible:
                shown.add(card)
        for card in self.cards:
            card.setVisible(card in shown)
        self.nothing.setVisible(not shown)

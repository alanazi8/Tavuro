import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from . import APP_NAME, APP_VERSION, REPOSITORY, i18n, icons, rtl
from .i18n import tr
from .common import THEME, open_repository

SECTIONS = [
    (tr("Getting around"), "all", [
        ("Ctrl+1 / Ctrl+2 / Ctrl+3", tr("Live TV, Movies, Series")),
        ("Ctrl+G", tr("TV Guide")),
        ("Ctrl+F", tr("Search everything")),
        ("↑ ↓ ← →", tr("Move around (← to categories)")),
        ("Enter", tr("Play, again for fullscreen")),
        ("Esc / Backspace", tr("Go back")),
        ("Ctrl+D", tr("Favorite on or off")),
        ("F5", tr("Update what's on show")),
        ("Shift+F5", tr("Update everything")),
        ("Ctrl+,", tr("Settings")),
    ]),
    (tr("Live TV"), "live", [
        ("0 – 9", tr("Jump to a channel number")),
        ("L", tr("Last channel")),
        ("PgUp / PgDn", tr("Previous / next channel")),
        ("← →", tr("Volume (fullscreen)")),
        ("I", tr("Info banner")),
        ("G", tr("TV guide (from fullscreen)")),
    ]),
    (tr("TV Guide"), "guide", [
        ("↑ ↓", tr("Channels")),
        ("← →", tr("Programs")),
        ("Home", tr("Back to now")),
        ("Enter", tr("Play now, watch past, or remind me")),
        (tr("Shift+Wheel"), tr("Scroll through time")),
        ("W", tr("Watch a reminded program")),
        (tr("Right-click"), tr("Record, or download from the archive")),
    ]),
    (tr("Movies, episodes and catch-up"), "movie", [
        ("← →", tr("Back / forward 10 seconds (Settings › Player)")),
        ("Shift+← / Shift+→", tr("Back / forward 1 minute")),
        ("↑ ↓", tr("Volume (fullscreen)")),
        ("[ / ]", tr("Slower / faster (0.5× – 2×)")),
        ("Home", tr("Start over")),
        ("PgUp / PgDn", tr("Previous / next episode")),
        ("Enter", tr("Banner, again to pause")),
        ("L", tr("Catch-up: back to live")),
    ]),
    (tr("Player"), "play", [
        ("Space", tr("Pause or play")),
        ("F / F11", tr("Fullscreen on or off")),
        (tr("+ / − / Wheel"), tr("Volume, up to 200%")),
        ("M", tr("Mute (fullscreen)")),
        ("A / S", tr("Audio / subtitle track (fullscreen)")),
        (tr("Right-click"), tr("Tracks, speed, picture shape, sleep timer, info")),
        (tr("Subtitles menu"), tr("Load a subtitle file (.srt …)")),
    ]),
    (tr("Lists and categories"), "folder", [
        (tr("Right-click"), tr("Hide, lock or move a category")),
        (tr("Drag"), tr("Your own category order")),
        (tr("Click search"), tr("Recent searches")),
        (tr("Edge tab"), tr("Hide or show the categories")),
        (tr("Sort buttons"), tr("Order categories and lists")),
    ]),
]
COLUMNS = 3
NOTICE = tr("Tavuro is a media player only. It doesn't include, provide, sell or link to any channels, streams or "
            "subscriptions. You're responsible for what you add to it and for having the right to watch it. Please don't "
            "use it to watch content without permission. Tavuro isn't affiliated with any TV provider.")
PERSONAL = tr("I made this app to be useful and to do good, and I don't condone using it for anything that displeases God.")
FULL_NOTICE = "\n\n".join((
    NOTICE,
    tr("Recording and downloading are for your own use, where the law and your provider allow it."),
    tr("Tavuro doesn't host any content, so a request to remove something has to go to whoever hosts it."),
    tr("Channel names, logos and other trademarks belong to their owners."),
    PERSONAL))


def key_chips(keys):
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
        self.setWindowTitle(tr("{app} — shortcuts and help", app=APP_NAME))
        screen = parent.screen().availableGeometry() if parent is not None and parent.screen() else None
        width = min(THEME.px(1320), int(screen.width() * 0.92)) if screen else THEME.px(1320)
        self.resize(width, min(THEME.px(680), int(screen.height() * 0.9)) if screen else THEME.px(680))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        head = QHBoxLayout()
        head.addWidget(QLabel(tr("Shortcuts and help"), objectName="Title"))
        head.addStretch()
        self.filter = QLineEdit(placeholderText=tr("Find a shortcut…  (for example: volume, subtitles, guide)"),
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
        self.cards, self.rows = [], []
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
                chips = QWidget() if i18n.ARABIC_RE.search(keys) else rtl.ltr(QWidget())
                chips.setLayout(key_chips(keys))
                what = QLabel(text, wordWrap=True, textFormat=Qt.PlainText)
                table.addWidget(what, r, 0, Qt.AlignVCenter)
                table.addWidget(chips, r, 1, Qt.AlignVCenter | Qt.AlignRight)
                self.rows.append((card, (chips, what), f"{title} {keys} {text}".casefold()))
            box.addLayout(table)
            box.addStretch()
            grid.addWidget(card, i // COLUMNS, i % COLUMNS)
            self.cards.append(card)
        for c in range(COLUMNS):
            grid.setColumnStretch(c, 1)
        self.nothing = QLabel(tr("No shortcut matches. Try another word."), objectName="Dim", alignment=Qt.AlignCenter)
        self.nothing.hide()
        grid.addWidget(self.nothing, grid.rowCount(), 0, 1, COLUMNS)
        grid.setRowStretch(grid.rowCount(), 1)
        scroll = QScrollArea(widgetResizable=True, frameShape=QScrollArea.NoFrame)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        foot = QHBoxLayout()
        about = html.escape(tr("{app} {version}  ·  Free software (GNU GPL v3 or later), no warranty: see "
                               "LICENSE next to the app  ·  A player only: it comes with no channels",
                               app=APP_NAME, version=APP_VERSION)).replace("  ", "&nbsp; ")
        link = f'<a href="{REPOSITORY}" style="color:{THEME.dim.name()}">{APP_VERSION}</a>'
        self.about = QLabel(i18n.rich(about.replace(APP_VERSION, link, 1)), objectName="Dim", wordWrap=True,
                            textFormat=Qt.RichText)
        self.about.linkActivated.connect(lambda _url: open_repository())
        foot.addWidget(self.about, 1)
        foot.addWidget(QPushButton(tr("Legal notice"), clicked=self.show_notice))
        logs = QPushButton(tr("Open logs folder"), clicked=self._open_logs)
        logs.setToolTip(tr("tavuro.log, and freeze.log or crash.log if Tavuro ever froze or crashed. "
                           "Logins and stream addresses are left out."))
        foot.addWidget(logs)
        close = QPushButton(tr("Close"), clicked=self.accept)
        close.setDefault(True)
        foot.addWidget(close)
        layout.addLayout(foot)

    def show_notice(self):
        QMessageBox.information(self, tr("Legal notice"), FULL_NOTICE)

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

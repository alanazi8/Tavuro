"""Search everywhere: one row of results each for Live TV, movies, series and the TV guide, each scrolling sideways."""
import time

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListView, QMenu, QPushButton, QScrollArea, QStyle,
    QStyledItemDelegate, QVBoxLayout, QWidget,
)

from . import db
from .common import ROW_ROLE, THEME, RowModel, when_text
from .vod import PosterDelegate, two_lines

LIVE = "live"
RESULT_LIMIT = 500  # per row; the heading gives the full count
SECTIONS = [(LIVE, "Live TV"), (db.EPG, "TV guide"), (db.CATCHUP, "Catch-up"), (db.MOVIE, "Movies"),
            (db.SERIES, "Series")]
CARD_KINDS = (LIVE, db.EPG, db.CATCHUP)  # the rows drawn as cards rather than posters


def _int(text):
    text = str(text or "").strip()
    return int(text) if text.isdigit() else None


def _rating(row):
    try:
        value = float(row["rating"] or 0)
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 10 else None  # some panels send vote counts or 0-100 scores


def _imdb(row):
    rating, votes = row["imdb_rating"], row["imdb_votes"] or 0
    return None if rating is None else (votes * rating + db.IMDB_MIN_VOTES * db.IMDB_MEAN) / (votes + db.IMDB_MIN_VOTES)


def _added(row):
    xid = _int(row["xid"])  # Xtream ids grow as titles are added: the order when the provider sends no date
    return None if not row["added"] and xid is None else (row["added"] or 0, xid or 0)


# Each row's sort choices: key -> (label, sort value of a row (None: has none, goes last), newest/highest first
# by default). The arrow next to the choice flips the order.
NAME = ("Name", lambda r: db.title_key(r["name"]), False)
PREFIX = ("Prefix", lambda r: db.prefix_key(r["name"]), False)
TITLE = ("Title", lambda r: db.title_key(r["title"]), False)
CHANNEL = ("Channel", lambda r: db.title_key(r["name"]), False)
VOD = {
    "added": ("Date added", _added, True),
    "year": ("Year", lambda r: _int(r["year"]), True),
    "name": NAME,
    "prefix": PREFIX,
    "rating": ("Rating", _rating, True),
    "imdb": ("IMDb rating", _imdb, True),
    "default": ("Provider order", lambda r: r["num"], False),
}
SEARCH_SORTS = {
    LIVE: {"number": ("Channel number", lambda r: r["num"], False), "name": NAME, "prefix": PREFIX},
    db.EPG: {"time": ("Time", lambda r: r["start"], False), "title": TITLE, "channel": CHANNEL},
    db.CATCHUP: {"time": ("Time", lambda r: r["start"], True), "title": TITLE, "channel": CHANNEL},
    db.MOVIE: VOD,
    db.SERIES: VOD,
}


def sort_results(rows, kind, key, descending):
    """The results in this order; rows without the value (no year, no rating …) last either way. Ties go by name."""
    _label, value, _desc = SEARCH_SORTS[kind][key]
    name = (lambda r: db.title_key(r["title"])) if kind in (db.EPG, db.CATCHUP) else (lambda r: db.title_key(r["name"]))
    keyed = [(value(r), r) for r in rows]
    have = sorted(((v, name(r), r) for v, r in keyed if v is not None), key=lambda t: (t[0], t[1]), reverse=descending)
    return [t[2] for t in have] + sorted((r for v, r in keyed if v is None), key=name)


class ChannelCardDelegate(QStyledItemDelegate):
    """A channel as a card: logo, name, and what's on now."""

    def __init__(self, view, model, logos):
        super().__init__(view)
        self.view, self.model, self.logos = view, model, logos

    @staticmethod
    def card_size():
        return QSize(THEME.px(184), THEME.px(158))

    def sizeHint(self, option, index):
        return self.card_size()

    def _card(self, p, option):
        """Draw the card's background and selection; returns its rectangle."""
        t = THEME
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = option.rect.adjusted(6, 8, -6, -6)
        p.setPen(Qt.NoPen)
        p.setBrush(t.hover if option.state & QStyle.State_MouseOver else t.input)
        p.drawRoundedRect(r, 10, 10)
        if option.state & QStyle.State_Selected:
            p.setPen(QPen(t.accent if self.view.hasFocus() else t.outline, 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 10, 10)
        return r

    def _logo(self, p, row, box):
        t = THEME
        pixmap = self.logos.get(row["logo"])
        if pixmap is not None:
            size = pixmap.size().scaled(box.size(), Qt.KeepAspectRatio) if (
                pixmap.width() > box.width() or pixmap.height() > box.height()) else pixmap.size()
            p.drawPixmap(QRect(box.x() + (box.width() - size.width()) // 2,
                               box.y() + (box.height() - size.height()) // 2, size.width(), size.height()), pixmap)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(128, 128, 128, 40))
            p.drawRoundedRect(box, 8, 8)
            p.setPen(t.dim)
            p.setFont(t.font(12, QFont.Bold))
            p.drawText(box, Qt.AlignCenter, "".join(w[0] for w in row["name"].split()[:2]).upper() or "?")

    def paint(self, p, option, index):
        row = index.data(ROW_ROLE)
        if row is None:
            return
        t = THEME
        p.save()
        r = self._card(p, option)
        box = QRect(r.x() + 12, r.y() + 12, r.width() - 24, t.px(62))
        self._logo(p, row, box)
        name = row["name"]
        if row["id"] == self.model.playing_id:
            name = "▶  " + name
        if row["name"] in self.model.favorites:
            name += "  ★"
        x, width = r.x() + 10, r.width() - 20
        font = t.font(9, QFont.DemiBold)
        fm = QFontMetrics(font)
        line1, line2 = two_lines(fm, name, width)
        p.setFont(font)
        p.setPen(t.text)
        y = box.bottom() + t.px(8)
        p.drawText(QRect(x, y, width, fm.height()), Qt.AlignHCenter | Qt.AlignTop, line1)
        if line2:
            p.drawText(QRect(x, y + fm.height(), width, fm.height()), Qt.AlignHCenter | Qt.AlignTop, line2)
        if row["now_title"]:
            small = t.font(8)
            sfm = QFontMetrics(small)
            p.setFont(small)
            p.setPen(t.dim)
            p.drawText(QRect(x, r.bottom() - sfm.height() - 6, width, sfm.height()), Qt.AlignHCenter | Qt.AlignTop,
                       sfm.elidedText(row["now_title"], Qt.ElideRight, width))
        p.restore()


class ProgrammeCardDelegate(ChannelCardDelegate):
    """A programme as a card: channel logo, title, when it airs and on which channel."""

    @staticmethod
    def card_size():
        return QSize(THEME.px(236), THEME.px(158))

    def paint(self, p, option, index):
        row = index.data(ROW_ROLE)
        if row is None:
            return
        t = THEME
        p.save()
        r = self._card(p, option)
        self._logo(p, row, QRect(r.x() + 12, r.y() + 12, r.width() - 24, t.px(40)))
        x, width = r.x() + 10, r.width() - 20
        font = t.font(9, QFont.DemiBold)
        fm = QFontMetrics(font)
        line1, line2 = two_lines(fm, row["title"], width)
        p.setFont(font)
        p.setPen(t.text)
        y = r.y() + 12 + t.px(40) + t.px(6)
        p.drawText(QRect(x, y, width, fm.height()), Qt.AlignHCenter | Qt.AlignTop, line1)
        if line2:
            p.drawText(QRect(x, y + fm.height(), width, fm.height()), Qt.AlignHCenter | Qt.AlignTop, line2)
        small = t.font(8)
        sfm = QFontMetrics(small)
        p.setFont(small)
        bottom = r.bottom() - sfm.height() - 6
        p.setPen(t.accent_text if row["start"] <= time.time() < row["stop"] else t.text)
        p.drawText(QRect(x, bottom - sfm.height(), width, sfm.height()), Qt.AlignHCenter | Qt.AlignTop,
                   sfm.elidedText(when_text(row["start"], row["stop"]), Qt.ElideRight, width))
        p.setPen(t.dim)
        p.drawText(QRect(x, bottom, width, sfm.height()), Qt.AlignHCenter | Qt.AlignTop,
                   sfm.elidedText(row["name"], Qt.ElideRight, width))
        p.restore()


class ResultRow(QListView):
    """One row of results. ↑ ↓ ask to move to the row above or below; the mouse wheel scrolls sideways."""

    moveRow = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(False)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.horizontalScrollBar().setSingleStep(48)

    def keyPressEvent(self, event):
        plain = not event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier)  # arrows carry Keypad
        if plain and event.key() in (Qt.Key_Up, Qt.Key_Down):
            self.moveRow.emit(-1 if event.key() == Qt.Key_Up else 1)
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event):
        bar = self.horizontalScrollBar()
        delta = event.angleDelta().x() or event.angleDelta().y()
        if bar.maximum() > 0 and delta:
            bar.setValue(bar.value() - delta)
            event.accept()
        else:
            event.ignore()  # nothing to scroll sideways: the page scrolls instead


class SearchPage(QScrollArea):
    """Search: “wwe”
         Live TV:  12      [card] [card] [card] …
         TV guide:  8      [card] [card] …
         Catch-up:  4      [card] [card] …
         Movies:  3        [poster] [poster] …
         Series:  1        [poster]
    """

    selected = Signal(str, object)                # kind, row: the highlighted result changed
    activated = Signal(str, object, list, int)    # kind, row, the row's results, index (Enter / double-click)
    menuRequested = Signal(str, object, object)   # kind, row, global position
    focusSearch = Signal()                        # ↑ from the top row

    def __init__(self, logos, posters, parent=None, settings=None):
        super().__init__(parent)
        self.settings = settings  # remembers each row's order (QSettings); None in tests
        self.show_imdb = True
        self.sorts = {}           # kind -> [sort key, descending]
        self._results = {}        # kind -> every result, as found
        self.sort_buttons = {}    # kind -> (sort button, collapse arrow)
        self.collapsed = {}       # kind -> True when only the row's heading shows
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(14, 10, 8, 10)
        layout.setSpacing(4)
        self.title = QLabel(objectName="Title")
        layout.addWidget(self.title)
        self.empty = QLabel(objectName="Dim", wordWrap=True)
        layout.addWidget(self.empty)
        self.sections = {}
        self._text = None
        self._last = None  # kind of the row that had focus last
        for kind, label in SECTIONS:
            header = QWidget()
            line = QHBoxLayout(header)
            line.setContentsMargins(0, 10, 0, 2)
            line.setSpacing(8)
            count = QLabel(objectName="NowTitle")
            choice = QPushButton(clicked=lambda _=False, k=kind: self._sort_menu(k))
            arrow = QPushButton(clicked=lambda _=False, k=kind: self._toggle(k))
            for button in (choice, arrow):
                button.setFocusPolicy(Qt.NoFocus)  # ↑ ↓ keep moving between the rows
                button.setCursor(Qt.PointingHandCursor)
            line.addWidget(count)
            line.addWidget(arrow)
            line.addSpacing(10)
            line.addWidget(choice)
            line.addStretch(1)
            header.count = count
            self.sort_buttons[kind] = (choice, arrow)
            self.sorts[kind] = self._saved_sort(kind)
            self.collapsed[kind] = self._saved_flag(f"search_collapsed/{kind}")
            self._update_sort_buttons(kind)
            model = RowModel(self, key={LIVE: "id", db.EPG: "pid", db.CATCHUP: "pid"}.get(kind, "xid"))
            view = ResultRow()
            view.setModel(model)
            if kind in CARD_KINDS:
                delegate = (ChannelCardDelegate if kind == LIVE else ProgrammeCardDelegate)(view, model, logos)
                logos.changed.connect(view.viewport().update)
            else:
                delegate = PosterDelegate(view, model, posters)
                posters.changed.connect(view.viewport().update)
            view.setItemDelegate(delegate)
            view.activated.connect(lambda index, k=kind: self._activate(k, index))
            view.selectionModel().currentChanged.connect(lambda cur, _prev, k=kind: self._current_changed(k, cur))
            view.moveRow.connect(lambda step, k=kind: self._move_row(k, step))
            view.customContextMenuRequested.connect(lambda pos, k=kind: self._menu(k, pos))
            view.installEventFilter(self)
            layout.addWidget(header)
            layout.addWidget(view)
            self.sections[kind] = (label, header, view, model, delegate)
        layout.addStretch(1)
        self.setWidget(body)
        self.apply_theme()

    def views(self):
        return [s[2] for s in self.sections.values()]

    def apply_theme(self, show_imdb=None):
        bar = THEME.px(14) + 8  # the horizontal scroll bar and its margins
        if show_imdb is not None:
            self.show_imdb = show_imdb
        for kind, (choice, arrow) in self.sort_buttons.items():
            choice.setMinimumHeight(THEME.px(34))
            arrow.setMinimumSize(THEME.px(42), THEME.px(34))
            if self.sorts[kind][0] == "imdb" and not self.show_imdb:  # IMDb ratings switched off
                self._set_sort(kind, "rating")
        for kind, (_label, _header, view, _model, delegate) in self.sections.items():
            if kind in CARD_KINDS:
                view.setFixedHeight(ChannelCardDelegate.card_size().height() + bar)
            else:
                view.setFixedHeight(THEME.cell.height() + bar)
                if show_imdb is not None:
                    delegate.show_imdb = show_imdb
            view.doItemsLayout()
            view.viewport().update()

    def show_results(self, text, results, favorites):
        """results / favorites: kind -> rows / favorite set. A new text starts every row at its beginning."""
        new = text != self._text
        self._text = text
        self.title.setText(f"Search:  “{text}”")
        total = 0
        for kind, section in self.sections.items():
            self._results[kind] = list(results.get(kind) or [])
            total += len(self._results[kind])
            section[3].favorites = favorites.get(kind, set())
            self._fill(kind, start=new)
        if len(text) < 2:
            self.empty.setText("Type at least 2 letters to search Live TV, Movies, Series and the TV guide.")
        else:
            self.empty.setText(f"Nothing in Live TV, Movies, Series or the TV guide matches “{text}”."
                               if not total else "")
        self.empty.setVisible(not total)
        if new:
            self.verticalScrollBar().setValue(0)

    def _fill(self, kind, start):
        """Show this row's results in its chosen order. start: from the beginning, else the highlight stays put."""
        label, header, view, model, _delegate = self.sections[kind]
        rows = self._results.get(kind) or []
        current = view.currentIndex().data(ROW_ROLE)
        keep = None if start or current is None else current[model.key]
        key, descending = self.sorts[kind]
        model.set_rows(sort_results(rows, kind, key, descending)[:RESULT_LIMIT])
        more = f"   (showing the first {RESULT_LIMIT:,})" if len(rows) > RESULT_LIMIT else ""
        header.count.setText(f"<b>{label}:</b>&nbsp;&nbsp;{len(rows):,}{more}")
        header.setVisible(bool(rows))
        view.setVisible(bool(rows) and not self.collapsed[kind])
        self.sort_buttons[kind][0].setVisible(not self.collapsed[kind])
        if rows:
            i = max(0, model.row_of(lambda r: r[model.key] == keep)) if keep is not None else 0
            view.selectionModel().blockSignals(True)
            view.setCurrentIndex(model.index(min(i, len(model.rows) - 1)))
            view.selectionModel().blockSignals(False)
            view.viewport().update()
            if start:
                view.horizontalScrollBar().setValue(0)

    # Each row's order: a choice (Date added, Name …) and an arrow that flips it
    def _saved_sort(self, kind):
        choices = SEARCH_SORTS[kind]
        key, _, way = str(self.settings.value(f"search_sort/{kind}", "") if self.settings else "").partition(":")
        if key not in choices:
            # Year, newest first: same-year titles by name, so "UFC 334" comes before "UFC 333" even when the
            # provider added them the other way round.
            key = "year" if kind in (db.MOVIE, db.SERIES) else next(iter(choices))
            way = ""
        return [key, way == "desc" if way in ("asc", "desc") else choices[key][2]]

    def _set_sort(self, kind, key, descending=None):
        self.sorts[kind] = [key, SEARCH_SORTS[kind][key][2] if descending is None else descending]
        if self.settings is not None:
            self.settings.setValue(f"search_sort/{kind}", f"{key}:{'desc' if self.sorts[kind][1] else 'asc'}")
        self._update_sort_buttons(kind)
        if kind in self._results:
            self._fill(kind, start=True)

    def _saved_flag(self, name):
        return bool(self.settings) and str(self.settings.value(name, False)).lower() in ("true", "1")

    def _toggle(self, kind):
        """Collapse the row to its heading, or open it again."""
        self.collapsed[kind] = not self.collapsed[kind]
        if self.settings is not None:
            self.settings.setValue(f"search_collapsed/{kind}", self.collapsed[kind])
        view = self.sections[kind][2]
        if self.collapsed[kind] and view.hasFocus():  # the highlight moves to the nearest open row
            order = list(self.sections)
            here = order.index(kind)
            open_ = sorted(self._visible_kinds(), key=lambda k: (order.index(k) < here, abs(order.index(k) - here)))
            self.sections[open_[0]][2].setFocus() if open_ else self.focusSearch.emit()
        self._update_sort_buttons(kind)
        self._fill(kind, start=False)

    def _sort_menu(self, kind):
        choice = self.sort_buttons[kind][0]
        key, descending = self.sorts[kind]
        menu = QMenu(self)
        for k, (label, _value, _desc) in SEARCH_SORTS[kind].items():
            if k == "imdb" and not self.show_imdb:
                continue
            action = menu.addAction(label, lambda k=k: self._set_sort(kind, k))
            action.setCheckable(True)
            action.setChecked(key == k)
        menu.addSeparator()
        for way in (False, True):
            action = menu.addAction(self._direction(kind, key, way), lambda w=way: self._set_sort(kind, key, w))
            action.setCheckable(True)
            action.setChecked(descending == way)
        menu.exec(choice.mapToGlobal(choice.rect().bottomLeft()))

    def _update_sort_buttons(self, kind):
        choice, arrow = self.sort_buttons[kind]
        key, descending = self.sorts[kind]
        label = SEARCH_SORTS[kind][key][0]
        choice.setText(f"Sort: {label}, {self._direction(kind, key, descending).lower()}  ▾")
        choice.setToolTip("How this row is ordered. Click to change it.")
        arrow.setText("▼" if self.collapsed[kind] else "▲")
        arrow.setToolTip("Show these results" if self.collapsed[kind] else "Hide these results")

    @staticmethod
    def _direction(kind, key, descending):
        """The order in words: "Newest first", "A to Z" …"""
        if key in ("name", "prefix", "title", "channel"):
            return "Z to A" if descending else "A to Z"
        if key == "time":
            return "Latest first" if descending else "Earliest first"
        if key in ("added", "year"):
            return "Newest first" if descending else "Oldest first"
        if key in ("rating", "imdb"):
            return "Highest first" if descending else "Lowest first"
        return "Last to first" if descending else "First to last"

    def set_favorites(self, kind, favorites):
        model = self.sections[kind][3]
        model.favorites = favorites
        model.refresh_all()

    def set_playing(self, live_id, movie_xid):
        for kind, playing in ((LIVE, live_id), (db.MOVIE, movie_xid)):
            model = self.sections[kind][3]
            if model.playing_id != playing:
                model.playing_id = playing
                model.refresh_all()

    def current(self):
        """(kind, row) of the highlighted result in the row used last, or (None, None)."""
        kind = self._last if self._last in self.sections else None
        if kind is None:
            return None, None
        return kind, self.sections[kind][2].currentIndex().data(ROW_ROLE)

    def _visible_kinds(self):
        return [k for k, s in self.sections.items() if s[3].rows and not self.collapsed[k]]

    def focus_current(self):
        """Focus the row used last (else the first with results); False when there are no results."""
        kinds = self._visible_kinds()
        if not kinds:
            return False
        self.sections[self._last if self._last in kinds else kinds[0]][2].setFocus()
        return True

    def _move_row(self, kind, step):
        kinds = self._visible_kinds()
        i = kinds.index(kind) + step if kind in kinds else 0
        if i < 0:
            self.focusSearch.emit()
        elif i < len(kinds):
            view = self.sections[kinds[i]][2]
            view.setFocus()
            self.ensureWidgetVisible(view, 0, 40)

    def _current_changed(self, kind, index):
        view = self.sections[kind][2]
        if view.hasFocus() and index.isValid():
            self.selected.emit(kind, index.data(ROW_ROLE))

    def _activate(self, kind, index):
        row = index.data(ROW_ROLE)
        if row is not None:
            self.activated.emit(kind, row, list(self.sections[kind][3].rows), index.row())

    def _menu(self, kind, pos):
        view = self.sections[kind][2]
        index = view.indexAt(pos)
        if index.isValid():
            view.setCurrentIndex(index)
            self.menuRequested.emit(kind, index.data(ROW_ROLE), view.viewport().mapToGlobal(pos))

    def eventFilter(self, obj, event):
        if event.type() == QEvent.FocusIn:
            kind = next((k for k, s in self.sections.items() if s[2] is obj), None)
            if kind is not None:
                self._last = kind
                self.ensureWidgetVisible(obj, 0, 40)
                index = obj.currentIndex()
                if not index.isValid() and obj.model().rowCount():
                    obj.setCurrentIndex(obj.model().index(0))
                elif index.isValid():
                    self.selected.emit(kind, index.data(ROW_ROLE))
        return super().eventFilter(obj, event)

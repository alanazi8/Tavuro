import time

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListView, QMenu, QPushButton, QScrollArea, QStackedWidget,
    QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from . import db, i18n, icons, rtl
from .i18n import tr
from .common import ROW_ROLE, THEME, RowModel, paint_logo, paint_playing, row_look, when_text
from .vod import PosterDelegate, PosterGrid, two_lines

LIVE = "live"
RESULT_LIMIT = 500
SECTIONS = [(LIVE, tr("Live TV")), (db.EPG, tr("TV guide")), (db.CATCHUP, tr("Catch-up")), (db.MOVIE, tr("Movies")),
            (db.SERIES, tr("Series"))]
CARD_KINDS = (LIVE, db.EPG, db.CATCHUP)


def _int(text):
    text = str(text or "").strip()
    return int(text) if text.isdigit() else None


def _rating(row):
    try:
        value = float(row["rating"] or 0)
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 10 else None


def _imdb(row):
    rating, votes = row["imdb_rating"], row["imdb_votes"] or 0
    return None if rating is None else (votes * rating + db.IMDB_MIN_VOTES * db.IMDB_MEAN) / (votes + db.IMDB_MIN_VOTES)


def _added(row):
    xid = _int(row["xid"])
    return None if not row["added"] and xid is None else (row["added"] or 0, xid or 0)


NAME = (tr("Name"), lambda r: db.title_key(r["name"]), False)
PREFIX = (tr("Prefix"), lambda r: db.prefix_key(r["name"]), False)
TITLE = (tr("Title"), lambda r: db.title_key(r["title"]), False)
CHANNEL = (tr("Channel"), lambda r: db.title_key(r["name"]), False)
VOD = {
    "added": (tr("Date added"), _added, True),
    "year": (tr("Year"), lambda r: _int(r["year"]), True),
    "name": NAME,
    "prefix": PREFIX,
    "rating": (tr("Rating"), _rating, True),
    "imdb": (tr("IMDb rating"), _imdb, True),
    "default": (tr("Provider order"), lambda r: r["num"], False),
}
SEARCH_SORTS = {
    LIVE: {"number": (tr("Channel number"), lambda r: r["num"], False), "name": NAME, "prefix": PREFIX},
    db.EPG: {"time": (tr("Time"), lambda r: r["start"], False), "title": TITLE, "channel": CHANNEL},
    db.CATCHUP: {"time": (tr("Time"), lambda r: r["start"], True), "title": TITLE, "channel": CHANNEL},
    db.MOVIE: VOD,
    db.SERIES: VOD,
}


def sort_results(rows, kind, key, descending):
    _label, value, _desc = SEARCH_SORTS[kind][key]
    name = (lambda r: db.title_key(r["title"])) if kind in (db.EPG, db.CATCHUP) else (lambda r: db.title_key(r["name"]))
    keyed = [(value(r), r) for r in rows]
    have = sorted(((v, name(r), r) for v, r in keyed if v is not None), key=lambda t: (t[0], t[1]), reverse=descending)
    return [t[2] for t in have] + sorted((r for v, r in keyed if v is None), key=name)


class ChannelCardDelegate(QStyledItemDelegate):
    def __init__(self, view, model, logos):
        super().__init__(view)
        self.view, self.model, self.logos = view, model, logos

    @staticmethod
    def card_size():
        return QSize(THEME.px(300), THEME.px(86))

    def sizeHint(self, option, index):
        return self.card_size()

    def _card(self, p, option):
        t = THEME
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = option.rect.adjusted(t.px(4), t.px(4), -t.px(4), -t.px(4))
        if not option.state & QStyle.State_Selected:
            p.setPen(Qt.NoPen)
            p.setBrush(t.hover2 if option.state & QStyle.State_MouseOver else t.panel)
            p.drawRoundedRect(QRectF(r), t.px(12), t.px(12))
        ink, dim, spot = row_look(p, r, option.state, self.view.hasFocus(), t.px(12), tick=False)
        if option.state & QStyle.State_Selected and not spot:
            p.setPen(QPen(t.outline, 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(r).adjusted(0.75, 0.75, -0.75, -0.75), t.px(12), t.px(12))
        return r, ink, dim, spot

    def _logo(self, p, row, r):
        t = THEME
        box = QRect(r.x() + t.px(12), r.center().y() - t.px(23), t.px(72), t.px(46))
        paint_logo(p, box, self.logos.get(row["logo"]), row["name"])
        return box.right() + t.px(14)

    def _lines(self, p, x, r, first, second, ink, dim, second_color=None, playing=False, favorite=False):
        t = THEME
        width = r.right() - x - t.px(14)
        font, small = t.font(10, QFont.DemiBold), t.font(9)
        fm, sfm = QFontMetrics(font), QFontMetrics(small)
        top = r.center().y() - (fm.height() + (sfm.height() + t.px(3) if second else 0)) // 2
        if playing:
            step = int(paint_playing(p, x, top + fm.height() / 2, ink if ink != t.text else t.accent, t.px(10)))
            x += step + t.px(7)
            width -= step + t.px(7)
        star = t.px(13) if favorite else 0
        text = fm.elidedText(first, Qt.ElideRight, width - (star + t.px(6) if star else 0))
        p.setFont(font)
        p.setPen(ink)
        p.drawText(QRect(x, top, width, fm.height()), Qt.AlignLeft | Qt.AlignVCenter, text)
        if star:
            p.drawPixmap(x + fm.horizontalAdvance(text) + t.px(6), top + (fm.height() - star) // 2,
                         icons.pixmap("star", star, QColor("#f5c518")))
        if second:
            p.setFont(small)
            p.setPen(second_color or dim)
            p.drawText(QRect(x, top + fm.height() + t.px(3), width, sfm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       sfm.elidedText(second, Qt.ElideRight, width))

    def paint(self, p, option, index):
        row = index.data(ROW_ROLE)
        if row is None:
            return
        p = rtl.mirror(p, option.rect)
        p.save()
        r, ink, dim, _spot = self._card(p, option)
        x = self._logo(p, row, r)
        self._lines(p, x, r, row["name"], row["now_title"] or "", ink, dim,
                    playing=row["id"] == self.model.playing_id, favorite=row["name"] in self.model.favorites)
        p.restore()


class ProgrammeCardDelegate(ChannelCardDelegate):
    @staticmethod
    def card_size():
        return QSize(THEME.px(330), THEME.px(86))

    def paint(self, p, option, index):
        row = index.data(ROW_ROLE)
        if row is None:
            return
        t = THEME
        p = rtl.mirror(p, option.rect)
        p.save()
        r, ink, dim, spot = self._card(p, option)
        x = self._logo(p, row, r)
        airing = row["start"] <= time.time() < row["stop"]
        when = i18n.join([when_text(row["start"], row["stop"]), row["name"]])
        self._lines(p, x, r, row["title"], when, ink, dim,
                    second_color=(t.accent_text if airing and not spot else None))
        p.restore()


class ChannelTileDelegate(QStyledItemDelegate):
    """The cards of "See all" for what has no poster: the channel's logo where a film has its picture."""
    LINES = 1

    def __init__(self, view, model, logos):
        super().__init__(view)
        self.view, self.model, self.logos = view, model, logos

    @staticmethod
    def logo_size():
        return QSize(THEME.px(150), THEME.px(84))

    @classmethod
    def cell(cls):
        name, small = QFontMetrics(cls.name_font()).height(), QFontMetrics(cls.small_font()).height()
        return QSize(THEME.px(236), THEME.px(148) + 2 * name + cls.LINES * (small + THEME.px(3)) + THEME.px(16))

    @staticmethod
    def name_font():
        return THEME.font(10, QFont.DemiBold)

    @staticmethod
    def small_font():
        return THEME.font(9)

    def sizeHint(self, option, index):
        return self.cell().expandedTo(self.view.gridSize())  # the cards share the width of the page

    def _texts(self, row):
        return row["name"], [(row["now_title"] or "", False)]

    def paint(self, p, option, index):
        row = index.data(ROW_ROLE)
        if row is None:
            return
        t = THEME
        p = rtl.mirror(p, option.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = option.rect
        picture = QRect(r.x() + t.px(10), r.y() + t.px(10), r.width() - t.px(20), t.px(126))
        selected, hover = bool(option.state & QStyle.State_Selected), bool(option.state & QStyle.State_MouseOver)
        radius = t.px(10)
        p.setPen(Qt.NoPen)
        p.setBrush(t.tile)
        p.drawRoundedRect(QRectF(picture), radius, radius)
        size = self.logo_size()
        logo = QRect(picture.center().x() - size.width() // 2, picture.center().y() - size.height() // 2,
                     size.width(), size.height())
        paint_logo(p, logo, self.logos.get(row["logo"]), row["name"])
        if selected or hover:
            focused = selected and self.view.hasFocus()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(t.spot if focused else t.outline if selected else t.hover_outline, t.px(3 if focused else 2)))
            gap = t.px(4 if focused else 2)
            p.drawRoundedRect(QRectF(picture).adjusted(-gap, -gap, gap, gap), radius + gap, radius + gap)
        x, y, width = picture.x(), picture.bottom() + t.px(12), picture.width()
        name, lines = self._texts(row)
        font = self.name_font()
        fm = QFontMetrics(font)
        playing = self.model.playing_id is not None and row[self.model.key] == self.model.playing_id
        if playing:
            step = int(paint_playing(p, x, y + fm.height() / 2, t.accent, t.px(10))) + t.px(7)
            x, width = x + step, width - step
        star = t.px(14) if row["name"] in self.model.favorites else 0
        p.setFont(font)
        p.setPen(t.text)
        for line in two_lines(fm, name, width - (star + t.px(6) if star else 0)):
            if line:
                p.drawText(QRect(x, y, width, fm.height()), Qt.AlignLeft | Qt.AlignVCenter, line)
                if star:
                    p.drawPixmap(x + fm.horizontalAdvance(line) + t.px(6), y + (fm.height() - star) // 2,
                                 icons.pixmap("star", star, QColor("#f5c518")))
                    star = 0
                y += fm.height()
        small = self.small_font()
        sfm = QFontMetrics(small)
        p.setFont(small)
        for text, now in lines:
            y += t.px(3)
            p.setPen(t.accent_text if now else t.dim)
            p.drawText(QRect(x, y, width, sfm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       sfm.elidedText(text, Qt.ElideRight, width))
            y += sfm.height()
        p.restore()


class ProgrammeTileDelegate(ChannelTileDelegate):
    LINES = 2

    def _texts(self, row):
        airing = row["start"] <= time.time() < row["stop"]
        return row["title"], [(when_text(row["start"], row["stop"]), airing), (row["name"], False)]


class ResultRow(QListView):
    """Moves sideways by its bar, its two arrows and the keyboard. The wheel always scrolls the page: over a row it
    used to push the results aside instead."""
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
        bar = self.horizontalScrollBar()
        bar.setSingleStep(48)
        bar.installEventFilter(self)
        self._slide = QPropertyAnimation(bar, b"value", self)
        self._slide.setEasingCurve(QEasingCurve.OutCubic)

    def slide(self, step):
        """One screenful of cards on (1) or back (-1), so that the first card shows in full."""
        bar = self.horizontalScrollBar()
        running = self._slide.state() == QPropertyAnimation.Running
        now = self._slide.endValue() if running else bar.value()
        card = max(1, self.sizeHintForColumn(0))
        shown = max(1, self.viewport().width() // card)
        first = now // card if step > 0 else -(-now // card)
        target = max(0, min(bar.maximum(), (first + step * shown) * card))
        self._slide.stop()
        ms = self.style().styleHint(QStyle.SH_Widget_Animation_Duration, None, self)
        if ms <= 0 or not self.isVisible():
            bar.setValue(target)
            return
        self._slide.setDuration(ms)
        self._slide.setStartValue(bar.value())
        self._slide.setEndValue(target)
        self._slide.start()

    def moveCursor(self, action, modifiers):
        return super().moveCursor(rtl.arrow(action), modifiers)

    def keyPressEvent(self, event):
        plain = not event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier)  # arrows carry Keypad
        if plain and event.key() in (Qt.Key_Up, Qt.Key_Down):
            self.moveRow.emit(-1 if event.key() == Qt.Key_Up else 1)
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event):
        event.ignore()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)


class PageTitle(QLabel):
    """Ends in … where there's no room for all of it."""

    def minimumSizeHint(self):
        return QSize(THEME.px(60), super().minimumSizeHint().height())

    def paintEvent(self, _event):
        p = QPainter(self)
        p.drawText(self.rect(), Qt.AlignVCenter | (Qt.AlignRight if rtl.mirrored() else Qt.AlignLeft),
                   self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width()))


class SearchPage(QStackedWidget):
    """A row of results for each kind, and "See all": one kind's results on a page of their own."""
    selected = Signal(str, object)
    activated = Signal(str, object, list, int)
    menuRequested = Signal(str, object, object)
    playRequested = Signal(object)
    focusSearch = Signal()

    def __init__(self, logos, posters, parent=None, settings=None, big_logos=None):
        super().__init__(parent)
        self.settings = settings
        self.show_imdb = True
        self.sorts = {}
        self._results = {}
        self.sort_buttons = {}
        self.orders, self.order_widths = {}, {}
        self.collapsed = {}
        self.move_buttons = {}
        self.all_kind = None
        self._build_all(big_logos or logos, posters)
        self.rows_page = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(*rtl.margins(THEME.px(20), THEME.px(14), THEME.px(10), THEME.px(10)))
        layout.setSpacing(THEME.px(4))
        self.title = QLabel(objectName="SearchTitle", textFormat=Qt.PlainText)
        layout.addWidget(self.title)
        self.empty = QLabel(objectName="Dim", wordWrap=True)
        layout.addWidget(self.empty)
        self.sections = {}
        self._text = None
        self._last = None
        for kind, label in SECTIONS:
            header = QWidget()
            line = QHBoxLayout(header)
            line.setContentsMargins(0, THEME.px(14), 0, THEME.px(2))
            line.setSpacing(THEME.px(6))
            count = QLabel(objectName="RowCount", textFormat=Qt.PlainText)
            choice = QPushButton(clicked=lambda _=False, k=kind: self._sort_menu(k), objectName="ListHeader")
            choice.setProperty("big", True)
            arrow = QPushButton(clicked=lambda _=False, k=kind: self._toggle(k), objectName="IconButton")
            for button in (choice, arrow):
                button.setFocusPolicy(Qt.NoFocus)
                button.setCursor(Qt.PointingHandCursor)
            line.addWidget(arrow)
            line.addWidget(QLabel(label, objectName="RowTitle", textFormat=Qt.PlainText))
            line.addSpacing(THEME.px(6))
            line.addWidget(count)
            line.addStretch(1)
            line.addWidget(choice)
            moves = [QPushButton(objectName="IconButton", toolTip=tip) for tip in (tr("Earlier in this row"),
                                                                                  tr("Later in this row"))]
            every = QPushButton(tr("See all"), objectName="ListHeader", clicked=lambda _=False, k=kind: self.see_all(k))
            every.setProperty("big", True)
            every.setToolTip(tr("Show only these results, on a page of their own"))
            every.setLayoutDirection(Qt.LeftToRight if rtl.mirrored() else Qt.RightToLeft)  # its arrow comes last
            for button in (*moves, every):
                button.setFocusPolicy(Qt.NoFocus)
                button.setCursor(Qt.PointingHandCursor)
                line.addWidget(button)
            for button in moves:
                button.setAccessibleName(button.toolTip())
            self.move_buttons[kind] = (*moves, every)
            header.count = count
            self.sort_buttons[kind] = (choice, arrow)
            self.sorts[kind] = self._saved_sort(kind)
            self.collapsed[kind] = self._saved_flag(f"search_collapsed/{kind}")
            self._update_sort_buttons(kind)
            model = RowModel(self, key={LIVE: "id", db.EPG: "pid", db.CATCHUP: "pid"}.get(kind, "xid"))
            view = ResultRow()
            view.setModel(model)
            model.repaint.connect(view.viewport().update)
            if kind in CARD_KINDS:
                delegate = (ChannelCardDelegate if kind == LIVE else ProgrammeCardDelegate)(view, model, logos)
                logos.changed.connect(view.viewport().update)
            else:
                delegate = PosterDelegate(view, model, posters)
                posters.changed.connect(view.viewport().update)
            view.setItemDelegate(delegate)
            for button, step in zip(moves, (-1, 1)):
                button.clicked.connect(lambda _=False, v=view, n=step: v.slide(n))
            bar = view.horizontalScrollBar()
            bar.rangeChanged.connect(lambda _low, _high, k=kind: (self._update_moves(k), self._fit()))
            bar.valueChanged.connect(lambda _value, k=kind: self._update_moves(k))
            view.activated.connect(lambda index, k=kind: self._activate(k, index))
            view.selectionModel().currentChanged.connect(lambda cur, _prev, k=kind: self._current_changed(k, cur))
            view.moveRow.connect(lambda step, k=kind: self._move_row(k, step))
            view.customContextMenuRequested.connect(lambda pos, k=kind: self._menu(k, pos))
            view.installEventFilter(self)
            layout.addWidget(header)
            layout.addWidget(view)
            self.sections[kind] = (label, header, view, model, delegate)
        layout.addStretch(1)
        self.rows_page.setWidget(body)
        self.addWidget(self.rows_page)
        self.addWidget(self.all_page)
        self.apply_theme()

    def _build_all(self, logos, posters):
        self.all_page = QWidget()
        page = QVBoxLayout(self.all_page)
        page.setContentsMargins(0, THEME.px(8), 0, 0)
        header = self.all_header = QHBoxLayout()
        header.setContentsMargins(THEME.px(8), 0, THEME.px(8), 0)
        header.setSpacing(THEME.px(8))
        self.back = QPushButton(tr("Back"), objectName="Ghost", clicked=lambda: self.close_all())
        self.back.setToolTip(tr("Back to all results  (Esc)"))
        self.all_title = PageTitle(objectName="Title", textFormat=Qt.PlainText)
        self.all_count = QLabel(objectName="RowCount", textFormat=Qt.PlainText)
        self.all_sort = QPushButton(objectName="ListHeader",
                                    clicked=lambda: self._sort_menu(self.all_kind, self.all_sort))
        self.all_sort.setProperty("big", True)
        for button in (self.back, self.all_sort):
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
        header.addWidget(self.back)
        header.addWidget(self.all_title)
        header.addWidget(self.all_count)
        header.addStretch(1)
        header.addWidget(self.all_sort)
        page.addLayout(header)
        self.all_model = RowModel(self)
        grid = self.grid = PosterGrid(objectName="Content")
        grid.setModel(self.all_model)
        grid.setViewMode(QListView.IconMode)
        grid.setResizeMode(QListView.Adjust)
        grid.setMovement(QListView.Static)
        grid.setWrapping(True)
        grid.setUniformItemSizes(True)
        grid.setLayoutMode(QListView.Batched)
        grid.setBatchSize(400)
        grid.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        grid.verticalScrollBar().setSingleStep(48)
        grid.setContextMenuPolicy(Qt.CustomContextMenu)
        grid.customContextMenuRequested.connect(self._all_menu)
        grid.activated.connect(self._all_activated)
        grid.playRequested.connect(lambda index: self.playRequested.emit(index.data(ROW_ROLE)))
        grid.selectionModel().currentChanged.connect(self._all_changed)
        grid.installEventFilter(self)
        pictures = PosterDelegate(grid, self.all_model, posters)
        programmes = ProgrammeTileDelegate(grid, self.all_model, logos)
        self.all_delegates = {LIVE: ChannelTileDelegate(grid, self.all_model, logos), db.EPG: programmes,
                              db.CATCHUP: programmes, db.MOVIE: pictures, db.SERIES: pictures}
        for cache in (logos, posters):
            cache.changed.connect(grid.viewport().update)
        page.addWidget(grid, 1)

    def see_all(self, kind):
        if not self._results.get(kind):
            return
        self.all_kind = self._last = kind
        source = self.sections[kind][3]
        self.all_model.set_rows([])  # what's shown now has other keys
        self.all_model.key, self.all_model.playing_id = source.key, source.playing_id
        self.all_model.favorites = source.favorites
        self.grid.setItemDelegate(self.all_delegates[kind])
        self._fill_all(start=True)
        self.setCurrentWidget(self.all_page)
        self.grid.fit_columns()
        self.grid.setFocus()

    def close_all(self, focus=True):
        """Back to the rows, where they were left. False when they are on show already."""
        if self.all_kind is None:
            return False
        kind, self.all_kind = self.all_kind, None
        self.setCurrentWidget(self.rows_page)
        self.all_model.set_rows([])
        if focus and not self.collapsed[kind]:
            self.sections[kind][2].setFocus()
        return True

    def _fill_all(self, start):
        kind, grid, model = self.all_kind, self.grid, self.all_model
        rows = self._results.get(kind) or []
        current = grid.currentIndex().data(ROW_ROLE)
        keep = None if start or current is None else current[model.key]
        model.set_rows(rows)
        self.all_title.setText(i18n.shown(tr("{kind}: “{text}”", kind=self.sections[kind][0], text=self._text)))
        self.all_count.setText(f"{len(rows):,}")
        self._fit()
        grid.setCurrentIndex(model.index(max(0, model.index_of_key(keep)) if keep is not None else 0))
        if start:
            grid.scrollToTop()

    def shown_rows(self, kind):
        return (self.all_model if kind == self.all_kind else self.sections[kind][3]).rows

    def _all_changed(self, index, _previous):
        if self.all_kind is not None and self.grid.hasFocus() and index.isValid():
            self.selected.emit(self.all_kind, index.data(ROW_ROLE))

    def _all_activated(self, index):
        row = index.data(ROW_ROLE)
        if row is not None:
            self.activated.emit(self.all_kind, row, list(self.all_model.rows), index.row())

    def _all_menu(self, pos):
        index = self.grid.indexAt(pos)
        if index.isValid():
            self.grid.setCurrentIndex(index)
            self.menuRequested.emit(self.all_kind, index.data(ROW_ROLE), self.grid.viewport().mapToGlobal(pos))

    def _update_moves(self, kind):
        bar = self.sections[kind][2].horizontalScrollBar() if kind in self.sections else None
        if bar is None:
            return
        back, on, _every = self.move_buttons[kind]
        more = bar.maximum() > 0 and not self.collapsed[kind]
        for button, name, there in ((back, "chevron_left", bar.value() > 0),
                                    (on, "chevron_right", bar.value() < bar.maximum())):
            button.setVisible(more)
            button.setEnabled(there)
            button.setIcon(icons.icon(rtl.flip(name), THEME.text if there else THEME.hover_outline, selected_color=None))

    def views(self):
        return [s[2] for s in self.sections.values()] + [self.grid]

    def apply_theme(self, show_imdb=None):
        bar = THEME.px(14) + 8
        if show_imdb is not None:
            self.show_imdb = show_imdb
        for kind, (choice, arrow) in self.sort_buttons.items():
            choice.setMinimumHeight(THEME.px(32))
            arrow.setFixedSize(THEME.px(32), THEME.px(32))
            self._update_sort_buttons(kind)
            if self.sorts[kind][0] == "imdb" and not self.show_imdb:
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
        for kind, (back, on, every) in self.move_buttons.items():
            self._update_moves(kind)
            for button in (back, on):
                button.setIconSize(QSize(THEME.px(18), THEME.px(18)))
                button.setFixedSize(THEME.px(36), THEME.px(36))
            every.setIcon(icons.icon(rtl.flip("chevron_right"), THEME.dim, selected_color=None))
            every.setIconSize(QSize(THEME.px(14), THEME.px(14)))
            every.setMinimumHeight(THEME.px(36))
        self.back.setIcon(icons.icon(rtl.flip("chevron_left"), THEME.dim, selected_color=None))
        self.back.setMinimumHeight(THEME.px(36))
        self.all_sort.setMinimumHeight(THEME.px(36))
        if show_imdb is not None:
            self.all_delegates[db.MOVIE].show_imdb = show_imdb
        self._fit()
        self.grid.fit_columns()
        self.grid.doItemsLayout()
        self.grid.viewport().update()

    def in_order(self, results):
        return {kind: sort_results(rows, kind, *self.sorts[kind]) for kind, rows in results.items()}

    def show_results(self, text, results, favorites):
        """results: from in_order"""
        new = text != self._text
        self._text = text
        if new:
            self.close_all(focus=self.grid.hasFocus())
        self.title.setText(tr("Results for “{text}”", text=text))
        total = 0
        for kind, section in self.sections.items():
            self._results[kind] = results.get(kind) or []
            total += len(self._results[kind])
            section[3].favorites = favorites.get(kind, set())
            self._fill(kind, start=new)
        if self.all_kind is not None:
            self.all_model.favorites = self.sections[self.all_kind][3].favorites
            if self._results[self.all_kind]:
                self._fill_all(start=False)
            else:
                self.close_all(focus=self.grid.hasFocus())
        if len(text) < 2:
            self.empty.setText(tr("Type at least 2 letters to search Live TV, Movies, Series and the TV guide."))
        else:
            self.empty.setText(tr("Nothing in Live TV, Movies, Series or the TV guide matches “{text}”.", text=text)
                               if not total else "")
        self.empty.setVisible(not total)
        if new:
            self.rows_page.verticalScrollBar().setValue(0)

    def _fill(self, kind, start):
        _label, header, view, model, _delegate = self.sections[kind]
        rows = self._results.get(kind) or []
        current = view.currentIndex().data(ROW_ROLE)
        keep = None if start or current is None else current[model.key]
        model.set_rows(rows[:RESULT_LIMIT])
        header.count.setText(f"{len(rows):,}")
        header.count.setToolTip(tr("This row has the first {n:,}. See all shows the rest too.", n=RESULT_LIMIT)
                                if len(rows) > RESULT_LIMIT else "")
        header.setVisible(bool(rows))
        view.setVisible(bool(rows) and not self.collapsed[kind])
        self.move_buttons[kind][2].setVisible(not self.collapsed[kind])
        self._update_moves(kind)
        self._fit()
        if rows:
            i = max(0, model.row_of(lambda r: r[model.key] == keep)) if keep is not None else 0
            view.selectionModel().blockSignals(True)
            view.setCurrentIndex(model.index(min(i, len(model.rows) - 1)))
            view.selectionModel().blockSignals(False)
            view.viewport().update()
            if start:
                view.horizontalScrollBar().setValue(0)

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
            self._results[kind] = sort_results(self._results[kind], kind, *self.sorts[kind])
            self._fill(kind, start=True)
            if kind == self.all_kind:
                self._fill_all(start=True)

    def _saved_flag(self, name):
        return bool(self.settings) and str(self.settings.value(name, False)).lower() in ("true", "1")

    def _toggle(self, kind):
        self.collapsed[kind] = not self.collapsed[kind]
        if self.settings is not None:
            self.settings.setValue(f"search_collapsed/{kind}", self.collapsed[kind])
        view = self.sections[kind][2]
        if self.collapsed[kind] and view.hasFocus():
            order = list(self.sections)
            here = order.index(kind)
            open_ = sorted(self._visible_kinds(), key=lambda k: (order.index(k) < here, abs(order.index(k) - here)))
            self.sections[open_[0]][2].setFocus() if open_ else self.focusSearch.emit()
        self._update_sort_buttons(kind)
        self._fill(kind, start=False)

    def _sort_menu(self, kind, button=None):
        choice = button or self.sort_buttons[kind][0]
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
        rtl.popup_below(menu, choice)

    def _update_sort_buttons(self, kind):
        choice, arrow = self.sort_buttons[kind]
        key, descending = self.sorts[kind]
        label = SEARCH_SORTS[kind][key][0]
        way = self._direction(kind, key, descending)
        way = way.lower() if i18n.language() == "en" else way
        self.orders[kind] = i18n.shown(f"{label}{i18n.comma()}{way}")
        choice.setIcon(icons.icon("sort", THEME.dim, selected_color=None))
        choice.ensurePolished()
        widths = []
        for text in (self.orders[kind], ""):
            choice.setText(text)
            widths.append(choice.sizeHint().width())
        self.order_widths[kind] = widths
        choice.setAccessibleName(self.orders[kind])
        self._fit()
        arrow.setIcon(icons.icon(rtl.flip("chevron_right") if self.collapsed[kind] else "chevron_down", THEME.dim,
                                 selected_color=None))
        arrow.setIconSize(QSize(THEME.px(16), THEME.px(16)))
        arrow.setToolTip(tr("Show these results") if self.collapsed[kind] else tr("Hide these results"))

    def _fit(self):
        """The sort buttons say their order in words where there's room, else in their tooltip. A very narrow row has
        none: "See all" does."""
        if self.count() < 2:  # still being built
            return

        def rest(layout, button):
            items = [layout.itemAt(i) for i in range(layout.count())]
            widths = [item.sizeHint().width() for item in items if item.widget() is not button
                      and not (item.widget() is not None and item.widget().isHidden())]
            around = layout.contentsMargins()
            return sum(widths) + layout.spacing() * len(widths) + around.left() + around.right()

        def show(kind, button, room, tip):
            words, icon = self.order_widths[kind]
            text = self.orders[kind] if words <= room else ""
            if button.text() != text:
                button.setText(text)
            button.setToolTip(tip if text else f"{self.orders[kind]}\n{tip}")
            return icon <= room

        around = self.rows_page.widget().layout().contentsMargins()
        room = (self.rows_page.width() - self.rows_page.verticalScrollBar().sizeHint().width() - around.left()
                - around.right())
        for kind, (choice, _arrow) in self.sort_buttons.items():
            fits = show(kind, choice, room - rest(self.sections[kind][1].layout(), choice),
                        tr("How this row is ordered. Click to change it."))
            choice.setVisible(fits and not self.collapsed[kind])
        if self.all_kind is not None:
            self.all_sort.setIcon(self.sort_buttons[self.all_kind][0].icon())
            show(self.all_kind, self.all_sort, self.width() - rest(self.all_header, self.all_sort),
                 tr("How the results are ordered. Click to change it."))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def minimumSizeHint(self):
        return self.rows_page.minimumSizeHint()

    @staticmethod
    def _direction(kind, key, descending):
        if key in ("name", "prefix", "title", "channel"):
            return tr("Z to A") if descending else tr("A to Z")
        if key == "time":
            return tr("Latest first") if descending else tr("Earliest first")
        if key in ("added", "year"):
            return tr("Newest first") if descending else tr("Oldest first")
        if key in ("rating", "imdb"):
            return tr("Highest first") if descending else tr("Lowest first")
        return tr("Last to first") if descending else tr("First to last")

    def set_favorites(self, kind, favorites):
        model = self.sections[kind][3]
        model.favorites = favorites
        model.refresh_all()
        if kind == self.all_kind:
            self.all_model.favorites = favorites
            self.all_model.refresh_all()

    def set_playing(self, live_id, movie_xid):
        for kind, playing in ((LIVE, live_id), (db.MOVIE, movie_xid)):
            model = self.sections[kind][3]
            if model.playing_id != playing:
                model.playing_id = playing
                model.refresh_all()
                if kind == self.all_kind:
                    self.all_model.playing_id = playing
                    self.all_model.refresh_all()

    def current(self):
        if self.all_kind is not None:
            return self.all_kind, self.grid.currentIndex().data(ROW_ROLE)
        kind = self._last if self._last in self.sections else None
        if kind is None:
            return None, None
        return kind, self.sections[kind][2].currentIndex().data(ROW_ROLE)

    def _visible_kinds(self):
        return [k for k, s in self.sections.items() if s[3].rows and not self.collapsed[k]]

    def focus_current(self):
        if self.all_kind is not None:
            self.grid.setFocus()
            return True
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
            self.rows_page.ensureWidgetVisible(view, 0, 40)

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
        if obj is self.grid:
            if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Escape, Qt.Key_Backspace):
                return self.close_all()
            if event.type() == QEvent.FocusIn and self.all_kind is not None and self.grid.currentIndex().isValid():
                self.selected.emit(self.all_kind, self.grid.currentIndex().data(ROW_ROLE))
        elif event.type() == QEvent.FocusIn:
            kind = next((k for k, s in self.sections.items() if s[2] is obj), None)
            if kind is not None:
                self._last = kind
                self.rows_page.ensureWidgetVisible(obj, 0, 40)
                index = obj.currentIndex()
                if not index.isValid() and obj.model().rowCount():
                    obj.setCurrentIndex(obj.model().index(0))
                elif index.isValid():
                    self.selected.emit(kind, index.data(ROW_ROLE))
        return super().eventFilter(obj, event)

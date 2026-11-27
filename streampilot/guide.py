"""TV guide grid: channels down the side, time across, a red line at the present, like a TV's programme guide.

Only the rows and hours on screen are painted, and their programmes are read from the library a few hours and
rows beyond what shows, so scrolling stays smooth on playlists with thousands of channels.
"""
import time

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractScrollArea

from . import db, icons
from .common import THEME, day_bounds, day_name, draw_tags, hhmm, name_and_tags, tag_font, tags_width

SLOT = 1800             # the time ruler marks every half hour
PX_PER_MIN = 6          # at 100% text size: half an hour is 180 px
CHANNEL_W = 250
HEADER_H = 40
ROW_H = 62
FUTURE = 4 * 86400      # guides reach a few days ahead
LOAD_MARGIN = 6 * 3600  # programmes read beyond the visible hours
ROW_MARGIN = 20         # and beyond the visible rows
NOW_RED = QColor("#e5312f")
RECORD_RED = QColor("#ef4444")


class GuideView(QAbstractScrollArea):
    currentChanged = Signal(object, object)          # channel row, programme dict or None
    activated = Signal(object, object)               # Enter / double-click
    menuRequested = Signal(object, object, object)   # channel row, programme or None, global QPoint
    leaveLeft = Signal()                             # ← at the start of the guide: to the categories

    def __init__(self, logos, fetch, parent=None):
        super().__init__(parent)
        self.logos = logos
        self.fetch = fetch          # (keys, start, stop) -> {epg_key: [programmes]}
        self.rows = []
        self.cache = {}             # epg_key -> (loaded from, loaded to, programmes)
        self.reminders = set()      # {(epg_key, start)}
        self.recordings = set()     # {(channel name, start)} waiting to be recorded or recording
        self.marks = None           # an object with .favorites and .playing_id (the channel list's model)
        self.past_days = db.DEFAULT_PAST_DAYS
        self.cur_row = 0
        self.cur_time = time.time()
        self.origin = self.end = 0
        self._placed = False        # scrolled to the present once there was something to show
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFrameShape(QAbstractScrollArea.NoFrame)
        self.viewport().setMouseTracking(True)
        self.logos.changed.connect(self.viewport().update)
        self.ticker = QTimer(self, interval=30_000, timeout=self.viewport().update)  # the now line moves on
        self.ticker.start()
        self._update_range()

    # Sizes, scaled with the text size
    @property
    def ppm(self):
        return PX_PER_MIN * THEME.scale

    @property
    def channel_w(self):
        return THEME.px(CHANNEL_W)

    @property
    def header_h(self):
        return THEME.px(HEADER_H)

    @property
    def row_h(self):
        return THEME.px(ROW_H)

    def x_of(self, t):
        return self.channel_w + (t - self.origin) / 60 * self.ppm - self.horizontalScrollBar().value()

    def t_of(self, x):
        return self.origin + (x - self.channel_w + self.horizontalScrollBar().value()) / self.ppm * 60

    def visible_span(self):
        """(first, last) moment on screen."""
        return self.t_of(self.channel_w), self.t_of(self.viewport().width())

    def visible_rows(self):
        first = self.verticalScrollBar().value() // max(1, self.row_h)
        count = (self.viewport().height() - self.header_h) // max(1, self.row_h) + 2
        return first, min(len(self.rows), first + count)

    # Data
    def set_channels(self, rows, keep_id=None):
        """The channels to list (the selected category's, in its order). keep_id: the channel to select."""
        same = [r["id"] for r in rows] == [r["id"] for r in self.rows]
        current = self.current_row()
        self.rows = list(rows)
        if not same:
            self.cache.clear()
            want = keep_id if keep_id is not None else current["id"] if current else None
            self.cur_row = next((i for i, r in enumerate(self.rows) if r["id"] == want), 0)
        self.cur_row = max(0, min(self.cur_row, len(self.rows) - 1))
        self._update_range()
        if not same:
            self.ensure_visible()
        self.viewport().update()

    def refresh(self):
        """The guide changed (a refresh, a cleared guide): read it again."""
        self.cache.clear()
        self.viewport().update()

    def set_past_days(self, days):
        if days != self.past_days:
            self.past_days = days
            self._update_range()

    def _update_range(self):
        old_left = self.t_of(self.channel_w) if self.origin else None
        self.origin = day_bounds(-self.past_days)[0]
        self.end = int(time.time()) + FUTURE
        width = (self.end - self.origin) / 60 * self.ppm
        view_w = max(1, self.viewport().width() - self.channel_w)
        h = self.horizontalScrollBar()
        h.setRange(0, max(0, int(width - view_w)))
        h.setPageStep(view_w)
        h.setSingleStep(int(SLOT / 60 * self.ppm / 2))
        view_h = max(1, self.viewport().height() - self.header_h)
        v = self.verticalScrollBar()
        v.setRange(0, max(0, len(self.rows) * self.row_h - view_h))
        v.setPageStep(view_h)
        v.setSingleStep(self.row_h)
        if old_left is not None and self._placed:
            self.scroll_to_time(old_left)

    def programmes(self, i, around=None):
        """Programmes of row i from the cache; `around` makes sure the hours near that moment are loaded."""
        if not (0 <= i < len(self.rows)):
            return []
        key = self.rows[i]["epg_key"]
        if not key:
            return []
        if around is not None:
            lo, hi, _p = self.cache.get(key, (0, 0, None))
            if not lo <= around - 3600 or not around + 3600 <= hi:
                self._load([key], around - LOAD_MARGIN, around + LOAD_MARGIN)
        return self.cache.get(key, (0, 0, []))[2]

    def _ensure(self, first, last, t0, t1):
        keys = []
        for i in range(max(0, first - ROW_MARGIN), min(len(self.rows), last + ROW_MARGIN)):
            key = self.rows[i]["epg_key"]
            lo, hi, _p = self.cache.get(key, (0, 0, None))
            if key and not (lo <= t0 and t1 <= hi):
                keys.append(key)
        if keys:
            self._load(list(dict.fromkeys(keys)), t0 - LOAD_MARGIN, t1 + LOAD_MARGIN)

    def _load(self, keys, start, stop):
        found = self.fetch(keys, int(start), int(stop))
        for key in keys:
            self.cache[key] = (start, stop, found.get(key, []))

    @staticmethod
    def at(programmes, t):
        return next((p for p in programmes if p["start"] <= t < p["stop"]), None)

    def current_row(self):
        return self.rows[self.cur_row] if 0 <= self.cur_row < len(self.rows) else None

    def current(self):
        """(channel row, programme or None) under the cursor."""
        row = self.current_row()
        if row is None:
            return None, None
        return row, self.at(self.programmes(self.cur_row, self.cur_time), self.cur_time)

    # Moving around
    def go_now(self):
        self.cur_time = time.time()
        self.scroll_to_time(self.cur_time - self.visible_minutes() * 60 / 4)
        self.ensure_visible()
        self._changed()

    def visible_minutes(self):
        return max(30, (self.viewport().width() - self.channel_w) / self.ppm)

    def scroll_to_time(self, t):
        self.horizontalScrollBar().setValue(int((t - self.origin) / 60 * self.ppm))

    def select(self, row_index, t=None):
        if not self.rows:
            return
        self.cur_row = max(0, min(row_index, len(self.rows) - 1))
        if t is not None:
            self.cur_time = max(self.origin, min(t, self.end - 60))
        self.ensure_visible()
        self._changed()

    def select_channel(self, channel_id):
        i = next((i for i, r in enumerate(self.rows) if r["id"] == channel_id), -1)
        if i >= 0 and i != self.cur_row:
            self.cur_row = i
            self.ensure_visible()
            self.viewport().update()

    def ensure_visible(self):
        if not self.rows:
            return
        top = self.cur_row * self.row_h
        v = self.verticalScrollBar()
        view_h = self.viewport().height() - self.header_h
        if top < v.value():
            v.setValue(top)
        elif top + self.row_h > v.value() + view_h:
            v.setValue(top + self.row_h - view_h)
        _row, p = self.current()
        a, b = (p["start"], p["stop"]) if p else (self.cur_time, self.cur_time + SLOT)
        v0, v1 = self.visible_span()
        span = v1 - v0
        if b <= v0:  # all of it is off to the left
            self.scroll_to_time(max(a, b - span * 0.75) - 600)
        elif a >= v1 - 300:  # starts off to the right (or right at the edge)
            self.scroll_to_time(a - 600)
        self.viewport().update()

    def _step(self, step):
        """← / →: the previous / next programme on this row (half an hour where there is no guide)."""
        progs = self.programmes(self.cur_row, self.cur_time)
        p = self.at(progs, self.cur_time)
        if step > 0:
            t = p["stop"] if p else self.cur_time + SLOT
            q = self.at(self.programmes(self.cur_row, t), t)
            target = t
        else:
            if self.cur_time <= self.origin + 60:
                self.leaveLeft.emit()
                return
            t = (p["start"] if p else self.cur_time) - 1
            q = self.at(self.programmes(self.cur_row, t), t)
            target = q["start"] if q else t // SLOT * SLOT
            v0 = self.visible_span()[0]
            if q and q["start"] < v0 < q["stop"]:
                target = v0  # a long programme: keep the focus on screen
        if target >= self.end:
            return
        self.cur_time = max(self.origin, target)
        self.ensure_visible()
        self._changed()

    def _changed(self):
        self.viewport().update()
        row, p = self.current()
        self.currentChanged.emit(row, p)

    # Input
    def keyPressEvent(self, event):
        key = event.key()
        page = max(1, (self.viewport().height() - self.header_h) // self.row_h - 1)
        moves = {Qt.Key_Up: -1, Qt.Key_Down: 1, Qt.Key_PageUp: -page, Qt.Key_PageDown: page}
        if key in moves and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self.select(self.cur_row + moves[key])
        elif key == Qt.Key_Left:
            self._step(-1)
        elif key == Qt.Key_Right:
            self._step(1)
        elif key == Qt.Key_Home:
            self.go_now()
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            row, p = self.current()
            if row is not None:
                self.activated.emit(row, p)
        else:
            super().keyPressEvent(event)

    def hit(self, pos):
        """(row index, moment, on the channel column) at a viewport position, or None above the rows."""
        if pos.y() < self.header_h:
            return None
        i = (pos.y() - self.header_h + self.verticalScrollBar().value()) // self.row_h
        if not 0 <= i < len(self.rows):
            return None
        return i, self.t_of(pos.x()), pos.x() < self.channel_w

    def mousePressEvent(self, event):
        found = self.hit(event.position().toPoint())
        if found is None:
            return
        i, t, on_channel = found
        if on_channel:
            self.select(i)
        else:
            p = self.at(self.programmes(i, t), t)
            self.select(i, max(p["start"], self.visible_span()[0]) if p else t)
        self.setFocus()
        if event.button() == Qt.RightButton:
            row, p = self.current()
            self.menuRequested.emit(row, None if on_channel else p, event.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, event):
        found = self.hit(event.position().toPoint())
        if found is None or event.button() != Qt.LeftButton:
            return
        row, p = self.current()
        self.activated.emit(row, None if found[2] else p)

    def wheelEvent(self, event):
        delta = event.angleDelta()
        if event.modifiers() & Qt.ShiftModifier or abs(delta.x()) > abs(delta.y()):
            amount = delta.x() or delta.y()
            h = self.horizontalScrollBar()
            h.setValue(h.value() - int(amount / 120 * SLOT / 60 * self.ppm))
        else:
            v = self.verticalScrollBar()
            v.setValue(v.value() - int(delta.y() / 120 * 3 * self.row_h))
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_range()
        if not self._placed and self.rows and self.viewport().width() > self.channel_w:
            self._placed = True
            self.go_now()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_range()
        if self.rows and not self._placed:
            self._placed = True
            QTimer.singleShot(0, self.go_now)

    def scrollContentsBy(self, _dx, _dy):
        self.viewport().update()

    # Painting
    def paintEvent(self, _event):
        t = THEME
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.viewport().width(), self.viewport().height()
        cw, hh, rh = self.channel_w, self.header_h, self.row_h
        p.fillRect(0, 0, w, h, t.bg)
        if not self.rows:
            p.setPen(t.dim)
            p.setFont(t.font(11))
            p.drawText(QRect(0, 0, w, h), Qt.AlignCenter, "No channels in this category")
            return
        t0, t1 = self.visible_span()
        first, last = self.visible_rows()
        self._ensure(first, last, t0, t1)
        now = time.time()
        title_font, small_font = t.font(9.5, QFont.DemiBold), t.font(8.5)
        title_h, small_h = QFontMetrics(title_font).height(), QFontMetrics(small_font).height()
        vy = self.verticalScrollBar().value()

        # Half-hour lines under the programmes.
        p.setClipRect(QRect(cw, hh, w - cw, h - hh))
        p.setPen(QPen(t.border, 1))
        tick = int(t0 // SLOT * SLOT)
        while tick <= t1:
            x = int(self.x_of(tick))
            p.drawLine(x, hh, x, h)
            tick += SLOT

        for i in range(first, last):
            row = self.rows[i]
            y = hh + i * rh - vy
            progs = self.programmes(i)
            selected_row = i == self.cur_row
            shown = [q for q in progs if q["stop"] > t0 and q["start"] < t1]
            if not shown:
                box = QRectF(cw + 2, y + 3, w - cw - 4, rh - 6)
                p.setPen(Qt.NoPen)
                p.setBrush(t.selected if selected_row else t.panel)
                p.drawRoundedRect(box, 6, 6)
                if selected_row and self.hasFocus():  # the soft selection with an outline, as everywhere else
                    p.setPen(QPen(t.accent, 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(box.adjusted(1, 1, -1, -1), 6, 6)
                p.setPen(t.dim)
                p.setFont(small_font)
                p.drawText(box.adjusted(12, 0, -12, 0), Qt.AlignVCenter | Qt.AlignLeft, "No information")
                continue
            current = self.at(progs, self.cur_time) if selected_row else None
            for q in shown:
                x0, x1 = self.x_of(q["start"]), self.x_of(q["stop"])
                box = QRectF(x0 + 1.5, y + 3, x1 - x0 - 3, rh - 6)
                on = current is q
                airing = q["start"] <= now < q["stop"]
                if on:
                    fill = t.selected
                elif airing:
                    fill = t.hover2
                elif q["stop"] <= now:
                    fill = t.panel
                else:
                    fill = t.input
                p.setPen(Qt.NoPen)
                p.setBrush(fill)
                p.drawRoundedRect(box, 6, 6)
                if on and self.hasFocus():
                    p.setPen(QPen(t.accent, 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(box.adjusted(1, 1, -1, -1), 6, 6)
                    p.setPen(Qt.NoPen)
                if airing:  # how far into it we are, along the bottom
                    frac = (now - q["start"]) / max(1, q["stop"] - q["start"])
                    p.setBrush(t.accent)
                    p.drawRoundedRect(QRectF(box.left(), box.bottom() - 3, box.width() * frac, 3), 1.5, 1.5)
                text_x = max(x0, cw) + 10
                text_w = int(x1 - text_x - 8)
                if text_w < 18:
                    continue
                ink = t.text if on else (t.dim if q["stop"] <= now else t.text)
                marks = (["catchup"] if db.catchup_ok(row, q, now) else []) + (
                    ["bell"] if (row["epg_key"], q["start"]) in self.reminders else []) + (
                    ["record"] if (row["name"], q["start"]) in self.recordings else [])
                top = y + (rh - title_h - small_h) // 2
                title_x, title_w = int(text_x), text_w
                mark = int(title_h * 0.8)
                for name in marks:  # drawn, not emoji: the same on every PC
                    if title_w < mark * 2:
                        break
                    color = ink if name == "catchup" else RECORD_RED if name == "record" else t.accent_text
                    p.drawPixmap(title_x, top + (title_h - mark) // 2, icons.pixmap(name, mark, color))
                    title_x += mark + 4
                    title_w -= mark + 4
                p.setPen(ink)
                p.setFont(title_font)
                p.drawText(QRect(title_x, top, title_w, title_h), Qt.AlignLeft | Qt.AlignVCenter,
                           QFontMetrics(title_font).elidedText(q["title"] or "No title", Qt.ElideRight, title_w))
                p.setFont(small_font)
                p.setPen(t.dim)
                p.drawText(QRect(int(text_x), top + title_h, text_w, small_h), Qt.AlignLeft | Qt.AlignVCenter,
                           QFontMetrics(small_font).elidedText(f"{hhmm(q['start'])} – {hhmm(q['stop'])}",
                                                               Qt.ElideRight, text_w))

        # The present.
        x_now = self.x_of(now)
        if cw <= x_now <= w:
            p.setPen(QPen(NOW_RED, 2))
            p.drawLine(int(x_now), hh, int(x_now), h)
        p.setClipping(False)

        # Channel column, over the programmes.
        p.fillRect(0, hh, cw, h - hh, t.panel)
        name_font = t.font(9.5, QFont.DemiBold)
        for i in range(first, last):
            row = self.rows[i]
            y = hh + i * rh - vy
            if y + rh < hh:
                continue
            p.save()
            p.setClipRect(QRect(0, hh, cw, h - hh))
            cell = QRect(0, y, cw, rh)
            if i == self.cur_row:
                p.fillRect(cell.adjusted(0, 2, 0, -2), t.selected)
                p.fillRect(QRect(0, y + 6, THEME.px(4), rh - 12), t.accent)
            p.setPen(t.dim)
            p.setFont(t.font(8.5))
            p.drawText(QRect(THEME.px(10), y, THEME.px(40), rh), Qt.AlignVCenter | Qt.AlignLeft, str(row["num"]))
            box = QRect(THEME.px(50), y + (rh - 34) // 2, 56, 34)
            pixmap = self.logos.get(row["logo"])
            if pixmap is not None:
                size = pixmap.size().scaled(box.size(), Qt.KeepAspectRatio)
                p.drawPixmap(QRect(box.x() + (box.width() - size.width()) // 2,
                                   box.y() + (box.height() - size.height()) // 2, size.width(), size.height()), pixmap)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(128, 128, 128, 40))
                p.drawRoundedRect(box, 5, 5)
                p.setPen(t.dim)
                p.setFont(t.font(8, QFont.Bold))
                p.drawText(box, Qt.AlignCenter, "".join(x[0] for x in row["name"].split()[:2]).upper() or "?")
            playing = self.marks.playing_id if self.marks else None
            favorites = self.marks.favorites if self.marks else ()
            clean, tags = name_and_tags(row["name"])  # the provider's tiny tags become badges under the name
            name = ("▶  " if row["id"] == playing else "") + clean + ("  ★" if row["name"] in favorites else "")
            x = box.right() + THEME.px(10)
            p.setPen(t.text)
            p.setFont(name_font)
            if tags and tags_width(tags) <= cw - x - 8:
                tag_h = QFontMetrics(tag_font()).height() + THEME.px(6)
                name_fm = QFontMetrics(name_font)
                p.drawText(QRect(x, y + 4, cw - x - 8, rh - tag_h - 6), Qt.AlignVCenter | Qt.AlignLeft,
                           name_fm.elidedText(name, Qt.ElideRight, cw - x - 8))
                draw_tags(p, x, y + rh - 6 - tag_h / 2, tags)
            else:
                p.drawText(QRect(x, y, cw - x - 8, rh), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap,
                           QFontMetrics(name_font).elidedText(name, Qt.ElideRight, 2 * (cw - x - 8)))
            p.restore()
        p.setPen(QPen(t.border, 1))
        p.drawLine(cw, hh, cw, h)

        # Time ruler.
        p.fillRect(0, 0, w, hh, t.panel)
        p.setFont(t.font(9, QFont.DemiBold))
        p.setPen(t.text)
        p.drawText(QRect(THEME.px(12), 0, cw - THEME.px(12), hh), Qt.AlignVCenter | Qt.AlignLeft,
                   day_name(max(t0, self.origin)))
        p.setClipRect(QRect(cw, 0, w - cw, hh))
        tick = int(t0 // SLOT * SLOT)
        p.setFont(t.font(8.5))
        while tick <= t1:
            x = int(self.x_of(tick))
            p.setPen(t.dim)
            p.drawLine(x, hh - 8, x, hh)
            label = hhmm(tick)
            local = time.localtime(tick)
            if local.tm_hour == 0 and local.tm_min == 0:  # midnight: say which day starts
                label = f"{day_name(tick)}  {label}"
            p.setPen(t.text)
            p.drawText(QRect(x + 6, 0, int(SLOT / 60 * self.ppm) - 8, hh), Qt.AlignVCenter | Qt.AlignLeft, label)
            tick += SLOT
        if cw <= x_now <= w:
            p.setPen(Qt.NoPen)
            p.setBrush(NOW_RED)
            size = THEME.px(7)
            p.drawPolygon([QPoint(int(x_now) - size, hh - size), QPoint(int(x_now) + size, hh - size),
                           QPoint(int(x_now), hh)])
        p.setClipping(False)
        p.setPen(QPen(t.border, 1))
        p.drawLine(0, hh, w, hh)

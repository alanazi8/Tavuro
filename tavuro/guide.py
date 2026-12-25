"""TV guide grid: channels down the side, time across, a red line at the present, like a TV's program guide.

Only the rows and hours on screen are painted, and their programs are read from the library a few hours and
rows beyond what shows, so scrolling stays smooth on playlists with thousands of channels.
"""
import time

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractScrollArea

from . import db, icons, rtl
from .banner import time_range
from .i18n import tr
from .common import (THEME, date_text, day_bounds, day_name, day_offset, draw_tags, hhmm, name_and_tags, paint_logo,
                     paint_playing, tag_font, tags_width)

SLOT = 1800
PX_PER_MIN = 6
CHANNEL_W = 270
HEADER_H = 46
ROW_H = 64
ARROW = 34
NOW, EARLIER, LATER = "now", "earlier", "later"
HOLD_MS, REPEAT_MS = 400, 200
FUTURE = 4 * 86400
LOAD_MARGIN = 6 * 3600
ROW_MARGIN = 20
NOW_RED = QColor("#e5312f")
RECORD_RED = QColor("#ef4444")
FAVORITE = QColor("#f5c518")


class GuideView(QAbstractScrollArea):
    currentChanged = Signal(object, object)
    activated = Signal(object, object)
    menuRequested = Signal(object, object, object)
    leaveLeft = Signal()

    def __init__(self, logos, fetch, parent=None):
        super().__init__(parent)
        self.logos = logos
        self.fetch = fetch
        self.rows = []
        self.cache = {}
        self.reminders = set()
        self.recordings = set()
        self.marks = None
        self.past_days = db.DEFAULT_PAST_DAYS
        self.cur_row = 0
        self.cur_time = time.time()
        self.origin = self.end = 0
        self._placed = False
        self._controls = {}
        self._hover = self._held = None
        self._repeat = QTimer(self, singleShot=True, timeout=self._on_held)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFrameShape(QAbstractScrollArea.NoFrame)
        self.viewport().setMouseTracking(True)
        self.logos.changed.connect(self.viewport().update)
        self.ticker = QTimer(self, interval=30_000, timeout=self.viewport().update)
        self.ticker.start()
        self._update_range()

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
        return self.t_of(self.channel_w), self.t_of(self.viewport().width())

    def visible_rows(self):
        first = self.verticalScrollBar().value() // max(1, self.row_h)
        count = (self.viewport().height() - self.header_h) // max(1, self.row_h) + 2
        return first, min(len(self.rows), first + count)

    def set_channels(self, rows, keep_id=None):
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
        row = self.current_row()
        if row is None:
            return None, None
        return row, self.at(self.programmes(self.cur_row, self.cur_time), self.cur_time)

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
        if b <= v0:
            self.scroll_to_time(max(a, b - span * 0.75) - 600)
        elif a >= v1 - 300:
            self.scroll_to_time(a - 600)
        self.viewport().update()

    def _step(self, step):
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
                target = v0
        if target >= self.end:
            return
        self.cur_time = max(self.origin, target)
        self.ensure_visible()
        self._changed()

    def _changed(self):
        self.viewport().update()
        row, p = self.current()
        self.currentChanged.emit(row, p)

    def keyPressEvent(self, event):
        key = event.key()
        page = max(1, (self.viewport().height() - self.header_h) // self.row_h - 1)
        moves = {Qt.Key_Up: -1, Qt.Key_Down: 1, Qt.Key_PageUp: -page, Qt.Key_PageDown: page}
        if key in moves and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self.select(self.cur_row + moves[key])
        elif key in (Qt.Key_Left, Qt.Key_Right):  # time runs right to left in Arabic
            self._step(-1 if (key == Qt.Key_Left) != rtl.mirrored() else 1)
        elif key == Qt.Key_Home:
            self.go_now()
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            row, p = self.current()
            if row is not None:
                self.activated.emit(row, p)
        else:
            super().keyPressEvent(event)

    def hit(self, pos):
        pos = rtl.unflip(pos, self.viewport().rect())
        if pos.y() < self.header_h:
            return None
        i = (pos.y() - self.header_h + self.verticalScrollBar().value()) // self.row_h
        if not 0 <= i < len(self.rows):
            return None
        return i, self.t_of(pos.x()), pos.x() < self.channel_w

    def _control_at(self, pos):
        """NOW, EARLIER or LATER: the buttons in the header."""
        pos = rtl.unflip(QPointF(pos), self.viewport().rect())
        return next((name for name, area in self._controls.items() if area.contains(pos)), None)

    def _set_hover(self, control):
        if control == self._hover:
            return
        self._hover = control
        self.viewport().setCursor(Qt.PointingHandCursor if control else Qt.ArrowCursor)
        self.viewport().setToolTip({NOW: tr("Back to the time now  (Home)"), EARLIER: tr("An hour earlier"),
                                    LATER: tr("An hour later")}.get(control, ""))
        self.viewport().update()

    def move_hours(self, hours):
        self.scroll_to_time(self.visible_span()[0] + hours * 3600)

    def _press(self, control):
        self.setFocus()
        if control == NOW:
            self.go_now()
            return
        self._held = control
        self.move_hours(1 if control == LATER else -1)
        self._repeat.start(HOLD_MS)

    def _on_held(self):
        if self._held is None or not self.isVisible():
            self._release()
            return
        self.move_hours(1 if self._held == LATER else -1)
        self._repeat.start(REPEAT_MS)

    def _release(self):
        self._held = None
        self._repeat.stop()

    def mouseReleaseEvent(self, event):
        self._release()
        super().mouseReleaseEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.Leave:
            self._set_hover(None)
        return super().viewportEvent(event)

    def mouseMoveEvent(self, event):
        self._set_hover(self._control_at(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        control = self._control_at(event.position().toPoint()) if event.button() == Qt.LeftButton else None
        if control:
            self._press(control)
            return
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
        control = self._control_at(event.position().toPoint()) if event.button() == Qt.LeftButton else None
        if control:  # the second of two quick clicks
            self._press(control)
            return
        found = self.hit(event.position().toPoint())
        if found is None or event.button() != Qt.LeftButton:
            return
        row, p = self.current()
        self.activated.emit(row, None if found[2] else p)

    def wheelEvent(self, event):
        delta = event.angleDelta()
        if event.modifiers() & Qt.ShiftModifier or abs(delta.x()) > abs(delta.y()):
            amount = (-delta.x() if rtl.mirrored() else delta.x()) or delta.y()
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

    def paintEvent(self, _event):
        t = THEME
        p = rtl.mirror(QPainter(self.viewport()), self.viewport().rect())
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.viewport().width(), self.viewport().height()
        cw, hh, rh = self.channel_w, self.header_h, self.row_h
        p.fillRect(0, 0, w, h, t.bg)
        if not self.rows:
            self._controls = {}
            p.setPen(t.dim)
            p.setFont(t.font(11))
            p.drawText(QRect(0, 0, w, h), Qt.AlignCenter, tr("No channels in this category"))
            return
        t0, t1 = self.visible_span()
        first, last = self.visible_rows()
        self._ensure(first, last, t0, t1)
        now = time.time()
        title_font, small_font = t.font(9.5, QFont.DemiBold), t.font(8.5, QFont.Normal, "num")
        title_h, small_h = QFontMetrics(title_font).height(), QFontMetrics(small_font).height()
        vy = self.verticalScrollBar().value()
        focused = self.hasFocus()
        radius = t.px(8)
        gap = max(2, t.px(2))
        elapsed = QColor(t.accent)
        elapsed.setAlpha(24 if not t.light else 40)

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
                box = QRectF(cw + gap, y + gap, w - cw - 2 * gap, rh - 2 * gap)
                p.setPen(Qt.NoPen)
                spot = selected_row and focused
                p.setBrush(t.spot if spot else t.selected if selected_row else t.panel)
                p.drawRoundedRect(box, radius, radius)
                p.setPen(t.spot_dim if spot else t.faint)
                p.setFont(t.font(9))
                p.drawText(box.adjusted(t.px(14), 0, -t.px(14), 0), Qt.AlignVCenter | Qt.AlignLeft,
                           tr("No information"))
                continue
            current = self.at(progs, self.cur_time) if selected_row else None
            for q in shown:
                x0, x1 = self.x_of(q["start"]), self.x_of(q["stop"])
                box = QRectF(x0 + gap / 2, y + gap, x1 - x0 - gap, rh - 2 * gap)
                on = current is q
                spot = on and focused
                airing = q["start"] <= now < q["stop"]
                past = q["stop"] <= now
                fill = t.spot if spot else t.selected if on else t.hover2 if airing else t.panel if past else t.input
                p.setPen(Qt.NoPen)
                p.setBrush(fill)
                p.drawRoundedRect(box, radius, radius)
                if airing and not spot:
                    frac = (now - q["start"]) / max(1, q["stop"] - q["start"])
                    p.save()
                    clip = QPainterPath()
                    clip.addRoundedRect(box, radius, radius)
                    p.setClipPath(clip, Qt.IntersectClip)
                    p.fillRect(QRectF(box.left(), box.top(), box.width() * frac, box.height()), elapsed)
                    p.restore()
                if on and not spot:
                    p.setBrush(t.accent)
                    p.drawRoundedRect(QRectF(box.left() + 3, box.center().y() - box.height() * 0.22, 3,
                                             box.height() * 0.44), 1.5, 1.5)
                text_x = max(x0, cw) + t.px(12)
                text_w = int(x1 - text_x - t.px(10))
                if text_w < 18:
                    continue
                ink = t.spot_ink if spot else (t.dim if past else t.text)
                sub = t.spot_dim if spot else (t.faint if past else t.dim)
                marks = (["catchup"] if db.catchup_ok(row, q, now) else []) + (
                    ["bell"] if (row["epg_key"], q["start"]) in self.reminders else []) + (
                    ["record"] if (row["name"], q["start"]) in self.recordings else [])
                top = y + (rh - title_h - small_h) // 2
                title_x, title_w = int(text_x), text_w
                mark = int(title_h * 0.72)
                for name in marks:
                    if title_w < mark * 2:
                        break
                    color = sub if name == "catchup" else RECORD_RED if name == "record" else (
                        t.spot_ink if spot else t.accent_text)
                    p.drawPixmap(title_x, top + (title_h - mark) // 2, icons.pixmap(name, mark, color))
                    title_x += mark + t.px(5)
                    title_w -= mark + t.px(5)
                p.setPen(ink)
                p.setFont(title_font)
                p.drawText(QRect(title_x, top, title_w, title_h), Qt.AlignLeft | Qt.AlignVCenter,
                           QFontMetrics(title_font).elidedText(q["title"] or tr("No title"), Qt.ElideRight, title_w))
                p.setFont(small_font)
                p.setPen(sub)
                p.drawText(QRect(int(text_x), top + title_h, text_w, small_h), Qt.AlignLeft | Qt.AlignVCenter,
                           QFontMetrics(small_font).elidedText(time_range(q["start"], q["stop"]),
                                                               Qt.ElideRight, text_w))

        x_now = self.x_of(now)
        if cw <= x_now <= w:
            line = QColor(NOW_RED)
            line.setAlpha(220)
            p.setPen(QPen(line, max(2, t.px(2))))
            p.drawLine(QPointF(x_now, hh), QPointF(x_now, h))
        p.setClipping(False)

        p.fillRect(0, hh, cw, h - hh, t.panel)
        name_font = t.font(10, QFont.DemiBold)
        playing = self.marks.playing_id if self.marks else None
        favorites = self.marks.favorites if self.marks else ()
        for i in range(first, last):
            row = self.rows[i]
            y = hh + i * rh - vy
            if y + rh < hh:
                continue
            p.save()
            p.setClipRect(QRect(0, hh, cw, h - hh))
            cell = QRectF(t.px(6), y + gap, cw - t.px(10), rh - 2 * gap)
            if i == self.cur_row:
                p.setPen(Qt.NoPen)
                p.setBrush(t.selected)
                p.drawRoundedRect(cell, radius, radius)
                p.setBrush(t.accent)
                p.drawRoundedRect(QRectF(cell.left() + 3, cell.center().y() - cell.height() * 0.22, 3,
                                         cell.height() * 0.44), 1.5, 1.5)
            p.setPen(t.accent_text if row["id"] == playing else t.dim)
            p.setFont(t.font(9.5, QFont.DemiBold, "digits"))
            p.drawText(QRect(t.px(12), y, t.px(34), rh), Qt.AlignVCenter | Qt.AlignRight, str(row["num"]))
            box = QRect(t.px(54), y + (rh - t.px(38)) // 2, t.px(62), t.px(38))
            paint_logo(p, box, self.logos.get(row["logo"]), row["name"])
            clean, tags = name_and_tags(row["name"])
            x = box.right() + t.px(12)
            if row["id"] == playing:
                x += int(paint_playing(p, x, y + rh / 2 - (t.px(8) if tags else 0), t.accent, t.px(10))) + t.px(6)
            star = t.px(14) if row["name"] in favorites else 0
            room = cw - x - t.px(12) - (star + t.px(4) if star else 0)
            name_fm = QFontMetrics(name_font)
            p.setPen(t.text)
            p.setFont(name_font)
            if tags and tags_width(tags) <= cw - x - 8:
                tag_h = QFontMetrics(tag_font()).height() + t.px(6)
                text = name_fm.elidedText(clean, Qt.ElideRight, room)
                p.drawText(QRect(x, y + t.px(4), room, rh - tag_h - t.px(6)), Qt.AlignVCenter | Qt.AlignLeft, text)
                draw_tags(p, x, y + rh - t.px(8) - tag_h / 2, tags)
                name_y = y + t.px(4) + (rh - tag_h - t.px(6)) / 2
            else:
                text = name_fm.elidedText(clean, Qt.ElideRight, room)
                p.drawText(QRect(x, y, room, rh), Qt.AlignVCenter | Qt.AlignLeft, text)
                name_y = y + rh / 2
            if star:
                sx = x + name_fm.horizontalAdvance(text) + t.px(6)
                p.drawPixmap(int(sx), int(name_y - star / 2), icons.pixmap("star", star, FAVORITE))
            p.restore()
        p.setPen(QPen(t.border, 1))
        p.drawLine(cw, hh, cw, h)

        p.fillRect(0, 0, w, hh, t.bg)
        day_t = max(t0, self.origin)
        offset = day_offset(day_t)
        named = {-1: tr("Yesterday"), 0: tr("Today"), 1: tr("Tomorrow")}.get(offset)
        day_font, date_font = t.font(12.5, QFont.DemiBold, "display"), t.font(8.5, QFont.Normal, "num")
        dh, sh = QFontMetrics(day_font).height(), QFontMetrics(date_font).height()
        top = (hh - dh - sh) // 2
        p.setFont(day_font)
        p.setPen(t.text if offset == 0 else t.accent_text)
        p.drawText(QRect(t.px(20), top, cw - t.px(28), dh), Qt.AlignVCenter | Qt.AlignLeft,
                   named or date_text(day_t, "%A"))
        p.setFont(date_font)
        p.setPen(t.dim)
        p.drawText(QRect(t.px(20), top + dh, cw - t.px(28), sh), Qt.AlignVCenter | Qt.AlignLeft,
                   date_text(day_t, "%a %d %b" if named else "%d %B"))
        p.setClipRect(QRect(cw, 0, w - cw, hh))
        tag = None
        if cw <= x_now <= w:
            font = t.font(8.5, QFont.Bold, "num")
            fm = QFontMetrics(font)
            text = hhmm(now)
            tw, th = fm.horizontalAdvance(text) + t.px(14), fm.height() + t.px(4)
            tag = QRectF(x_now - tw / 2, hh - th - t.px(5), tw, th)
        size = t.px(ARROW)
        self._controls = {EARLIER: QRectF(cw + t.px(6), (hh - size) / 2, size, size),
                          LATER: QRectF(w - t.px(6) - size, (hh - size) / 2, size, size)}
        label_font = t.font(9.5, QFont.DemiBold, "num")
        label_fm = QFontMetrics(label_font)
        p.setFont(label_font)
        tick = int(t0 // SLOT * SLOT)
        while tick <= t1:
            x = int(self.x_of(tick))
            p.setPen(QPen(t.outline, 1))
            p.drawLine(x, hh - t.px(7), x, hh)
            label = hhmm(tick)
            local = time.localtime(tick)
            if local.tm_hour == 0 and local.tm_min == 0:
                label = f"{day_name(tick)}  {label}"
            box = QRect(x + t.px(8), 0, int(SLOT / 60 * self.ppm) - t.px(10), hh)
            ink = label_fm.boundingRect(box, Qt.AlignVCenter | Qt.AlignLeft, label)
            taken = [area.adjusted(-t.px(4), -hh, t.px(4), hh) for area in self._controls.values()]
            if tag is not None:
                taken.append(tag.adjusted(-t.px(6), -hh, t.px(6), 0))
            if box.left() >= cw and not any(area.intersects(QRectF(ink)) for area in taken):
                p.setPen(t.text if local.tm_min == 0 else t.dim)
                p.drawText(box, Qt.AlignVCenter | Qt.AlignLeft, label)
            tick += SLOT
        self._paint_arrows(p)
        if tag is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(NOW_RED)
            p.drawRoundedRect(tag, th / 2, th / 2)
            p.drawRect(QRectF(x_now - 1, tag.bottom() - 1, 2, hh - tag.bottom() + 1))
            p.setPen(QColor("#ffffff"))
            p.setFont(font)
            p.drawText(tag, Qt.AlignCenter, text)
        else:
            self._paint_now_pill(p, now, x_now < cw, cw, w, hh)
        p.setClipping(False)
        p.setPen(QPen(t.border, 1))
        p.drawLine(0, hh, w, hh)

    def _paint_arrows(self, p):
        t, bar = THEME, self.horizontalScrollBar()
        for name, room in ((EARLIER, bar.value() > bar.minimum()), (LATER, bar.value() < bar.maximum())):
            area = self._controls[name]
            hot = room and self._hover == name
            p.setPen(Qt.NoPen)
            p.setBrush(t.selected if hot else t.hover2)
            p.drawEllipse(area)
            size = area.width() * 0.46
            self._chevron(p, area.center().x() - size / 2, area.center().y(), size, name == EARLIER,
                          t.text if room else t.faint)

    @staticmethod
    def _chevron(p, x, cy, size, back, color):
        """Points to the past or to the future, whichever side of the screen that is."""
        p.setPen(QPen(color, max(1.8, THEME.px(2)), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        d = size * 0.64
        base, tip = (0.62, 0.2) if back != rtl.mirrored() else (0.38, 0.8)
        p.drawPolyline([QPointF(x + size * base, cy - d), QPointF(x + size * tip, cy), QPointF(x + size * base, cy +
                                                                                               d)])

    def _paint_now_pill(self, p, now, left, cw, w, hh):
        t = THEME
        font, time_font = t.font(9, QFont.DemiBold), t.font(9, QFont.Bold, "num")
        fm, tfm = QFontMetrics(font), QFontMetrics(time_font)
        words, clock = tr("Back to now"), hhmm(now)
        arrow = t.px(12)
        pad, gap = t.px(14), t.px(8)
        width = pad + arrow + gap + fm.horizontalAdvance(words) + t.px(10) + tfm.horizontalAdvance(clock) + pad
        height = max(fm.height(), tfm.height()) + t.px(12)
        beside = t.px(ARROW) + t.px(14)
        x = cw + beside if left else w - width - beside
        pill = QRectF(x, (hh - height) / 2, width, height)
        self._controls[NOW] = pill
        p.save()
        p.setClipping(False)
        color = QColor(NOW_RED).lighter(112) if self._hover == NOW else QColor(NOW_RED)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(pill.translated(0, 2), height / 2, height / 2)
        p.setBrush(color)
        p.drawRoundedRect(pill, height / 2, height / 2)
        white = QColor("#ffffff")
        ax = pill.left() + pad if left else pill.right() - pad - arrow
        tx = pill.left() + pad + (arrow + gap if left else 0)
        self._chevron(p, ax, pill.center().y(), arrow, left, white)
        p.setPen(white)
        p.setFont(font)
        ww = fm.horizontalAdvance(words)
        p.drawText(QRectF(tx, pill.top(), ww, pill.height()), Qt.AlignVCenter | Qt.AlignLeft, words)
        p.setFont(time_font)
        p.drawText(QRectF(tx + ww + t.px(10), pill.top(), tfm.horizontalAdvance(clock) + 2, pill.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, clock)
        p.restore()

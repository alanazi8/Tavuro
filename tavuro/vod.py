"""Movies and series: poster grid, episode list, detail panel, player controls and on-demand info.

Lists come from the local library. Details that only the provider has
(get_vod_info, get_series_info) are fetched on a background thread, cached in
the library, and shown when they arrive.
"""
import html
import json
import queue
import re
import time

from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QRect, QRectF, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractButton, QHBoxLayout, QLabel, QLayout, QListView, QPushButton, QSizePolicy, QSlider, QStyle,
    QStyledItemDelegate, QToolTip, QVBoxLayout, QWidget,
)

from . import db, i18n, icons, rtl, sources
from .banner import (
    GOLD, VOLUME_MAX, draw_fullscreen_icon, draw_next_icon, draw_play_pause, draw_speaker, draw_volume_track, duration_text,
    snap_volume, volume_color,
)
from .i18n import tr, trn
from .common import (IMDB_YELLOW, ROW_ROLE, THEME, RowModel, field, paint_playing, paint_progress, provider_rating,
                     rich_safe, row_look, score_text, votes_text)

RECORD_RED = QColor("#ef4444")
GAP = "  "
IMDB_ID_RE = re.compile(r"tt\d{7,10}")


def imdb_url(imdb_id):
    return f"https://www.imdb.com/title/{imdb_id}/" if imdb_id and IMDB_ID_RE.fullmatch(str(imdb_id)) else None


def open_imdb(url):
    if re.fullmatch(r"https://www\.imdb\.com/title/tt\d{7,10}/", url or ""):
        QDesktopServices.openUrl(QUrl(url))
INFO_MAX_AGE = {db.MOVIE: 7 * 86400, db.SERIES: 12 * 3600}


def watch_fraction(position, duration):
    if not position or not duration:
        return None
    if position >= duration - db.WATCHED_TAIL:
        return 1.0
    return position / duration


def needs_info(row):
    return time.time() - (row["info_at"] or 0) > INFO_MAX_AGE[row["kind"]]


def two_lines(fm, text, width):
    words, line1, i = text.split(), "", 0
    while i < len(words):
        trial = f"{line1} {words[i]}".strip()
        if fm.horizontalAdvance(trial) > width:
            break
        line1, i = trial, i + 1
    if not line1:
        return fm.elidedText(text, Qt.ElideRight, width), ""
    return line1, fm.elidedText(" ".join(words[i:]), Qt.ElideRight, width)


def paint_placeholder(p, rect, name, kind):
    t = THEME
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0, t.ph1)
    grad.setColorAt(1, t.ph2)
    p.fillRect(rect, grad)
    size = max(20, rect.width() // 4)
    p.drawPixmap(rect.center().x() - size // 2, rect.top() + rect.height() // 3 - size // 2,
                 icons.pixmap("series" if kind == db.SERIES else "movie", size, t.outline))
    p.setPen(t.dim)
    p.setFont(t.font(10, QFont.DemiBold))
    p.drawText(rect.adjusted(12, rect.height() // 3 + size // 2 + 8, -12, -12), Qt.AlignHCenter | Qt.AlignTop
               | Qt.TextWordWrap, name)


def placeholder_pixmap(size, name, kind):
    pixmap = QPixmap(size)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, size.width(), size.height()), 8, 8)
    p.setClipPath(clip)
    paint_placeholder(p, QRect(0, 0, size.width(), size.height()), name, kind)
    p.end()
    return pixmap


def fit_facts(fm, facts, width):
    """The year and ratings under a poster: closer together before the year goes, so no rating is cut short."""
    for start in range(len(facts)):
        for sep in ("   ·   ", "  ·  ", " · "):
            text = i18n.join(facts[start:], sep)
            if fm.horizontalAdvance(text) <= width:
                return text
    return fm.elidedText(i18n.join(facts[-1:]), Qt.ElideRight, width)


class HintListView(QListView):
    def __init__(self, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.hint_icon, self.hint_title, self.hint_text = "", "", ""

    def setModel(self, model):
        super().setModel(model)
        if isinstance(model, RowModel):
            model.repaint.connect(self.viewport().update)

    def set_hint(self, icon_name, title, text=""):
        if (icon_name, title, text) != (self.hint_icon, self.hint_title, self.hint_text):
            self.hint_icon, self.hint_title, self.hint_text = icon_name, title, text
            self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.model() is None or self.model().rowCount() or not self.hint_title:
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        r = self.viewport().rect().adjusted(32, 0, -32, 0)
        size = THEME.px(40)
        top = r.center().y() - THEME.px(80)
        if self.hint_icon:
            disc = QRectF(r.center().x() - size, top - size / 2, size * 2, size * 2)
            p.setPen(Qt.NoPen)
            p.setBrush(THEME.hover2)
            p.drawEllipse(disc)
            p.drawPixmap(int(disc.center().x() - size / 2), int(disc.center().y() - size / 2),
                         icons.pixmap(self.hint_icon, size, THEME.dim))
            top += size // 2 + THEME.px(8)
        title_font, text_font = THEME.font(13, QFont.DemiBold, "display"), THEME.font(10)
        y = top + size + THEME.px(16)
        p.setFont(title_font)
        p.setPen(THEME.text)
        title_h = QFontMetrics(title_font).height()
        p.drawText(QRect(r.left(), y, r.width(), title_h), Qt.AlignHCenter | Qt.AlignTop, self.hint_title)
        if self.hint_text:
            p.setFont(text_font)
            p.setPen(THEME.dim)
            p.drawText(QRect(r.left(), y + title_h + THEME.px(8), r.width(), THEME.px(120)),
                       Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.hint_text)


class PosterGrid(HintListView):
    playRequested = Signal(object)

    def __init__(self, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.setMouseTracking(True)
        self._play_pressed = None

    def moveCursor(self, action, modifiers):
        return super().moveCursor(rtl.arrow(action), modifiers)

    def _play_at(self, pos):
        delegate = self.itemDelegate()
        index = self.indexAt(pos)
        if not index.isValid() or not hasattr(delegate, "play_rect"):
            return None
        row = index.data(ROW_ROLE)
        cell = self.visualRect(index)
        if delegate.has_play(row) and delegate.play_rect(cell).contains(rtl.unflip(QPointF(pos), cell)):
            return index
        return None

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        index = self._play_at(event.position().toPoint())
        xid = index.data(ROW_ROLE)["xid"] if index is not None else None
        delegate = self.itemDelegate()
        if getattr(delegate, "play_hover", None) != xid:
            delegate.play_hover = xid
            self.viewport().setCursor(Qt.PointingHandCursor if index is not None else Qt.ArrowCursor)
            self.viewport().update()

    def leaveEvent(self, event):
        delegate = self.itemDelegate()
        if getattr(delegate, "play_hover", None) is not None:
            delegate.play_hover = None
            self.viewport().setCursor(Qt.ArrowCursor)
            self.viewport().update()
        super().leaveEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.ToolTip:
            index = self._play_at(event.pos())
            if index is not None:
                note = field(index.data(ROW_ROLE), "note")
                QToolTip.showText(event.globalPos(), i18n.join([tr("Play"), note], "  ·  ") if note
                                  else tr("Play the first episode"), self)
                return True
        return super().viewportEvent(event)

    def mousePressEvent(self, event):
        index = self._play_at(event.position().toPoint()) if event.button() == Qt.LeftButton else None
        self._play_pressed = index
        if index is not None:
            self.setCurrentIndex(index)
            self.setFocus()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        pressed, self._play_pressed = self._play_pressed, None
        if pressed is not None:
            if self._play_at(event.position().toPoint()) == pressed:
                self.playRequested.emit(pressed)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._play_at(event.position().toPoint()) is not None:
            return
        super().mouseDoubleClickEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_columns()

    def fit_columns(self):
        cell = getattr(self.itemDelegate(), "cell", lambda: THEME.cell)()
        width = self.width() - 2 * self.frameWidth() - self.verticalScrollBar().sizeHint().width() - THEME.px(8)
        columns = max(1, width // cell.width())
        size = QSize(max(cell.width(), width // columns), cell.height())
        if size != self.gridSize():
            self.setGridSize(size)


class PosterDelegate(QStyledItemDelegate):
    def __init__(self, view, model, posters):
        super().__init__(view)
        self.view, self.model, self.posters = view, model, posters
        self.show_imdb = False
        self.play_hover = None

    def sizeHint(self, option, index):
        return THEME.cell

    @staticmethod
    def poster_rect(cell):
        size = THEME.poster
        return QRect(cell.x() + (cell.width() - size.width()) // 2, cell.y() + THEME.px(14), size.width(),
                     size.height())

    @staticmethod
    def has_play(row):
        return row is not None and row["kind"] == db.SERIES

    @staticmethod
    def play_rect(cell):
        poster = PosterDelegate.poster_rect(cell)
        r = THEME.px(20)
        return QRectF(poster.right() - THEME.px(6) - r, poster.bottom() - THEME.px(8) - r, 2 * r, 2 * r)

    def _paint_play(self, p, cell, hot):
        t = THEME
        p, button = rtl.glyph(p, self.play_rect(cell))
        if hot:
            button = button.adjusted(-t.px(2), -t.px(2), t.px(2), t.px(2))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawEllipse(button.translated(0, t.px(3)))
        p.setBrush(t.accent_fill if hot else t.spot)
        p.drawEllipse(button)
        p.setBrush(t.on_accent if hot else t.spot_ink)
        c, u = button.center(), button.width() / 40
        p.drawPolygon(QPolygonF([QPointF(c.x() - 5 * u, c.y() - 8 * u), QPointF(c.x() + 9 * u, c.y()),
                                 QPointF(c.x() - 5 * u, c.y() + 8 * u)]))
        p.restore()

    def paint(self, p, option, index):
        row = index.data(Qt.UserRole + 1)
        if row is None:
            return
        t = THEME
        p = rtl.mirror(p, option.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = option.rect
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        focused = selected and self.view.hasFocus()
        poster = self.poster_rect(r)
        radius = t.px(10)
        if focused or hover:
            for i, alpha in enumerate((70, 40, 20)):
                spread = t.px(3) * (i + 1)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, alpha))
                p.drawRoundedRect(QRectF(poster).adjusted(-spread, -spread + t.px(4), spread, spread + t.px(6)),
                                  radius + spread, radius + spread)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(poster), radius, radius)
        p.setClipPath(clip)
        pixmap = self.posters.get(row["poster"])
        if pixmap is not None:
            p.fillRect(poster, t.input)
            p.drawPixmap(poster.x() + (poster.width() - pixmap.width()) // 2,
                         poster.y() + (poster.height() - pixmap.height()) // 2, pixmap)
        else:
            paint_placeholder(p, poster, row["name"], row["kind"])
        note = field(row, "note")
        frac = watch_fraction(row["position"], row["duration"]) if row["kind"] == db.MOVIE or note else None
        if frac is not None and frac < 1.0:
            shade = QLinearGradient(0, poster.bottom() - t.px(40), 0, poster.bottom())
            shade.setColorAt(0, QColor(0, 0, 0, 0))
            shade.setColorAt(1, QColor(0, 0, 0, 200))
            p.fillRect(QRect(poster.x(), poster.bottom() - t.px(40), poster.width(), t.px(40)), shade)
            bar = QRectF(poster.x() + t.px(10), poster.bottom() - t.px(12), poster.width() - t.px(20), t.px(4))
            paint_progress(p, bar, frac, t.accent, QColor(255, 255, 255, 70))
        p.setClipping(False)
        if focused:
            p.setPen(QPen(t.spot, t.px(3)))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(poster).adjusted(-t.px(4), -t.px(4), t.px(4), t.px(4)), radius + t.px(3),
                              radius + t.px(3))
        elif selected:
            p.setPen(QPen(t.outline, t.px(2)))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(poster).adjusted(-t.px(3), -t.px(3), t.px(3), t.px(3)), radius + t.px(2),
                              radius + t.px(2))
        else:
            edge = QColor(255, 255, 255, 22 if not hover else 60)
            p.setPen(QPen(edge, 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(poster).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)

        mark = t.px(24)
        if row["xid"] in self.model.favorites:
            disc = QRectF(poster.right() - mark - t.px(7), poster.top() + t.px(7), mark, mark)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawEllipse(disc)
            p.drawPixmap(disc.adjusted(t.px(5), t.px(5), -t.px(5), -t.px(5)).toRect(),
                         icons.pixmap("star", mark - t.px(10), GOLD))
        if frac == 1.0 and not note:
            disc = QRectF(poster.left() + t.px(7), poster.top() + t.px(7), mark, mark)
            p.setPen(Qt.NoPen)
            p.setBrush(t.spot)
            p.drawEllipse(disc)
            p.setPen(QPen(t.spot_ink, max(1.6, t.px(2)), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            c = disc.center()
            u = mark / 24
            p.drawPolyline([QPointF(c.x() - 5 * u, c.y()), QPointF(c.x() - 1.5 * u, c.y() + 3.5 * u),
                            QPointF(c.x() + 5.5 * u, c.y() - 4 * u)])

        if self.has_play(row) and (selected or hover):
            self._paint_play(p, r, self.play_hover == row["xid"])

        x, width = poster.x(), poster.width()
        title_font = t.font(9.5, QFont.DemiBold)
        fm = QFontMetrics(title_font)
        line1, line2 = two_lines(fm, row["name"], width)
        p.setFont(title_font)
        p.setPen(t.text if (selected or hover) else QColor(t.text).darker(108))
        y = poster.bottom() + t.px(12)
        p.drawText(QRect(x, y, width, fm.height()), Qt.AlignLeft | Qt.AlignTop, line1)
        if line2:
            y += fm.height()
            p.drawText(QRect(x, y, width, fm.height()), Qt.AlignLeft | Qt.AlignTop, line2)
        y += fm.height() + t.px(2)
        small = t.font(8.5, QFont.Normal, "num")
        sfm = QFontMetrics(small)
        p.setFont(small)
        if note:
            p.setPen(t.accent_text)
            p.drawText(QRect(x, y, width, sfm.height()), Qt.AlignLeft | Qt.AlignTop,
                       sfm.elidedText(note, Qt.ElideRight, width))
        else:
            facts = [str(row["year"])] if row["year"] else []
            provider = provider_rating(row["rating"])
            if provider is not None:
                facts.append(f"★ {score_text(provider)}")
            imdb = field(row, "imdb_rating") if self.show_imdb else None
            if imdb:
                facts.append(f"IMDb {score_text(imdb)}")
            p.setPen(t.dim)
            p.drawText(QRect(x, y, width, sfm.height()), Qt.AlignLeft | Qt.AlignTop, fit_facts(sfm, facts, width))
        p.restore()


EPISODE_PREFIX_RE = re.compile(r"^[\s._|:–—-]+|[\s._|:–—-]+$")


def episode_title(title, number):
    match, _show = sources.episode_of(title or "")
    rest = title[match.end():] if match else title
    rest = EPISODE_PREFIX_RE.sub("", rest or "")
    if title == f"Episode {number}":  # the library's own name for an episode without one
        title = ""
    return rest if rest and match else (title if not match and title else tr("Episode {n}", n=number))


class EpisodeDelegate(QStyledItemDelegate):
    def __init__(self, view, model):
        super().__init__(view)
        self.view, self.model = view, model
        self.mark_hover = None

    def sizeHint(self, option, index):
        return QSize(0, THEME.px(66))

    @staticmethod
    def mark_rect(cell):
        t = THEME
        r = QRect(cell).adjusted(t.px(8), t.px(2), -t.px(8), -t.px(2))
        size = t.px(24)
        return QRectF(r.right() - t.px(16) - size, r.center().y() - size / 2, size, size)

    def _paint_mark(self, p, box, watched, hot, show, spot, ink):
        t = THEME
        if not (watched or show):
            return
        p.save()
        if watched:
            p.setPen(Qt.NoPen)
            p.setBrush(t.accent_fill)
            p.drawEllipse(box)
            mark = QColor(t.on_accent)
        else:
            ring = QColor(t.accent if hot else (ink if spot else t.outline))
            p.setPen(QPen(ring, max(1.5, t.px(1.8))))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(box.adjusted(1, 1, -1, -1))
            mark = ring if hot else QColor(ring.red(), ring.green(), ring.blue(), 110)
        p.setPen(QPen(mark, max(1.6, t.px(2)), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        c, u = box.center(), box.width() / 24
        p.drawPolyline([QPointF(c.x() - 5 * u, c.y() + 0.5 * u), QPointF(c.x() - 1.5 * u, c.y() + 4 * u),
                        QPointF(c.x() + 5.5 * u, c.y() - 3.5 * u)])
        p.restore()

    def paint(self, p, option, index):
        row = index.data(Qt.UserRole + 1)
        if row is None:
            return
        t = THEME
        name_font, small_font = t.font(10.5, QFont.DemiBold), t.font(9.5)
        p = rtl.mirror(p, option.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRect(option.rect).adjusted(t.px(8), t.px(2), -t.px(8), -t.px(2))
        ink, dim, spot = row_look(p, r, option.state, self.view.hasFocus())
        playing = row["xid"] == self.model.playing_id
        x = r.left() + t.px(12)
        p.setFont(t.font(15, QFont.DemiBold, "digits"))
        p.setPen(t.accent_text if playing and not spot else dim)
        p.drawText(QRect(x, r.top(), t.px(40), r.height()), Qt.AlignVCenter | Qt.AlignHCenter, str(row["episode"]))
        x += t.px(40) + t.px(14)
        frac = watch_fraction(row["position"], row["watched_duration"] or row["duration"])
        right_text = ""
        if frac == 1.0:
            right_text = tr("Watched")
        elif frac is not None and row["watched_duration"]:
            right_text = tr("{n} min left", n=max(1, round((row["watched_duration"] - row["position"]) / 60)))
        elif row["duration"]:
            right_text = tr("{n} min", n=max(1, round(row["duration"] / 60)))
        num_font = t.font(9, QFont.Normal, "num")
        right_w = QFontMetrics(num_font).horizontalAdvance(right_text) if right_text else 0
        mark = self.mark_rect(option.rect)
        width = int(mark.left()) - x - right_w - t.px(28)
        title = episode_title(row["title"], row["episode"])
        name_h, small_h = QFontMetrics(name_font).height(), QFontMetrics(small_font).height()
        has_plot = bool(row["plot"])
        top = r.center().y() - (name_h + (small_h + t.px(2) if has_plot else 0)) // 2
        if playing:
            step = int(paint_playing(p, x, top + name_h / 2, ink if spot else t.accent, t.px(11))) + t.px(8)
            x += step
            width -= step
        p.setFont(name_font)
        p.setPen(ink)
        p.drawText(QRect(x, top, width, name_h), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(name_font).elidedText(title, Qt.ElideRight, width))
        if has_plot:
            p.setFont(small_font)
            p.setPen(dim)
            p.drawText(QRect(x, top + name_h + t.px(2), width, small_h), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(small_font).elidedText(row["plot"], Qt.ElideRight, width))
        hovered = bool(option.state & QStyle.State_MouseOver)
        self._paint_mark(p, mark, frac == 1.0, self.mark_hover == row["xid"],
                         hovered or bool(option.state & QStyle.State_Selected), spot, ink)
        right = int(mark.left()) - t.px(12)
        if right_text:
            p.setFont(num_font)
            p.setPen(dim)
            p.drawText(QRect(right - right_w, top, right_w, name_h), Qt.AlignVCenter | Qt.AlignRight, right_text)
        if frac is not None and frac < 1.0:
            meter = max(right_w, t.px(58))
            track = QColor(ink)
            track.setAlpha(40)
            paint_progress(p, QRectF(right - meter, top + name_h + t.px(8), meter, t.px(3)), frac,
                           ink if spot else t.accent, track)
        p.restore()


def rounded_pixmap(pixmap, radius):
    out = QPixmap(pixmap.size())
    out.setDevicePixelRatio(pixmap.devicePixelRatio())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    ratio = pixmap.devicePixelRatio() or 1
    path.addRoundedRect(QRectF(0, 0, pixmap.width() / ratio, pixmap.height() / ratio), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pixmap)
    p.end()
    return out


def ambient_of(pixmap):
    tiny = pixmap.scaled(6, 9, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return tiny.scaled(60, 90, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


class VodDetail(QWidget):
    playRequested = Signal(bool)
    episodesRequested = Signal()
    continueRequested = Signal()
    favoriteRequested = Signal()
    downloadRequested = Signal()

    def __init__(self, posters, parent=None):
        super().__init__(parent)
        self.setObjectName("Detail")
        self.posters = posters
        self._poster_url = ""
        self._ambient = None
        self._tall = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(THEME.px(16), THEME.px(18), THEME.px(16), THEME.px(8))
        outer.addStretch(0)
        layout = QHBoxLayout()
        layout.setSpacing(THEME.px(22))
        outer.addLayout(layout)
        outer.addStretch(1)
        self.poster = QLabel(alignment=Qt.AlignTop | Qt.AlignHCenter)
        layout.addWidget(self.poster)
        col = QVBoxLayout()
        col.setSpacing(THEME.px(7))
        self.title = QLabel(objectName="DetailTitle", wordWrap=True, textFormat=Qt.PlainText)
        self.meta = QLabel(objectName="NowTitle", wordWrap=True, textFormat=Qt.RichText)
        self.meta.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        self.meta.linkActivated.connect(open_imdb)
        self.meta.linkHovered.connect(lambda url: self.meta.setToolTip(tr("Open on IMDb") if url else ""))
        self.show_imdb = False
        self.plot = QLabel(objectName="Dim", wordWrap=True, alignment=Qt.AlignTop | Qt.AlignLeft,
                           textFormat=Qt.PlainText)
        self.credits = QLabel(objectName="Dim", wordWrap=True, textFormat=Qt.PlainText)
        self.resume = QLabel(objectName="NowTitle", textFormat=Qt.PlainText)
        for w in (self.title, self.meta, self.plot, self.credits, self.resume):
            col.addWidget(w)
        col.addSpacing(6)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.play_button = QPushButton(GAP + tr("Play"), objectName="Primary", clicked=lambda: self._primary())
        self.restart_button = QPushButton(GAP + tr("Start over"), clicked=lambda: self.playRequested.emit(True))
        self.episodes_button = QPushButton(GAP + tr("Episodes"), clicked=lambda: self.episodesRequested.emit())
        self.fav_button = QPushButton(GAP + tr("Favorite"), clicked=lambda: self.favoriteRequested.emit())
        self.download_button = QPushButton(GAP + tr("Download"), clicked=lambda: self.downloadRequested.emit())
        self.download_button.setToolTip(tr("Save this movie to your recordings folder, to watch without the internet"))
        self._buttons = (self.play_button, self.restart_button, self.episodes_button, self.fav_button,
                         self.download_button)
        for b in self._buttons:
            b.setFocusPolicy(Qt.NoFocus)
            buttons.addWidget(b)
        buttons.addStretch()
        col.addLayout(buttons)
        col.addStretch()
        layout.addLayout(col, 1)
        self._kind = None
        self._next_up = None
        self._placeholder = False
        posters.changed.connect(self._refresh_poster)
        self.apply_theme()
        self.clear()

    POSTER_TALL = 1.4

    def poster_size(self):
        size = THEME.poster
        return size * self.POSTER_TALL if self._tall else size

    def set_tall(self, tall):
        if tall == self._tall:
            return
        self._tall = tall
        outer = self.layout()
        outer.setStretch(0, 2 if tall else 0)
        outer.setStretch(2, 3 if tall else 1)
        self.title.setObjectName("DetailTitleTall" if tall else "DetailTitle")
        self.title.style().unpolish(self.title)
        self.title.style().polish(self.title)
        self.apply_theme()

    def apply_theme(self):
        self.poster.setFixedWidth(self.poster_size().width())
        self.poster.clear()
        self._refresh_poster()
        self.play_button.setIcon(icons.icon("play", THEME.spot_ink, selected_color=None))
        self.restart_button.setIcon(icons.icon("refresh", selected_color=None))
        self.episodes_button.setIcon(icons.icon("series", selected_color=None))
        self.download_button.setIcon(icons.icon("download", selected_color=None))

    def clear(self):
        self._kind = None
        self._next_up = None
        self._poster_url = ""
        self._ambient = None
        self.update()
        self.poster.clear()
        for w in (self.title, self.meta, self.plot, self.credits, self.resume):
            w.clear()
        for b in self._buttons:
            b.hide()

    def _primary(self):
        if self._kind == db.SERIES:
            (self.continueRequested if self._next_up else self.episodesRequested).emit()
        else:
            self.playRequested.emit(False)

    def _refresh_poster(self):
        if self._kind is None or not (self.poster.pixmap().isNull() or self._placeholder):
            return
        pixmap = self.posters.get(self._poster_url) if self._poster_url else None
        if pixmap is not None:
            shown = pixmap
            if self._tall:
                ratio = pixmap.devicePixelRatio() or 1
                shown = pixmap.scaled(pixmap.size() * self.POSTER_TALL, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                shown.setDevicePixelRatio(ratio)
            self.poster.setPixmap(rounded_pixmap(shown, THEME.px(12)))
            self._ambient = ambient_of(pixmap)
            self._placeholder = False
            self.update()
        elif self.poster.pixmap().isNull():
            self.poster.setPixmap(placeholder_pixmap(self.poster_size(), self.title.text(), self._kind))
            self._ambient = None
            self._placeholder = True
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), THEME.bg)
        if self._ambient is None:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        cover = max(w / self._ambient.width(), h / self._ambient.height())
        tw, th = self._ambient.width() * cover, self._ambient.height() * cover
        p.setOpacity(0.32 if THEME.light else 0.5)
        p.drawPixmap(QRectF((w - tw) / 2, (h - th) / 2, tw, th), self._ambient, QRectF(self._ambient.rect()))
        p.setOpacity(1.0)
        veil = QColor(THEME.bg)
        veil.setAlpha(110)
        p.fillRect(self.rect(), veil)
        fade = QLinearGradient(0, 0, 0, h)
        clear, solid = QColor(THEME.bg), QColor(THEME.bg)
        clear.setAlpha(0)
        fade.setColorAt(0, clear)
        fade.setColorAt(0.85, solid)
        p.fillRect(self.rect(), fade)

    def show_item(self, item, favorite, resume_at=0.0, episodes=None, loading=False, next_up=None):
        self._kind = item["kind"]
        self._next_up = next_up
        self._poster_url = item["poster"]
        self.poster.clear()
        info = json.loads(item["info"]) if item["info"] else {}
        self.title.setText(i18n.shown(item["name"]))
        self._refresh_poster()
        facts = [html.escape(item["year"] or info.get("released", "")[:4])]
        rating = provider_rating(info.get("rating")) or provider_rating(item["rating"])
        if rating is not None:
            facts.append(f"★ {score_text(rating)}")
        imdb = field(item, "imdb_rating") if self.show_imdb else None
        if imdb:
            badge = (f'<span style="background:{IMDB_YELLOW.name()}; color:#000000; font-weight:700">'
                     f"&nbsp;IMDb&nbsp;</span> {score_text(imdb)}")
            url = imdb_url(field(item, "imdb_id"))
            if url:
                badge = f'<a href="{url}" style="color:{THEME.text.name()}; text-decoration:none">{badge}</a>'
            votes = (f'<span style="color:{THEME.dim.name()}">'
                     f'&nbsp;({tr("{n} votes", n=votes_text(item["imdb_votes"]))})</span>')
            facts.append(i18n.whole(i18n.whole(badge, "ltr") + votes))
        if info.get("genre"):
            facts.append(html.escape(info["genre"]))
        if info.get("duration"):
            facts.append(duration_text(info["duration"]) if info["duration"] >= 3600 else tr("{n} min",
                                                                                             n=info["duration"] // 60))
        if episodes:
            seasons = len({e["season"] for e in episodes})
            facts.append(trn("{n} season", "{n} seasons", seasons) + " · " + trn("{n} episode", "{n} episodes",
                                                                                 len(episodes)))
        self.meta.setText(i18n.rich("&nbsp;&nbsp; · &nbsp;&nbsp;".join(f if i18n.is_whole(f) else i18n.iso(f)
                                                                       for f in facts if f)))
        plot = i18n.shown(item["plot"]) or (tr("Loading details…") if loading else "")
        self.plot.setText(plot)
        credits = []
        if info.get("director"):
            credits.append(tr("Director: {names}", names=str(info["director"])))
        if info.get("cast"):
            credits.append(tr("Cast: {names}", names=str(info["cast"])))
        self.credits.setText("\n".join(credits))
        self.fav_button.setText(GAP + tr("Favorite"))
        self.fav_button.setIcon(icons.icon("star" if favorite else "star_outline",
                                           "#f5c518" if favorite else None, selected_color=None))
        self.fav_button.show()
        self.play_button.show()
        self.download_button.setVisible(item["kind"] == db.MOVIE)
        self.episodes_button.hide()
        self.restart_button.hide()
        if item["kind"] == db.SERIES:
            if next_up:
                e, resume = next_up
                where = i18n.episode_code(e["season"], e["episode"])
                if resume:
                    self.play_button.setText(GAP + tr("Resume {what}", what=where))
                    self.resume.setText(tr("{episode} stopped at {time}", episode=where,
                                           time=duration_text(e["position"])))
                else:
                    self.play_button.setText(GAP + tr("Play {what}", what=where))
                    self.resume.setText(tr("Up next: {episode}", episode=i18n.join([where, e["title"]], "  ")))
                self.episodes_button.show()
            else:
                self.play_button.setText(GAP + tr("Episodes"))
                self.resume.setText(tr("Loading episodes…") if loading and not episodes else "")
        elif resume_at:
            self.play_button.setText(GAP + tr("Resume {what}", what=duration_text(resume_at)))
            self.restart_button.show()
            self.resume.setText(tr("Stopped at {time}", time=duration_text(resume_at)))
        else:
            self.play_button.setText(GAP + tr("Play"))
            self.resume.setText("")


class SeekSlider(QSlider):
    seekRequested = Signal(float)
    RANGE = 1000

    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.setRange(0, self.RANGE)
        self.setFocusPolicy(Qt.NoFocus)
        rtl.ltr(self)
        self.dragging = False

    def _set_from(self, event):
        self.setValue(int(min(1.0, max(0.0, event.position().x() / max(1, self.width()))) * self.RANGE))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self._set_from(event)

    def mouseMoveEvent(self, event):
        if self.dragging:
            self._set_from(event)

    def mouseReleaseEvent(self, event):
        if self.dragging:
            self.dragging = False
            self._set_from(event)
            self.seekRequested.emit(self.value() / self.RANGE)


class RoundButton(QAbstractButton):
    filled = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.apply_theme()

    def apply_theme(self):
        self.setFixedSize(THEME.px(40), THEME.px(40))

    def draw_icon(self, p, rect, ink):
        raise NotImplementedError

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.filled:
            fill = QColor(THEME.spot)
            if self.isDown():
                fill = QColor(THEME.dim)
            elif not self.underMouse():
                fill.setAlpha(235)
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawEllipse(r)
            self.draw_icon(p, r, QColor(THEME.spot_ink))
            return
        ink = QColor(THEME.text)
        if not self.isEnabled():
            ink.setAlpha(80)
        if self.underMouse() or self.isDown():
            halo = QColor(ink)
            halo.setAlpha(60 if self.isDown() else 34)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(r)
        self.draw_icon(p, r, ink)


class PlayPauseButton(RoundButton):
    paused = False
    filled = True

    def set_paused(self, paused):
        if paused != self.paused:
            self.paused = paused
            self.update()

    def draw_icon(self, p, rect, ink):
        draw_play_pause(p, rect, self.paused, ink)


class FullscreenButton(RoundButton):
    def draw_icon(self, p, rect, ink):
        draw_fullscreen_icon(p, rect, False, ink)


class NextButton(RoundButton):
    def draw_icon(self, p, rect, ink):
        draw_next_icon(p, rect, ink)


class StreamChips(QWidget):
    alertClicked = Signal()

    """What the player measured in the stream (FHD · 30 FPS · STEREO), as solid chips: a different kind of fact
    from the provider's tags in a channel's name, so it looks different. Drawn here, with its size known at once,
    so the control bar can make them smaller (or move them to their own line) instead of dropping them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.texts, self.compact = [], False
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setMouseTracking(True)

    def _spots(self):
        """[(tag, where it is)], from the start of the line."""
        _font, fm, pad, gap, h = self._metrics()
        x, y, spots = 0.0, (self.height() - h) / 2, []
        for text in self.texts:
            r = QRectF(x, y, fm.horizontalAdvance(text) + 2 * pad, h)
            spots.append((text, r))
            x = r.right() + gap
        return spots

    def _tag_at(self, pos):
        x = self.width() - pos.x() if rtl.mirrored() else pos.x()
        return next((text for text, r in self._spots() if r.left() - 2 <= x <= r.right() + 2), "")

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            note = getattr(self._tag_at(event.pos()), "note", "")
            QToolTip.showText(event.globalPos(), rich_safe(note or tr(
                "What the player measured in this stream: picture, frame rate and sound")), self)
            return True
        return super().event(event)

    def mouseMoveEvent(self, event):
        alert = getattr(self._tag_at(event.position()), "alert", False)
        self.setCursor(Qt.PointingHandCursor if alert else Qt.ArrowCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and getattr(self._tag_at(event.position()), "alert", False):
            self.alertClicked.emit()
        else:
            super().mousePressEvent(event)

    def set_chips(self, texts):
        self.texts = list(texts)
        self.setVisible(bool(self.texts))
        self.updateGeometry()
        self.update()

    def set_compact(self, compact):
        if compact != self.compact:
            self.compact = compact
            self.updateGeometry()
            self.update()

    def _metrics(self):
        t = THEME
        font = t.font(7 if self.compact else 8, QFont.Bold, "digits")
        return font, QFontMetrics(font), t.px(4 if self.compact else 7), t.px(4), t.px(18 if self.compact else 24)

    def sizeHint(self):
        _font, fm, pad, gap, h = self._metrics()
        width = sum(fm.horizontalAdvance(x) + 2 * pad for x in self.texts) + gap * max(0, len(self.texts) - 1)
        return QSize(max(1, width), h)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        t = THEME
        font = self._metrics()[0]
        p = rtl.mirror(QPainter(self), self.rect())
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(font)
        for text, r in self._spots():
            alert = getattr(text, "alert", False)
            p.setPen(Qt.NoPen)
            p.setBrush(GOLD if alert else t.dim)
            p.drawRoundedRect(r, t.px(4 if self.compact else 5), t.px(4 if self.compact else 5))
            p.setPen(QColor("#141414") if alert else t.spot_ink)
            p.drawText(r, Qt.AlignCenter, text)


class VolumeControl(QWidget):
    volumeRequested = Signal(int)
    muteRequested = Signal()
    compact = ""   # "bar": a shorter bar; "speaker": only the speaker, where the wheel still works

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_Hover)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Volume: drag, click or scroll (+ − keys too). Past the middle boosts it above 100%.\n"
                           "Click the speaker to mute."))
        self.volume, self.muted = 100, False
        rtl.ltr(self)
        self._dragging = False
        self._hover = None
        self.apply_theme()

    def apply_theme(self):
        width = {"bar": 150, "speaker": 28}.get(self.compact, 214)
        self.setFixedSize(THEME.px(width), THEME.px(28))
        self.update()

    def set_compact(self, compact):
        if compact != self.compact:
            self.compact = compact
            self.apply_theme()

    def set_volume(self, volume, muted):
        if (volume, muted) != (self.volume, self.muted):
            self.volume, self.muted = volume, muted
            self.update()

    def _speaker_rect(self):
        side = self.height()
        return QRectF(0, 0, side, side)

    def track_rect(self):
        h = THEME.px(4)
        left = self.height() + THEME.px(8)
        pct = THEME.px(46)
        return QRectF(left, (self.height() - h) / 2, self.width() - left - pct - THEME.px(8), h)

    def volume_at(self, x):
        t = self.track_rect()
        return snap_volume((x - t.x()) / max(1.0, t.width()) * VOLUME_MAX)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ink = QColor(THEME.text)
        speaker = self._speaker_rect()
        if self._hover == "mute":
            halo = QColor(ink)
            halo.setAlpha(40)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(speaker)
        draw_speaker(p, speaker.adjusted(3, 3, -3, -3), self.volume, self.muted, ink)
        if self.compact == "speaker":
            return
        track = self.track_rect()
        big = self._dragging or self._hover == "track"
        draw_volume_track(p, track, self.volume, self.muted, ink, THEME.px(7 if big else 6))
        p.setFont(THEME.font(8.5, QFont.DemiBold))
        p.setPen(THEME.dim if self.muted else volume_color(self.volume, THEME.dim))
        p.drawText(QRectF(track.right() + THEME.px(10), 0, THEME.px(46), self.height()),
                   Qt.AlignLeft | Qt.AlignVCenter, tr("Muted") if self.muted else f"{self.volume}%")

    def _part_at(self, pos):
        if self._speaker_rect().contains(pos):
            return "mute"
        if self.compact == "speaker":
            return None
        t = self.track_rect()
        knob = THEME.px(8)
        return "track" if t.x() - knob <= pos.x() <= t.right() + knob else None

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        part = self._part_at(event.position())
        if part == "mute":
            self.muteRequested.emit()
        elif part == "track":
            self._dragging = True
            self.volumeRequested.emit(self.volume_at(event.position().x()))
            self.update()

    def mouseMoveEvent(self, event):
        if self._dragging:
            value = self.volume_at(event.position().x())
            if value != self.volume:
                self.volumeRequested.emit(value)
            return
        part = self._part_at(event.position())
        if part != self._hover:
            self._hover = part
            self.update()

    def mouseReleaseEvent(self, event):
        if self._dragging and event.button() == Qt.LeftButton:
            self._dragging = False
            self.update()

    def leaveEvent(self, _event):
        self._hover = None
        self.update()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.volumeRequested.emit(max(0, min(VOLUME_MAX, self.volume + (5 if delta > 0 else -5))))


class Transport(QWidget):
    seekRequested = Signal(float)
    pauseRequested = Signal()
    nextRequested = Signal()
    liveRequested = Signal()
    audioRequested = Signal()
    subsRequested = Signal()
    fullscreenRequested = Signal()
    volumeRequested = Signal(int)
    muteRequested = Signal()
    recordRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(4, 0, 4, 0)
        outer.setSpacing(10)
        self.pause_button = PlayPauseButton()
        self.pause_button.setToolTip(tr("Pause / play  (Space)"))
        self.pause_button.clicked.connect(lambda: self.pauseRequested.emit())
        playing = rtl.ltr(QWidget())  # Next stays to the right of Pause
        pair = QHBoxLayout(playing)
        pair.setContentsMargins(0, 0, 0, 0)
        pair.addWidget(self.pause_button)
        outer.addWidget(playing, 0, Qt.AlignVCenter)
        self.next_button = NextButton()
        self.next_button.setToolTip(tr("Next episode  (PgDn in fullscreen)"))
        self.next_button.clicked.connect(lambda: self.nextRequested.emit())
        self.next_button.hide()
        pair.addWidget(self.next_button)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        outer.addLayout(col, 1)

        self.seek_row = rtl.ltr(QWidget())
        row = QHBoxLayout(self.seek_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.elapsed = QLabel("0:00", objectName="Times")
        self.total = QLabel("--:--", objectName="Times")
        self.slider = SeekSlider()
        self.slider.seekRequested.connect(self.seekRequested.emit)
        row.addWidget(self.elapsed)
        row.addWidget(self.slider, 1)
        row.addWidget(self.total)
        col.addWidget(self.seek_row)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(6)
        self.volume = VolumeControl()
        self.volume.volumeRequested.connect(self.volumeRequested.emit)
        self.volume.muteRequested.connect(self.muteRequested.emit)
        controls.addWidget(self.volume)
        controls.addSpacing(8)
        self.live_tag = QLabel("● " + tr("LIVE"), objectName="LiveTag")
        controls.addWidget(self.live_tag, 0, Qt.AlignVCenter)
        self.live_button = QPushButton("● " + tr("Go live"), objectName="TrackPill",
                                       clicked=lambda: self.liveRequested.emit())
        self.live_button.setFocusPolicy(Qt.NoFocus)
        self.live_button.setToolTip(tr("Back to the channel live  (L)"))
        self.live_button.hide()
        controls.addWidget(self.live_button)
        self.record_button = QPushButton(GAP + tr("Record"), objectName="TrackPill",
                                         clicked=lambda: self.recordRequested.emit())
        self.record_button.setFocusPolicy(Qt.NoFocus)
        self.record_button.hide()
        controls.addWidget(self.record_button)
        self.badge_box = StreamChips()
        controls.addWidget(self.badge_box, 0, Qt.AlignVCenter)
        controls.addStretch(1)
        self._controls = controls
        self.audio_button = QPushButton(tr("Audio"), objectName="TrackPill", clicked=lambda: self.audioRequested.emit())
        self.subs_button = QPushButton(tr("Subtitles"), objectName="TrackPill",
                                       clicked=lambda: self.subsRequested.emit())
        for b in (self.audio_button, self.subs_button):
            b.setFocusPolicy(Qt.NoFocus)
            controls.addWidget(b)
        col.addLayout(controls)
        self.chip_line = QHBoxLayout()
        self.chip_line.setContentsMargins(0, 0, 0, 0)
        col.addLayout(self.chip_line)
        self.full_button = FullscreenButton()
        self.full_button.setToolTip(tr("Fullscreen  (F or double-click the video)"))
        self.full_button.clicked.connect(lambda: self.fullscreenRequested.emit())
        outer.addWidget(self.full_button, 0, Qt.AlignVCenter)
        self._record_text = GAP + tr("Record")
        self._track_texts = (self.audio_button.text(), self.subs_button.text())
        # With everything showing, the bar needs ~780 px, which kept the player column (and so the panel dividers)
        # from moving freely on narrower windows. It gives way instead: see _fit_width.
        self.setMinimumWidth(THEME.px(300))

    # Narrow player column, step by step: the track buttons shorten, the stream's chips get smaller, the volume bar
    # shorter, the track buttons go (A / S and the fullscreen banner still switch tracks), Record keeps only its
    # icon, the chips move to a line of their own, and last the volume keeps only its speaker. The chips never go.
    # Everything comes back with room.
    FIT_LEVELS = 8

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_width()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_width()

    def _fit_width(self):
        if not self.isVisible() or QCoreApplication.closingDown():
            return
        layouts = [self.layout(), *self.findChildren(QLayout)]
        for level in range(self.FIT_LEVELS):
            self._apply_fit(level)
            for layout in layouts:  # showing or hiding parts updates the sizes later otherwise
                layout.invalidate()
            if self.layout().minimumSize().width() <= self.width():
                break
        self.layout().activate()  # sizes from the step before would stay on screen

    def _apply_fit(self, level):
        audio, subs = self._track_texts
        self.audio_button.setText(audio if level < 1 else tr("Audio") + "  ▾")
        self.subs_button.setText(subs if level < 1 else tr("Subs") + "  ▾")
        self.badge_box.set_compact(2 <= level < 6)
        self.volume.set_compact("speaker" if level >= 7 else "bar" if level >= 3 else "")
        for b in (self.audio_button, self.subs_button):
            b.setVisible(level < 4)
        self.record_button.setText(self._record_text if level < 5 else "")
        own_line = level >= 6
        if own_line != (self.chip_line.indexOf(self.badge_box) >= 0):
            (self._controls if own_line else self.chip_line).removeWidget(self.badge_box)
            if own_line:
                self.chip_line.addWidget(self.badge_box)
                self.chip_line.addStretch(1)
            else:
                while self.chip_line.count():
                    self.chip_line.takeAt(0)
                self._controls.insertWidget(self._controls.indexOf(self.record_button) + 1, self.badge_box, 0,
                                            Qt.AlignVCenter)

    def apply_theme(self):
        for widget in (self.pause_button, self.next_button, self.full_button, self.volume):
            widget.apply_theme()

    def set_next(self, available):
        self.next_button.setVisible(available is not None)
        self.next_button.setEnabled(bool(available))
        if not available:
            self.next_button.setToolTip(tr("This is the last episode"))

    def set_volume(self, volume, muted):
        self.volume.set_volume(volume, muted)

    def set_live(self, live, catchup=False):
        self.seek_row.setVisible(not live)
        self.live_tag.setVisible(live)
        self.live_button.setVisible(catchup)
        self.record_button.setVisible(live or catchup)
        self.set_recording(False, catchup)

    def set_recording(self, recording, catchup=False):
        self.record_button.setIcon(icons.icon("record", RECORD_RED, selected_color=None))
        self._record_text = GAP + ((i18n.lookup("Recording now") or "Recording") if recording else
                                   tr("Save") if catchup else tr("Record"))
        self.record_button.setText(self._record_text)
        self._fit_width()
        self.record_button.setStyleSheet(f"color: {RECORD_RED.name()};" if recording else "")
        self.record_button.setToolTip(tr("Recording this channel: click to stop") if recording else
                                      tr("Save this program to your recordings") if catchup else
                                      tr("Record this program, or the channel for a set time"))
        self.next_button.setToolTip(tr("Next program  (PgDn in fullscreen)") if catchup
                                    else tr("Next episode  (PgDn in fullscreen)"))

    def set_badges(self, badges):
        looks = lambda tags: [(str(b), getattr(b, "note", "")) for b in tags]
        if looks(badges) != looks(self.badge_box.texts):
            self.badge_box.set_chips(badges)
            self._fit_width()

    def set_tracks(self, audio, audio_count, subs, subs_count):
        self._track_texts = (i18n.join([tr("Audio"), audio], "  ·  ") + "  ▾",
                             i18n.join([tr("Subtitles"), subs or tr("Off")], "  ·  ") + "  ▾")
        self.audio_button.setText(self._track_texts[0])
        self.audio_button.setEnabled(audio_count > 1)
        self.audio_button.setToolTip(trn("{n} audio track  (A in fullscreen)", "{n} audio tracks  (A in fullscreen)",
                                         audio_count))
        self.subs_button.setText(self._track_texts[1])
        self.subs_button.setEnabled(subs_count > 0)
        self.subs_button.setToolTip(trn("{n} subtitle track  (S in fullscreen)",
                                        "{n} subtitle tracks  (S in fullscreen)", subs_count)
                                    if subs_count else tr("This stream has no subtitles"))
        self._fit_width()

    def set_paused(self, paused):
        self.pause_button.set_paused(paused)

    def update_position(self, pos, dur, paused):
        self.set_paused(paused)
        self.elapsed.setText(duration_text(pos))
        self.total.setText(duration_text(dur) if dur else "--:--")
        if not self.slider.dragging:
            self.slider.setValue(int(pos / dur * SeekSlider.RANGE) if dur else 0)


class InfoFetcher(QThread):
    done = Signal(int, str, str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._queue = queue.LifoQueue()
        self._pending = set()

    def request(self, source_id, kind, xid):
        job = (source_id, kind, xid)
        if job in self._pending:
            return
        self._pending.add(job)
        self._queue.put(job)
        if not self.isRunning():
            self.start()

    def stop(self):
        if self.isRunning():
            self._queue.put(None)
            self.wait(3000)

    def run(self):
        conn = db.connect()
        try:
            while (job := self._queue.get()) is not None:
                source_id, kind, xid = job
                error = ""
                try:
                    src = db.load_source(conn, source_id)
                    if src is not None and src["kind"] == "xtream":
                        if kind == db.MOVIE:
                            sources.fetch_vod_info(conn, src, xid)
                        else:
                            sources.fetch_series_info(conn, src, xid)
                except Exception as e:
                    error = str(e) or type(e).__name__
                self._pending.discard(job)
                self.done.emit(source_id, kind, xid, error)
        finally:
            conn.close()

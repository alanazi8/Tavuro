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

from PySide6.QtCore import QCoreApplication, QRect, QRectF, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QHBoxLayout, QLabel, QLayout, QPushButton, QSlider, QStyle, QStyledItemDelegate, QVBoxLayout,
    QWidget,
)

from . import db, icons, sources
from .banner import (
    VOLUME_MAX, draw_fullscreen_icon, draw_next_icon, draw_play_pause, draw_speaker, draw_volume_track, duration_text,
    snap_volume, volume_color,
)
from .common import IMDB_YELLOW, THEME, field, provider_rating, score_text, votes_text

GOLD = QColor("#ffc940")
RECORD_RED = QColor("#ef4444")
GAP = "  "
IMDB_ID_RE = re.compile(r"tt\d{7,10}")


def imdb_url(imdb_id):
    """The title's IMDb page, or None for anything that isn't an IMDb id."""
    return f"https://www.imdb.com/title/{imdb_id}/" if imdb_id and IMDB_ID_RE.fullmatch(str(imdb_id)) else None


def open_imdb(url):
    """Open an IMDb title page in the browser; nothing else gets through."""
    if re.fullmatch(r"https://www\.imdb\.com/title/tt\d{7,10}/", url or ""):
        QDesktopServices.openUrl(QUrl(url))
INFO_MAX_AGE = {db.MOVIE: 7 * 86400, db.SERIES: 12 * 3600}


def watch_fraction(position, duration):
    """None when unwatched, 1.0 when finished, otherwise how far in."""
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
    """A poster for a title the provider has no picture for: a soft gradient, an icon and the name."""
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


class PosterDelegate(QStyledItemDelegate):
    def __init__(self, view, model, posters):
        super().__init__(view)
        self.view, self.model, self.posters = view, model, posters
        self.show_imdb = False

    def sizeHint(self, option, index):
        return THEME.cell

    def paint(self, p, option, index):
        row = index.data(Qt.UserRole + 1)
        if row is None:
            return
        t = THEME
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = option.rect
        size = t.poster
        selected = bool(option.state & QStyle.State_Selected)
        poster = QRect(r.x() + (r.width() - size.width()) // 2, r.y() + 10, size.width(), size.height())
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(poster), 8, 8)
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
            bar = QRect(poster.x(), poster.bottom() - 5, poster.width(), 6)
            p.fillRect(bar, QColor(0, 0, 0, 170))
            p.fillRect(QRect(bar.x(), bar.y(), int(bar.width() * frac), bar.height()), t.accent)
        p.setClipping(False)

        if selected:
            p.setPen(QPen(t.accent if self.view.hasFocus() else t.outline, 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(poster).adjusted(-2.5, -2.5, 2.5, 2.5), 10, 10)
        elif option.state & QStyle.State_MouseOver:
            p.setPen(QPen(t.hover_outline, 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(poster).adjusted(-2, -2, 2, 2), 10, 10)

        badge_font = t.font(8, QFont.Bold)
        p.setFont(badge_font)
        if row["xid"] in self.model.favorites:
            star = QRectF(poster.right() - 30, poster.top() + 6, 24, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 170))
            p.drawEllipse(star)
            p.setPen(GOLD)
            p.drawText(star, Qt.AlignCenter, "★")
        y = poster.top() + 6
        if frac == 1.0 and not note:
            tick = QRectF(poster.left() + 6, y, 24, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(t.accent_fill)
            p.drawEllipse(tick)
            p.setPen(QColor("#ffffff"))
            p.drawText(tick, Qt.AlignCenter, "✓")
            y += 28
        pills = []
        provider = provider_rating(row["rating"])
        if provider is not None:
            pills.append((f"★ {score_text(provider)}", QColor(0, 0, 0, 170), GOLD))
        imdb = field(row, "imdb_rating") if self.show_imdb else None
        if imdb:
            pills.append((f"IMDb {score_text(imdb)}", IMDB_YELLOW, QColor("#000000")))
        fm = QFontMetrics(badge_font)
        for text, background, color in pills:
            pill = QRectF(poster.left() + 6, y, fm.horizontalAdvance(text) + 12, fm.height() + 4)
            p.setPen(Qt.NoPen)
            p.setBrush(background)
            p.drawRoundedRect(pill, 5, 5)
            p.setPen(color)
            p.drawText(pill, Qt.AlignCenter, text)
            y += pill.height() + 4

        width = r.width() - 16
        x = r.x() + 8
        title_font = t.font(9, QFont.DemiBold)
        fm = QFontMetrics(title_font)
        line1, line2 = two_lines(fm, row["name"], width)
        p.setFont(title_font)
        p.setPen(t.text)
        y = poster.bottom() + 8
        p.drawText(QRect(x, y, width, fm.height()), Qt.AlignHCenter | Qt.AlignTop, line1)
        if line2:
            p.drawText(QRect(x, y + fm.height(), width, fm.height()), Qt.AlignHCenter | Qt.AlignTop, line2)
        caption = note or row["year"]
        if caption:
            small = t.font(8, QFont.DemiBold if note else QFont.Normal)
            p.setFont(small)
            p.setPen(t.accent_text if note else t.dim)
            p.drawText(QRect(x, y + 2 * fm.height() + 1, width, QFontMetrics(small).height()),
                       Qt.AlignHCenter | Qt.AlignTop, QFontMetrics(small).elidedText(caption, Qt.ElideRight, width))
        p.restore()


class EpisodeDelegate(QStyledItemDelegate):
    def __init__(self, view, model):
        super().__init__(view)
        self.view, self.model = view, model

    def sizeHint(self, option, index):
        return QSize(0, THEME.px(62))

    def paint(self, p, option, index):
        row = index.data(Qt.UserRole + 1)
        if row is None:
            return
        t = THEME
        k = t.scale
        name_font, small_font = t.font(10, QFont.DemiBold), t.font(9)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = option.rect.adjusted(6, 2, -6, -2)
        selected = bool(option.state & QStyle.State_Selected)
        p.setPen(Qt.NoPen)
        if selected:  # the same selection look as the channel list
            p.setBrush(t.selected)
            p.drawRoundedRect(r, 8, 8)
            if self.view.hasFocus():
                p.setPen(QPen(t.accent, 2))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 8, 8)
                p.setPen(Qt.NoPen)
        elif option.state & QStyle.State_MouseOver:
            p.setBrush(t.hover)
            p.drawRoundedRect(r, 8, 8)
        on_accent = False
        dim = t.dim
        x = r.left() + 12
        p.setFont(small_font)
        p.setPen(dim)
        p.drawText(QRect(x, r.top(), int(44 * k), r.height()), Qt.AlignVCenter | Qt.AlignLeft, f"E{row['episode']}")
        x += int(48 * k)
        frac = watch_fraction(row["position"], row["watched_duration"] or row["duration"])
        right_text = ""
        if frac == 1.0:
            right_text = "✓ Watched"
        elif frac is not None and row["watched_duration"]:
            right_text = f"{max(1, round((row['watched_duration'] - row['position']) / 60))} min left"
        elif row["duration"]:
            right_text = f"{max(1, round(row['duration'] / 60))} min"
        right_w = QFontMetrics(small_font).horizontalAdvance(right_text) + 16 if right_text else 0
        width = r.right() - x - right_w - 10
        title = row["title"]
        if row["xid"] == self.model.playing_id:
            title = "▶  " + title
        p.setFont(name_font)
        p.setPen(QColor("#ffffff") if on_accent else t.text)
        p.drawText(QRect(x, r.top() + int(8 * k), width, int(22 * k)), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(name_font).elidedText(title, Qt.ElideRight, width))
        if row["plot"]:
            p.setFont(small_font)
            p.setPen(dim)
            p.drawText(QRect(x, r.top() + int(30 * k), width, int(18 * k)), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(small_font).elidedText(row["plot"], Qt.ElideRight, width))
        if right_text:
            p.setFont(small_font)
            p.setPen(dim)
            p.drawText(QRect(r.right() - right_w - 6, r.top(), right_w, r.height()),
                       Qt.AlignVCenter | Qt.AlignRight, right_text)
        if frac is not None and frac < 1.0:
            bar = QRect(x, r.bottom() - 7, width, 3)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(128, 128, 128, 70))
            p.drawRoundedRect(bar, 1.5, 1.5)
            p.setBrush(QColor("#ffffff") if on_accent else t.accent)
            p.drawRoundedRect(QRect(bar.x(), bar.y(), int(bar.width() * frac), 3), 1.5, 1.5)
        p.restore()


class VodDetail(QWidget):
    """Poster, facts and plot for the selected movie or series."""

    playRequested = Signal(bool)     # True = start over
    episodesRequested = Signal()
    continueRequested = Signal()     # series: play the next-up episode
    favoriteRequested = Signal()
    downloadRequested = Signal()

    def __init__(self, posters, parent=None):
        super().__init__(parent)
        self.posters = posters
        self._poster_url = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 0)
        layout.setSpacing(16)
        self.poster = QLabel(alignment=Qt.AlignTop | Qt.AlignHCenter)
        layout.addWidget(self.poster)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.title = QLabel(objectName="ChannelTitle", wordWrap=True, textFormat=Qt.PlainText)
        self.meta = QLabel(objectName="NowTitle", wordWrap=True, textFormat=Qt.RichText)
        self.meta.setTextInteractionFlags(Qt.LinksAccessibleByMouse)  # the IMDb badge is a link
        self.meta.linkActivated.connect(open_imdb)
        self.meta.linkHovered.connect(lambda url: self.meta.setToolTip("Open on IMDb" if url else ""))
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
        self.play_button = QPushButton("  Play", objectName="Primary", clicked=lambda: self._primary())
        self.restart_button = QPushButton("  Start over", clicked=lambda: self.playRequested.emit(True))
        self.episodes_button = QPushButton("  Episodes", clicked=lambda: self.episodesRequested.emit())
        self.fav_button = QPushButton("  Favorite", clicked=lambda: self.favoriteRequested.emit())
        self.download_button = QPushButton("  Download", clicked=lambda: self.downloadRequested.emit())
        self.download_button.setToolTip("Save this movie to your recordings folder, to watch without the internet")
        self._buttons = (self.play_button, self.restart_button, self.episodes_button, self.fav_button,
                         self.download_button)
        for b in self._buttons:
            b.setFocusPolicy(Qt.NoFocus)
            buttons.addWidget(b)
        buttons.addStretch()
        col.addLayout(buttons)
        col.addStretch()  # buttons right under the details, not pinned to the bottom of the panel
        layout.addLayout(col, 1)
        self._kind = None
        self._next_up = None
        self._placeholder = False
        posters.changed.connect(self._refresh_poster)
        self.apply_theme()
        self.clear()

    def apply_theme(self):
        self.poster.setFixedWidth(THEME.poster.width())
        self.poster.clear()
        self._refresh_poster()
        self.play_button.setIcon(icons.icon("play", "#ffffff", selected_color=None))
        self.restart_button.setIcon(icons.icon("refresh", selected_color=None))
        self.episodes_button.setIcon(icons.icon("series", selected_color=None))
        self.download_button.setIcon(icons.icon("download", selected_color=None))

    def clear(self):
        self._kind = None
        self._next_up = None
        self._poster_url = ""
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
            self.poster.setPixmap(pixmap)
            self._placeholder = False
        elif self.poster.pixmap().isNull():
            self.poster.setPixmap(placeholder_pixmap(THEME.poster, self.title.text(), self._kind))
            self._placeholder = True

    def show_item(self, item, favorite, resume_at=0.0, episodes=None, loading=False, next_up=None):
        """item: a full `vod` row. next_up: (episode row, resume?) from db.up_next for a series."""
        self._kind = item["kind"]
        self._next_up = next_up
        self._poster_url = item["poster"]
        self.poster.clear()
        info = json.loads(item["info"]) if item["info"] else {}
        self.title.setText(item["name"])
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
            if url:  # the badge and score open the title's IMDb page
                badge = f'<a href="{url}" style="color:{THEME.text.name()}; text-decoration:none">{badge}</a>'
            facts.append(badge + f'<span style="color:{THEME.dim.name()}">'
                                 f'&nbsp;({votes_text(item["imdb_votes"])}&nbsp;votes)</span>')
        if info.get("genre"):
            facts.append(html.escape(info["genre"]))
        if info.get("duration"):
            facts.append(duration_text(info["duration"]) if info["duration"] >= 3600 else f"{info['duration'] // 60} min")
        if episodes:
            seasons = len({e["season"] for e in episodes})
            facts.append(f"{seasons} season{'s' * (seasons != 1)} · {len(episodes)} episodes")
        self.meta.setText("&nbsp;&nbsp; · &nbsp;&nbsp;".join(f for f in facts if f))
        plot = item["plot"] or ("Loading details…" if loading else "")
        self.plot.setText(plot)
        credits = []
        if info.get("director"):
            credits.append(f"Director: {info['director']}")
        if info.get("cast"):
            credits.append(f"Cast: {info['cast']}")
        self.credits.setText("\n".join(credits))
        self.fav_button.setText("  Favorite")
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
                where = f"S{e['season']} E{e['episode']}"
                if resume:
                    self.play_button.setText(f"  Resume {where}")
                    self.resume.setText(f"{where} stopped at {duration_text(e['position'])}")
                else:
                    self.play_button.setText(f"  Play {where}")
                    self.resume.setText(f"Up next: {where}  {e['title']}" if e["title"] else f"Up next: {where}")
                self.episodes_button.show()
            else:
                self.play_button.setText("  Episodes")
                self.resume.setText("Loading episodes…" if loading and not episodes else "")
        elif resume_at:
            self.play_button.setText(f"  Resume {duration_text(resume_at)}")
            self.restart_button.show()
            self.resume.setText(f"Stopped at {duration_text(resume_at)}")
        else:
            self.play_button.setText("  Play")
            self.resume.setText("")


class SeekSlider(QSlider):
    """Click or drag anywhere on the bar to seek; reports a 0..1 fraction on release."""

    seekRequested = Signal(float)
    RANGE = 1000

    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.setRange(0, self.RANGE)
        self.setFocusPolicy(Qt.NoFocus)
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
    """A round icon button in the style of the fullscreen banner's play/pause button."""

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
        ink = QColor(THEME.text)
        if not self.isEnabled():
            ink.setAlpha(80)
        rim, fill = QColor(ink), QColor(ink)
        rim.setAlpha(150 if self.underMouse() else 110)
        fill.setAlpha(90 if self.isDown() else 60 if self.underMouse() else 22)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(rim, 1.2))
        p.setBrush(fill)
        p.drawEllipse(r)
        self.draw_icon(p, r, ink)


class PlayPauseButton(RoundButton):
    paused = False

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


class VolumeControl(QWidget):
    """(speaker) ━━━━━━●━━━━ 100%   The middle of the bar is 100%; the right half boosts up to 200% and
    turns yellow, orange, then red. Click the speaker to mute; drag, click or scroll the bar."""

    volumeRequested = Signal(int)
    muteRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_Hover)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Volume: drag, click or scroll (+ − keys too). Past the middle boosts it above 100%.\n"
                        "Click the speaker to mute.")
        self.volume, self.muted = 100, False
        self._dragging = False
        self._hover = None
        self.apply_theme()

    def apply_theme(self):
        self.setFixedSize(THEME.px(214), THEME.px(28))
        self.update()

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
        track = self.track_rect()
        big = self._dragging or self._hover == "track"
        draw_volume_track(p, track, self.volume, self.muted, ink, THEME.px(7 if big else 6))
        p.setFont(THEME.font(8.5, QFont.DemiBold))
        p.setPen(THEME.dim if self.muted else volume_color(self.volume, THEME.dim))
        p.drawText(QRectF(track.right() + THEME.px(10), 0, THEME.px(46), self.height()),
                   Qt.AlignLeft | Qt.AlignVCenter, "Muted" if self.muted else f"{self.volume}%")

    def _part_at(self, pos):
        if self._speaker_rect().contains(pos):
            return "mute"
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
    """Controls under the windowed player.

    Movies:    (❚❚)        0:05:25 ━━━━━●──────── 1:41:46                         (⤢)
                           (🔊) ━━━●━━ 100%  [4K] [24 FPS] [5.1]   (Audio · English ▾) (Subtitles · Off ▾)
    Episodes:  (❚❚) (▶|)   the same, with the next-episode button
    Live TV:   (❚❚)        (🔊) ━━━●━━ 100%  LIVE [FHD] [50 FPS] [STEREO]   Audio ▾  Subtitles ▾  (⤢)
    """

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
        self.pause_button.setToolTip("Pause / play  (Space)")
        self.pause_button.clicked.connect(lambda: self.pauseRequested.emit())
        outer.addWidget(self.pause_button, 0, Qt.AlignVCenter)
        self.next_button = NextButton()
        self.next_button.setToolTip("Next episode  (PgDn in fullscreen)")
        self.next_button.clicked.connect(lambda: self.nextRequested.emit())
        self.next_button.hide()
        outer.addWidget(self.next_button, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        outer.addLayout(col, 1)

        self.seek_row = QWidget()
        row = QHBoxLayout(self.seek_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.elapsed = QLabel("0:00", objectName="Dim")
        self.total = QLabel("--:--", objectName="Dim")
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
        self.live_tag = QLabel("LIVE", objectName="LiveTag")
        controls.addWidget(self.live_tag)
        self.live_button = QPushButton("●  Go live", objectName="TrackPill", clicked=lambda: self.liveRequested.emit())
        self.live_button.setFocusPolicy(Qt.NoFocus)
        self.live_button.setToolTip("Back to the channel live  (L)")
        self.live_button.hide()
        controls.addWidget(self.live_button)
        # Record what's on (live) or save the programme (catch-up): opens the same choices as right-click.
        self.record_button = QPushButton(GAP + "Record", objectName="TrackPill",
                                         clicked=lambda: self.recordRequested.emit())
        self.record_button.setFocusPolicy(Qt.NoFocus)
        self.record_button.hide()
        controls.addWidget(self.record_button)
        self.badge_row = QHBoxLayout()
        self.badge_row.setSpacing(4)
        controls.addLayout(self.badge_row)
        controls.addStretch(1)
        # Boxed like the fullscreen banner's pills, so they don't get lost under the picture.
        self.audio_button = QPushButton("Audio", objectName="TrackPill", clicked=lambda: self.audioRequested.emit())
        self.subs_button = QPushButton("Subtitles", objectName="TrackPill", clicked=lambda: self.subsRequested.emit())
        for b in (self.audio_button, self.subs_button):
            b.setFocusPolicy(Qt.NoFocus)
            controls.addWidget(b)
        col.addLayout(controls)
        self.full_button = FullscreenButton()
        self.full_button.setToolTip("Fullscreen  (F or double-click the video)")
        self.full_button.clicked.connect(lambda: self.fullscreenRequested.emit())
        outer.addWidget(self.full_button, 0, Qt.AlignVCenter)
        self._badges = []
        self._track_texts = (self.audio_button.text(), self.subs_button.text())
        # With everything showing, the bar needs ~780 px, which kept the player column (and so the panel dividers)
        # from moving freely on narrower windows. It gives way instead: see _fit_width.
        self.setMinimumWidth(THEME.px(300))

    # Narrow player column: first the badges go (the fullscreen banner has them), then the track buttons shorten,
    # then they go (A / S and the fullscreen banner still switch tracks). Everything comes back when there's room.
    FIT_LEVELS = 4

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_width()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_width()

    def _fit_width(self):
        if not self.isVisible() or QCoreApplication.closingDown():  # fitted when shown; never while shutting down
            return
        layouts = [self.layout(), *self.findChildren(QLayout)]
        for level in range(self.FIT_LEVELS):
            self._apply_fit(level)
            for layout in layouts:  # showing or hiding parts updates the sizes later otherwise
                layout.invalidate()
            if self.layout().minimumSize().width() <= self.width():
                return

    def _apply_fit(self, level):
        for b in self._badges:
            b.setVisible(level < 1)
        audio, subs = self._track_texts
        self.audio_button.setText(audio if level < 2 else "Audio  ▾")
        self.subs_button.setText(subs if level < 2 else "Subs  ▾")
        for b in (self.audio_button, self.subs_button):
            b.setVisible(level < 3)

    def apply_theme(self):
        for widget in (self.pause_button, self.next_button, self.full_button, self.volume):
            widget.apply_theme()

    def set_next(self, available):
        """None: not a series (no button). True/False: an episode, with or without one after it."""
        self.next_button.setVisible(available is not None)
        self.next_button.setEnabled(bool(available))
        if not available:
            self.next_button.setToolTip("This is the last episode")

    def set_volume(self, volume, muted):
        self.volume.set_volume(volume, muted)

    def set_live(self, live, catchup=False):
        self.seek_row.setVisible(not live)
        self.live_tag.setVisible(live)
        self.live_button.setVisible(catchup)
        self.record_button.setVisible(live or catchup)
        self.set_recording(False, catchup)

    def set_recording(self, recording, catchup=False):
        """The Record button's look: red "Recording" while this channel records."""
        self.record_button.setIcon(icons.icon("record", RECORD_RED, selected_color=None))
        self.record_button.setText(GAP + ("Recording" if recording else "Save" if catchup else "Record"))
        self.record_button.setStyleSheet(f"color: {RECORD_RED.name()};" if recording else "")
        self.record_button.setToolTip("Recording this channel: click to stop" if recording else
                                      "Save this programme to your recordings" if catchup else
                                      "Record this programme, or the channel for a set time")
        self.next_button.setToolTip("Next programme  (PgDn in fullscreen)" if catchup
                                    else "Next episode  (PgDn in fullscreen)")

    def set_badges(self, badges):
        if badges == [b.text() for b in self._badges]:
            return
        for b in self._badges:
            self.badge_row.removeWidget(b)
            b.hide()
            b.deleteLater()
        self._badges = [QLabel(text, objectName="Badge") for text in badges]
        for b in self._badges:
            self.badge_row.addWidget(b)
        self._fit_width()

    def set_tracks(self, audio, audio_count, subs, subs_count):
        """audio/subs: short names of the selected tracks ('' when none / subtitles off)."""
        self._track_texts = (f"Audio  ·  {audio}  ▾" if audio else "Audio  ▾", f"Subtitles  ·  {subs or 'Off'}  ▾")
        self.audio_button.setText(self._track_texts[0])
        self.audio_button.setEnabled(audio_count > 1)
        self.audio_button.setToolTip(f"{audio_count} audio track{'s' * (audio_count != 1)}  (A in fullscreen)")
        self.subs_button.setText(self._track_texts[1])
        self.subs_button.setEnabled(subs_count > 0)
        self.subs_button.setToolTip(f"{subs_count} subtitle track{'s' * (subs_count != 1)}  (S in fullscreen)"
                                    if subs_count else "This stream has no subtitles")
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
    """Background get_vod_info / get_series_info calls, newest request first."""

    done = Signal(int, str, str, str)  # source_id, kind, xid, error ('' on success)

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

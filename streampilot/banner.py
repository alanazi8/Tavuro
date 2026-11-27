"""Info banner drawn on top of the video in fullscreen.

mpv renders into a native window that Qt widgets cannot cover, so the banner
is painted with QPainter into an image and handed to mpv as an OSD overlay
(`overlay-add`). Layout units are for a 1920-pixel-wide picture and scale with
the real OSD size. Its buttons (play/pause, next episode, mute, audio, subtitles, exit fullscreen), the
volume slider and the seek bar are hit-tested by the window from the pointer position.
"""
import time

from PySide6.QtCore import QDateTime, QLocale, QObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from .system import UI_FONTS

BANNER_ID, CLOCK_ID = 1, 2
ACCENT = QColor("#3d8bfd")  # replaced by the window when the theme changes
LIVE_RED = QColor("#e5312f")
HIDE_AFTER_MS = 5000
# "Hide instantly" (0): gone this soon after the mouse stops (not at once, which would flicker during tiny pauses),
# but up long enough to read when a key or a channel change brought it up.
MOUSE_GRACE_MS = 500
READ_MS = 1500
REF_WIDTH = 1920
CLOCK_MIN_WIDTH = 1100  # OSD pixels; below this only the banner shows
PAUSE, AUDIO, SUBS, EXIT, SEEK = "pause", "audio", "subs", "exit", "seek"
NEXT, MUTE, VOLUME = "next", "mute", "volume"
# Volume runs 0-200%: the middle of the slider is 100%, beyond it mpv amplifies and the bar turns
# yellow, orange, then red.
VOLUME_MAX = 200
VOLUME_SNAP = 4  # dragging this close to 100% lands on 100%
BOOST_COLORS = (QColor("#ffd84d"), QColor("#ff9a1f"), QColor("#ff3b30"))


def resolution_label(width, height):
    """4K / FHD / HD / SD by picture size. Wide films are cropped in height
    (Foundation streams at 3840x1920), so width counts as well: a frame is
    treated as tall as a 16:9 frame of the same width would be."""
    if not height:
        return ""
    height = max(height, (width or 0) * 9 // 16)
    if height >= 2160:
        return "4K"
    if height >= 1080:
        return "FHD"
    if height >= 720:
        return "HD"
    return "SD"


def fps_label(fps):
    if not fps:
        return ""
    if abs(fps - round(fps)) < 0.01:
        return f"{round(fps)} FPS"
    return f"{fps:.2f}".rstrip("0").rstrip(".") + " FPS"


def audio_label(channels):
    return {1: "MONO", 2: "STEREO", 6: "5.1", 8: "7.1"}.get(channels, f"{channels} CH" if channels else "")


def badges_for(info):
    return [b for b in (resolution_label(info.get("w"), info.get("h")), fps_label(info.get("fps")),
                        audio_label(info.get("channels"))) if b]


def clock_text(ts):
    locale = QLocale.system()
    return locale.toString(QDateTime.fromSecsSinceEpoch(int(ts)).time(), QLocale.ShortFormat)


def time_range(start, stop):
    return f"{clock_text(start)} – {clock_text(stop)}"


def duration_text(seconds):
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _font(px, weight=QFont.Normal):
    f = QFont()
    f.setFamilies(UI_FONTS)
    f.setPixelSize(max(9, int(px)))
    f.setWeight(weight)
    return f


def _initials(name):
    return "".join(w[0] for w in name.split()[:2]).upper() or "?"


def draw_play_pause(p, rect, paused, color):
    """A play triangle (when paused) or two pause bars, centred in rect."""
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    c = rect.center()
    k = min(rect.width(), rect.height()) * 0.2
    if paused:
        p.drawPolygon(QPolygonF([QPointF(c.x() - k * 0.8, c.y() - k * 1.1), QPointF(c.x() - k * 0.8, c.y() + k * 1.1),
                                 QPointF(c.x() + k * 1.2, c.y())]))
    else:
        p.drawRoundedRect(QRectF(c.x() - k * 0.95, c.y() - k, k * 0.65, k * 2), k * 0.15, k * 0.15)
        p.drawRoundedRect(QRectF(c.x() + k * 0.3, c.y() - k, k * 0.65, k * 2), k * 0.15, k * 0.15)


def draw_fullscreen_icon(p, rect, leave, color, k=0.2):
    """Four corner brackets centred in rect: pointing out (enter fullscreen) or in (leave it)."""
    c = rect.center()
    size = min(rect.width(), rect.height())
    half, arm = size * k * 1.15, size * k * 0.75
    pen = QPen(color, max(1.4, size * 0.055))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    for sx in (-1, 1):
        for sy in (-1, 1):
            if leave:  # the corner sits near the middle and the arms reach outwards
                x, y, dx, dy = c.x() + sx * (half - arm), c.y() + sy * (half - arm), sx * arm, sy * arm
            else:
                x, y, dx, dy = c.x() + sx * half, c.y() + sy * half, -sx * arm, -sy * arm
            p.drawPolyline([QPointF(x + dx, y), QPointF(x, y), QPointF(x, y + dy)])


def draw_next_icon(p, rect, color):
    """Skip-to-next: a play triangle followed by a bar, centred in rect."""
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    c = rect.center()
    k = min(rect.width(), rect.height()) * 0.19
    x = c.x() - k * 0.25
    p.drawPolygon(QPolygonF([QPointF(x - k, c.y() - k), QPointF(x - k, c.y() + k), QPointF(x + k * 0.75, c.y())]))
    p.drawRoundedRect(QRectF(x + k * 0.85, c.y() - k, k * 0.42, k * 2), k * 0.12, k * 0.12)


def draw_speaker(p, rect, volume, muted, color):
    """A speaker with 0-3 sound waves for the volume, or a cross when muted."""
    size = min(rect.width(), rect.height())
    c = rect.center()
    u = lambda dx, dy: QPointF(c.x() + dx * size, c.y() + dy * size)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPolygon(QPolygonF([u(-0.40, -0.12), u(-0.24, -0.12), u(-0.04, -0.32), u(-0.04, 0.32),
                             u(-0.24, 0.12), u(-0.40, 0.12)]))
    pen = QPen(color, max(1.3, size * 0.075))
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if muted:
        p.drawLine(u(0.12, -0.13), u(0.38, 0.13))
        p.drawLine(u(0.12, 0.13), u(0.38, -0.13))
        return
    waves = 0 if volume <= 0 else 1 if volume <= 40 else 2 if volume <= 100 else 3
    for i in range(waves):
        r = (0.13 + 0.12 * i) * size
        p.drawArc(QRectF(c.x() - 0.02 * size - r, c.y() - r, 2 * r, 2 * r), -45 * 16, 90 * 16)


def draw_volume_track(p, track, volume, muted, color, knob_r):
    """The 0-200% bar: `color` up to 100% (the middle), then yellow-orange-red up to the knob."""
    mid = track.x() + track.width() / 2
    vx = track.x() + track.width() * min(1.0, max(0.0, volume / VOLUME_MAX))
    boost = QLinearGradient(mid, 0, track.right(), 0)
    for i, c in enumerate(BOOST_COLORS):
        boost.setColorAt(i / (len(BOOST_COLORS) - 1), c)
    radius = track.height() / 2
    clip = QPainterPath()
    clip.addRoundedRect(track, radius, radius)
    p.save()
    p.setClipPath(clip)
    p.setPen(Qt.NoPen)
    faint = QColor(color)
    faint.setAlpha(55)
    p.fillRect(QRectF(track.x(), track.y(), mid - track.x(), track.height()), faint)
    p.setOpacity(0.28)  # the boost half shows its colors faintly even when unused
    p.fillRect(QRectF(mid, track.y(), track.right() - mid, track.height()), boost)
    p.setOpacity(0.45 if muted else 1.0)
    p.fillRect(QRectF(track.x(), track.y(), min(vx, mid) - track.x(), track.height()), color)
    if vx > mid:
        p.fillRect(QRectF(mid, track.y(), vx - mid, track.height()), boost)
    p.restore()
    if knob_r:
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(vx, track.center().y()), knob_r, knob_r)


def volume_color(volume, normal):
    """Text color for a volume figure: normal up to 100%, then the boost colors."""
    return normal if volume <= 100 else BOOST_COLORS[0 if volume < 140 else 1 if volume < 175 else 2]


def snap_volume(value):
    value = max(0, min(VOLUME_MAX, int(round(value))))
    return 100 if abs(value - 100) <= VOLUME_SNAP else value


def render_banner(data, osd_w, osd_h, info, logo):
    """Return (image, hit rects in image coordinates: {"seek"|"pause"|"next"|"mute"|"volume"|"audio"|"subs"|"exit":
    QRect})."""
    s = max(0.5, osd_w / REF_WIDTH)
    height = int(min(osd_h * 0.5, 250 * s))
    img = QImage(osd_w, height, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    hits = {}
    hover = data.get("hover")

    grad = QLinearGradient(0, 0, 0, height)
    grad.setColorAt(0.0, QColor(0, 0, 0, 0))
    grad.setColorAt(0.35, QColor(0, 0, 0, 150))
    grad.setColorAt(1.0, QColor(0, 0, 0, 225))
    p.fillRect(img.rect(), grad)

    pad = int(56 * s)
    live = data["live"]
    box = QRect(pad, int(40 * s), int(150 * s), int(150 * s)) if live else \
        QRect(pad, int(22 * s), int(130 * s), int(195 * s))
    box.moveBottom(height - int(30 * s))
    if logo is not None and not logo.isNull():
        scaled = logo.scaled(box.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap(box.x() + (box.width() - scaled.width()) // 2,
                     box.y() + (box.height() - scaled.height()) // 2, scaled)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 28))
        p.drawRoundedRect(box, 10 * s, 10 * s)
        p.setPen(QColor(255, 255, 255, 200))
        p.setFont(_font(40 * s, QFont.Bold))
        p.drawText(box, Qt.AlignCenter, _initials(data["name"]))

    x = box.right() + int(36 * s)
    right = osd_w - pad
    width = max(10, right - x)
    white, dim = QColor("#ffffff"), QColor(255, 255, 255, 185)
    row1_y = box.top() + int(78 * s)
    row2_y = row1_y + int(42 * s)
    title_rect = QRect(x, box.top() + int(6 * s), width, int(54 * s))
    if not live:
        title_rect.moveTop(box.top() + int(40 * s))
        row1_y = title_rect.bottom() + int(6 * s)
        row2_y = row1_y + int(46 * s)

    small = _font(22 * s)
    small_fm = QFontMetrics(small)
    row_h = int(34 * s)

    # Buttons on the right: [Audio · Arabic] [Subtitles · Off] [⤡ Exit fullscreen]
    pill_font = _font(19 * s, QFont.DemiBold)
    pill_fm = QFontMetrics(pill_font)
    pill_h, pill_gap, pill_pad = int(38 * s), int(12 * s), int(16 * s)
    pills = []
    if data.get("audio"):
        pills.append((AUDIO, f"Audio  ·  {data['audio']}"))
    if data.get("subs"):
        pills.append((SUBS, f"Subtitles  ·  {data['subs']}"))
    pills.append((EXIT, "Exit fullscreen"))
    icon_w = int(30 * s)  # room for the exit pill's corner icon
    pill_w = lambda text, key=None: pill_fm.horizontalAdvance(text) + 2 * pill_pad + (icon_w if key == EXIT else 0)
    pills_w = sum(pill_w(t, k) + pill_gap for k, t in pills)

    # Volume, just left of the buttons: (speaker) ━━━━━━●━━━━ 120%
    show_volume = data.get("volume") is not None
    volume, muted = data.get("volume") or 0, bool(data.get("muted"))
    speaker_w, track_w = int(42 * s), int(200 * s)
    pct_font = _font(19 * s, QFont.DemiBold)
    pct_w = QFontMetrics(pct_font).horizontalAdvance("Muted") + int(8 * s)
    volume_w = speaker_w + int(8 * s) + track_w + int(14 * s) + pct_w + int(10 * s) if show_volume else 0
    pills_w += volume_w  # everything on the buttons' row, right-aligned

    def draw_volume(cy):
        vx = right - pills_w + pill_gap
        speaker = QRectF(vx, cy - speaker_w / 2, speaker_w, speaker_w)
        if hover == MUTE:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 50))
            p.drawEllipse(speaker)
        draw_speaker(p, speaker.adjusted(5 * s, 5 * s, -5 * s, -5 * s), volume, muted, white)
        hits[MUTE] = speaker.toAlignedRect()
        track = QRectF(speaker.right() + 8 * s, cy - 3 * s, track_w, 6 * s)
        draw_volume_track(p, track, volume, muted, white, (11 if hover == VOLUME else 9) * s)
        hits[VOLUME] = QRect(int(track.x()), int(cy - 18 * s), int(track.width()), int(36 * s))
        p.setFont(pct_font)
        p.setPen(dim if muted else volume_color(volume, white))
        p.drawText(QRectF(track.right() + 14 * s, cy - 20 * s, pct_w, 40 * s), Qt.AlignLeft | Qt.AlignVCenter,
                   "Muted" if muted else f"{volume}%")

    def draw_pills(cy):
        if show_volume:
            draw_volume(cy)
        px = right - pills_w + volume_w + pill_gap
        p.setFont(pill_font)
        for key, text in pills:
            w = pill_w(text, key)
            r = QRectF(px, cy - pill_h / 2, w, pill_h)
            p.setPen(QColor(255, 255, 255, 120))
            p.setBrush(QColor(255, 255, 255, 70 if hover == key else 22))
            p.drawRoundedRect(r, pill_h / 2, pill_h / 2)
            if key == EXIT:
                icon = QRectF(r.x() + pill_pad * 0.6, r.y(), icon_w, r.height())
                draw_fullscreen_icon(p, icon, True, white, k=0.26)
                p.setPen(white)
                p.drawText(r.adjusted(icon_w, 0, 0, 0), Qt.AlignCenter, text)
            else:
                p.setPen(white)
                p.drawText(r, Qt.AlignCenter, text)
            hits[key] = r.toAlignedRect()
            px += w + pill_gap

    title_font = _font(34 * s, QFont.DemiBold)
    p.setFont(title_font)
    p.setPen(white)
    title_w = width - (pills_w if live else 0)  # live: the pills sit beside the next-up row, not the title

    def draw_round_button(bx, cy, key, draw_icon, enabled=True):
        button = QRectF(bx, cy - 24 * s, 48 * s, 48 * s)
        p.setOpacity(1.0 if enabled else 0.35)
        p.setPen(QColor(255, 255, 255, 120))
        p.setBrush(QColor(255, 255, 255, 70 if hover == key and enabled else 22))
        p.drawEllipse(button)
        draw_icon(button)
        p.setOpacity(1.0)
        if enabled:
            hits[key] = button.toAlignedRect()
        return int(button.right() + 20 * s)

    def draw_pause_button(cy):
        """The round play/pause button at the start of the second row (movies and live alike), followed by
        the next-episode button for series."""
        bx = draw_round_button(x, cy, PAUSE, lambda r: draw_play_pause(p, r, data.get("paused"), white))
        if data.get("has_next") is not None:
            bx = draw_round_button(bx - int(8 * s), cy, NEXT, lambda r: draw_next_icon(p, r, white),
                                   bool(data["has_next"]))
        return bx

    p.drawText(title_rect, Qt.AlignLeft | Qt.AlignVCenter,
               QFontMetrics(title_font).elidedText(data["title"], Qt.ElideRight, max(10, title_w)))

    if data.get("paused"):  # ❚❚ PAUSED above the title, the bars drawn like the button's
        label = QRect(x, title_rect.top() - int(36 * s), width, int(30 * s))
        icon = 46 * s
        draw_play_pause(p, QRectF(x - icon * 0.3, label.center().y() - icon / 2, icon, icon), False, white)
        p.setFont(_font(20 * s, QFont.DemiBold))
        p.setPen(white)
        p.drawText(label.adjusted(int(icon * 0.62), 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, "PAUSED")

    badges = badges_for(info)
    badge_font = _font(17 * s, QFont.DemiBold)
    badge_fm = QFontMetrics(badge_font)
    badge_pad, badge_gap = int(10 * s), int(10 * s)
    badges_w = sum(badge_fm.horizontalAdvance(b) + 2 * badge_pad + badge_gap for b in badges)

    def draw_badges(bx, cy, limit):
        p.setFont(badge_font)
        bh = int(30 * s)
        for b in badges:
            bw = badge_fm.horizontalAdvance(b) + 2 * badge_pad
            if bx + bw > limit:
                break
            r = QRectF(bx, cy - bh / 2, bw, bh)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 230))
            p.drawRoundedRect(r, 5 * s, 5 * s)
            p.setPen(QColor("#111318"))
            p.drawText(r, Qt.AlignCenter, b)
            bx += bw + badge_gap

    cy = row1_y + row_h // 2
    if live:
        cx = x
        p.setFont(small)
        now = time.time()
        if data.get("now"):
            start, stop = data["now"]
            text = time_range(start, stop)
            p.setPen(dim)
            p.drawText(QRect(cx, row1_y, width, row_h), Qt.AlignLeft | Qt.AlignVCenter, text)
            cx += small_fm.horizontalAdvance(text) + int(22 * s)
            bar = QRectF(cx, cy - 2.5 * s, 90 * s, 5 * s)
            frac = min(1.0, max(0.0, (now - start) / max(1, stop - start)))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 70))
            p.drawRoundedRect(bar, 2.5 * s, 2.5 * s)
            p.setBrush(white)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * frac, bar.height()), 2.5 * s, 2.5 * s)
            cx = int(bar.right() + 18 * s)
            left = f"{max(0, round((stop - now) / 60))} min"
            p.setPen(dim)
            p.setFont(small)
            p.drawText(QRect(cx, row1_y, width, row_h), Qt.AlignLeft | Qt.AlignVCenter, left)
            cx += small_fm.horizontalAdvance(left) + int(36 * s)
        name_font = _font(25 * s, QFont.DemiBold)
        name_fm = QFontMetrics(name_font)
        label = f"{data['number']}   {data['name']}" if data.get("number") else data["name"]
        avail = max(0, right - cx - badges_w - int(20 * s))
        label = name_fm.elidedText(label, Qt.ElideRight, avail)
        p.setFont(name_font)
        p.setPen(white)
        p.drawText(QRect(cx, row1_y, avail + 2, row_h), Qt.AlignLeft | Qt.AlignVCenter, label)
        draw_badges(cx + name_fm.horizontalAdvance(label) + int(28 * s), cy, right)

        nx = draw_pause_button(row2_y + row_h / 2)
        p.setFont(small)
        nxt = data.get("next")
        next_right = right - pills_w - int(16 * s)
        if nxt:
            start, stop, title = nxt
            text = time_range(start, stop)
            p.setPen(dim)
            p.drawText(QRect(nx, row2_y, width, row_h), Qt.AlignLeft | Qt.AlignVCenter, text)
            tx = nx + small_fm.horizontalAdvance(text) + int(22 * s)
            p.setPen(white)
            p.drawText(QRect(tx, row2_y, max(0, next_right - tx), row_h), Qt.AlignLeft | Qt.AlignVCenter,
                       small_fm.elidedText(title or "No information", Qt.ElideRight, max(0, next_right - tx)))
        draw_pills(row2_y + row_h / 2)
    else:
        sub = data.get("subtitle") or ""
        limit = right - pills_w - int(16 * s)
        avail = max(0, limit - x - badges_w - int(24 * s))
        sub = small_fm.elidedText(sub, Qt.ElideRight, avail)
        p.setFont(small)
        p.setPen(dim)
        p.drawText(QRect(x, row1_y, avail + 2, row_h), Qt.AlignLeft | Qt.AlignVCenter, sub)
        draw_badges(x + (small_fm.horizontalAdvance(sub) + int(24 * s) if sub else 0), cy, limit)
        draw_pills(cy)

        # Progress row: (play/pause) 0:12:34 ━━━━━●──────── 1:20:00 (total length, like the windowed player)
        bx = draw_pause_button(row2_y + row_h / 2)

        pos, dur = data.get("position") or 0, data.get("duration") or 0
        elapsed = duration_text(pos)
        total = duration_text(dur) if dur else "--:--"
        p.setFont(small)
        ew = small_fm.horizontalAdvance("0:00:00") + int(16 * s)
        p.setPen(white)
        p.drawText(QRect(bx, row2_y, ew, row_h), Qt.AlignLeft | Qt.AlignVCenter, elapsed)
        p.setPen(dim)
        p.drawText(QRect(right - ew, row2_y, ew, row_h), Qt.AlignRight | Qt.AlignVCenter, total)
        run = data.get("seek_run")
        if run is not None and abs(run) >= 0.5:
            # How far the skips so far have moved: [+1:20], or [−0:30] going back. Drawn under the elapsed time,
            # so the bar doesn't move while the keys are held.
            text = f"[{'+' if run > 0 else '−'}{duration_text(abs(run))}]"
            p.setPen(white)
            p.drawText(QRect(bx, row2_y + row_h - int(8 * s), int(300 * s), small_fm.height()),
                       Qt.AlignLeft | Qt.AlignTop, text)
        bar = QRectF(bx + ew, row2_y + row_h / 2 - 3 * s, max(10, right - bx - 2 * ew), 6 * s)
        frac = min(1.0, max(0.0, pos / dur)) if dur else 0.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 70))
        p.drawRoundedRect(bar, 3 * s, 3 * s)
        p.setBrush(ACCENT)
        p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * frac, bar.height()), 3 * s, 3 * s)
        p.setBrush(white)
        knob = (11 if hover == SEEK else 9) * s
        p.drawEllipse(QRectF(bar.x() + bar.width() * frac - knob, bar.center().y() - knob, 2 * knob, 2 * knob))
        # Generous hit area so the thin bar is easy to click.
        hits[SEEK] = QRect(int(bar.x()), int(bar.y() - 14 * s), int(bar.width()), int(bar.height() + 28 * s))
    p.end()
    return img, hits


def render_clock(osd_w, live, ends_at=None):
    s = max(0.5, osd_w / REF_WIDTH)
    w, h = int(620 * s), int(130 * s)
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    margin = int(48 * s)
    now = QDateTime.currentDateTime()
    locale = QLocale.system()
    text = f"{locale.toString(now, 'ddd, MMM d')}, {locale.toString(now.time(), QLocale.ShortFormat)}"
    font = _font(40 * s, QFont.DemiBold)
    rect = QRect(0, int(26 * s), w - margin, int(56 * s))
    path = QPainterPath()
    fm = QFontMetrics(font)
    tx = rect.right() - fm.horizontalAdvance(text)
    path.addText(tx, rect.top() + fm.ascent() + (rect.height() - fm.height()) / 2, font, text)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 110))
    p.drawPath(path.translated(2 * s, 2 * s))  # soft shadow keeps it readable on bright video
    p.setBrush(QColor("#ffffff"))
    p.drawPath(path)

    tag_font = _font(17 * s, QFont.Bold)
    tag_fm = QFontMetrics(tag_font)
    p.setFont(tag_font)
    if live:
        tw = tag_fm.horizontalAdvance("LIVE") + int(18 * s)
        tag = QRectF(rect.right() - tw, rect.bottom() + 8 * s, tw, 28 * s)
        p.setBrush(LIVE_RED)
        p.drawRoundedRect(tag, 5 * s, 5 * s)
        p.setPen(QColor("#ffffff"))
        p.drawText(tag, Qt.AlignCenter, "LIVE")
    elif ends_at:
        label = f"Ends at {clock_text(ends_at)}"
        p.setPen(QColor(0, 0, 0, 120))
        r = QRect(0, int(rect.bottom() + 8 * s), w - margin, int(28 * s))
        p.drawText(r.translated(int(2 * s), int(2 * s)), Qt.AlignRight | Qt.AlignVCenter, label)
        p.setPen(QColor(255, 255, 255, 220))
        p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, label)
    p.end()
    return img


class Banner(QObject):
    """Shows, refreshes and auto-hides the banner and clock overlays on a VideoView.

    `content` is a callable returning the banner data dict (or None), so every
    repaint shows fresh guide/position data. Nothing is drawn while `enabled` is
    False: the windowed player has its own controls under the video.
    """

    def __init__(self, video, images, content, parent=None):
        super().__init__(parent)
        self.video, self.images, self.content = video, images, content
        self.visible = False
        self.enabled = False
        self.show_clock = True
        self.hover = None
        self.hits = {}
        self._top = 0
        self.keep_up = lambda: False  # the window says when not to hide yet: dragging, a menu open, pointer on it
        self._hide_timer = QTimer(self, singleShot=True, interval=HIDE_AFTER_MS, timeout=self.hide)
        self._tick = QTimer(self, interval=1000, timeout=self.render)
        video.osdResized.connect(self._repaint_if_visible)
        video.streamInfo.connect(self._repaint_if_visible)
        video.tracksChanged.connect(self._repaint_if_visible)

    hide_after_ms = HIDE_AFTER_MS  # the viewer's setting; 0 = hide as soon as the mouse stops

    def _delay(self, by_mouse):
        if self.hide_after_ms:
            return self.hide_after_ms
        return MOUSE_GRACE_MS if by_mouse else READ_MS

    def set_enabled(self, on):
        self.enabled = on
        if not on:
            self.clear()

    def show(self, timeout=None):
        if not self.enabled:
            return
        self.visible = True
        self._hide_timer.start(timeout or self._delay(by_mouse=False))
        self._tick.start()
        self.render()

    def poke(self):
        """Mouse movement: show if hidden, otherwise just keep it up."""
        if not self.visible:
            self.show()
        self._hide_timer.start(self._delay(by_mouse=True))

    def hide(self):
        data = self.content() if self.visible else None
        if data and (data.get("paused") or self.keep_up()):
            # Up while paused, and while the viewer is using it: try again shortly.
            self._hide_timer.start(max(MOUSE_GRACE_MS, min(self._delay(by_mouse=True), 1000)))
            return
        self.clear()

    def toggle(self):
        if self.visible:
            self.clear()  # an explicit toggle hides even while paused
        else:
            self.show()

    def clear(self):
        self.visible = False
        self.hits = {}
        self.hover = None
        self._tick.stop()
        self._hide_timer.stop()
        self.video.remove_overlay(BANNER_ID)
        self.video.remove_overlay(CLOCK_ID)
        self.video.lift_subtitles(0)

    def hit_at(self, x, y):
        """Name of the button or bar under OSD pixel (x, y), or None."""
        if not self.visible:
            return None
        return next((key for key, r in self.hits.items() if r.translated(0, self._top).contains(x, y)), None)

    def covers(self, x, y):
        """Whether OSD pixel (x, y) is on the banner, button or not."""
        return self.visible and y >= self._top

    def set_hover(self, x, y):
        key = self.hit_at(x, y)
        if key != self.hover:
            self.hover = key
            self.render()

    def seek_fraction(self, x, y):
        """Fraction of the seek bar under OSD pixel (x, y), or None when outside it."""
        if self.hit_at(x, y) != SEEK:
            return None
        return self.fraction_at_x(x)

    def fraction_at_x(self, x):
        """While dragging: the bar fraction for OSD x, wherever the pointer is vertically."""
        r = self.hits.get(SEEK)
        if r is None:
            return None
        return min(1.0, max(0.0, (x - r.left()) / max(1, r.width())))

    def volume_at_x(self, x):
        """While dragging the volume: the volume for OSD x, wherever the pointer is vertically."""
        r = self.hits.get(VOLUME)
        if r is None:
            return None
        return snap_volume((x - r.left()) / max(1, r.width()) * VOLUME_MAX)

    def button_rect(self, key):
        """A button's rect in OSD pixels (for placing its menu), or None."""
        r = self.hits.get(key)
        return r.translated(0, self._top) if r is not None else None

    def _repaint_if_visible(self, *_):
        if self.visible:
            self.render()

    def render(self):
        if not self.visible or not self.enabled:
            return
        data = self.content()
        if not data:
            self.hide()
            return
        w, h = self.video.osd_size()
        if w < 50 or h < 50:
            return
        data["hover"] = self.hover
        logo = self.images.get(data.get("logo") or "")
        img, self.hits = render_banner(data, w, h, self.video.stream_info, logo)
        self._top = h - img.height()
        self.video.set_overlay(BANNER_ID, img, 0, self._top)
        self.video.lift_subtitles(img.height() / h * 0.8)  # the banner's top fifth is a transparent fade
        if self.show_clock and w >= CLOCK_MIN_WIDTH:
            clock = render_clock(w, data["live"], data.get("ends_at"))
            self.video.set_overlay(CLOCK_ID, clock, w - clock.width(), 0)
        else:
            self.video.remove_overlay(CLOCK_ID)

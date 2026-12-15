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

from .system import DISPLAY_FONTS, NUMBER_FONTS, UI_FONTS

BANNER_ID, CLOCK_ID, BUFFER_ID = 1, 2, 3
ACCENT = QColor("#f2a93b")  # replaced by the window when the theme changes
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


def _font(px, weight=QFont.Normal, families=None):
    from .fonts import make  # (fonts and common import from this module's neighbours; kept local)
    f = make(families or UI_FONTS, weight)
    f.setPixelSize(max(9, int(px)))
    return f


def _label_font(px):
    """Small capitals in the DIN face: the channel line, NEXT, PAUSED."""
    f = _font(px, QFont.DemiBold, NUMBER_FONTS)
    f.setCapitalization(QFont.AllUppercase)
    f.setLetterSpacing(QFont.AbsoluteSpacing, px * 0.13)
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
    QRect}).

    Live:    [logo]   9   ATLAS SPORTS 1   UHD  4K  50 FPS  5.1
                      Tennis Masters Final
                      6:45 PM ━━━━━━━━━━━━━━━━━━━━━━━──────────── 8:45 PM    54 min left
                      (❚❚)  NEXT  8:45 PM  Golf Open: Round 3      (🔊)━━━●━━ 100%  [Audio] [Subtitles] [Exit]
    Movies:  [poster] 2025   4K  24 FPS  5.1
                      North of Nowhere
                      40:10 ━━━━━━━━━━━━━━━━●──────────────────────────────── 1:45:00
                      (❚❚) (▶|)                                    (🔊)━━━●━━ 100%  [Audio] [Subtitles] [Exit]
    """
    s = max(0.5, osd_w / REF_WIDTH)
    height = int(min(osd_h * 0.56, 300 * s))
    img = QImage(osd_w, height, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    hits = {}
    hover = data.get("hover")
    live = data["live"]
    white, dim, faint = QColor("#ffffff"), QColor(255, 255, 255, 190), QColor(255, 255, 255, 135)

    grad = QLinearGradient(0, 0, 0, height)
    grad.setColorAt(0.0, QColor(8, 8, 10, 0))
    grad.setColorAt(0.32, QColor(8, 8, 10, 150))
    grad.setColorAt(1.0, QColor(8, 8, 10, 238))
    p.fillRect(img.rect(), grad)

    pad = int(64 * s)
    bottom = height - int(36 * s)
    controls_cy = bottom - 26 * s
    progress_cy = controls_cy - 62 * s
    title_rect = QRect(0, int(progress_cy - 26 * s - 58 * s), 0, int(58 * s))
    label_rect = QRect(0, title_rect.top() - int(34 * s), 0, int(30 * s))

    # The logo on its plate (live), or the poster (movies, episodes, catch-up).
    if live:
        box = QRectF(pad, 0, 224 * s, 140 * s)
    else:
        box = QRectF(pad, 0, 140 * s, 210 * s)
    box.moveBottom(bottom)
    radius = 14 * s
    clip = QPainterPath()
    clip.addRoundedRect(box, radius, radius)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(22, 22, 25, 235))
    p.drawRoundedRect(box, radius, radius)
    if logo is not None and not logo.isNull():
        p.save()
        p.setClipPath(clip)
        inner = box.adjusted(18 * s, 14 * s, -18 * s, -14 * s) if live else box
        scaled = logo.scaled(inner.size().toSize(), Qt.KeepAspectRatio if live else Qt.KeepAspectRatioByExpanding,
                             Qt.SmoothTransformation)
        p.drawPixmap(int(inner.center().x() - scaled.width() / 2), int(inner.center().y() - scaled.height() / 2),
                     scaled)
        p.restore()
    else:
        p.setPen(QColor(255, 255, 255, 200))
        p.setFont(_font(40 * s, QFont.Bold, NUMBER_FONTS))
        p.drawText(box, Qt.AlignCenter, _initials(data["name"]))
    p.setPen(QPen(QColor(255, 255, 255, 34), max(1.0, 1.2 * s)))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)

    x = int(box.right() + 40 * s)
    right = osd_w - pad
    width = max(10, right - x)
    for r in (title_rect, label_rect):
        r.setLeft(x)
        r.setRight(right)

    num = _font(23 * s, QFont.Normal, NUMBER_FONTS)
    num_bold = _font(23 * s, QFont.DemiBold, NUMBER_FONTS)
    num_fm = QFontMetrics(num)
    body = _font(22 * s)
    body_fm = QFontMetrics(body)
    label = _label_font(18 * s)
    label_fm = QFontMetrics(label)

    # The first line: the channel (or the year / episode), then the stream's badges, outlined.
    lx = x
    if data.get("paused"):
        text = "Paused"
        tw = label_fm.horizontalAdvance(text.upper()) + int(22 * s)
        tag = QRectF(lx, label_rect.center().y() - 15 * s, tw, 30 * s)
        p.setPen(Qt.NoPen)
        p.setBrush(ACCENT)
        p.drawRoundedRect(tag, 6 * s, 6 * s)
        p.setFont(label)
        p.setPen(QColor("#121212"))
        p.drawText(tag, Qt.AlignCenter, text)
        lx = int(tag.right() + 18 * s)
    from .common import name_and_tags  # (common imports this module)
    tags = ()
    if live:
        name, tags = name_and_tags(data["name"])  # the provider's own tags (ᵁᴴᴰ): part of the channel's name
        line = f"{data['number']}     {name}" if data.get("number") else name
    else:
        line = data.get("subtitle") or ""
    # What the player measured (FHD, 30 FPS, STEREO) is a different kind of fact from what the provider wrote in
    # the name (VIP, UHD, 3840P), so it looks different and sits apart: solid chips at the right end of the row.
    # The provider's tags stay with the name, as quiet text.
    facts = badges_for(info)
    chip_font = _font(17 * s, QFont.Bold, NUMBER_FONTS)
    chip_fm = QFontMetrics(chip_font)
    chip_pad, chip_gap, chip_h = 12 * s, 8 * s, 30 * s
    chips_w = sum(chip_fm.horizontalAdvance(b) + 2 * chip_pad for b in facts) + chip_gap * max(0, len(facts) - 1)
    cx = right - chips_w
    p.setFont(chip_font)
    for b in facts:
        cw = chip_fm.horizontalAdvance(b) + 2 * chip_pad
        r = QRectF(cx, label_rect.center().y() - chip_h / 2, cw, chip_h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 225))
        p.drawRoundedRect(r, 6 * s, 6 * s)
        p.setPen(QColor("#141414"))
        p.drawText(r, Qt.AlignCenter, b)
        cx += cw + chip_gap
    room = max(0, right - lx - (chips_w + 40 * s if facts else 0))
    tag_text = "  ·  ".join(t.upper() for t in tags)
    tag_font = _label_font(15 * s)
    tag_fm = QFontMetrics(tag_font)
    tag_w = tag_fm.horizontalAdvance(tag_text) + int(20 * s) if tag_text else 0
    p.setFont(label)
    p.setPen(dim)
    line = label_fm.elidedText(line.upper(), Qt.ElideRight, max(0, room - tag_w))
    p.drawText(QRect(lx, label_rect.top(), room, label_rect.height()), Qt.AlignLeft | Qt.AlignVCenter, line)
    if tag_text and room - label_fm.horizontalAdvance(line) >= tag_w:
        p.setFont(tag_font)
        p.setPen(faint)
        p.drawText(QRect(int(lx + label_fm.horizontalAdvance(line) + 20 * s), label_rect.top(), tag_w,
                         label_rect.height()), Qt.AlignLeft | Qt.AlignVCenter, tag_text)

    title_font = _font(46 * s, QFont.DemiBold, DISPLAY_FONTS)
    p.setFont(title_font)
    p.setPen(white)
    p.drawText(title_rect, Qt.AlignLeft | Qt.AlignVCenter,
               QFontMetrics(title_font).elidedText(data["title"], Qt.ElideRight, width))

    # The progress line: how far into the programme, or where you are in the film.
    p.setFont(num)
    if live:
        if data.get("now"):
            start, stop = data["now"]
            now = time.time()
            a, b = clock_text(start), clock_text(stop)
            left = f"{max(0, round((stop - now) / 60))} min left"
            aw, bw, lw = num_fm.horizontalAdvance(a), num_fm.horizontalAdvance(b), num_fm.horizontalAdvance(left)
            row = QRect(x, int(progress_cy - 18 * s), width, int(36 * s))
            p.setPen(white)
            p.drawText(row, Qt.AlignLeft | Qt.AlignVCenter, a)
            bar = QRectF(x + aw + 18 * s, progress_cy - 3 * s, max(10, width - aw - bw - lw - 18 * s * 3 - 30 * s),
                         6 * s)
            frac = min(1.0, max(0.0, (now - start) / max(1, stop - start)))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 60))
            p.drawRoundedRect(bar, 3 * s, 3 * s)
            p.setBrush(ACCENT)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(6 * s, bar.width() * frac), bar.height()), 3 * s, 3 * s)
            p.setPen(white)
            p.drawText(QRect(int(bar.right() + 18 * s), row.y(), bw + 4, row.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       b)
            p.setPen(faint)
            p.drawText(QRect(right - lw, row.y(), lw, row.height()), Qt.AlignRight | Qt.AlignVCenter, left)
    else:
        pos, dur = data.get("position") or 0, data.get("duration") or 0
        elapsed = duration_text(pos)
        total = duration_text(dur) if dur else "--:--"
        ew = num_fm.horizontalAdvance("0:00:00") + int(14 * s)
        row = QRect(x, int(progress_cy - 18 * s), width, int(36 * s))
        p.setFont(num_bold)
        p.setPen(white)
        p.drawText(QRect(x, row.y(), ew, row.height()), Qt.AlignLeft | Qt.AlignVCenter, elapsed)
        p.setFont(num)
        p.setPen(faint)
        p.drawText(QRect(right - ew, row.y(), ew, row.height()), Qt.AlignRight | Qt.AlignVCenter, total)
        bar = QRectF(x + ew, progress_cy - 3 * s, max(10, width - 2 * ew), 6 * s)
        frac = min(1.0, max(0.0, pos / dur)) if dur else 0.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 60))
        p.drawRoundedRect(bar, 3 * s, 3 * s)
        p.setBrush(ACCENT)
        p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * frac, bar.height()), 3 * s, 3 * s)
        head = bar.x() + bar.width() * frac
        run = data.get("seek_run")
        if run is not None and abs(run) >= 0.5:
            # While ← → skip, the knob becomes how far the skips have moved, at the playhead where the eye is:
            # [+1:20], or [−0:30] going back. It stays on the bar's own row, clear of the title.
            text = f"{'+' if run > 0 else '−'}{duration_text(abs(run))}"
            p.setFont(num_bold)
            tw, th = QFontMetrics(num_bold).horizontalAdvance(text) + 26 * s, 34 * s
            left = min(max(head - tw / 2, bar.left() - 6 * s), bar.right() - tw + 6 * s)
            pill = QRectF(left, bar.center().y() - th / 2, tw, th)
            p.setBrush(QColor(0, 0, 0, 110))
            p.drawRoundedRect(pill.translated(0, 2 * s), th / 2, th / 2)
            p.setBrush(ACCENT)
            p.drawRoundedRect(pill, th / 2, th / 2)
            p.setPen(QColor("#121212") if QColor(ACCENT).lightnessF() > 0.5 else white)
            p.drawText(pill, Qt.AlignCenter, text)
        else:
            p.setBrush(white)
            knob = (12 if hover == SEEK else 9) * s
            p.drawEllipse(QRectF(head - knob, bar.center().y() - knob, 2 * knob, 2 * knob))
        # Generous hit area so the thin bar is easy to click.
        hits[SEEK] = QRect(int(bar.x()), int(bar.y() - 16 * s), int(bar.width()), int(bar.height() + 32 * s))

    # The controls row: play / pause (and next) on the left, volume and the track buttons on the right.
    def round_button(bx, key, draw_icon, enabled=True, filled=False):
        size = 54 * s if filled else 48 * s
        button = QRectF(bx, controls_cy - size / 2, size, size)
        p.setOpacity(1.0 if enabled else 0.35)
        p.setPen(Qt.NoPen)
        if filled:
            p.setBrush(QColor(255, 255, 255, 255 if hover == key else 236))
        else:
            p.setBrush(QColor(255, 255, 255, 64 if hover == key and enabled else 26))
        p.drawEllipse(button)
        draw_icon(button, QColor("#121212") if filled else white)
        p.setOpacity(1.0)
        if enabled:
            hits[key] = button.toAlignedRect()
        return int(button.right() + 14 * s)

    cx = round_button(x, PAUSE, lambda r, ink: draw_play_pause(p, r, data.get("paused"), ink), filled=True)
    if data.get("has_next") is not None:
        cx = round_button(cx, NEXT, lambda r, ink: draw_next_icon(p, r, ink), bool(data["has_next"]))

    pill_font = _font(19 * s, QFont.DemiBold)
    pill_fm = QFontMetrics(pill_font)
    pill_h, pill_gap, pill_pad = int(42 * s), int(10 * s), int(18 * s)
    pills = []
    if data.get("audio"):
        pills.append((AUDIO, f"Audio   {data['audio']}"))
    if data.get("subs"):
        pills.append((SUBS, f"Subtitles   {data['subs']}"))
    pills.append((EXIT, "Exit fullscreen"))
    icon_w = int(30 * s)  # room for the exit pill's corner icon
    pill_w = lambda text, key=None: pill_fm.horizontalAdvance(text) + 2 * pill_pad + (icon_w if key == EXIT else 0)
    px = right - sum(pill_w(t, k) for k, t in pills) - pill_gap * (len(pills) - 1)

    show_volume = data.get("volume") is not None
    volume, muted = data.get("volume") or 0, bool(data.get("muted"))
    if show_volume:
        speaker_w, track_w = int(44 * s), int(190 * s)
        pct_font = _font(19 * s, QFont.DemiBold, NUMBER_FONTS)
        pct_w = QFontMetrics(pct_font).horizontalAdvance("Muted") + int(6 * s)
        vx = px - int(34 * s) - pct_w - int(12 * s) - track_w - int(8 * s) - speaker_w
        speaker = QRectF(vx, controls_cy - speaker_w / 2, speaker_w, speaker_w)
        if hover == MUTE:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 50))
            p.drawEllipse(speaker)
        draw_speaker(p, speaker.adjusted(6 * s, 6 * s, -6 * s, -6 * s), volume, muted, white)
        hits[MUTE] = speaker.toAlignedRect()
        track = QRectF(speaker.right() + 8 * s, controls_cy - 3 * s, track_w, 6 * s)
        draw_volume_track(p, track, volume, muted, white, (11 if hover == VOLUME else 8) * s)
        hits[VOLUME] = QRect(int(track.x()), int(controls_cy - 18 * s), int(track.width()), int(36 * s))
        p.setFont(pct_font)
        p.setPen(dim if muted else volume_color(volume, white))
        p.drawText(QRectF(track.right() + 12 * s, controls_cy - 20 * s, pct_w, 40 * s), Qt.AlignLeft | Qt.AlignVCenter,
                   "Muted" if muted else f"{volume}%")
        limit = vx - int(30 * s)
    else:
        limit = px - int(30 * s)

    p.setFont(pill_font)
    for key, text in pills:
        w = pill_w(text, key)
        r = QRectF(px, controls_cy - pill_h / 2, w, pill_h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 70 if hover == key else 30))
        p.drawRoundedRect(r, pill_h / 2, pill_h / 2)
        p.setPen(white)
        if key == EXIT:
            icon = QRectF(r.x() + pill_pad * 0.6, r.y(), icon_w, r.height())
            draw_fullscreen_icon(p, icon, True, white, k=0.26)
            p.drawText(r.adjusted(icon_w, 0, 0, 0), Qt.AlignCenter, text)
        else:
            p.drawText(r, Qt.AlignCenter, text)
        hits[key] = r.toAlignedRect()
        px += w + pill_gap

    # Live: what's on next, between the buttons and the volume.
    nxt = data.get("next") if live else None
    if nxt:
        start, stop, title = nxt
        nx = cx + int(18 * s)
        p.setFont(_label_font(16 * s))
        p.setPen(faint)
        tag = "Next"
        p.drawText(QRect(nx, int(controls_cy - 18 * s), width, int(36 * s)), Qt.AlignLeft | Qt.AlignVCenter, tag)
        nx += QFontMetrics(_label_font(16 * s)).horizontalAdvance(tag.upper()) + int(16 * s)
        when = clock_text(start)
        p.setFont(num)
        p.setPen(dim)
        p.drawText(QRect(nx, int(controls_cy - 18 * s), width, int(36 * s)), Qt.AlignLeft | Qt.AlignVCenter, when)
        nx += num_fm.horizontalAdvance(when) + int(14 * s)
        p.setFont(body)
        p.setPen(white)
        room = max(0, limit - nx)
        p.drawText(QRect(nx, int(controls_cy - 18 * s), room, int(36 * s)), Qt.AlignLeft | Qt.AlignVCenter,
                   body_fm.elidedText(title or "No information", Qt.ElideRight, room))
    p.end()
    return img, hits


def render_buffering(osd_w, osd_h, have, need, live_buffer=False):
    """The card in the middle of the picture while the stream fills its buffer: a ring filling up in the accent,
    "Buffering", and how far along: 3 of 5 s. So a wait for the buffer doesn't look like a broken stream."""
    s = max(0.62, min(osd_w / 1920, osd_h / 1080))
    title_font = _font(30 * s, QFont.DemiBold, DISPLAY_FONTS)
    sub_font = _font(19 * s, QFont.Normal, NUMBER_FONTS)
    have = max(0.0, min(have, need))
    sub = f"{have:.0f} of {need:.0f} s" + ("  ·  Live TV buffer" if live_buffer else "")
    ring, pad, gap = 54 * s, 24 * s, 20 * s
    text_w = max(QFontMetrics(title_font).horizontalAdvance("Buffering"), QFontMetrics(sub_font).horizontalAdvance(sub))
    w, h = int(pad + ring + gap + text_w + pad + 6 * s), int(ring + 2 * pad)
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(12, 12, 12, 205))
    p.drawRoundedRect(QRectF(0, 0, w, h), 18 * s, 18 * s)
    r = QRectF(pad, pad, ring, ring).adjusted(3 * s, 3 * s, -3 * s, -3 * s)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 50), 6 * s))
    p.drawEllipse(r)
    p.setPen(QPen(ACCENT, 6 * s, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(r, 90 * 16, -int(360 * 16 * (have / need if need else 0)) or -16)
    x = pad + ring + gap
    p.setPen(QColor("#ffffff"))
    p.setFont(title_font)
    p.drawText(QRectF(x, pad - 2 * s, text_w + 6 * s, ring * 0.58), Qt.AlignLeft | Qt.AlignVCenter, "Buffering")
    p.setPen(QColor(255, 255, 255, 175))
    p.setFont(sub_font)
    p.drawText(QRectF(x, pad + ring * 0.56, text_w + 6 * s, ring * 0.44), Qt.AlignLeft | Qt.AlignVCenter, sub)
    p.end()
    return img


def render_clock(osd_w, live, ends_at=None):
    """Top right: the time, large, with the date above it; under it LIVE, or when the film ends."""
    s = max(0.5, osd_w / REF_WIDTH)
    w, h = int(520 * s), int(170 * s)
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    margin = int(56 * s)
    right = w - margin
    now = QDateTime.currentDateTime()
    locale = QLocale.system()

    def shadowed(text, font, top, color):
        fm = QFontMetrics(font)
        path = QPainterPath()
        path.addText(right - fm.horizontalAdvance(text), top + fm.ascent(), font, text)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawPath(path.translated(0, 2 * s))  # a soft shadow keeps it readable on bright video
        p.setBrush(color)
        p.drawPath(path)
        return top + fm.height()

    date_font = _label_font(17 * s)
    y = shadowed(locale.toString(now, "ddd d MMM").upper(), date_font, int(34 * s), QColor(255, 255, 255, 215))
    time_font = _font(52 * s, QFont.DemiBold, NUMBER_FONTS)
    y = shadowed(locale.toString(now.time(), QLocale.ShortFormat), time_font, y - int(2 * s), QColor("#ffffff"))
    if live:
        tag_font = _label_font(15 * s)
        tw = QFontMetrics(tag_font).horizontalAdvance("LIVE") + int(36 * s)
        tag = QRectF(right - tw, y + 6 * s, tw, 30 * s)
        p.setPen(Qt.NoPen)
        p.setBrush(LIVE_RED)
        p.drawRoundedRect(tag, 6 * s, 6 * s)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(tag.x() + 14 * s, tag.center().y()), 4 * s, 4 * s)
        p.setFont(tag_font)
        p.setPen(QColor("#ffffff"))
        p.drawText(tag.adjusted(20 * s, 0, 0, 0), Qt.AlignCenter, "LIVE")
    elif ends_at:
        shadowed(f"Ends at {clock_text(ends_at)}", _font(20 * s, QFont.DemiBold), y + int(6 * s),
                 QColor(255, 255, 255, 220))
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

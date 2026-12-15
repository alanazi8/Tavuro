"""The app's icons: simple line drawings on a 24-unit grid, painted in the theme's colors.

Drawn rather than taken from a font, so they look the same on every PC (emoji and symbol fonts vary between
Windows versions) and stay crisp at any text size.
"""
import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from .common import THEME

SCALE = 4  # drawn at 4x and scaled down
_cache = {}
_pixmaps = {}  # pixmap(): drawn icons by (name, size, colour, canvas, offset)


def _star(cx, cy, outer, inner):
    points = []
    for i in range(10):
        r = outer if i % 2 == 0 else inner
        a = math.radians(-90 + i * 36)
        points.append(QPointF(cx + r * math.cos(a), cy + r * math.sin(a)))
    return QPolygonF(points)


def _arc_arrow(p, rect, start, span, head=4.2):
    """An arc (Qt angles: degrees, counter-clockwise from 3 o'clock) with an arrowhead where it ends."""
    path = QPainterPath()
    path.arcMoveTo(rect, start)
    path.arcTo(rect, start, span)
    p.drawPath(path)
    end = math.radians(start + span)
    c, r = rect.center(), rect.width() / 2
    tip = QPointF(c.x() + r * math.cos(end), c.y() - r * math.sin(end))
    sign = 1 if span > 0 else -1
    direction = math.atan2(-math.cos(end) * sign, -math.sin(end) * sign)  # travel direction on screen
    for side in (-1, 1):
        a = direction + math.pi + side * math.radians(38)
        p.drawLine(tip, QPointF(tip.x() + head * math.cos(a), tip.y() + head * math.sin(a)))


def _draw(p, name, color):
    pen = QPen(color, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    line = lambda *xy: p.drawLine(QPointF(*xy[:2]), QPointF(*xy[2:]))
    if name == "live":  # a TV
        p.drawRoundedRect(QRectF(2.5, 6.5, 19, 13.5), 2.2, 2.2)
        p.drawPolyline([QPointF(8, 2.5), QPointF(12, 6.5), QPointF(16, 2.5)])
    elif name == "guide":  # a programme grid
        p.drawRoundedRect(QRectF(2.5, 3.5, 19, 17), 2.2, 2.2)
        line(2.5, 9, 21.5, 9)
        line(2.5, 14.8, 21.5, 14.8)
        line(9, 9, 9, 14.8)
        line(15, 14.8, 15, 20.5)
        line(7, 3.5, 7, 9)
    elif name == "movie":  # a film strip
        p.drawRoundedRect(QRectF(3, 2.5, 18, 19), 2.2, 2.2)
        line(7.5, 2.5, 7.5, 21.5)
        line(16.5, 2.5, 16.5, 21.5)
        line(3, 12, 21, 12)
        for y in (7.2, 16.8):
            line(3, y, 7.5, y)
            line(16.5, y, 21, y)
    elif name == "series":  # stacked screens
        p.drawRoundedRect(QRectF(2.5, 8, 19, 13), 2.2, 2.2)
        line(5, 5, 19, 5)
        line(7.5, 2.3, 16.5, 2.3)
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(10.2, 11.5), QPointF(10.2, 17.5), QPointF(15, 14.5)]))
    elif name == "search":
        p.drawEllipse(QPointF(10.5, 10.5), 6.8, 6.8)
        line(15.6, 15.6, 21, 21)
    elif name == "refresh":
        _arc_arrow(p, QRectF(3.5, 3.5, 17, 17), 200, -300)
    elif name == "catchup":  # a clock turned back
        _arc_arrow(p, QRectF(3, 3, 18, 18), -60, 290, 3.8)
        p.drawPolyline([QPointF(12, 7.5), QPointF(12, 12), QPointF(15, 14)])
    elif name == "playlists":
        for y, x2 in ((6, 15.5), (11.5, 15.5), (17, 10.5)):
            line(3, y, x2, y)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(15, 14), QPointF(15, 21), QPointF(21, 17.5)]))
    elif name == "settings":
        p.translate(12, 12)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for i in range(8):
            p.save()
            p.rotate(i * 45)
            p.drawRoundedRect(QRectF(-2, -10.6, 4, 4.4), 1, 1)
            p.restore()
        ring = QPainterPath()
        ring.addEllipse(QPointF(0, 0), 7.6, 7.6)
        hole = QPainterPath()
        hole.addEllipse(QPointF(0, 0), 3.1, 3.1)
        p.drawPath(ring.subtracted(hole))
    elif name == "help":
        p.drawEllipse(QPointF(12, 12), 9.5, 9.5)
        path = QPainterPath(QPointF(9.2, 9.4))
        path.cubicTo(9.4, 7.6, 10.6, 6.8, 12.1, 6.8)
        path.cubicTo(13.8, 6.8, 15, 7.9, 15, 9.4)
        path.cubicTo(15, 11.4, 12, 11.6, 12, 13.8)
        p.drawPath(path)
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(12, 17.2), 1.25, 1.25)
    elif name in ("star", "star_outline"):
        if name == "star":
            p.setBrush(color)
        p.drawPolygon(_star(12, 12.6, 9.6, 4.2))
    elif name == "recent":  # a clock
        p.drawEllipse(QPointF(12, 12), 9.3, 9.3)
        p.drawPolyline([QPointF(12, 6.8), QPointF(12, 12), QPointF(15.6, 14.2)])
    elif name == "all":  # four tiles
        for x, y in ((3, 3), (13.5, 3), (3, 13.5), (13.5, 13.5)):
            p.drawRoundedRect(QRectF(x, y, 7.5, 7.5), 1.8, 1.8)
    elif name == "continue":  # play in a circle
        p.drawEllipse(QPointF(12, 12), 9.3, 9.3)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(10, 8), QPointF(10, 16), QPointF(16.2, 12)]))
    elif name == "play":
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(7, 4.5), QPointF(7, 19.5), QPointF(19.5, 12)]))
    elif name in ("lock", "unlock"):
        p.drawRoundedRect(QRectF(4.5, 10.5, 15, 10.5), 2.2, 2.2)
        path = QPainterPath(QPointF(8, 10.5))
        if name == "lock":
            path.lineTo(8, 7.5)
            path.arcTo(QRectF(8, 3.5, 8, 8), 180, -180)
            path.lineTo(16, 10.5)
        else:
            path.lineTo(8, 6.5)
            path.arcTo(QRectF(8, 2.5, 8, 8), 180, -150)
        p.drawPath(path)
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(12, 15.6), 1.6, 1.6)
    elif name == "check":  # a tick in a circle: watched
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        p.drawPolyline([QPointF(8.2, 12.3), QPointF(10.9, 15), QPointF(15.9, 9.4)])
    elif name == "bell":
        path = QPainterPath(QPointF(6, 16.5))
        path.lineTo(6, 11)
        path.cubicTo(6, 7.4, 8.6, 4.8, 12, 4.8)
        path.cubicTo(15.4, 4.8, 18, 7.4, 18, 11)
        path.lineTo(18, 16.5)
        p.drawPath(path)
        line(4, 16.8, 20, 16.8)
        line(12, 2.6, 12, 4.8)
        line(10.2, 20.3, 13.8, 20.3)
    elif name == "moon":
        moon = QPainterPath()
        moon.addEllipse(QPointF(11.5, 12.5), 8.8, 8.8)
        bite = QPainterPath()
        bite.addEllipse(QPointF(17, 7.5), 7.4, 7.4)
        p.drawPath(moon.subtracted(bite))
    elif name == "plus":
        line(12, 5, 12, 19)
        line(5, 12, 19, 12)
    elif name == "info":
        p.drawEllipse(QPointF(12, 12), 9.3, 9.3)
        line(12, 11, 12, 16.5)
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(12, 7.6), 1.25, 1.25)
    elif name == "stop":
        p.setBrush(color)
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2, 2)
    elif name == "fullscreen":
        for corner in (((3.5, 8.5), (3.5, 3.5), (8.5, 3.5)), ((15.5, 3.5), (20.5, 3.5), (20.5, 8.5)),
                       ((20.5, 15.5), (20.5, 20.5), (15.5, 20.5)), ((8.5, 20.5), (3.5, 20.5), (3.5, 15.5))):
            p.drawPolyline([QPointF(*xy) for xy in corner])
    elif name == "folder":
        path = QPainterPath(QPointF(3, 7))
        path.lineTo(3, 18.5)
        path.quadTo(3, 20, 4.5, 20)
        path.lineTo(19.5, 20)
        path.quadTo(21, 20, 21, 18.5)
        path.lineTo(21, 9.5)
        path.quadTo(21, 8, 19.5, 8)
        path.lineTo(12, 8)
        path.lineTo(10, 5)
        path.lineTo(4.5, 5)
        path.quadTo(3, 5, 3, 6.5)
        p.drawPath(path)
    elif name == "download":  # an arrow down onto a tray
        line(12, 3.5, 12, 15)
        p.drawPolyline([QPointF(7, 10.5), QPointF(12, 15.5), QPointF(17, 10.5)])
        p.drawPolyline([QPointF(4, 16), QPointF(4, 20), QPointF(20, 20), QPointF(20, 16)])
    elif name == "category":  # a list: three short rows with a dot each
        for y in (7, 12, 17):
            p.setBrush(color)
            p.drawEllipse(QPointF(6, y), 1.3, 1.3)
            line(10, y, 19, y)
    elif name == "close":
        line(6.5, 6.5, 17.5, 17.5)
        line(17.5, 6.5, 6.5, 17.5)
    elif name == "sort":  # an arrow up and an arrow down, side by side
        line(8, 19, 8, 5)
        p.drawPolyline([QPointF(4.5, 8.5), QPointF(8, 5), QPointF(11.5, 8.5)])
        line(16, 5, 16, 19)
        p.drawPolyline([QPointF(12.5, 15.5), QPointF(16, 19), QPointF(19.5, 15.5)])
    elif name in ("chevron_left", "chevron_right", "chevron_down"):
        pen.setWidthF(2.2)
        p.setPen(pen)
        if name == "chevron_left":
            p.drawPolyline([QPointF(14.5, 6), QPointF(8.5, 12), QPointF(14.5, 18)])
        elif name == "chevron_right":
            p.drawPolyline([QPointF(9.5, 6), QPointF(15.5, 12), QPointF(9.5, 18)])
        else:
            p.drawPolyline([QPointF(6, 9.5), QPointF(12, 15.5), QPointF(18, 9.5)])
    elif name == "record":  # a filled dot in a ring, like a recorder's button
        p.drawEllipse(QPointF(12, 12), 9.3, 9.3)
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(12, 12), 5.2, 5.2)
    elif name in ("eye", "eye_off"):  # show / hide what's typed in a password box
        path = QPainterPath(QPointF(2.5, 12))
        path.quadTo(12, 2.5, 21.5, 12)
        path.quadTo(12, 21.5, 2.5, 12)
        p.drawPath(path)
        p.drawEllipse(QPointF(12, 12), 3.2, 3.2)
        if name == "eye_off":
            line(4, 20, 20, 4)
    else:
        raise KeyError(name)


def pixmap(name, size, color=None, canvas=None, offset=(0, 0)):
    """name drawn size x size (logical px) in color; canvas (w, h) and offset place it on a larger transparent
    pixmap, for list icons that line up with wider ones."""
    color = QColor(color) if color is not None else THEME.text
    key = (name, size, color.rgba(), tuple(canvas) if canvas else None, tuple(offset))
    cached = _pixmaps.get(key)
    if cached is not None:  # lists paint the same few marks on every row, every frame: draw each once
        return cached
    w, h = canvas or (size, size)
    pm = QPixmap(int(w * SCALE), int(h * SCALE))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(offset[0] * SCALE, offset[1] * SCALE)
    p.scale(size * SCALE / 24, size * SCALE / 24)
    try:
        _draw(p, name, color)
    finally:
        p.end()  # an open painter on a pixmap that goes away crashes Qt
    pm.setDevicePixelRatio(SCALE)
    if len(_pixmaps) > 600:
        _pixmaps.clear()
    _pixmaps[key] = pm
    return pm


TEXT = object()  # icon(): "in the theme's text colour"


def icon(name, color=None, selected_color=TEXT, size=24):
    """A QIcon in the theme's text color (or color), in selected_color where a menu entry is highlighted (the text
    color by default: menus highlight with a soft fill). selected_color=None keeps one look for every state."""
    color = QColor(color) if color is not None else THEME.text
    if selected_color is TEXT:
        selected_color = THEME.text.name()
    key = (name, color.name(QColor.HexArgb), selected_color, size)
    if key not in _cache:
        ic = QIcon(pixmap(name, size, color))
        if selected_color:
            for mode in (QIcon.Selected, QIcon.Active):  # a selected row, a highlighted menu entry
                ic.addPixmap(pixmap(name, size, selected_color), mode)
        _cache[key] = ic
    return _cache[key]


LIST_ICON_W, LIST_ICON_H = 20, 16  # the category list's icon column: every row has its icon in the same place


def list_icon(name, color=None):
    """For the category list: the symbol in the middle of the list's 20 x 16 icon column, so every row's icon and
    name start at the same place. The spotlit row (a light fill) shows it in the spotlight's ink."""
    color = QColor(color) if color is not None else THEME.dim
    key = ("list", name, color.name(QColor.HexArgb), THEME.light)
    if key not in _cache:
        canvas, offset = (LIST_ICON_W, LIST_ICON_H), ((LIST_ICON_W - 16) / 2, 0)
        ic = QIcon(pixmap(name, 16, color, canvas=canvas, offset=offset))
        if color.alpha():
            ic.addPixmap(pixmap(name, 16, THEME.spot_ink, canvas=canvas, offset=offset), QIcon.Selected)
        _cache[key] = ic
    return _cache[key]


def clear_cache():
    """The theme changed: draw again in its colors."""
    _cache.clear()
    _pixmaps.clear()


def icon_size(points=16):
    return QSize(THEME.px(points), THEME.px(points))

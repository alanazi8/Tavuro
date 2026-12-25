"""Finds text that the app paints into a box too small for it. tools/ui_shots.py --find-cut uses it.

QFontMetrics.height() only knows the font that was asked for. Letters it doesn't have come from another font, which can
be taller, so this measures what is really painted.
"""
import sys
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter, QTextLayout

ROOM = 1.5  # less than that is only the soft edge of the letters
draw_text = QPainter.drawText


def lost(box, flags, text, font):
    """How many pixels of the letters fall outside the box, up and down and sideways."""
    metrics, flags = QFontMetricsF(font), int(flags)
    if flags & int(Qt.TextWordWrap) or "\n" in text:
        needs = metrics.boundingRect(QRectF(0, 0, box.width(), 100_000), flags & ~int(Qt.AlignVertical_Mask), text)
        return needs.height() - box.height(), needs.width() - box.width()
    layout = QTextLayout(text, font)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(100_000)
    layout.endLayout()
    ink = metrics.tightBoundingRect(text)
    spare = box.height() - line.height()
    top = spare / 2 if flags & int(Qt.AlignVCenter) else spare if flags & int(Qt.AlignBottom) else 0
    baseline = top + line.ascent()
    return max(-(baseline + ink.top()), baseline + ink.bottom() - box.height()), line.naturalTextWidth() - box.width()


def watch():
    """The list fills with (place in the code, text, pixels lost in height, in width) while the app paints."""
    found = {}

    def drawText(painter, *args):
        if len(args) >= 3 and isinstance(args[0], (QRect, QRectF)) and isinstance(args[2], str) and args[2].strip() \
                and args[0].width() > 0:
            high, wide = lost(QRectF(args[0]), args[1], args[2], painter.font())
            if high > ROOM or wide > ROOM:
                frame = sys._getframe(1)
                while Path(frame.f_code.co_filename).name == "rtl.py":
                    frame = frame.f_back
                if Path(frame.f_code.co_filename).name == "ui_shots.py":  # its made-up posters
                    return draw_text(painter, *args)
                place = f"{Path(frame.f_code.co_filename).name}:{frame.f_lineno}"
                found.setdefault((place, args[2]), (round(high, 1), round(wide, 1)))
        return draw_text(painter, *args)

    QPainter.drawText = drawText
    return found

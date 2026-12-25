"""tools\\make_icon.py writes assets\\tavuro.ico; with a folder name, the pictures of the Mac icon go there."""
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)

OUT = Path(__file__).resolve().parent.parent / "assets" / "tavuro.ico"


def render(size):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size
    m = s * 0.04
    tile = QRectF(m, m, s - 2 * m, s - 2 * m)
    grad = QLinearGradient(0, 0, 0, s)
    grad.setColorAt(0, QColor("#232327"))
    grad.setColorAt(1, QColor("#0f0f11"))
    p.setPen(QPen(QColor(255, 255, 255, 40), max(1.0, s * 0.012)))
    p.setBrush(grad)
    p.drawRoundedRect(tile, s * 0.23, s * 0.23)
    play = QPainterPath()
    play.moveTo(s * 0.37, s * 0.29)
    play.lineTo(s * 0.37, s * 0.71)
    play.lineTo(s * 0.73, s * 0.50)
    play.closeSubpath()
    p.setPen(QPen(QColor("#f2f0eb"), s * 0.07, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor("#f2f0eb"))
    p.drawPath(play)
    p.setPen(Qt.NoPen)
    glow = QRadialGradient(QPointF(s * 0.77, s * 0.23), s * 0.16)
    glow.setColorAt(0, QColor(242, 169, 59, 120))
    glow.setColorAt(1, QColor(242, 169, 59, 0))
    p.setBrush(glow)
    p.drawEllipse(QPointF(s * 0.77, s * 0.23), s * 0.16, s * 0.16)
    p.setBrush(QColor("#f2a93b"))
    p.drawEllipse(QPointF(s * 0.77, s * 0.23), s * 0.065, s * 0.065)
    p.end()
    return img


def mac_icon(size):
    """Mac icons leave more room around the tile: it's 824 of 1024 pixels wide."""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    tile = render(round(size * 824 / 1024 / 0.92))
    p = QPainter(img)
    p.drawImage(QPointF((size - tile.width()) / 2, (size - tile.height()) / 2), tile)
    p.end()
    return img


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    if len(sys.argv) > 1:
        for points in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                name = f"icon_{points}x{points}{'@2x' if scale == 2 else ''}.png"
                if not mac_icon(points * scale).save(str(Path(sys.argv[1]) / name), "PNG"):
                    sys.exit(f"Couldn't write {name}")
        sys.exit()
    OUT.parent.mkdir(exist_ok=True)
    if not render(256).save(str(OUT), "ICO"):
        sys.exit("ICO writer unavailable")
    print(OUT)

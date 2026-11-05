"""Render assets/streampilot.ico (multi-size) with Qt."""
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPolygonF

OUT = Path(__file__).resolve().parent.parent / "assets" / "streampilot.ico"


def render(size):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0, QColor("#5aa2ff"))
    grad.setColorAt(1, QColor("#2456c9"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    m = size * 0.04
    p.drawRoundedRect(QRectF(m, m, size - 2 * m, size - 2 * m), size * 0.22, size * 0.22)
    p.setBrush(QColor("#ffffff"))
    s = size
    p.drawPolygon(QPolygonF([QPointF(s * 0.38, s * 0.28), QPointF(s * 0.38, s * 0.72), QPointF(s * 0.75, s * 0.50)]))
    p.end()
    return img


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    OUT.parent.mkdir(exist_ok=True)
    if not render(256).save(str(OUT), "ICO"):
        sys.exit("ICO writer unavailable")
    print(OUT)

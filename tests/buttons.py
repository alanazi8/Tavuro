"""Buttons and labels too small for their words, or cut off by the edge of what they're in."""
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QLabel, QPushButton, QStyle, QStyleOptionButton


def squeezed(widget):
    found = []
    for button in widget.findChildren(QPushButton):
        if not button.isVisibleTo(widget) or not button.text().strip():
            continue
        option = QStyleOptionButton()
        button.initStyleOption(option)
        room = button.style().subElementRect(QStyle.SE_PushButtonContents, option, button)
        words = QFontMetrics(button.font())
        if room.height() < words.height() - 1 or button.width() < button.minimumSizeHint().width() - 1:
            found.append((button.text(), room.height(), words.height(), button.width(), button.minimumSizeHint().width()))
    return found


def cut_off(card):
    """For a card that has to show everything in it: what is squeezed, too low for its lines, or past the edge."""
    found = squeezed(card)
    for part in (*card.findChildren(QPushButton), *card.findChildren(QLabel)):
        if part.isHidden() or not part.text():
            continue
        place = QRect(part.mapTo(card, QPoint(0, 0)), part.size())
        needs = part.sizeHint().height() if isinstance(part, QPushButton) else QFontMetrics(part.font()).boundingRect(
            0, 0, part.width(), 10_000, Qt.TextWordWrap, part.text()).height()
        if not card.rect().contains(place) or part.height() < needs - 1:
            found.append((part.text(), place.getRect(), part.height(), needs))
    return found

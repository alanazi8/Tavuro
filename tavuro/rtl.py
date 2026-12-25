"""Right-to-left screens. Qt mirrors its own widgets and layouts and joins Arabic letters; what the app paints by hand
is written left to right, and Mirror flips it."""
from PySide6.QtCore import QLibraryInfo, QLocale, QPoint, QPointF, QRect, QRectF, QSettings, Qt, QTranslator
from PySide6.QtGui import QPainterPath, QPolygonF
from PySide6.QtWidgets import QAbstractItemView

from . import APP_NAME, OLD_NAME, i18n, system
from .i18n import mirrored

QT_CONTEXTS = ("QPlatformTheme", "QLineEdit", "QWidgetTextControl", "QAbstractSpinBox")
FLIPPED = {"left": "right", "right": "left", "LEFT": "RIGHT", "RIGHT": "LEFT",
           "chevron_left": "chevron_right", "chevron_right": "chevron_left"}


def app_settings():
    """The registry on Windows; tests can redirect it with QSettings.setDefaultFormat. The portable copy keeps its
    settings in its own data folder, so nothing is left on the PC."""
    if system.portable_dir() is not None:
        return QSettings(str(system.data_dir() / "settings.ini"), QSettings.IniFormat)
    return QSettings(QSettings.defaultFormat(), QSettings.UserScope, APP_NAME, APP_NAME)


def copy_old_settings():
    """The settings from before the app was renamed, the first time it starts with its new name."""
    if system.portable_dir() is not None:
        return
    old = QSettings(QSettings.defaultFormat(), QSettings.UserScope, OLD_NAME, OLD_NAME)
    new = app_settings()
    for settings in (old, new):
        settings.setFallbacksEnabled(False)
    if not new.allKeys():
        for key in old.allKeys():
            new.setValue(key, old.value(key))
        new.sync()


def system_locale():
    """The computer's language and clock. An app that Finder opens has no language in its environment, and then
    QLocale.system() is "C" on a Mac: 24-hour times, no language. The default locale is the one macOS names."""
    return QLocale() if system.MACOS else QLocale.system()


def system_language():
    names = system_locale().uiLanguages()
    parts = names[0].split("-") if names else ["en"]
    exact = f"{parts[0]}-{parts[-1]}"  # "pt-BR"; Chinese says "zh-Hans-CN"
    return next((code for code in (exact, parts[0]) if code in i18n.LANGUAGES), "en")


class QtTexts(QTranslator):
    """The buttons and text box menus Qt words itself, in the words of the app's own file."""

    def isEmpty(self):
        return False

    def translate(self, context, text, _note=None, _n=-1):
        return i18n.lookup(text.replace("&", "")) if context in QT_CONTEXTS else ""


def setup(app, language="", direction=""):
    """Before the app's other modules load: they translate many of their texts on import."""
    i18n.set_language(language or system_language(), direction == "ltr")
    app.setLayoutDirection(Qt.RightToLeft if mirrored() else Qt.LeftToRight)
    if i18n.language() != "en":
        texts = QTranslator(app)
        if texts.load(f"qtbase_{i18n.language().replace('-', '_')}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            app.installTranslator(texts)
        app.installTranslator(QtTexts(app))
        app.setLayoutDirection(Qt.RightToLeft if mirrored() else Qt.LeftToRight)


def would_change(language, direction):
    """Whether these settings show something else than now, after a restart."""
    language = language or system_language()
    return language != i18n.language() or (language in i18n.RTL and direction != "ltr") != mirrored()


def arrow(action):
    """A list lays its items out from the right, but its left arrow key still goes to the item before."""
    if mirrored():
        return {QAbstractItemView.MoveLeft: QAbstractItemView.MoveRight,
                QAbstractItemView.MoveRight: QAbstractItemView.MoveLeft}.get(action, action)
    return action


def flip(name):
    return FLIPPED[name] if mirrored() else name


def margins(left, top, right, bottom):
    """Qt mirrors a layout's contents, but not its margins."""
    return (right, top, left, bottom) if mirrored() else (left, top, right, bottom)


def ltr(widget):
    """Addresses, and players' bars, run left to right in every language."""
    widget.setLayoutDirection(Qt.LeftToRight)
    return widget


def unflip(pos, area):
    """Where a click lands in the left-to-right drawing of `area`."""
    if not mirrored():
        return pos
    x = 2 * area.x() + area.width() - pos.x()
    return QPointF(x, pos.y()) if isinstance(pos, QPointF) else QPoint(x - 1, pos.y())


def popup_below(menu, button):
    x = button.width() - menu.sizeHint().width() if mirrored() else 0
    menu.exec(button.mapToGlobal(QPoint(x, button.height())))
    menu.deleteLater()


def mirror(p, area):
    return Mirror(p, area) if mirrored() else p


def raw(p):
    return p.painter if isinstance(p, Mirror) else p


def place(p, rect):
    return p.rect(rect) if isinstance(p, Mirror) else rect


def glyph(p, rect):
    """A symbol of several parts (a speaker, play, next) moves to its mirrored place as it is."""
    return raw(p), place(p, rect)


class Mirror:
    """A painter for left-to-right code: rectangles land on the other side of `area`, "left" text lines up right,
    and shapes and pictures move without turning around."""

    def __init__(self, painter, area):
        self.painter = painter
        self.sum = 2 * area.x() + area.width()
        painter.setLayoutDirection(Qt.RightToLeft)

    def __getattr__(self, name):
        return getattr(self.painter, name)

    def rect(self, r):
        kind = QRectF if isinstance(r, QRectF) else QRect
        return kind(self.sum - r.x() - r.width(), r.y(), r.width(), r.height())

    def _shift(self, box):
        return self.sum - 2 * box.center().x()

    def _point(self, p):
        return QPointF(self.sum - p.x(), p.y())

    def drawText(self, rect, flags, text):
        self.painter.drawText(self.rect(rect), int(flags) | int(Qt.TextDontClip), i18n.shown(text))

    def drawPixmap(self, *args):
        if isinstance(args[0], (QRect, QRectF)):
            self.painter.drawPixmap(self.rect(args[0]), *args[1:])
            return
        x, y, pixmap = args
        self.painter.drawPixmap(int(self.sum - x - pixmap.deviceIndependentSize().width()), y, pixmap)

    def drawRoundedRect(self, rect, *args):
        self.painter.drawRoundedRect(self.rect(rect), *args)

    def drawRect(self, rect):
        self.painter.drawRect(self.rect(rect))

    def drawArc(self, rect, *args):
        self.painter.drawArc(self.rect(rect), *args)

    def drawEllipse(self, shape, *radii):
        self.painter.drawEllipse(self._point(shape) if radii else self.rect(shape), *radii)

    def drawLine(self, *args):
        if len(args) == 4:
            x1, y1, x2, y2 = args
            args = QPointF(x1, y1), QPointF(x2, y2)
        self.painter.drawLine(*(self._point(a) for a in args))

    def drawPolyline(self, points):
        shape = QPolygonF(points)
        self.painter.drawPolyline(shape.translated(self._shift(shape.boundingRect()), 0))

    def drawPolygon(self, shape):
        self.painter.drawPolygon(shape.translated(self._shift(shape.boundingRect()), 0))

    def _path(self, path):
        return QPainterPath(path).translated(self._shift(path.boundingRect()), 0)

    def drawPath(self, path):
        self.painter.drawPath(self._path(path))

    def setClipPath(self, path, *args):
        self.painter.setClipPath(self._path(path), *args)

    def setClipRect(self, rect, *args):
        self.painter.setClipRect(self.rect(rect), *args)

    def fillRect(self, *args):
        if len(args) == 5:
            args = QRect(*args[:4]), args[4]
        self.painter.fillRect(self.rect(args[0]), args[1])

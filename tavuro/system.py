"""What differs between Windows, Linux and macOS: where data lives, fonts, and how video is drawn.

No Qt here, so the library code (db, sources) can use it too.
"""
import os
import sys
from pathlib import Path

from . import APP_NAME, OLD_NAME
from .i18n import tr

WINDOWS = sys.platform == "win32"
MACOS = sys.platform == "darwin"
LINUX = sys.platform.startswith("linux")

# The interface fonts, with fallbacks (Qt and style sheets take the first one that's installed). Three voices:
# UI_FONTS for reading, DISPLAY_FONTS for the big titles, and NUMBER_FONTS for times, channel numbers and the small
# capital labels: a DIN-style face, like the numbers on a TV guide or a broadcast graphic.
if WINDOWS:
    UI_FONTS = ["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"]
    DISPLAY_FONTS = ["Segoe UI Variable Display", "Segoe UI Variable", "Segoe UI"]
    NUMBER_FONTS = ["Bahnschrift", "Segoe UI"]
elif MACOS:
    UI_FONTS = ["Helvetica Neue", "Helvetica"]
    DISPLAY_FONTS = UI_FONTS
    NUMBER_FONTS = ["DIN Alternate", "Avenir Next", "Helvetica Neue"]
else:
    UI_FONTS = ["Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans", "Liberation Sans"]
    DISPLAY_FONTS = UI_FONTS
    NUMBER_FONTS = ["Barlow", "DIN", "Noto Sans Display", *UI_FONTS]
# For a language that the fonts above can't write: Helvetica and DIN have no Arabic. It has to be measured like any other
# font, and the one macOS picks by itself is taller.
ARABIC_FONTS = ["Arial"] if MACOS else []
# mpv looks fonts up itself (fontconfig on Linux, which understands the generic "sans-serif").
MPV_FONT = "Segoe UI" if WINDOWS else "Helvetica Neue" if MACOS else "sans-serif"
MPV_GPU_API = "d3d11" if WINDOWS else "auto"
# On Linux the GPU outputs refuse a software-only OpenGL, so plain X11 is the last resort.
MPV_VO = "gpu-next" if WINDOWS or MACOS else "gpu-next,gpu,xv,x11"


PORTABLE_MARKER = "portable.txt"
LIBRARY = "library.db"


def portable_dir():
    """The portable zip ships portable.txt; the installer doesn't."""
    if not getattr(sys, "frozen", False):
        return None
    app_dir = Path(sys.executable).resolve().parent
    return app_dir / "data" if (app_dir / PORTABLE_MARKER).is_file() else None


def _usual_dir(name):
    if WINDOWS:
        return Path(os.environ.get("APPDATA") or Path.home()) / name
    return (Path.home() / "Library" / "Application Support" if MACOS
            else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")) / name


def _old_dir():
    """The library from before the app was renamed, while the new place has none."""
    if not (_usual_dir(APP_NAME) / LIBRARY).exists():
        for old in (_usual_dir(OLD_NAME), Path(os.environ.get("APPDATA") or Path.home()) / OLD_NAME):
            if (old / LIBRARY).exists():
                return old
    return None


def data_dir() -> Path:
    """Where the library, caches and settings files live:
    Windows %APPDATA%\\Tavuro, macOS ~/Library/Application Support/Tavuro,
    Linux $XDG_DATA_HOME/Tavuro (~/.local/share/Tavuro), or the portable copy's own 'data' folder.
    TAVURO_DATA_DIR overrides it."""
    override = os.environ.get("TAVURO_DATA_DIR")
    path = Path(override) if override else portable_dir() or _old_dir() or _usual_dir(APP_NAME)
    path.mkdir(parents=True, exist_ok=True)
    return path


def move_old_data():
    """Called once as the app starts. If the folder can't move (the old app is open), it's used where it is."""
    old = None if os.environ.get("TAVURO_DATA_DIR") or portable_dir() else _old_dir()
    if old is None:
        return
    new = _usual_dir(APP_NAME)
    try:
        if new.exists():
            new.rmdir()  # only an empty one
        new.parent.mkdir(parents=True, exist_ok=True)
        old.rename(new)
    except OSError:
        pass


def secret_store_name():
    return tr("your Windows account") if WINDOWS else tr("your login keychain") if MACOS else tr("your login keyring")

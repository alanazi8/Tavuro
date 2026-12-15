"""What differs between Windows, Linux and macOS: where data lives, fonts, and how video is drawn.

No Qt here, so the library code (db, sources) can use it too.
"""
import os
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
MACOS = sys.platform == "darwin"
LINUX = sys.platform.startswith("linux")

# The interface fonts, with fallbacks (Qt and style sheets take the first one that's installed). Three voices:
# UI_FONTS for reading, DISPLAY_FONTS for the big titles, and NUMBER_FONTS for times, channel numbers and the small
# capital labels: a DIN-style face, like the numbers on a TV guide or a broadcast graphic.
if WINDOWS:
    UI_FONTS = ["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"]
    DISPLAY_FONTS = ["Segoe UI Variable Display", "Segoe UI Variable", "Segoe UI"]
    NUMBER_FONTS = ["Bahnschrift", "Segoe UI"]  # DIN 1451, in every Windows since 10
elif MACOS:
    UI_FONTS = ["Helvetica Neue", "Helvetica"]
    DISPLAY_FONTS = UI_FONTS
    NUMBER_FONTS = ["DIN Alternate", "Avenir Next", "Helvetica Neue"]
else:
    UI_FONTS = ["Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans", "Liberation Sans"]
    DISPLAY_FONTS = UI_FONTS
    NUMBER_FONTS = ["Barlow", "DIN", "Noto Sans Display", *UI_FONTS]
# mpv looks fonts up itself (fontconfig on Linux, which understands the generic "sans-serif").
MPV_FONT = "Segoe UI" if WINDOWS else "Helvetica Neue" if MACOS else "sans-serif"
# How mpv draws: Direct3D 11 on Windows; elsewhere it picks (OpenGL or Vulkan).
MPV_GPU_API = "d3d11" if WINDOWS else "auto"
# Video outputs to try in order. On Linux the GPU ones refuse a software-only OpenGL (virtual machines, no driver),
# so plain X11 output is the last resort there: slower, but it shows a picture.
MPV_VO = "gpu-next" if WINDOWS or MACOS else "gpu-next,gpu,xv,x11"


def css_fonts():
    """UI_FONTS for a style sheet's font-family."""
    return ", ".join(f"'{name}'" for name in UI_FONTS) + ", sans-serif"


PORTABLE_MARKER = "portable.txt"


def portable_dir():
    """The portable copy's data folder: 'data' next to StreamPilot.exe when portable.txt is there too (the portable
    zip ships it; the installer doesn't). None for an installed app or one run from source."""
    if not getattr(sys, "frozen", False):
        return None
    app_dir = Path(sys.executable).resolve().parent
    return app_dir / "data" if (app_dir / PORTABLE_MARKER).is_file() else None


def data_dir() -> Path:
    """Where the library, caches and settings files live:
    Windows %APPDATA%\\StreamPilot, macOS ~/Library/Application Support/StreamPilot,
    Linux $XDG_DATA_HOME/StreamPilot (~/.local/share/StreamPilot), or the portable copy's own 'data' folder.
    STREAMPILOT_DATA_DIR overrides it."""
    override = os.environ.get("STREAMPILOT_DATA_DIR")
    if override:
        path = Path(override)
    elif portable_dir() is not None:
        path = portable_dir()
    elif WINDOWS:
        path = Path(os.environ.get("APPDATA") or Path.home()) / "StreamPilot"
    else:
        base = (Path.home() / "Library" / "Application Support" if MACOS
                else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"))
        path = base / "StreamPilot"
        legacy = Path(os.environ.get("APPDATA") or Path.home()) / "StreamPilot"  # where 1.14 and earlier put it
        if legacy.is_dir() and not path.exists():
            path = legacy
    path.mkdir(parents=True, exist_ok=True)
    return path


def secret_store_name():
    """Where logins are protected, for messages: "your Windows account", "your login keyring"."""
    return "your Windows account" if WINDOWS else "your login keychain" if MACOS else "your login keyring"

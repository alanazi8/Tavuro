"""The address goes in a temp playlist file, not on the command line: it can hold the login."""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import threading

from .i18n import tr

PLAYERS = {
    "mpc-hc": ("MPC-HC", ("mpc-hc64.exe", "mpc-hc.exe"), (
        r"%ProgramFiles%\MPC-HC\mpc-hc64.exe",
        r"%ProgramFiles(x86)%\K-Lite Codec Pack\MPC-HC64\mpc-hc64.exe",
        r"%ProgramFiles%\K-Lite Codec Pack\MPC-HC64\mpc-hc64.exe",
        r"%ProgramFiles(x86)%\MPC-HC\mpc-hc.exe",
        r"%LOCALAPPDATA%\Programs\MPC-HC\mpc-hc64.exe",
    )),
    "mpc-be": ("MPC-BE", ("mpc-be64.exe", "mpc-be.exe"), (
        r"%ProgramFiles%\MPC-BE x64\mpc-be64.exe",
        r"%ProgramFiles%\MPC-BE\mpc-be64.exe",
        r"%ProgramFiles(x86)%\MPC-BE\mpc-be.exe",
    )),
    "vlc": ("VLC", ("vlc.exe", "vlc"), (
        r"%ProgramFiles%\VideoLAN\VLC\vlc.exe",
        r"%ProgramFiles(x86)%\VideoLAN\VLC\vlc.exe",
        "/Applications/VLC.app/Contents/MacOS/VLC",
    )),
}
CUSTOM = "custom"
_PLAYLIST_PREFIX = "tavuro-play-"
STREAM_SCHEMES = ("http://", "https://")


class BlockedAddress(OSError):
    pass


def _from_registry(program):
    if sys.platform != "win32":
        return None
    import winreg
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{program}") as key:
                path = winreg.QueryValue(key, None)
                if path and os.path.isfile(path.strip('"')):
                    return path.strip('"')
        except OSError:
            pass
    return None


def find(key):
    if key not in PLAYERS:
        return None
    _name, programs, places = PLAYERS[key]
    for program in programs:
        found = _from_registry(program)
        if found:
            return found
    for place in places:
        path = os.path.expandvars(place)
        if os.path.isfile(path):
            return path
    return next((p for p in (shutil.which(name) for name in programs) if p), None)


def installed():
    return {key: path for key in PLAYERS if (path := find(key))}


_known = None


def look():
    """Looking through the registry and the disk can take half a second, so it's done before Settings needs it."""
    def run():
        global _known
        _known = installed()
    threading.Thread(target=run, daemon=True, name="players").start()


def known():
    return installed() if _known is None else dict(_known)


def _cleanup():
    for folder in glob.glob(os.path.join(tempfile.gettempdir(), _PLAYLIST_PREFIX + "*")):
        shutil.rmtree(folder, ignore_errors=True)


def play(key, program, url, title, user_agent="", start=0.0, local=False):
    """Unless local, url must be http(s): a playlist can't point the player at a local or network path."""
    if not program or not os.path.isfile(program):
        raise OSError(tr("The player program isn't there any more. Choose it again in Settings › Video."))
    if local:
        if not os.path.isfile(url):
            raise OSError(tr("That recording's file isn't there any more."))
        target = url
    elif not url.lower().startswith(STREAM_SCHEMES):
        raise BlockedAddress(tr("Blocked: this stream's address isn't http or https"))
    else:
        _cleanup()
        folder = tempfile.mkdtemp(prefix=_PLAYLIST_PREFIX)
        target = os.path.join(folder, "Tavuro.m3u")
        lines = ["#EXTM3U", f"#EXTINF:-1,{' '.join(title.split())}"]
        if user_agent:
            lines.append(f"#EXTVLCOPT:http-user-agent={user_agent}")
        lines.append(url)
        with open(target, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    args = [program, target]
    if start >= 1:
        if key in ("mpc-hc", "mpc-be"):
            args += ["/start", str(int(start * 1000))]
        elif key == "vlc":
            args = [program, f"--start-time={int(start)}", target]
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(args, close_fds=True, creationflags=flags if sys.platform == "win32" else 0,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

"""Another player for movies and episodes (and live TV if wanted): MPC-HC, MPC-BE, VLC, or any program the viewer
picks. Windows first; "Another program…" works anywhere.

The stream goes to the player in a one-line playlist file, not on its command line: a stream address can carry the
provider login, and a playlist file sits in this account's own temp folder. VLC also reads the playlist's user agent
line. StreamPilot can't follow the position in another player, so resume points aren't saved from there.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

PLAYERS = {  # key -> (name, program names, where installers put it)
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
_PLAYLIST_PREFIX = "streampilot-play-"
STREAM_SCHEMES = ("http://", "https://")  # as for StreamPilot's own player: nothing else from a playlist goes out


class BlockedAddress(OSError):
    """A stream address that isn't http or https: it isn't handed to another player."""


def _from_registry(program):
    """Windows' App Paths entry for a program (where installers register it), or None."""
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
    """Where an installed player is, or None."""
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
    """{key: path} of the players found on this computer."""
    return {key: path for key in PLAYERS if (path := find(key))}


def _cleanup():
    for folder in glob.glob(os.path.join(tempfile.gettempdir(), _PLAYLIST_PREFIX + "*")):
        shutil.rmtree(folder, ignore_errors=True)


def play(key, program, url, title, user_agent="", start=0.0, local=False):
    """Open url in the player. local=True: a recording or download on this computer (the file itself); anything
    else must be an http(s) stream, so a playlist can't point the player at a local or network path or at a
    player's own address types. Raises OSError (BlockedAddress for a refused address) when it can't be started."""
    if not program or not os.path.isfile(program):
        raise OSError("The player program isn't there any more. Choose it again in Settings › Video.")
    if local:
        if not os.path.isfile(url):
            raise OSError("That recording's file isn't there any more.")
        target = url
    elif not url.lower().startswith(STREAM_SCHEMES):
        raise BlockedAddress("Blocked: this stream's address isn't http or https")
    else:
        _cleanup()  # the previous one's playlist: the player has read it long since
        folder = tempfile.mkdtemp(prefix=_PLAYLIST_PREFIX)  # in this account's own temp folder
        target = os.path.join(folder, "StreamPilot.m3u")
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

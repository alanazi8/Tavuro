"""Backup and restore: playlists, their logins and your own things (favorites, folders, hidden and locked
categories, resume points, reminders), and the app's settings, in one file you can carry to another computer.

Logins, addresses and the parental-control PIN hash are encrypted with a password you choose (scrypt +
AES-256-GCM), so the file is safe to keep anywhere. Without the password nothing in it reveals a login or the PIN.
Everything else is plain JSON.

A backup file may come from someone else, so nothing in it is trusted further than its own playlists and
settings: its encryption settings are bounded, a PIN hash must be one this app can check, and a playlist address
that points to another computer's network share isn't restored.

No Qt here: the window collects and applies the settings, this module does the file and the library.
"""
import base64
import json
import os
import re
import time
import urllib.parse
import urllib.request

from . import APP_VERSION, vault

FORMAT = "StreamPilot backup"
VERSION = 2  # 2: the parental PIN hash is sealed with the logins (1 kept it with the plain settings)
EXTENSION = ".spbackup"
MAX_SIZE = 64 * 1024 * 1024  # a backup is mostly resume points and favorites: far smaller than this
MIN_PASSWORD = 6
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1
# A file names its own scrypt cost. Up to twice the memory this version uses (128·r·N bytes), in one pass: a
# tampered file can't make the restore freeze the window or run out of memory.
MAX_SCRYPT_MEMORY = 64 << 20
# Settings that are secrets in their own right: they travel sealed with the logins, not as plain JSON.
PRIVATE_SETTINGS = ("parental/pin",)

# What belongs to you rather than to the provider, per playlist. Channels, movies and the guide are not saved:
# they load again from the provider after a restore.
PERSONAL_TABLES = ("favorites", "vod_favorites", "resume", "continue_hidden", "group_prefs", "folders",
                   "folder_groups", "recent", "reminders")
LOGIN_FIELDS = ("url", "username", "password", "epg_url")

# Settings that only make sense on this computer, or name things by numbers that change on another one.
LOCAL_SETTINGS = ("geometry", "splitter", "source", "channel", "group", "movie_group", "series_group", "tab",
                  "volume", "subtitles")


class BackupError(Exception):
    """A file that isn't a StreamPilot backup, or one that can't be read: the message says which."""


class WrongPassword(BackupError):
    pass


def keep_setting(key):
    """Whether a settings key travels in a backup."""
    if key in ("prefs/record_folder", "prefs/external_player_path"):  # places on this computer
        return False
    top = key.split("/")[0]
    return not any(top == k or top.startswith(k) for k in LOCAL_SETTINGS)


def _on_network_share(address):
    """Whether a playlist or guide address names a file on another computer: a Windows network path (\\\\server\\share,
    //server/share), a file: address with a host, or any scheme other than http, https and file. StreamPilot opens a
    new playlist's addresses by itself after the restart, and on Windows opening a network path signs in to that
    computer with the user's Windows account. A web address, or a file on this computer, is fine."""
    address = address.strip()
    if address.lower().startswith(("http://", "https://")):
        return False
    if address.lower().startswith("file://"):
        rest = address[7:]
        host = urllib.parse.unquote(rest.split("/", 1)[0])
        if host and host.lower() != "localhost":
            return True
        paths = (rest, urllib.request.url2pathname(rest))  # as sources.download turns it into a path
    elif re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", address):  # ftp://, smb:// and the like
        return True
    else:
        paths = (address,)
    return any(urllib.parse.unquote(p).replace("\\", "/").startswith("//") for p in paths)


def _json_value(value):
    """Settings values that JSON can hold (Qt's byte arrays, window layouts, are left out)."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return True, value
    if isinstance(value, (list, tuple)) and all(isinstance(v, (str, int, float, bool)) for v in value):
        return True, list(value)
    return False, None


def _key(password, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P).derive(password.encode("utf-8"))


def _seal(data, password):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, nonce = os.urandom(16), os.urandom(12)
    sealed = AESGCM(_key(password, salt)).encrypt(nonce, json.dumps(data).encode("utf-8"), FORMAT.encode())
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return {"cipher": "scrypt+aes-256-gcm", "n": SCRYPT_N, "r": SCRYPT_R, "p": SCRYPT_P,
            "salt": b64(salt), "nonce": b64(nonce), "data": b64(sealed)}


def _open(box, password):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    try:
        if box.get("cipher") != "scrypt+aes-256-gcm":
            raise BackupError("This backup uses a kind of encryption this version doesn't know.")
        n, r, p = int(box["n"]), int(box["r"]), int(box["p"])
        if not (2 ** 10 <= n and 1 <= r and 128 * r * n <= MAX_SCRYPT_MEMORY and p == 1):  # see MAX_SCRYPT_MEMORY
            raise BackupError("This backup's encryption settings aren't valid.")
        salt, nonce, data = (base64.b64decode(box[k]) for k in ("salt", "nonce", "data"))
        key = Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(password.encode("utf-8"))
        return json.loads(AESGCM(key).decrypt(nonce, data, FORMAT.encode()))
    except InvalidTag as e:
        raise WrongPassword("That password doesn't open this backup.") from e
    except (KeyError, TypeError, ValueError) as e:
        raise BackupError("This backup is damaged: its logins can't be read.") from e


def _rows(conn, table, source_id):
    cur = conn.execute(f"SELECT * FROM {table} WHERE source_id=?", (source_id,))
    columns = [d[0] for d in cur.description if d[0] != "source_id"]
    return {"columns": columns, "rows": [[row[c] for c in columns] for row in cur.fetchall()]}


def make_backup(lib, settings, password):
    """The backup as a dict. settings: key -> value from the app's settings (filtered here)."""
    if len(password) < MIN_PASSWORD:
        raise BackupError(f"Use a password of at least {MIN_PASSWORD} characters.")
    playlists, logins = [], []
    for src in lib.sources():
        playlists.append({
            "name": src["name"], "kind": src["kind"], "user_agent": src["user_agent"],
            "tables": {t: _rows(lib.conn, t, src["id"]) for t in PERSONAL_TABLES},
        })
        logins.append({k: src[k] for k in LOGIN_FIELDS})
    kept, private = {}, {}
    for key, value in settings.items():
        ok, value = _json_value(value)
        if ok and keep_setting(key):
            (private if key in PRIVATE_SETTINGS else kept)[key] = value
    return {"format": FORMAT, "version": VERSION, "app_version": APP_VERSION, "created": int(time.time()),
            "settings": kept, "playlists": playlists,
            "logins": _seal({"logins": logins, "settings": private}, password)}


def write(path, backup):
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(backup, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def read(path):
    """The backup's dict, checked for shape; BackupError when it isn't one."""
    try:
        if os.path.getsize(path) > MAX_SIZE:
            raise BackupError("This file is too big to be a StreamPilot backup.")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise BackupError("This file isn't a StreamPilot backup, or it's damaged.") from e
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise BackupError("This file isn't a StreamPilot backup.")
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        raise BackupError("This backup was made by a newer StreamPilot. Update StreamPilot first.")
    if not isinstance(data.get("playlists"), list) or not isinstance(data.get("settings"), dict) \
            or not isinstance(data.get("logins"), dict):
        raise BackupError("This backup is damaged.")
    return data


def summary(data):
    """For the confirmation: when it was made and what's in it."""
    names = [str(p.get("name", "")) for p in data["playlists"] if isinstance(p, dict)]
    return {"created": data.get("created") or 0, "app_version": str(data.get("app_version", "")),
            "playlists": names}


def restore(lib, data, password):
    """Add the backup's playlists (or fill in ones already here with the same address and login) and their
    personal data. Returns (settings to apply, playlists added, playlists merged, what was left out: a list of
    "name" or "name (TV guide)" whose address is a network share). WrongPassword before any change."""
    sealed = _open(data["logins"], password)
    # Version 1 sealed the logins alone; version 2 seals them with the private settings.
    logins, private = (sealed.get("logins"), sealed.get("settings")) if isinstance(sealed, dict) else (sealed, {})
    playlists = data["playlists"]
    if not isinstance(logins, list) or len(logins) != len(playlists):
        raise BackupError("This backup is damaged: its logins don't match its playlists.")
    existing = {(s["kind"], s["url"], s["username"]): s["id"] for s in lib.sources()}
    added = merged = 0
    left_out = []
    tables = {t: {r[1] for r in lib.conn.execute(f"PRAGMA table_info({t})")} for t in PERSONAL_TABLES}
    for pl, login in zip(playlists, logins):
        if not isinstance(pl, dict) or not isinstance(login, dict):
            continue
        kind = pl.get("kind") if pl.get("kind") in ("m3u", "xtream") else None
        fields = {k: str(login.get(k) or "") for k in LOGIN_FIELDS}
        if kind is None or not fields["url"]:
            continue
        name = str(pl.get("name") or "Playlist")[:200]
        sid = existing.get((kind, fields["url"], fields["username"]))
        if sid is None and _on_network_share(fields["url"]):  # one already here is only filled in, never opened anew
            left_out.append(name)
            continue
        if sid is None and _on_network_share(fields["epg_url"]):
            left_out.append(f"{name} (TV guide)")
            fields["epg_url"] = ""
        if sid is None:
            sid = lib.add_source(name, kind, fields["url"], fields["username"],
                                 fields["password"], fields["epg_url"], str(pl.get("user_agent") or "")[:500])
            existing[(kind, fields["url"], fields["username"])] = sid
            added += 1
        else:
            merged += 1
        with lib.conn:
            for table, saved in (pl.get("tables") or {}).items():
                if table not in PERSONAL_TABLES or not isinstance(saved, dict):
                    continue
                columns = [c for c in saved.get("columns") or [] if c in tables[table] and c != "source_id"]
                if not columns:
                    continue
                index = [saved["columns"].index(c) for c in columns]
                rows = [[sid] + [row[i] for i in index] for row in saved.get("rows") or []
                        if isinstance(row, list) and len(row) == len(saved["columns"])]
                sql = (f"INSERT OR REPLACE INTO {table}(source_id, {', '.join(columns)})"
                       f" VALUES({', '.join('?' * (len(columns) + 1))})")
                lib.conn.executemany(sql, rows)
    settings = {k: v for k, v in data["settings"].items() if isinstance(k, str) and keep_setting(k)
                and _json_value(v)[0]}
    if isinstance(private, dict):  # version 2 (a version 1 file kept these with the plain settings above)
        settings.update({k: v for k, v in private.items() if k in PRIVATE_SETTINGS})
    if "parental/pin" in settings and not vault.is_pin_hash(settings["parental/pin"]):
        del settings["parental/pin"]  # not a PIN hash this app wrote: the PIN on this computer stays as it is
    return settings, added, merged, left_out

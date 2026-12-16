"""Playlist (M3U / Xtream Codes), movies/series and XMLTV EPG import.

Runs on a background thread with its own SQLite connection. Downloads are
streamed to a temp file and parsed incrementally so huge EPGs never sit in RAM.
"""
import base64
import calendar
import gzip
import json
import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import APP_NAME, APP_VERSION
from .db import (DEFAULT_PAST_DAYS, GUIDE, MOVIE, PARTS, SERIES, get_state, load_source, mark_updated, purge_guide,
                 save_server, search_key, set_state)

DEFAULT_UA = f"{APP_NAME}/{APP_VERSION}"
EPG_KEEP_FUTURE = 4 * 86400
# Far above any real provider, so a broken or hostile server can't fill the disk or memory.
MAX_DOWNLOAD = 2 << 30
MAX_UNPACKED = 4 << 30
MAX_API_RESPONSE = 512 << 20
# Bytes alone don't bound memory: a few bytes of JSON or playlist each become a Python object of hundreds of bytes,
# so the number of things a server can make the app build is capped too (still well above real providers).
MAX_API_OBJECTS = 1_000_000    # JSON objects and arrays in one Xtream answer
MAX_M3U_ENTRIES = 1_000_000    # channels, movies and episodes in one playlist
MAX_M3U_LINE = 64 << 10        # longer #EXTINF / #EXTM3U lines are cut: real ones are a few hundred characters
MAX_M3U_FIELD = 4096           # one name, group, logo or address
MAX_GUIDE_CHANNELS = 200_000
MAX_LINKED_LOGINS = 3          # Xtream servers a plain playlist's addresses may send the app to (see link_xtream_channels)
MAX_GUIDE_ITEM = 1000          # elements inside one <program> or <channel>
MAX_GUIDE_TEXT = 256 << 10     # text inside one <program> or <channel>
# Guide times and account expiry come from the provider as moments in time. Anything outside 1970-3000 is impossible
# and would also break date display (Windows can't show dates outside that range), so it's dropped or treated as
# unknown. Times that are merely wrong (an hour off, wrong time zone) are kept as they are.
MAX_EPOCH = 32503680000        # 1 January 3000
# Time limits, so a server that sends a trickle of data can't keep a refresh (and closing the app) waiting for ever.
READ_TIMEOUT = 30              # seconds with no data at all
DOWNLOAD_DEADLINE = 20 * 60    # a whole playlist or guide: generous even for a slow line
API_DEADLINE = 5 * 60          # one Xtream API answer
WEB_SCHEMES = ("http://", "https://")
GAP_AGE = 20 * 3600  # guides reach back about a day, so a longer break than this can leave a hole
FILL_PAUSE = 0.05    # seconds between guide requests when filling in: gentle on the provider
FILL_MAX_FAILURES = 3
DEFAULT_CATCHUP_DAYS = 5  # for a playlist that says how to reach its archive but not how far back it goes
CATCHUP_MODES = {
    "default": "default", "append": "append", "shift": "shift", "timeshift": "shift", "xc": "xc", "xtream": "xc",
    "xtreamcodes": "xc", "flussonic": "flussonic", "flussonic-hls": "flussonic", "flussonic-ts": "flussonic",
    "fs": "flussonic",
}
XTREAM_STREAM_RE = re.compile(r"^(https?://[^/]+)/(?:live/)?([^/]+)/([^/]+)/(\d+)(?:\.\w+)?$")
FLUSSONIC_HLS_RE = re.compile(r"^(.+)/(index|video|mono|playlist)\.m3u8(\?.*)?$")
CATCHUP_FIELD_RE = re.compile(r"\$?\{(\w+)(?::(\d+))?\}")
# Both patterns run on text a provider writes, so they're built to take time linear in its length: the attribute
# name can't start inside another name, and the episode marker is searched for instead of reached through a lazy prefix.
ATTR_RE = re.compile(r'(?<![\w-])([\w-]+)="([^"]*)"')
YEAR_RE = re.compile(r"[(\[]((?:19|20)\d\d)[)\]]|\s-\s((?:19|20)\d\d)\s*$")
EPISODE_RE = re.compile(r"\bS(?P<season>\d{1,3})\s*(?:[._-]\s*)?E(?P<episode>\d{1,4})", re.I)
MAX_NAME_SCAN = 1024  # an episode marker further into a name than this isn't looked for
# Xtream stream addresses are stored with these in place of the login, so library.db holds no password in its
# channel, movie and episode rows; stream_address() puts the login back just before playing.
USER_TOKEN, PASS_TOKEN = "{sp-user}", "{sp-pass}"
VOD_EXTENSIONS = (".mp4", ".mkv", ".avi", ".mov", ".m4v", ".wmv", ".mpg", ".mpeg", ".webm")


class SourceError(Exception):
    pass


def _is_local(path):
    return not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", path) or path.startswith("file://")


def _int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):  # OverflowError: "inf", "1e999"
        return 0


def _epoch(value):
    """A provider's moment in time (seconds), or 0 when it's missing or impossible (before 1970, after 3000)."""
    t = _int(value)
    return t if 0 < t <= MAX_EPOCH else 0


def _year(name, *candidates):
    for c in candidates:
        if c and re.match(r"^(19|20)\d\d", str(c)):
            return str(c)[:4]
    m = YEAR_RE.search(name or "")
    return (m.group(1) or m.group(2)) if m else ""


def chunks(resp, label, deadline, stopped=lambda: False):
    """A response's data as it arrives, ending with SourceError once `deadline` seconds have gone by or `stopped()`
    says the app is closing. read1 returns what has arrived rather than waiting for a full megabyte, so the checks
    run even when a server sends a byte at a time."""
    end = time.monotonic() + deadline
    read = resp.read1 if hasattr(resp, "read1") else resp.read
    while chunk := read(1 << 20):
        if stopped():
            raise SourceError(f"{label}: stopped")
        if time.monotonic() > end:
            raise SourceError(f"{label}: the server took longer than {deadline // 60} minutes, try again later")
        yield chunk


def download(url, user_agent, progress, label, stopped=lambda: False):
    """Fetch url (or copy a local file) into a temp file and return its path."""
    fd, tmp = tempfile.mkstemp(prefix="sp_", suffix=".dl")
    os.close(fd)
    try:
        if _is_local(url):
            path = urllib.request.url2pathname(url[7:]) if url.startswith("file://") else url
            shutil.copyfile(path, tmp)
            return tmp
        req = urllib.request.Request(url, headers={"User-Agent": user_agent or DEFAULT_UA})
        with urllib.request.urlopen(req, timeout=READ_TIMEOUT) as resp, open(tmp, "wb") as out:
            done, last = 0, 0.0
            for chunk in chunks(resp, label, DOWNLOAD_DEADLINE, stopped):
                out.write(chunk)
                done += len(chunk)
                if done > MAX_DOWNLOAD:
                    raise SourceError(f"{label}: download is larger than {MAX_DOWNLOAD >> 30} GB")
                if time.monotonic() - last > 0.3:
                    progress(f"{label}: downloaded {done / 1e6:.1f} MB")
                    last = time.monotonic()
        return tmp
    except Exception:
        os.remove(tmp)
        raise


class SizeLimited:
    """A file that stops at MAX_UNPACKED, so a small gzip can't expand without end."""

    def __init__(self, f):
        self.f, self.left = f, MAX_UNPACKED

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.f.close()

    def _counted(self, data):
        self.left -= len(data)
        if self.left < 0:
            raise SourceError(f"file is larger than {MAX_UNPACKED >> 30} GB when unpacked")
        return data

    def read(self, size=1 << 20):
        return self._counted(self.f.read(size))

    def __iter__(self):
        return iter(lambda: self._counted(self.f.readline(1 << 20)), b"")


def open_maybe_gzip(path):
    with open(path, "rb") as f:
        magic = f.read(2)
    return SizeLimited(gzip.open(path, "rb") if magic == b"\x1f\x8b" else open(path, "rb"))


def read_limited(resp, label, deadline=API_DEADLINE, stopped=lambda: False):
    body = bytearray()
    for chunk in chunks(resp, label, deadline, stopped):
        body += chunk
        if len(body) > MAX_API_RESPONSE:
            raise SourceError(f"{label}: response is larger than {MAX_API_RESPONSE >> 20} MB")
    return body


# M3U

def _split_extinf(line):
    """Return (attribute part, display name) splitting on the first comma outside quotes."""
    quoted = False
    for i, ch in enumerate(line):
        if ch == '"':
            quoted = not quoted
        elif ch == "," and not quoted:
            return line[:i], line[i + 1:].strip()
    return line, ""


def catchup_fields(attrs, header):
    """A playlist entry's catch-up tags, which the #EXTM3U line can set for every channel. Empty when it has none."""
    def tag(*names):
        return next((found[name] for found in (attrs, header) for name in names if found.get(name)), "")

    days = _int(tag("catchup-days", "timeshift", "tvg-rec"))
    kind, source = tag("catchup", "catchup-type").lower(), tag("catchup-source")
    mode = CATCHUP_MODES.get(kind, "") if kind else ("default" if source else "shift" if days else "")
    if not mode or (mode in ("default", "append") and not source):
        return {}
    return {"catchup_mode": mode, "archive_days": days or DEFAULT_CATCHUP_DAYS, "catchup_source": source}


def parse_m3u(path, stopped=lambda: False):
    channels, header_epg, header = [], "", {}
    current, group_tag = None, ""
    cut = lambda text: text[:MAX_M3U_FIELD]
    with open_maybe_gzip(path) as f:
        for n, raw in enumerate(f):
            if n % 10000 == 0 and stopped():
                raise SourceError("stopped")
            line = raw.decode("utf-8", "replace").strip().lstrip("﻿")
            if not line:
                continue
            if line.startswith("#"):
                line = line[:MAX_M3U_LINE]
            if line.startswith("#EXTM3U"):
                header = {k: cut(v) for k, v in ATTR_RE.findall(line)}
                header_epg = header.get("url-tvg") or header.get("x-tvg-url") or ""
                header_epg = header_epg.split(",")[0].strip()
            elif line.startswith("#EXTINF"):
                head, name = _split_extinf(line)
                attrs = dict(ATTR_RE.findall(head))
                current = {
                    "name": cut(name or attrs.get("tvg-name") or "Unnamed"),
                    "grp": cut(attrs.get("group-title", "")),
                    "logo": cut(attrs.get("tvg-logo", "")),
                    "tvg_id": cut(attrs.get("tvg-id", "")),
                    "type": cut(attrs.get("tvg-type") or attrs.get("type") or "").lower(),
                    **catchup_fields(attrs, header),
                }
                group_tag = ""
            elif line.startswith("#EXTGRP:"):
                group_tag = cut(line[8:].strip())
            elif line.startswith("#"):
                continue
            elif current is not None:
                current["url"] = cut(line)
                if not current["grp"]:
                    current["grp"] = group_tag or "Uncategorized"
                channels.append(current)
                current = None
                if len(channels) > MAX_M3U_ENTRIES:
                    raise SourceError(f"playlist has more than {MAX_M3U_ENTRIES:,} entries")
    return channels, header_epg


def episode_of(name):
    """(match, show name) for an 'S01E02'-style name; match is None when it has no episode marker."""
    m = EPISODE_RE.search(name[:MAX_NAME_SCAN])
    return m, (name[:m.start()].strip(" \t._|:-") if m else "")


def classify_entry(entry):
    """'live', MOVIE or SERIES for one M3U entry, from its tags or its URL."""
    tag = entry.get("type", "")
    if tag in ("movie", "movies", "vod", "film"):
        return MOVIE
    if tag in ("series", "serie", "tvshow", "show", "episode"):
        return SERIES
    if tag == "live":
        return "live"
    path = urllib.parse.urlsplit(entry["url"]).path.lower()
    if "/movie/" in path:
        return MOVIE
    if "/series/" in path:
        return SERIES
    if path.endswith(VOD_EXTENSIONS):
        return SERIES if episode_of(entry["name"])[0] else MOVIE
    return "live"


def split_m3u(entries):
    """Split playlist entries into live channels, movies, series and their episodes."""
    channels, movies, series, episodes = [], [], {}, []
    for e in entries:
        kind = classify_entry(e)
        if kind == "live":
            channels.append(e)
        elif kind == MOVIE:
            movies.append({
                "xid": e["url"], "name": e["name"], "cat": e["grp"], "poster": e["logo"],
                "year": _year(e["name"]), "rating": "", "url": e["url"], "plot": "",
            })
        else:
            m, show = episode_of(e["name"])
            show = show or e["name"]
            key = "m3u:" + show.lower()
            show_row = series.get(key)
            if show_row is None:
                show_row = series[key] = {
                    "xid": key, "name": show, "cat": e["grp"], "poster": e["logo"],
                    "year": _year(show), "rating": "", "url": "", "plot": "", "count": 0,
                }
            show_row["count"] += 1
            episodes.append({
                "series_xid": key,
                "season": int(m.group("season")) if m else 1,
                "episode": int(m.group("episode")) if m else show_row["count"],
                "xid": e["url"], "title": e["name"], "url": e["url"], "still": e["logo"],
            })
    return channels, movies, list(series.values()), episodes


# Xtream Codes

def xtream_base(server):
    server = server.strip().rstrip("/")
    if not re.match(r"^https?://", server):
        server = "http://" + server
    return server


class Xtream:
    """player_api.php client. Errors become SourceError with the real cause and no credentials."""

    def __init__(self, src, stopped=lambda: False):
        self.src, self.stopped = src, stopped
        self.base = xtream_base(src["url"])
        self.user, self.password = src["username"], src["password"]
        self.api = f"{self.base}/player_api.php?" + urllib.parse.urlencode(
            {"username": self.user, "password": self.password})
        self.u = urllib.parse.quote(self.user, safe="")
        self.p = urllib.parse.quote(self.password, safe="")

    def _redact(self, text):
        for secret in sorted({self.password, self.p, self.user, self.u}, key=len, reverse=True):
            if secret:
                text = text.replace(secret, "***")
        return text

    def call(self, action=None, **params):
        label = action or "login"
        url = self.api + (f"&action={action}" if action else "")
        if params:
            url += "&" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": self.src["user_agent"] or DEFAULT_UA})
        try:
            with urllib.request.urlopen(req, timeout=READ_TIMEOUT) as resp:
                body = read_limited(resp, label, stopped=self.stopped)
        except urllib.error.HTTPError as e:
            raise SourceError(f"{label}: HTTP {e.code} {e.reason}") from None
        except urllib.error.URLError as e:
            raise SourceError(self._redact(f"{label}: {e.reason}")) from None
        except OSError as e:  # timeouts, resets
            raise SourceError(self._redact(f"{label}: {e or type(e).__name__}")) from None
        if body.count(b"{") + body.count(b"[") > MAX_API_OBJECTS:
            # Checked before parsing: json.loads alone builds ~24 bytes of objects per byte of '{},{},...'.
            raise SourceError(f"{label}: the server sent more than {MAX_API_OBJECTS:,} entries")
        text = body.decode("utf-8", "replace").strip()
        del body  # don't hold the bytes and the text at once while parsing
        if not text:
            raise SourceError(f"{label}: empty response from server")
        try:
            data = json.loads(text)
        except ValueError:
            snippet = re.sub(r"\s+", " ", text[:80])
            raise SourceError(self._redact(f"{label}: server did not return JSON ({snippet!r})")) from None
        if action and isinstance(data, dict) and "user_info" in data and "info" not in data:
            # Panels answer unknown actions with the account info.
            raise SourceError(f"{label}: not supported by this provider")
        return data

    def items(self, action, **params):
        """A list action; some panels return a dict keyed by index, or null when empty."""
        data = self.call(action, **params)
        if isinstance(data, dict):
            data = list(data.values())
        return [d for d in data or [] if isinstance(d, dict)]

    def login(self):
        info = self.call()
        user_info = info.get("user_info") if isinstance(info, dict) else None
        if not isinstance(user_info, dict):
            raise SourceError("login: unexpected response (is this an Xtream Codes server?)")
        if str(user_info.get("auth")) == "0":
            raise SourceError("Xtream login rejected (check username/password)")
        status = str(user_info.get("status") or "")
        if status and status.lower() not in ("active", "trial"):
            raise SourceError(f"Xtream account status: {status}")
        return info

    def categories(self, action):
        return {str(c.get("category_id")): c.get("category_name") or "" for c in self.items(action)}

    def stream_url(self, kind, stream_id, ext):
        """The stored address: the login stays out of it (see stream_address)."""
        return f"{self.base}/{kind}/{USER_TOKEN}/{PASS_TOKEN}/{stream_id}.{ext or 'mp4'}"


PLAIN_HTTP_NOTE = "the server only answers over http, so its login is sent unencrypted"


def prefer_https(conn, src, stopped=lambda: False):
    """An Xtream server saved without http:// or https:// (as providers often write it) is tried over https first,
    so the login doesn't cross the network in the clear when the server can do better. What answers is saved with
    its scheme, so this happens once per account: https (stored stream addresses move along), else http with a note
    for the status line. Returns (source, note); when neither answers, the source as it was, to try again next time."""
    address = (src.get("url") or "").strip()
    if src.get("kind") != "xtream" or not address or re.match(r"^https?://", address):
        return src, ""
    for scheme in ("https://", "http://"):
        candidate = dict(src, url=scheme + address)
        try:
            Xtream(candidate, stopped).login()
        except (SourceError, ValueError):  # ValueError: an address urllib can't use (http.client.InvalidURL)
            continue
        save_server(conn, src["id"], candidate["url"], xtream_base(address), xtream_base(candidate["url"]))
        return load_source(conn, src["id"]), "" if scheme == "https://" else PLAIN_HTTP_NOTE
    return src, ""


def stream_address(src, url):
    """A stored stream address made playable: an Xtream account's login put back in, but only on that account's own
    server. A row from another playlist, or one stored for the server an edited account used before, gets no login
    (it fails to play rather than handing this account's password to someone else). Others come back as they are."""
    if not url or USER_TOKEN not in url and PASS_TOKEN not in url:
        return url
    src = src or {}
    if src.get("kind") != "xtream" or not src.get("url") or not url.startswith(xtream_base(src["url"]) + "/"):
        return url.replace(USER_TOKEN, "").replace(PASS_TOKEN, "")
    return (url.replace(USER_TOKEN, urllib.parse.quote(src.get("username") or "", safe=""))
            .replace(PASS_TOKEN, urllib.parse.quote(src.get("password") or "", safe="")))


def account_summary(info):
    """What the panel says about the account: expiry (epoch, 0 = never or unknown), connections, status, trial."""
    user = info.get("user_info") if isinstance(info, dict) else None
    user = user if isinstance(user, dict) else {}
    return {"expires": _epoch(user.get("exp_date")), "max_connections": _int(user.get("max_connections")),
            "active_connections": _int(user.get("active_cons")), "status": str(user.get("status") or ""),
            "trial": str(user.get("is_trial")) == "1", "checked": int(time.time())}


def server_clock(info):
    """(time zone name, seconds ahead of UTC) from a login response; ("", 0) when the panel doesn't say."""
    server = info.get("server_info") if isinstance(info, dict) else None
    server = server if isinstance(server, dict) else {}
    try:
        offset = calendar.timegm(time.strptime(server["time_now"], "%Y-%m-%d %H:%M:%S")) - int(server["timestamp_now"])
    except (KeyError, TypeError, ValueError):
        offset = 0
    return str(server.get("timezone") or ""), offset


def server_time(epoch, zone, offset):
    """This moment on the server's clock. The zone name also gets clock changes right; a fixed offset can't."""
    try:
        return datetime.fromtimestamp(epoch, ZoneInfo(zone))
    except (KeyError, ValueError, OSError, OverflowError):  # no zone given, or one we have no data for
        try:
            return datetime.fromtimestamp(epoch + offset, timezone.utc)
        except (ValueError, OSError, OverflowError):  # an impossible clock offset from the panel: use UTC
            return datetime.fromtimestamp(epoch, timezone.utc)


def fill_catchup_template(template, start, minutes):
    """Put times into a playlist's catch-up URL: {utc} ${start} {lutc} {duration} {duration:60} {Y}{m}{d}{H}{M}{S}…"""
    now, stop, seconds = int(time.time()), start + minutes * 60, minutes * 60
    when = time.gmtime(start)
    values = {"utc": start, "start": start, "utcend": stop, "end": stop, "lutc": now, "now": now, "timestamp": now,
              "duration": seconds, "offset": now - start, "Y": f"{when.tm_year:04}", "m": f"{when.tm_mon:02}",
              "d": f"{when.tm_mday:02}", "H": f"{when.tm_hour:02}", "M": f"{when.tm_min:02}", "S": f"{when.tm_sec:02}"}

    def field(m):
        value = values.get(m.group(1))
        if value is None:
            return m.group(0)
        return str(value // int(m.group(2))) if m.group(2) and isinstance(value, int) else str(value)

    return CATCHUP_FIELD_RE.sub(field, template)


def catchup_url(src, channel, start, minutes):
    """One channel's archive from `start` (epoch, to the minute) for `minutes`."""
    mode, url = channel["catchup_mode"], stream_address(src, channel["url"])
    if mode == "xc":
        m = XTREAM_STREAM_RE.match(url)
        if not m:
            raise SourceError("this channel's catch-up address isn't one the app understands")
        base, user, password, stream_id = m.groups()
        when = server_time(start, src["server_tz"], src["server_offset"])
        return f"{base}/timeshift/{user}/{password}/{minutes}/{when:%Y-%m-%d:%H-%M}/{stream_id}.ts"
    if mode == "append":
        return url + fill_catchup_template(channel["catchup_source"], start, minutes)
    if mode == "shift":
        return f"{url}{'&' if '?' in url else '?'}utc={start}&lutc={int(time.time())}"
    if mode == "flussonic":
        hls = FLUSSONIC_HLS_RE.match(url)
        if hls:
            return f"{hls[1]}/{hls[2]}-{start}-{minutes * 60}.m3u8{hls[3] or ''}"
        return f"{url.rsplit('/', 1)[0]}/timeshift_abs-{start}.ts"
    return fill_catchup_template(channel["catchup_source"], start, minutes)


def fetch_xtream(src, progress, account=None):
    """Channels, the guide address and the server clock; `account` (a dict) is filled with account_summary."""
    x = Xtream(src)
    info = x.login()
    clock = server_clock(info)
    if account is not None:
        account.update(account_summary(info))
    progress(f"{src['name']}: loading categories")
    names = x.categories("get_live_categories")
    progress(f"{src['name']}: loading channels")
    streams = x.items("get_live_streams")
    channels = [
        {
            "name": s.get("name") or "Unnamed",
            "grp": names.get(str(s.get("category_id")), "") or "Uncategorized",
            "logo": s.get("stream_icon") or "",
            "tvg_id": s.get("epg_channel_id") or "",
            "url": f"{x.base}/live/{USER_TOKEN}/{PASS_TOKEN}/{s.get('stream_id')}.ts",
            "stream_id": _int(s.get("stream_id")),
            **archive_of(s),
        }
        for s in streams if s.get("stream_id") is not None  # like movies and series: no id, nothing to play
    ]
    return channels, xtream_epg_url(src), clock


def xtream_epg_url(src):
    """An Xtream account's own XMLTV guide."""
    x = Xtream(src)
    return f"{x.base}/xmltv.php?" + urllib.parse.urlencode({"username": x.user, "password": x.password})


def link_xtream_channels(src, channels, stopped=lambda: False):
    """A plain M3U from an Xtream panel has no catch-up tags, but its URLs name the server, the login and the stream,
    so that server can be asked. Returns its clock, or None. A login whose playlist has tags of its own is left alone.
    A real panel playlist names one login (a few with mirrors), so only the MAX_LINKED_LOGINS with the most channels
    are asked: a playlist can't send the app to any number of servers. Closing the app stops it at once."""
    accounts, clock = {}, None
    for channel in channels:
        m = XTREAM_STREAM_RE.match(channel["url"])
        if m:
            accounts.setdefault(m.group(1, 2, 3), []).append((channel, m[4]))
    busiest = sorted(accounts.items(), key=lambda kv: len(kv[1]), reverse=True)[:MAX_LINKED_LOGINS]
    for (base, user, password), found in busiest:
        if stopped():
            raise SourceError("stopped")
        if any(channel.get("archive_days") for channel, _id in found):
            continue
        x = Xtream(dict(src, url=base, username=urllib.parse.unquote(user), password=urllib.parse.unquote(password)),
                   stopped)
        try:
            clock = server_clock(x.login())
            streams = {str(s.get("stream_id")): s for s in x.items("get_live_streams")}
        except SourceError:
            continue  # not an Xtream server after all
        for channel, stream_id in found:
            stream = streams.get(stream_id)
            if stream:
                channel.update(stream_id=_int(stream_id), **archive_of(stream))
    return clock


def archive_of(stream):
    """The catch-up fields of one get_live_streams entry."""
    days = _int(stream.get("tv_archive_duration")) if str(stream.get("tv_archive")) == "1" else 0
    return {"archive_days": days, "catchup_mode": "xc" if days else ""}


def _decoded(text):
    """get_simple_data_table sends titles and descriptions in base64."""
    try:
        return base64.b64decode(text or "", validate=True).decode("utf-8", "replace").strip()
    except ValueError:
        return (text or "").strip()


def fill_gaps(conn, src, progress, keep_days, stopped=lambda: False):
    """Fill in past programs for catch-up channels from the provider's own listing, which reaches back further than
    its XMLTV guide. Used when the app missed days. What's already stored stays; only empty time is filled. This is
    a request per channel, so it can take minutes: stopped (closing the app) ends it, and the next refresh carries on."""
    source_id, now = src["id"], int(time.time())
    keep_from = now - keep_days * 86400
    title_id = _title_ids(conn, source_id)
    channels = conn.execute(
        "SELECT epg_key, stream_id, MIN(num) FROM channels WHERE source_id=? AND archive_days>0 AND stream_id>0"
        " AND epg_key>? GROUP BY epg_key ORDER BY epg_key", (source_id, src["history_from"])).fetchall()
    x = Xtream(src)
    added = failures = 0
    for i, channel in enumerate(channels, 1):
        if stopped():
            return added
        if i % 20 == 1:
            progress(f"{src['name']}: filling in past programs, {len(channels) - i + 1:,} channels to go")
        try:
            data = x.call("get_simple_data_table", stream_id=channel["stream_id"])
            failures = 0
        except SourceError:
            failures += 1
            if failures >= FILL_MAX_FAILURES:
                raise
            continue
        rows = []
        for p in (data.get("epg_listings") or []) if isinstance(data, dict) else []:
            start, stop = _int(p.get("start_timestamp")), _int(p.get("stop_timestamp"))
            if 0 < start < stop <= now and stop >= keep_from:
                rows.append((source_id, channel["epg_key"], start, stop, title_id(_decoded(p.get("title"))),
                             _decoded(p.get("description")), source_id, channel["epg_key"], start, stop))
        with conn:
            added += conn.executemany(
                "INSERT OR IGNORE INTO programmes SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM programmes q"
                " INDEXED BY ix_programmes_ends WHERE q.source_id=? AND q.epg_key=? AND q.stop>? AND q.start<?)",
                rows).rowcount
            conn.execute("UPDATE sources SET history_from=? WHERE id=?", (channel["epg_key"], source_id))
        time.sleep(FILL_PAUSE)
    with conn:
        conn.execute("UPDATE sources SET history_from='', history_at=? WHERE id=?", (now, source_id))
    return added


def fetch_xtream_movies(src, progress):
    x = Xtream(src)
    progress(f"{src['name']}: loading movie categories")
    names = x.categories("get_vod_categories")
    progress(f"{src['name']}: loading movies")
    return [
        {
            "xid": str(m["stream_id"]),
            "name": m.get("name") or "Untitled",
            "cat": names.get(str(m.get("category_id")), "") or "Uncategorized",
            "poster": m.get("stream_icon") or "",
            "year": _year(m.get("name"), m.get("year"), m.get("releasedate")),
            "rating": str(m.get("rating") or ""),
            "url": x.stream_url("movie", m["stream_id"], m.get("container_extension")),
            "plot": m.get("plot") or "",
            "added": _int(m.get("added")),
        }
        for m in x.items("get_vod_streams") if m.get("stream_id") is not None
    ]


def fetch_xtream_series(src, progress):
    x = Xtream(src)
    progress(f"{src['name']}: loading series categories")
    names = x.categories("get_series_categories")
    progress(f"{src['name']}: loading series")
    return [
        {
            "xid": str(s["series_id"]),
            "name": s.get("name") or "Untitled",
            "cat": names.get(str(s.get("category_id")), "") or "Uncategorized",
            "poster": s.get("cover") or "",
            "year": _year(s.get("name"), s.get("year"), s.get("releaseDate"), s.get("release_date")),
            "rating": str(s.get("rating") or ""),
            "url": "",
            "plot": s.get("plot") or "",
            "added": _int(s.get("last_modified")),
        }
        for s in x.items("get_series") if s.get("series_id") is not None
    ]


def _info_dict(data):
    info = data.get("info") if isinstance(data, dict) else None
    return info if isinstance(info, dict) else {}


def _save_info(conn, source_id, kind, xid, details, plot):
    conn.execute(
        "UPDATE vod SET info=?, info_at=?, plot=CASE WHEN ?<>'' THEN ? ELSE plot END"
        " WHERE source_id=? AND kind=? AND xid=?",
        (json.dumps(details), int(time.time()), plot, plot, source_id, kind, xid),
    )


def fetch_vod_info(conn, src, xid):
    """get_vod_info: plot, genre, cast and duration for one movie."""
    info = _info_dict(Xtream(src).call("get_vod_info", vod_id=xid))
    details = {
        "genre": info.get("genre") or "",
        "cast": info.get("cast") or info.get("actors") or "",
        "director": info.get("director") or "",
        "duration": _int(info.get("duration_secs")),
        "released": info.get("releasedate") or info.get("release_date") or "",
        "rating": str(info.get("rating") or ""),
    }
    with conn:
        _save_info(conn, src["id"], MOVIE, xid, details, info.get("plot") or info.get("description") or "")


def fetch_series_info(conn, src, series_xid):
    """get_series_info: seasons and episodes for one series. Returns the episode count."""
    x = Xtream(src)
    data = x.call("get_series_info", series_id=series_xid)
    if not isinstance(data, dict):
        raise SourceError("get_series_info: unexpected response")
    info = _info_dict(data)
    seasons = {
        str(s.get("season_number")): s.get("name") or ""
        for s in data.get("seasons") or [] if isinstance(s, dict)
    }
    groups = data.get("episodes") or {}
    groups = groups.values() if isinstance(groups, dict) else groups
    rows = []
    for group in groups:
        for e in group if isinstance(group, list) else [group]:
            if not isinstance(e, dict) or e.get("id") is None:
                continue
            einfo = e.get("info") if isinstance(e.get("info"), dict) else {}
            number = _int(e.get("episode_num"))
            rows.append((
                src["id"], series_xid, _int(e.get("season")), number, str(e["id"]),
                e.get("title") or f"Episode {number}",
                x.stream_url("series", e["id"], e.get("container_extension")),
                einfo.get("plot") or "", _int(einfo.get("duration_secs")), einfo.get("movie_image") or "",
            ))
    details = {
        "genre": info.get("genre") or "",
        "cast": info.get("cast") or "",
        "director": info.get("director") or "",
        "released": info.get("releaseDate") or info.get("release_date") or "",
        "rating": str(info.get("rating") or ""),
        "seasons": seasons,
    }
    with conn:
        conn.execute("DELETE FROM episodes WHERE source_id=? AND series_xid=?", (src["id"], series_xid))
        conn.executemany("INSERT INTO episodes VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        _save_info(conn, src["id"], SERIES, series_xid, details, info.get("plot") or "")
    return len(rows)


# XMLTV

def parse_xmltv_time(value):
    value = value.strip()
    stamp, tz = value[:14], value[14:].strip()
    dt = datetime.strptime(stamp.ljust(14, "0"), "%Y%m%d%H%M%S")
    epoch = calendar.timegm(dt.timetuple())
    if tz and tz[0] in "+-" and len(tz) >= 5:
        offset = int(tz[1:3]) * 3600 + int(tz[3:5]) * 60
        epoch -= offset if tz[0] == "+" else -offset
    return epoch


def _store_incoming(conn, source_id, keep_days):
    """Swap in the parsed guide. Each channel's rows starting at or after the feed's first program are replaced;
    earlier ones stay, because a feed only reaches back about a day and the history has to build up here."""
    conn.execute("CREATE INDEX IF NOT EXISTS temp.ix_incoming ON incoming(epg_key, start)")
    conn.execute("DELETE FROM programmes WHERE source_id=? AND start>="
                 "(SELECT MIN(i.start) FROM incoming i WHERE i.epg_key=programmes.epg_key)", (source_id,))
    conn.execute("INSERT OR REPLACE INTO programmes SELECT ?, epg_key, start, stop, title_id, descr FROM incoming",
                 (source_id,))
    conn.execute("DELETE FROM incoming")
    purge_guide(conn, keep_days)


def _title_ids(conn, source_id):
    """A function giving a title's row in epg_titles, adding it when new."""
    titles = {r["title"]: r["id"] for r in conn.execute("SELECT id, title FROM epg_titles WHERE source_id=?",
                                                        (source_id,))}

    def title_id(title):
        if title not in titles:
            titles[title] = conn.execute("INSERT INTO epg_titles(source_id, title, skey) VALUES(?,?,?)",
                                         (source_id, title, search_key(title))).lastrowid
        return titles[title]

    return title_id


def import_xmltv(conn, source_id, path, progress, label, keep_days=DEFAULT_PAST_DAYS, stopped=lambda: False):
    """Stream a guide into the library. Memory stays flat whatever the layout: every element directly under <tv> is
    dropped once it ends (not only programmes and channels), and what one entry and the channel list can hold is
    capped, so a small gzip can't build an unbounded tree."""
    now = int(time.time())
    keep_from, keep_to = now - keep_days * 86400, now + EPG_KEEP_FUTURE
    display_names = {}  # lowercased display-name -> xmltv channel id
    xml_ids = set()
    batch, total = [], 0
    insert = "INSERT INTO incoming VALUES(?,?,?,?,?)"
    title_id = _title_ids(conn, source_id)
    with conn:
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS incoming(epg_key TEXT, start INTEGER, stop INTEGER,"
                     " title_id INTEGER, descr TEXT)")
        conn.execute("DELETE FROM incoming")
        with open_maybe_gzip(path) as f:
            events = ET.iterparse(f, events=("start", "end"))
            _, root = next(events)
            depth, inner, text, seen = 1, 0, 0, 0
            for event, el in events:
                if event == "start":
                    depth += 1
                    # Counted as it opens, not as it ends: elements opened inside one entry and never closed
                    # (<a><a><a>…) stay in the tree until the entry ends, so the cap has to apply before that.
                    if depth > 2:
                        inner += 1
                        if inner > MAX_GUIDE_ITEM:
                            raise SourceError(f"{label}: guide entry is too large")
                    continue
                depth -= 1
                if depth > 1:  # inside one entry: bound the text it can hold
                    text += len(el.text or "") + len(el.tail or "")
                    if text > MAX_GUIDE_TEXT:
                        raise SourceError(f"{label}: guide entry is too large")
                    continue
                if text + len(el.text or "") > MAX_GUIDE_TEXT:  # the entry's own text, outside its children
                    raise SourceError(f"{label}: guide entry is too large")
                inner = text = 0
                seen += 1
                if seen % 10000 == 0 and stopped():
                    raise SourceError(f"{label}: stopped")
                if el.tag == "programme":
                    try:
                        start = parse_xmltv_time(el.get("start", ""))
                        stop = parse_xmltv_time(el.get("stop", "")) if el.get("stop") else start + 1800
                    except ValueError:
                        root.clear()
                        continue
                    if not (0 < start <= MAX_EPOCH and 0 < stop <= MAX_EPOCH):  # an impossible time: skip it
                        root.clear()
                        continue
                    if stop >= keep_from and start <= keep_to:
                        batch.append((
                            el.get("channel", ""), start, stop,
                            title_id((el.findtext("title") or "").strip()),
                            (el.findtext("desc") or "").strip(),
                        ))
                        if len(batch) >= 5000:
                            conn.executemany(insert, batch)
                            total += len(batch)
                            batch.clear()
                            progress(f"{label}: {total:,} programs")
                    root.clear()
                elif el.tag == "channel":
                    if len(xml_ids) >= MAX_GUIDE_CHANNELS:
                        raise SourceError(f"{label}: guide has more than {MAX_GUIDE_CHANNELS:,} channels")
                    cid = el.get("id", "")
                    xml_ids.add(cid)
                    for dn in el.findall("display-name"):
                        if dn.text:
                            display_names.setdefault(dn.text.strip().lower(), cid)
                    root.clear()
                else:
                    root.clear()  # anything else under <tv>: nothing to keep
        if batch:
            conn.executemany(insert, batch)
            total += len(batch)
        _store_incoming(conn, source_id, keep_days)
        link_epg(conn, source_id, xml_ids, display_names)
        conn.execute("UPDATE sources SET epg_updated_at=? WHERE id=?", (now, source_id))
    return total


def link_epg(conn, source_id, xml_ids, display_names):
    """Point each channel at its XMLTV id: tvg-id first, then by display name."""
    updates = []
    for row in conn.execute("SELECT id, name, tvg_id FROM channels WHERE source_id=?", (source_id,)):
        key = row["tvg_id"] if row["tvg_id"] in xml_ids else display_names.get(row["name"].strip().lower(), "")
        updates.append((key or row["tvg_id"], row["id"]))
    conn.executemany("UPDATE channels SET epg_key=? WHERE id=?", updates)


# Refresh

def store_channels(conn, source_id, channels):
    with conn:
        conn.execute("DELETE FROM channels WHERE source_id=?", (source_id,))
        conn.executemany(
            "INSERT INTO channels(source_id, num, name, grp, logo, url, tvg_id, epg_key, skey, stream_id, archive_days,"
            " catchup_mode, catchup_source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (source_id, i, c["name"], c["grp"], c["logo"], c["url"], c["tvg_id"], c["tvg_id"], search_key(c["name"]),
                 c.get("stream_id", 0), c.get("archive_days", 0), c.get("catchup_mode", ""), c.get("catchup_source", ""))
                for i, c in enumerate(channels, 1)
            ],
        )
        conn.execute("UPDATE sources SET updated_at=? WHERE id=?", (int(time.time()), source_id))


def store_clock(conn, source_id, clock):
    if clock:
        with conn:
            conn.execute("UPDATE sources SET server_tz=?, server_offset=? WHERE id=?", (*clock, source_id))


def store_vod(conn, source_id, kind, items):
    """Replace one source's movies or series, keeping details already fetched on demand."""
    with conn:
        kept = {
            r["xid"]: (r["plot"], r["info"], r["info_at"])
            for r in conn.execute(
                "SELECT xid, plot, info, info_at FROM vod WHERE source_id=? AND kind=? AND info_at>0",
                (source_id, kind))
        }
        conn.execute("DELETE FROM vod WHERE source_id=? AND kind=?", (source_id, kind))
        rows = []
        for i, it in enumerate(items, 1):
            plot, info, info_at = kept.get(it["xid"], ("", "", 0))
            rows.append((source_id, kind, it["xid"], i, it["name"], it["cat"], it["poster"], it["year"],
                         it["rating"], it["url"], plot or it["plot"], info, info_at, it.get("added", 0),
                         search_key(it["name"])))
        conn.executemany(
            "INSERT INTO vod(source_id, kind, xid, num, name, cat, poster, year, rating, url, plot, info, info_at,"
            " added, skey) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )


def store_m3u_episodes(conn, source_id, episodes):
    with conn:
        conn.execute("DELETE FROM episodes WHERE source_id=?", (source_id,))
        conn.executemany(
            "INSERT INTO episodes(source_id, series_xid, season, episode, xid, title, url, still)"
            " VALUES(?,?,?,?,?,?,?,?)",
            [(source_id, e["series_xid"], e["season"], e["episode"], e["xid"], e["title"], e["url"], e["still"])
             for e in episodes],
        )


def refresh_source(conn, source_id, progress, changed=lambda: None, keep_days=DEFAULT_PAST_DAYS, stopped=lambda: False,
                   parts=PARTS):
    """Update some or all of one playlist: "live" (channels), "guide", "movie", "series" (db.PARTS). Each part is
    fetched on its own, so a slow line can take one at a time. Returns a short status message.

    An M3U playlist is one file holding channels, movies and series alike, so updating any of those loads all three.
    `changed` is called after each stage is stored so the UI can show it right away.
    """
    src = load_source(conn, source_id)
    if src is None:
        return "source removed"
    name, parts = src["name"], set(parts)
    lines, failures = [], []
    missed_days = not src["history_at"] or src["history_from"] or time.time() - src["epg_updated_at"] > GAP_AGE
    if src["kind"] == "xtream":
        src, note = prefer_https(conn, src, stopped)
        if note:
            failures.append(note)
        auto_epg = xtream_epg_url(src)
        if "live" in parts:
            progress(f"{name}: loading channels")
            account = {}
            channels, _epg, clock = fetch_xtream(src, progress, account)
            store_channels(conn, source_id, channels)
            store_clock(conn, source_id, clock)
            with conn:
                conn.execute("UPDATE sources SET account=? WHERE id=?", (json.dumps(account), source_id))
            mark_updated(conn, source_id, "live")
            lines.append(f"{len(channels):,} channels")
            changed()
        for label, kind, fetch in (("movies", MOVIE, fetch_xtream_movies), ("series", SERIES, fetch_xtream_series)):
            if kind not in parts or stopped():
                continue
            try:
                items = fetch(src, progress)
                store_vod(conn, source_id, kind, items)
                mark_updated(conn, source_id, kind)
                lines.append(f"{len(items):,} {label}")
                changed()
            except Exception as e:  # a VOD failure must not lose live TV
                failures.append(f"{label} failed: {e}")
    elif parts & {"live", MOVIE, SERIES}:
        progress(f"{name}: loading playlist")
        tmp = download(src["url"], src["user_agent"], progress, name, stopped)
        try:
            entries, auto_epg = parse_m3u(tmp, stopped)
        finally:
            os.remove(tmp)
        if not entries:
            raise SourceError(f"{name}: playlist has no channels")
        channels, movies, series, episodes = split_m3u(entries)
        store_clock(conn, source_id, link_xtream_channels(src, channels, stopped))
        store_channels(conn, source_id, channels)
        store_vod(conn, source_id, MOVIE, movies)
        store_vod(conn, source_id, SERIES, series)
        store_m3u_episodes(conn, source_id, episodes)
        set_state(conn, source_id, "auto_epg", auto_epg)
        for part in ("live", MOVIE, SERIES):
            mark_updated(conn, source_id, part)
        lines.append(f"{len(channels):,} channels")
        if movies:
            lines.append(f"{len(movies):,} movies")
        if series:
            lines.append(f"{len(series):,} series")
        changed()
    else:
        auto_epg = get_state(conn, source_id, "auto_epg")  # named by the playlist when it was last loaded

    if GUIDE in parts and not stopped():
        has_channels = conn.execute("SELECT 1 FROM channels WHERE source_id=? LIMIT 1", (source_id,)).fetchone()
        # The viewer's own guide address may be a file; one named by a playlist must be a web address.
        epg_url = src["epg_url"] or (auto_epg if auto_epg.lower().startswith(WEB_SCHEMES) else "")
        if not epg_url:
            if parts == {GUIDE}:
                failures.append("no TV guide address: add one in Playlists › Edit…")
        elif has_channels:
            try:
                progress(f"{name}: loading TV guide")
                tmp = download(epg_url, src["user_agent"], progress, f"{name} guide", stopped)
                try:
                    count = import_xmltv(conn, source_id, tmp, progress, f"{name} guide", keep_days, stopped)
                finally:
                    os.remove(tmp)
                mark_updated(conn, source_id, GUIDE)
                lines.append(f"{count:,} programs")
            except Exception as e:  # guide failure must not lose the channel list
                failures.append(f"guide failed: {e}")
        if src["kind"] == "xtream" and missed_days and has_channels and not stopped():
            changed()  # this can take minutes: show the new guide first
            try:
                added = fill_gaps(conn, load_source(conn, source_id), progress, keep_days, stopped)
                if added:
                    lines.append(f"{added:,} past programs filled in")
            except Exception as e:  # the guide itself is already in; the next refresh can try again
                failures.append(f"filling in past programs failed: {e}")
    return f"{name}: " + (", ".join(lines) or "nothing new") + "".join(f"  ·  {f}" for f in failures)

"""Playlist (M3U / Xtream Codes), movies/series and XMLTV EPG import.

Runs on a background thread with its own SQLite connection. Downloads are
streamed to a temp file and parsed incrementally so huge EPGs never sit in RAM.
"""
import base64
import calendar
import codecs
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

from . import APP_NAME, APP_VERSION, i18n
from .i18n import tr, trn
from .db import (DEFAULT_PAST_DAYS, GUIDE, MOVIE, PARTS, SERIES, TURNS, get_state, load_source, mark_updated,
                 purge_guide, save_server, search_key, set_state)
from .web import ssl_context

DEFAULT_UA = f"{APP_NAME}/{APP_VERSION}"
EPG_KEEP_FUTURE = 4 * 86400
# Far above any real provider, so a broken or hostile server can't fill the disk or memory.
MAX_DOWNLOAD = 2 << 30
MAX_UNPACKED = 4 << 30
MAX_API_RESPONSE = 512 << 20
# A few bytes of JSON become hundreds of bytes of objects, so counts are capped too, not just bytes.
MAX_API_OBJECTS = 1_000_000    # JSON objects and arrays in one Xtream answer
MAX_M3U_ENTRIES = 1_000_000
PIECE = 256 << 10
MAX_M3U_LINE = 64 << 10
MAX_M3U_FIELD = 4096
MAX_GUIDE_CHANNELS = 200_000
MAX_LINKED_LOGINS = 3
MAX_GUIDE_ITEM = 1000
MAX_GUIDE_TEXT = 256 << 10
# Windows can't show dates outside 1970-3000, so impossible times from a provider are dropped.
MAX_EPOCH = 32503680000
# Time limits, so a server that sends a trickle of data can't keep a refresh (and closing the app) waiting for ever.
READ_TIMEOUT = 30
DOWNLOAD_DEADLINE = 20 * 60
API_DEADLINE = 5 * 60
WEB_SCHEMES = ("http://", "https://")
GAP_AGE = 20 * 3600  # guides reach back about a day, so a longer break than this can leave a hole
FILL_PAUSE = 0.05
FILL_MAX_FAILURES = 3
DEFAULT_CATCHUP_DAYS = 5
CATCHUP_MODES = {
    "default": "default", "append": "append", "shift": "shift", "timeshift": "shift", "xc": "xc", "xtream": "xc",
    "xtreamcodes": "xc", "flussonic": "flussonic", "flussonic-hls": "flussonic", "flussonic-ts": "flussonic",
    "fs": "flussonic",
}
XTREAM_STREAM_RE = re.compile(r"^(https?://[^/]+)/(?:live/)?([^/]+)/([^/]+)/(\d+)(?:\.\w+)?$")
FLUSSONIC_HLS_RE = re.compile(r"^(.+)/(index|video|mono|playlist)\.m3u8(\?.*)?$")
JSON_SPACE_RE = re.compile(r"[ \t\n\r]*")
JSON_AFTER_VALUE = tuple(" \t\n\r,:]}")
CATCHUP_FIELD_RE = re.compile(r"\$?\{(\w+)(?::(\d+))?\}")
# These run on text a provider writes: keep them linear-time (no lazy prefixes).
ATTR_RE = re.compile(r'(?<![\w-])([\w-]+)="([^"]*)"')
YEAR_RE = re.compile(r"[(\[]((?:19|20)\d\d)[)\]]|\s-\s((?:19|20)\d\d)\s*$")
EPISODE_RE = re.compile(r"\bS(?P<season>\d{1,3})\s*(?:[._-]\s*)?E(?P<episode>\d{1,4})", re.I)
MAX_NAME_SCAN = 1024
# Stored in place of the login, so Xtream rows in library.db hold no password; stream_address() puts it back.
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
    t = _int(value)
    return t if 0 < t <= MAX_EPOCH else 0


def _year(name, *candidates):
    for c in candidates:
        if c and re.match(r"^(19|20)\d\d", str(c)):
            return str(c)[:4]
    m = YEAR_RE.search(name or "")
    return (m.group(1) or m.group(2)) if m else ""


def chunks(resp, label, deadline, stopped=lambda: False):
    """read1 returns what has arrived, so the deadline holds even when a server sends a byte at a time."""
    end = time.monotonic() + deadline
    read = resp.read1 if hasattr(resp, "read1") else resp.read
    while chunk := read(1 << 20):
        if stopped():
            raise SourceError(tr("{label}: stopped", label=label))
        if time.monotonic() > end:
            raise SourceError(tr("{label}: the server took longer than {n} minutes, try again later", label=label,
                                 n=deadline // 60))
        yield chunk


def download(url, user_agent, progress, label, stopped=lambda: False):
    fd, tmp = tempfile.mkstemp(prefix="sp_", suffix=".dl")
    os.close(fd)
    try:
        if _is_local(url):
            path = urllib.request.url2pathname(url[7:]) if url.startswith("file://") else url
            shutil.copyfile(path, tmp)
            return tmp
        req = urllib.request.Request(url, headers={"User-Agent": user_agent or DEFAULT_UA})
        with urllib.request.urlopen(req, timeout=READ_TIMEOUT, context=ssl_context()) as resp, open(tmp, "wb") as out:
            done, last = 0, 0.0
            for chunk in chunks(resp, label, DOWNLOAD_DEADLINE, stopped):
                out.write(chunk)
                done += len(chunk)
                if done > MAX_DOWNLOAD:
                    raise SourceError(tr("{label}: download is larger than {n} GB", label=label, n=MAX_DOWNLOAD >> 30))
                if time.monotonic() - last > 0.3:
                    progress(tr("{label}: downloaded {n:.1f} MB", label=label, n=done / 1e6))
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
            raise SourceError(tr("file is larger than {n} GB when unpacked", n=MAX_UNPACKED >> 30))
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
            raise SourceError(tr("{label}: response is larger than {n} MB", label=label, n=MAX_API_RESPONSE >> 20))
    return body


def _split_extinf(line):
    quoted = False
    for i, ch in enumerate(line):
        if ch == '"':
            quoted = not quoted
        elif ch == "," and not quoted:
            return line[:i], line[i + 1:].strip()
    return line, ""


def catchup_fields(attrs, header):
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
                    raise SourceError(tr("playlist has more than {n:,} entries", n=MAX_M3U_ENTRIES))
    return channels, header_epg


def episode_of(name):
    m = EPISODE_RE.search(name[:MAX_NAME_SCAN])
    return m, (name[:m.start()].strip(" \t._|:-") if m else "")


def classify_entry(entry):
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


def xtream_base(server):
    server = server.strip().rstrip("/")
    if not re.match(r"^https?://", server):
        server = "http://" + server
    return server


def json_entries(body):
    """The entries of a JSON list, or (name, entry) of an object, one at a time.

    json.loads would do a big provider's whole list in one go, and the window can't run any Python meanwhile."""
    decoder, scan = codecs.getincrementaldecoder("utf-8")("replace"), json.JSONDecoder().raw_decode
    text, at, read = "", 0, 0

    def more(amount):
        nonlocal text, at, read
        if read >= len(body):
            return False
        pieces = [text[at:]]
        for _ in range(max(1, amount // PIECE)):
            pieces.append(decoder.decode(body[read:read + PIECE], read + PIECE >= len(body)))
            read += PIECE
            if read >= len(body):
                break
        text, at = "".join(pieces), 0
        return True

    def next_char():
        nonlocal at
        while True:
            at = JSON_SPACE_RE.match(text, at).end()
            if at < len(text):
                return text[at]
            if not more(PIECE):
                raise ValueError("the text ends early")

    def value():
        nonlocal at
        next_char()
        while True:
            try:
                found, end = scan(text, at)
            except json.JSONDecodeError:
                if not more(len(text) - at):
                    raise
                continue
            if text[end:end + 1] not in JSON_AFTER_VALUE and more(PIECE):  # a number that goes on in the next piece
                continue
            at = end
            return found

    named = next_char() == "{"
    close = "}" if named else "]"
    if not named and text[at] != "[":
        raise ValueError("neither a list nor an object")
    at += 1
    if next_char() == close:
        at += 1
    else:
        while True:
            name = value() if named else None
            if named:
                if not isinstance(name, str) or next_char() != ":":
                    raise ValueError("an entry without a name")
                at += 1
            found = value()
            yield (name, found) if named else found
            char = next_char()
            at += 1
            if char == close:
                break
            if char != ",":
                raise ValueError("no comma between two entries")
    while JSON_SPACE_RE.match(text, at).end() == len(text):
        if not more(PIECE):
            return
    raise ValueError("more text after the end")


class Xtream:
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

    def _answer(self, action, params):
        label = action or "login"
        url = self.api + (f"&action={action}" if action else "")
        if params:
            url += "&" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": self.src["user_agent"] or DEFAULT_UA})
        try:
            with urllib.request.urlopen(req, timeout=READ_TIMEOUT, context=ssl_context()) as resp:
                body = read_limited(resp, label, stopped=self.stopped)
        except urllib.error.HTTPError as e:
            raise SourceError(tr("{label}: HTTP {code} {reason}", label=label, code=e.code, reason=e.reason)) from None
        except urllib.error.URLError as e:
            raise SourceError(self._redact(f"{label}: {e.reason}")) from None
        except OSError as e:
            raise SourceError(self._redact(f"{label}: {e or type(e).__name__}")) from None
        if sum(body.count(mark, at, at + PIECE) for mark in (b"{", b"[") for at in range(0, len(body), PIECE)
               ) > MAX_API_OBJECTS:
            # Checked before parsing: json.loads alone builds ~24 bytes of objects per byte of '{},{},...'.
            raise SourceError(tr("{label}: the server sent more than {n:,} entries", label=label, n=MAX_API_OBJECTS))
        return body

    def _not_json(self, label, body):
        text = body[:1024].decode("utf-8", "replace").strip()
        if not text:
            return SourceError(tr("{label}: empty response from server", label=label))
        snippet = re.sub(r"\s+", " ", text[:80])
        return SourceError(self._redact(tr("{label}: server did not return JSON ({snippet})",
                                           label=label, snippet=repr(snippet))))

    def call(self, action=None, **params):
        label = action or "login"
        body = self._answer(action, params)
        try:
            data = json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            raise self._not_json(label, body) from None
        if action and isinstance(data, dict) and "user_info" in data and "info" not in data:
            # Panels answer unknown actions with the account info.
            raise SourceError(tr("{label}: not supported by this provider", label=label))
        return data

    def items(self, action, **params):
        """The entries of a list that can be long. Some panels return a dict keyed by index, or null when empty."""
        return self._entries(action, self._answer(action, params))

    def _entries(self, action, body):
        if body[:100].strip() in (b"null", b"false", b'""'):
            return
        try:
            for entry in TURNS.gently(json_entries(body)):
                if isinstance(entry, tuple):
                    name, entry = entry
                    if name == "user_info":
                        raise SourceError(tr("{label}: not supported by this provider", label=action))
                if isinstance(entry, dict):
                    yield entry
        except ValueError:
            raise self._not_json(action, body) from None

    def login(self):
        info = self.call()
        user_info = info.get("user_info") if isinstance(info, dict) else None
        if not isinstance(user_info, dict):
            raise SourceError(tr("login: unexpected response (is this an Xtream Codes server?)"))
        if str(user_info.get("auth")) == "0":
            raise SourceError(tr("Xtream login rejected (check username/password)"))
        status = str(user_info.get("status") or "")
        if status and status.lower() not in ("active", "trial"):
            raise SourceError(tr("Xtream account status: {status}", status=status))
        return info

    def categories(self, action):
        return {str(c.get("category_id")): c.get("category_name") or "" for c in self.items(action)}

    def stream_url(self, kind, stream_id, ext):
        return f"{self.base}/{kind}/{USER_TOKEN}/{PASS_TOKEN}/{stream_id}.{ext or 'mp4'}"


PLAIN_HTTP_NOTE = tr("the server only answers over http, so its login is sent unencrypted")


def prefer_https(conn, src, stopped=lambda: False):
    """Tries https first, so the login doesn't cross the network in the clear."""
    address = (src.get("url") or "").strip()
    if src.get("kind") != "xtream" or not address or re.match(r"^https?://", address):
        return src, ""
    for scheme in ("https://", "http://"):
        candidate = dict(src, url=scheme + address)
        try:
            Xtream(candidate, stopped).login()
        except (SourceError, ValueError):
            continue
        save_server(conn, src["id"], candidate["url"], xtream_base(address), xtream_base(candidate["url"]))
        return load_source(conn, src["id"]), "" if scheme == "https://" else PLAIN_HTTP_NOTE
    return src, ""


def stream_address(src, url):
    """The login goes only to that account's own server; any other address comes back without it."""
    if not url or USER_TOKEN not in url and PASS_TOKEN not in url:
        return url
    src = src or {}
    if src.get("kind") != "xtream" or not src.get("url") or not url.startswith(xtream_base(src["url"]) + "/"):
        return url.replace(USER_TOKEN, "").replace(PASS_TOKEN, "")
    return (url.replace(USER_TOKEN, urllib.parse.quote(src.get("username") or "", safe=""))
            .replace(PASS_TOKEN, urllib.parse.quote(src.get("password") or "", safe="")))


def account_summary(info):
    user = info.get("user_info") if isinstance(info, dict) else None
    user = user if isinstance(user, dict) else {}
    return {"expires": _epoch(user.get("exp_date")), "max_connections": _int(user.get("max_connections")),
            "active_connections": _int(user.get("active_cons")), "status": str(user.get("status") or ""),
            "trial": str(user.get("is_trial")) == "1", "checked": int(time.time())}


def server_clock(info):
    server = info.get("server_info") if isinstance(info, dict) else None
    server = server if isinstance(server, dict) else {}
    try:
        offset = calendar.timegm(time.strptime(server["time_now"], "%Y-%m-%d %H:%M:%S")) - int(server["timestamp_now"])
    except (KeyError, TypeError, ValueError):
        offset = 0
    return str(server.get("timezone") or ""), offset


def server_time(epoch, zone, offset):
    """The zone name follows clock changes; a fixed offset can't."""
    try:
        return datetime.fromtimestamp(epoch, ZoneInfo(zone))
    except (KeyError, ValueError, OSError, OverflowError):
        try:
            return datetime.fromtimestamp(epoch + offset, timezone.utc)
        except (ValueError, OSError, OverflowError):
            return datetime.fromtimestamp(epoch, timezone.utc)


def fill_catchup_template(template, start, minutes):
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
    mode, url = channel["catchup_mode"], stream_address(src, channel["url"])
    if mode == "xc":
        m = XTREAM_STREAM_RE.match(url)
        if not m:
            raise SourceError(tr("this channel's catch-up address isn't one the app understands"))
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
    x = Xtream(src)
    info = x.login()
    clock = server_clock(info)
    if account is not None:
        account.update(account_summary(info))
    progress(tr("{name}: loading categories", name=src['name']))
    names = x.categories("get_live_categories")
    progress(tr("{name}: loading channels", name=src['name']))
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
        for s in streams if s.get("stream_id") is not None
    ]
    return channels, xtream_epg_url(src), clock


def xtream_epg_url(src):
    x = Xtream(src)
    return f"{x.base}/xmltv.php?" + urllib.parse.urlencode({"username": x.user, "password": x.password})


def link_xtream_channels(src, channels, stopped=lambda: False):
    """Only MAX_LINKED_LOGINS are asked: a playlist can't send the app to any number of servers."""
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
            continue
        for channel, stream_id in found:
            stream = streams.get(stream_id)
            if stream:
                channel.update(stream_id=_int(stream_id), **archive_of(stream))
    return clock


def archive_of(stream):
    days = _int(stream.get("tv_archive_duration")) if str(stream.get("tv_archive")) == "1" else 0
    return {"archive_days": days, "catchup_mode": "xc" if days else ""}


def _decoded(text):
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
            progress(tr("{name}: filling in past programs, {n:,} channels to go",
                        name=src['name'], n=len(channels) - i + 1))
        try:
            data = x.call("get_simple_data_table", stream_id=channel["stream_id"])
            failures = 0
        except SourceError:
            failures += 1
            if failures >= FILL_MAX_FAILURES:
                raise
            continue
        found = []
        for p in (data.get("epg_listings") or []) if isinstance(data, dict) else []:
            start, stop = _int(p.get("start_timestamp")), _int(p.get("stop_timestamp"))
            if 0 < start < stop <= now and stop >= keep_from:
                found.append((start, stop, _decoded(p.get("title")), _decoded(p.get("description"))))
        with TURNS.background(conn):
            rows = [(source_id, channel["epg_key"], start, stop, title_id(title), descr,
                     source_id, channel["epg_key"], start, stop) for start, stop, title, descr in found]
            added += conn.executemany(
                "INSERT OR IGNORE INTO programmes SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM programmes q"
                " INDEXED BY ix_programmes_ends WHERE q.source_id=? AND q.epg_key=? AND q.stop>? AND q.start<?)",
                rows).rowcount
            conn.execute("UPDATE sources SET history_from=? WHERE id=?", (channel["epg_key"], source_id))
        time.sleep(FILL_PAUSE)
    with TURNS.background(conn):
        conn.execute("UPDATE sources SET history_from='', history_at=? WHERE id=?", (now, source_id))
    return added


def fetch_xtream_movies(src, progress):
    x = Xtream(src)
    progress(tr("{name}: loading movie categories", name=src['name']))
    names = x.categories("get_vod_categories")
    progress(tr("{name}: loading movies", name=src['name']))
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
    progress(tr("{name}: loading series categories", name=src['name']))
    names = x.categories("get_series_categories")
    progress(tr("{name}: loading series", name=src['name']))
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
    info = _info_dict(Xtream(src).call("get_vod_info", vod_id=xid))
    details = {
        "genre": info.get("genre") or "",
        "cast": info.get("cast") or info.get("actors") or "",
        "director": info.get("director") or "",
        "duration": _int(info.get("duration_secs")),
        "released": info.get("releasedate") or info.get("release_date") or "",
        "rating": str(info.get("rating") or ""),
    }
    with TURNS.background(conn):
        _save_info(conn, src["id"], MOVIE, xid, details, info.get("plot") or info.get("description") or "")


def fetch_series_info(conn, src, series_xid):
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
    with TURNS.background(conn):
        conn.execute("DELETE FROM episodes WHERE source_id=? AND series_xid=?", (src["id"], series_xid))
        conn.executemany("INSERT INTO episodes VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        _save_info(conn, src["id"], SERIES, series_xid, details, info.get("plot") or "")
    return len(rows)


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
    """A feed reaches back about a day, so earlier rows stay and the history builds up here."""
    with conn:
        conn.execute("CREATE INDEX IF NOT EXISTS temp.ix_incoming ON incoming(epg_key, start)")
    keys = conn.execute("SELECT DISTINCT epg_key FROM incoming").fetchall()

    def store(some):
        for (key,) in some:
            conn.execute("DELETE FROM programmes WHERE source_id=? AND epg_key=? AND start>="
                         "(SELECT MIN(start) FROM incoming WHERE epg_key=?)", (source_id, key, key))
            conn.execute("INSERT OR IGNORE INTO epg_titles(source_id, title, skey) SELECT ?, title, skey"
                         " FROM incoming_titles WHERE id IN (SELECT title_id FROM incoming WHERE epg_key=?)",
                         (source_id, key))
            conn.execute("INSERT OR REPLACE INTO programmes SELECT ?, i.epg_key, i.start, i.stop, t.id, i.descr"
                         " FROM incoming i CROSS JOIN incoming_titles n ON n.id=i.title_id"
                         " CROSS JOIN epg_titles t ON t.source_id=? AND t.title=n.title WHERE i.epg_key=?",
                         (source_id, source_id, key))

    TURNS.steps(conn, keys, store, size=4)
    purge_guide(conn, keep_days)


def _title_ids(conn, source_id):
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
    display_names = {}
    xml_ids = set()
    batch, total = [], 0
    titles, new_titles = {}, []

    def title_id(title):
        if title not in titles:
            titles[title] = len(titles) + 1
            new_titles.append((titles[title], title, search_key(title)))
        return titles[title]

    def flush():
        nonlocal total
        with conn:  # only the temporary tables, which nobody waits for
            conn.executemany("INSERT INTO incoming_titles VALUES(?,?,?)", new_titles)
            conn.executemany("INSERT INTO incoming VALUES(?,?,?,?,?)", batch)
        total += len(batch)
        batch.clear()
        new_titles.clear()

    try:
        with conn:
            conn.execute("CREATE TEMP TABLE incoming(epg_key TEXT, start INTEGER, stop INTEGER, title_id INTEGER,"
                         " descr TEXT)")
            conn.execute("CREATE TEMP TABLE incoming_titles(id INTEGER PRIMARY KEY, title TEXT, skey TEXT)")
        with open_maybe_gzip(path) as f:
            events = ET.iterparse(f, events=("start", "end"))
            _, root = next(events)
            depth, inner, text, seen = 1, 0, 0, 0
            for event, el in TURNS.gently(events, 1000):
                if event == "start":
                    depth += 1
                    # Counted as it opens: unclosed elements (<a><a><a>…) stay in the tree until the entry ends.
                    if depth > 2:
                        inner += 1
                        if inner > MAX_GUIDE_ITEM:
                            raise SourceError(tr("{label}: guide entry is too large", label=label))
                    continue
                depth -= 1
                if depth > 1:
                    text += len(el.text or "") + len(el.tail or "")
                    if text > MAX_GUIDE_TEXT:
                        raise SourceError(tr("{label}: guide entry is too large", label=label))
                    continue
                if text + len(el.text or "") > MAX_GUIDE_TEXT:
                    raise SourceError(tr("{label}: guide entry is too large", label=label))
                inner = text = 0
                seen += 1
                if seen % 10000 == 0 and stopped():
                    raise SourceError(tr("{label}: stopped", label=label))
                if el.tag == "programme":
                    try:
                        start = parse_xmltv_time(el.get("start", ""))
                        stop = parse_xmltv_time(el.get("stop", "")) if el.get("stop") else start + 1800
                    except ValueError:
                        root.clear()
                        continue
                    if not (0 < start <= MAX_EPOCH and 0 < stop <= MAX_EPOCH):
                        root.clear()
                        continue
                    if stop >= keep_from and start <= keep_to:
                        batch.append((
                            el.get("channel", ""), start, stop,
                            title_id((el.findtext("title") or "").strip()),
                            (el.findtext("desc") or "").strip(),
                        ))
                        if len(batch) >= 5000:
                            flush()
                            progress(i18n.shown(f"{i18n.iso(label)}: {count_text(GUIDE, total)}"))
                    root.clear()
                elif el.tag == "channel":
                    if len(xml_ids) >= MAX_GUIDE_CHANNELS:
                        raise SourceError(tr("{label}: guide has more than {n:,} channels",
                                             label=label, n=MAX_GUIDE_CHANNELS))
                    cid = el.get("id", "")
                    xml_ids.add(cid)
                    for dn in el.findall("display-name"):
                        if dn.text:
                            display_names.setdefault(dn.text.strip().lower(), cid)
                    root.clear()
                else:
                    root.clear()
        flush()
        _store_incoming(conn, source_id, keep_days)
        link_epg(conn, source_id, xml_ids, display_names)
        with TURNS.background(conn):
            conn.execute("UPDATE sources SET epg_updated_at=? WHERE id=?", (now, source_id))
    finally:
        with conn:
            conn.execute("DROP TABLE IF EXISTS temp.incoming")
            conn.execute("DROP TABLE IF EXISTS temp.incoming_titles")
    return total


def link_epg(conn, source_id, xml_ids, display_names):
    updates = []
    for row in TURNS.gently(conn.execute("SELECT id, name, tvg_id, epg_key FROM channels WHERE source_id=?",
                                         (source_id,))):
        key = row["tvg_id"] if row["tvg_id"] in xml_ids else display_names.get(row["name"].strip().lower(), "")
        if (key or row["tvg_id"]) != row["epg_key"]:
            updates.append((key or row["tvg_id"], row["id"]))
    TURNS.steps(conn, updates, lambda some: conn.executemany("UPDATE channels SET epg_key=? WHERE id=?", some))


def _store_changes(conn, table, columns, stored, rows, key):
    """Makes `table` hold `rows` by writing only what's different: most of a provider's list is the same every day.
    Rows leave last, so the list is never empty on the way. stored: (id, *columns) of the rows there now, last first;
    key: which column tells whether two rows are the same item."""
    there = {}
    for row in TURNS.gently(stored):
        row = tuple(row)
        there.setdefault(row[key + 1], []).append((row[0], hash(row[1:])))
    changed, new = [], []
    for row in TURNS.gently(rows):
        same = there.get(row[key])
        if not same:
            new.append(row)
            continue
        row_id, content = same.pop()
        if content != hash(row):
            changed.append((*row, row_id))
    gone = [(row_id,) for same in there.values() for row_id, _content in same]
    marks = ",".join("?" * len(columns))
    for sql, some_rows in ((f"UPDATE {table} SET {','.join(f'{c}=?' for c in columns)} WHERE rowid=?", changed),
                           (f"INSERT INTO {table}({','.join(columns)}) VALUES({marks})", new),
                           (f"DELETE FROM {table} WHERE rowid=?", gone)):
        TURNS.steps(conn, some_rows, lambda some, sql=sql: conn.executemany(sql, some))


def store_channels(conn, source_id, channels):
    columns = ("source_id", "num", "name", "grp", "logo", "url", "tvg_id", "epg_key", "skey", "stream_id",
               "archive_days", "catchup_mode", "catchup_source")
    # The guide links some channels by name (link_epg), which holds until the provider changes their guide id.
    linked = {r["url"]: (r["tvg_id"], r["epg_key"]) for r in conn.execute(
        "SELECT url, tvg_id, epg_key FROM channels WHERE source_id=? AND epg_key<>tvg_id", (source_id,))}
    rows = []
    for i, c in enumerate(TURNS.gently(channels), 1):
        tvg_id, epg_key = linked.get(c["url"], (None, ""))
        rows.append((source_id, i, c["name"], c["grp"], c["logo"], c["url"], c["tvg_id"],
                     epg_key if tvg_id == c["tvg_id"] else c["tvg_id"], search_key(c["name"]), c.get("stream_id", 0),
                     c.get("archive_days", 0), c.get("catchup_mode", ""), c.get("catchup_source", "")))
    _store_changes(conn, "channels", columns, conn.execute(
        f"SELECT id,{','.join(columns)} FROM channels WHERE source_id=? ORDER BY num DESC", (source_id,)), rows, key=5)
    with TURNS.background(conn):
        conn.execute("UPDATE sources SET updated_at=? WHERE id=?", (int(time.time()), source_id))


def store_clock(conn, source_id, clock):
    if clock:
        with TURNS.background(conn):
            conn.execute("UPDATE sources SET server_tz=?, server_offset=? WHERE id=?", (*clock, source_id))


def store_vod(conn, source_id, kind, items):
    """Details fetched for a title (info, info_at, its plot) stay."""
    columns = ("source_id", "kind", "xid", "num", "name", "cat", "poster", "year", "rating", "url", "plot", "added",
               "skey")
    plots = {r["xid"]: r["plot"] for r in conn.execute(
        "SELECT xid, plot FROM vod WHERE source_id=? AND kind=? AND info_at>0 AND plot<>''", (source_id, kind))}
    rows = [(source_id, kind, it["xid"], i, it["name"], it["cat"], it["poster"], it["year"], it["rating"], it["url"],
             plots.get(it["xid"]) or it["plot"], it.get("added", 0), search_key(it["name"]))
            for i, it in enumerate(TURNS.gently(items), 1)]
    _store_changes(conn, "vod", columns, conn.execute(
        f"SELECT id,{','.join(columns)} FROM vod WHERE source_id=? AND kind=? ORDER BY num DESC", (source_id, kind)),
        rows, key=2)


def store_m3u_episodes(conn, source_id, episodes):
    columns = ("source_id", "series_xid", "season", "episode", "xid", "title", "url", "still")
    rows = [(source_id, e["series_xid"], e["season"], e["episode"], e["xid"], e["title"], e["url"], e["still"])
            for e in episodes]
    _store_changes(conn, "episodes", columns, conn.execute(
        f"SELECT rowid,{','.join(columns)} FROM episodes WHERE source_id=? ORDER BY rowid DESC", (source_id,)),
        rows, key=4)


def count_text(part, n):
    if part == GUIDE:
        return trn("{n} program", "{n:,} programs", n)
    if part == MOVIE:
        return trn("{n} movie", "{n:,} movies", n)
    if part == SERIES:
        return trn("{n} series", "{n:,} series", n)
    return trn("{n} channel", "{n:,} channels", n)


def refresh_source(conn, source_id, progress, changed=lambda: None, keep_days=DEFAULT_PAST_DAYS, stopped=lambda: False,
                   parts=PARTS):
    """Update some or all of one playlist: "live" (channels), "guide", "movie", "series" (db.PARTS). Each part is
    fetched on its own, so a slow line can take one at a time. Returns a short status message.

    An M3U playlist is one file holding channels, movies and series alike, so updating any of those loads all three.
    `changed` is called after each stage is stored so the UI can show it right away.
    """
    src = load_source(conn, source_id)
    if src is None:
        return tr("source removed")
    name, parts = src["name"], set(parts)
    lines, failures = [], []
    missed_days = not src["history_at"] or src["history_from"] or time.time() - src["epg_updated_at"] > GAP_AGE
    if src["kind"] == "xtream":
        src, note = prefer_https(conn, src, stopped)
        if note:
            failures.append(note)
        auto_epg = xtream_epg_url(src)
        if "live" in parts:
            progress(tr("{name}: loading channels", name=name))
            account = {}
            channels, _epg, clock = fetch_xtream(src, progress, account)
            store_channels(conn, source_id, channels)
            store_clock(conn, source_id, clock)
            with TURNS.background(conn):
                conn.execute("UPDATE sources SET account=? WHERE id=?", (json.dumps(account), source_id))
            mark_updated(conn, source_id, "live")
            lines.append(count_text("live", len(channels)))
            changed()
        for kind, fetch in ((MOVIE, fetch_xtream_movies), (SERIES, fetch_xtream_series)):
            if kind not in parts or stopped():
                continue
            try:
                items = fetch(src, progress)
                store_vod(conn, source_id, kind, items)
                mark_updated(conn, source_id, kind)
                lines.append(count_text(kind, len(items)))
                changed()
            except Exception as e:  # a VOD failure must not lose live TV
                failures.append(tr("movies failed: {error}", error=str(e)) if kind == MOVIE else
                                tr("series failed: {error}", error=str(e)))
    elif parts & {"live", MOVIE, SERIES}:
        progress(tr("{name}: loading playlist", name=name))
        tmp = download(src["url"], src["user_agent"], progress, name, stopped)
        try:
            entries, auto_epg = parse_m3u(tmp, stopped)
        finally:
            os.remove(tmp)
        if not entries:
            raise SourceError(tr("{name}: playlist has no channels", name=name))
        channels, movies, series, episodes = split_m3u(entries)
        store_clock(conn, source_id, link_xtream_channels(src, channels, stopped))
        store_channels(conn, source_id, channels)
        store_vod(conn, source_id, MOVIE, movies)
        store_vod(conn, source_id, SERIES, series)
        store_m3u_episodes(conn, source_id, episodes)
        set_state(conn, source_id, "auto_epg", auto_epg)
        for part in ("live", MOVIE, SERIES):
            mark_updated(conn, source_id, part)
        lines.append(count_text("live", len(channels)))
        if movies:
            lines.append(count_text(MOVIE, len(movies)))
        if series:
            lines.append(count_text(SERIES, len(series)))
        changed()
    else:
        auto_epg = get_state(conn, source_id, "auto_epg")

    if GUIDE in parts and not stopped():
        has_channels = conn.execute("SELECT 1 FROM channels WHERE source_id=? LIMIT 1", (source_id,)).fetchone()
        # The viewer's own guide address may be a file; one named by a playlist must be a web address.
        epg_url = src["epg_url"] or (auto_epg if auto_epg.lower().startswith(WEB_SCHEMES) else "")
        if not epg_url:
            if parts == {GUIDE}:
                failures.append(tr("no TV guide address: add one in Playlists › Edit…"))
        elif has_channels:
            try:
                progress(tr("{name}: loading TV guide", name=name))
                tmp = download(epg_url, src["user_agent"], progress, f"{name} guide", stopped)
                try:
                    count = import_xmltv(conn, source_id, tmp, progress, f"{name} guide", keep_days, stopped)
                finally:
                    os.remove(tmp)
                mark_updated(conn, source_id, GUIDE)
                lines.append(count_text(GUIDE, count))
            except Exception as e:  # guide failure must not lose the channel list
                failures.append(tr("guide failed: {error}", error=str(e)))
        if src["kind"] == "xtream" and missed_days and has_channels and not stopped():
            changed()
            try:
                added = fill_gaps(conn, load_source(conn, source_id), progress, keep_days, stopped)
                if added:
                    lines.append(trn("{n} past program filled in", "{n:,} past programs filled in", added))
            except Exception as e:
                failures.append(tr("filling in past programs failed: {error}", error=str(e)))
    done = i18n.comma().join(lines) or tr("nothing new")
    return i18n.shown(f"{i18n.iso(name)}: {done}" + "".join(f"  ·  {f}" for f in failures))

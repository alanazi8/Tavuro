import heapq
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from . import i18n, system, vault
from .i18n import tr, trn


def data_dir() -> Path:
    return system.data_dir()


DB_PATH = data_dir() / "library.db"


class _Turns:
    """SQLite lets one connection write at a time, and an update of a big playlist writes for minutes. It does that in
    steps of about STEP seconds, and between them the window goes first, so a click never waits longer than a step.
    Python runs one thread at a time too, so an update's long loops also pause while the window has something to do."""
    STEP = 0.02
    PAUSE = 0.1
    STUCK = 0.5  # busy for longer than this isn't Python's turn to wait for

    def __init__(self):
        self._writing = threading.RLock()
        self._counting = threading.Lock()
        self._window_waits = 0
        self._busy_since = 0.0

    def window_awake(self):
        self._busy_since = self._busy_since or time.perf_counter()

    def window_idle(self):
        self._busy_since = 0.0

    def let_window(self):
        began = time.perf_counter()
        while (since := self._busy_since) and (now := time.perf_counter()) - since < self.STUCK and now - began < self.PAUSE:
            time.sleep(0.001)

    def gently(self, rows, every=100):
        """The same rows, with a look at the window now and then."""
        for i, row in enumerate(rows):
            if self._busy_since and i % every == 0:
                self.let_window()
            yield row

    @contextmanager
    def window(self, conn):
        with self._counting:
            self._window_waits += 1
        try:
            self._writing.acquire()
        finally:
            with self._counting:
                self._window_waits -= 1
        try:
            with conn:
                yield
        finally:
            self._writing.release()

    @contextmanager
    def background(self, conn):
        while True:
            while self._window_waits:
                time.sleep(0.001)
            self._writing.acquire()
            if not self._window_waits:
                break
            self._writing.release()
        try:
            with conn:
                yield
        finally:
            self._writing.release()

    def steps(self, conn, rows, write, size=100):
        """write(some of the rows), until all are written. How many at once follows from how long the last ones took."""
        at = count = 0
        while at < len(rows):
            self.let_window()
            with self.background(conn):
                began = time.perf_counter()
                write(rows[at:at + size])
            took = time.perf_counter() - began  # with the commit, which can be the longest part
            at += size
            count += 1
            size = max(1, min(5000, int(size * min(2, self.STEP / max(took, 1e-4)))))
            if count % CHECKPOINT_STEPS == 0:
                checkpoint(conn)
        checkpoint(conn)


TURNS = _Turns()
CHECKPOINT_STEPS = 25
WINDOW_CHECKPOINT = 20000  # pages, 80 MB


def checkpoint(conn):
    """Moves finished writes into the main file. That can take a while, but nobody has to wait for it."""
    conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources(
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,              -- 'm3u' or 'xtream'
    url TEXT NOT NULL,               -- playlist URL/path, or Xtream server
    username TEXT NOT NULL DEFAULT '',
    password TEXT NOT NULL DEFAULT '',
    epg_url TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL DEFAULT 0,
    epg_updated_at INTEGER NOT NULL DEFAULT 0,
    server_tz TEXT NOT NULL DEFAULT '',        -- Xtream server's time zone: catch-up URLs use its local time
    server_offset INTEGER NOT NULL DEFAULT 0,  -- seconds ahead of UTC, for a zone name we can't look up
    history_at INTEGER NOT NULL DEFAULT 0,     -- when past programmes were last filled in from the provider
    history_from TEXT NOT NULL DEFAULT '',     -- guide id that filling in reached, while it's unfinished
    account TEXT NOT NULL DEFAULT ''           -- Xtream account details (JSON): expiry, connections, status
);
CREATE TABLE IF NOT EXISTS channels(
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL,
    num INTEGER NOT NULL,
    name TEXT NOT NULL,
    grp TEXT NOT NULL DEFAULT '',
    logo TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    tvg_id TEXT NOT NULL DEFAULT '',
    epg_key TEXT NOT NULL DEFAULT '',
    skey TEXT NOT NULL DEFAULT '',   -- search_key(name)
    stream_id INTEGER NOT NULL DEFAULT 0,    -- Xtream stream id
    archive_days INTEGER NOT NULL DEFAULT 0, -- days of catch-up the provider keeps, 0 for none
    catchup_mode TEXT NOT NULL DEFAULT '',   -- how to reach the archive: xc, default, append, shift or flussonic
    catchup_source TEXT NOT NULL DEFAULT ''  -- the playlist's URL template, for default and append
);
CREATE INDEX IF NOT EXISTS ix_channels_num ON channels(source_id, num);
CREATE INDEX IF NOT EXISTS ix_channels_grp ON channels(source_id, grp, num);
CREATE INDEX IF NOT EXISTS ix_channels_epg ON channels(source_id, epg_key, num);
CREATE INDEX IF NOT EXISTS ix_channels_name ON channels(source_id, name);
CREATE TABLE IF NOT EXISTS epg_titles(  -- each programme title once, so days of guide stay small to store and search
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    skey TEXT NOT NULL DEFAULT '',   -- search_key(title)
    UNIQUE(source_id, title)
);
CREATE TABLE IF NOT EXISTS programmes(
    source_id INTEGER NOT NULL,
    epg_key TEXT NOT NULL,
    start INTEGER NOT NULL,
    stop INTEGER NOT NULL,
    title_id INTEGER NOT NULL,
    descr TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(source_id, epg_key, start)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_programmes_ends ON programmes(source_id, epg_key, stop, title_id);
CREATE INDEX IF NOT EXISTS ix_programmes_when ON programmes(stop, title_id);
CREATE TABLE IF NOT EXISTS favorites(
    source_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY(source_id, name)
);
CREATE TABLE IF NOT EXISTS vod(
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL,
    kind TEXT NOT NULL,              -- 'movie' or 'series'
    xid TEXT NOT NULL,               -- Xtream stream/series id; URL or series key for M3U
    num INTEGER NOT NULL,
    name TEXT NOT NULL,
    cat TEXT NOT NULL DEFAULT '',
    poster TEXT NOT NULL DEFAULT '',
    year TEXT NOT NULL DEFAULT '',
    rating TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',    -- movies only
    plot TEXT NOT NULL DEFAULT '',
    info TEXT NOT NULL DEFAULT '',   -- JSON from get_vod_info / get_series_info
    info_at INTEGER NOT NULL DEFAULT 0,
    added INTEGER NOT NULL DEFAULT 0, -- provider's "added" / "last_modified" time, 0 when unknown
    skey TEXT NOT NULL DEFAULT ''     -- search_key(name)
);
CREATE INDEX IF NOT EXISTS ix_vod_cat ON vod(source_id, kind, cat, num);
CREATE INDEX IF NOT EXISTS ix_vod_xid ON vod(source_id, kind, xid);
CREATE INDEX IF NOT EXISTS ix_vod_num ON vod(source_id, kind, num);
CREATE TABLE IF NOT EXISTS episodes(
    source_id INTEGER NOT NULL,
    series_xid TEXT NOT NULL,
    season INTEGER NOT NULL,
    episode INTEGER NOT NULL,
    xid TEXT NOT NULL,               -- Xtream episode id; URL for M3U
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    plot TEXT NOT NULL DEFAULT '',
    duration INTEGER NOT NULL DEFAULT 0,
    still TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_episodes ON episodes(source_id, series_xid, season, episode);
CREATE INDEX IF NOT EXISTS ix_episodes_xid ON episodes(source_id, xid);
CREATE TABLE IF NOT EXISTS vod_favorites(
    source_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    xid TEXT NOT NULL,
    PRIMARY KEY(source_id, kind, xid)
);
CREATE TABLE IF NOT EXISTS resume(
    source_id INTEGER NOT NULL,
    key TEXT NOT NULL,               -- 'movie:<xid>' or 'episode:<xid>'
    position REAL NOT NULL,
    duration REAL NOT NULL,
    updated INTEGER NOT NULL,
    PRIMARY KEY(source_id, key)
);
CREATE TABLE IF NOT EXISTS continue_hidden(  -- removed from Continue watching until watched again
    source_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    xid TEXT NOT NULL,
    at INTEGER NOT NULL,
    PRIMARY KEY(source_id, kind, xid)
);
CREATE TABLE IF NOT EXISTS group_prefs(  -- per-tab category settings
    source_id INTEGER NOT NULL,
    tab TEXT NOT NULL,               -- 'live', 'movie' or 'series'
    grp TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0,
    pos INTEGER,                     -- place in the custom order, NULL when never arranged
    locked INTEGER NOT NULL DEFAULT 0, -- parental control: needs the PIN
    PRIMARY KEY(source_id, tab, grp)
);
CREATE TABLE IF NOT EXISTS folders(  -- the viewer's own folders in the category list
    source_id INTEGER NOT NULL,
    tab TEXT NOT NULL,
    name TEXT NOT NULL,
    pos INTEGER NOT NULL DEFAULT 0,
    open INTEGER NOT NULL DEFAULT 1, -- expanded in the list
    PRIMARY KEY(source_id, tab, name)
);
CREATE TABLE IF NOT EXISTS folder_groups(  -- which folder a category was moved into (one at most)
    source_id INTEGER NOT NULL,
    tab TEXT NOT NULL,
    grp TEXT NOT NULL,
    folder TEXT NOT NULL,
    PRIMARY KEY(source_id, tab, grp)
);
CREATE TABLE IF NOT EXISTS recent(   -- recently watched channels, by name like favorites
    source_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    at INTEGER NOT NULL,
    PRIMARY KEY(source_id, name)
);
CREATE TABLE IF NOT EXISTS reminders(  -- programmes the viewer asked to be reminded of
    source_id INTEGER NOT NULL,
    epg_key TEXT NOT NULL,
    start INTEGER NOT NULL,
    stop INTEGER NOT NULL,
    title TEXT NOT NULL,
    channel TEXT NOT NULL,           -- channel name: ids change with every refresh
    PRIMARY KEY(source_id, epg_key, start)
);
CREATE TABLE IF NOT EXISTS recordings(  -- programmes recorded, being recorded, or waiting to be (recorder.py)
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL,
    kind TEXT NOT NULL,              -- 'live': recorded as it airs; 'catchup': from the archive; 'movie', 'episode'
    channel TEXT NOT NULL,           -- channel name (ids change with every refresh); a series' name for an episode
    epg_key TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    start INTEGER NOT NULL,
    stop INTEGER NOT NULL,
    status TEXT NOT NULL,            -- scheduled, recording, done, stopped, failed, missed
    path TEXT NOT NULL DEFAULT '',
    size INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    created INTEGER NOT NULL DEFAULT 0,
    xid TEXT NOT NULL DEFAULT ''     -- the movie or episode downloaded
);
CREATE INDEX IF NOT EXISTS ix_recordings_status ON recordings(status, start);
CREATE TABLE IF NOT EXISTS source_state(  -- per playlist: when each part was last updated, and the like
    source_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY(source_id, key)
);
CREATE TABLE IF NOT EXISTS imdb(     -- IMDb rating matched to a movie or series by imdb.py
    source_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    xid TEXT NOT NULL,
    tconst TEXT NOT NULL,
    rating REAL NOT NULL,
    votes INTEGER NOT NULL,
    PRIMARY KEY(source_id, kind, xid)
);
"""

MOVIE, SERIES = "movie", "series"
GUIDE_PAST_DAYS = (1, 3, 7, 14)
DEFAULT_PAST_DAYS = 7
PROGRAMME_MATCHES = 2000
NOT_PLACEHOLDER = "t.skey NOT GLOB 'time*shift [0-9]*' AND t.skey NOT IN ('timeshift', 'time shift')"
# CROSS JOIN fixes the join order: left to choose, SQLite can take half an hour (see tests/test_guide.py).
ON_NOW = (" SELECT p.epg_key, t.title, p.start, p.stop FROM keys k"
          " CROSS JOIN programmes p INDEXED BY ix_programmes_ends ON p.source_id=:sid AND p.epg_key=k.epg_key"
          "  AND p.stop=(SELECT MIN(n.stop) FROM programmes n INDEXED BY ix_programmes_ends"
          "   WHERE n.source_id=:sid AND n.epg_key=k.epg_key AND n.stop>:now)"
          " CROSS JOIN epg_titles t ON t.id=p.title_id WHERE p.start<=:now GROUP BY p.epg_key")
MATCHING_TITLES = f"SELECT t.id FROM epg_titles t WHERE t.source_id=:sid AND t.skey LIKE :q AND {NOT_PLACEHOLDER}"
PROGRAMME_ROWS = (
    " SELECT f.epg_key || ':' || f.start AS pid, c.id, MIN(c.num) AS num, c.name, c.grp, c.logo, c.url, c.epg_key,"
    " c.stream_id, c.archive_days, c.catchup_mode, c.catchup_source, f.start, f.stop, t.title, d.descr FROM found f"
    " CROSS JOIN channels c ON c.source_id=:sid AND c.epg_key=f.epg_key"
    " CROSS JOIN epg_titles t ON t.id=f.title_id"
    " CROSS JOIN programmes d ON d.source_id=f.source_id AND d.epg_key=f.epg_key AND d.start=f.start"
)
CATCHUP_EDGE = 300  # the archive's oldest moment moves on while you watch
CATCHUP_STARTED = 60
WATCHED_TAIL = 90
STARTED_AFTER = 30

LIVE = "live"
EPG = "epg"
CATCHUP = "catchup"
ALL = "__all__"
FAVORITES = "__fav__"
RECENT = "__recent__"
RECENT_MAX = 30
REMINDER_LEAD = 60
REMINDER_GRACE = 600
SECRET_FIELDS = ("url", "username", "password", "epg_url")
SCHEMA_VERSION = 13
GUIDE = "guide"
PARTS = ("live", GUIDE, "movie", "series")
PART_NAMES = {"live": tr("Live TV channels"), GUIDE: tr("TV guide"), "movie": tr("Movies"), "series": tr("Series")}
UPDATE_ON_OPEN, UPDATE_NEVER = 0, -1
UPDATE_CHOICES = [(tr("Every time the app opens"), UPDATE_ON_OPEN), (tr("Every day"), 1)] + [
    (trn("Every day", "Every {n} days", n), n) for n in range(2, 8)] + [(tr("Never (update manually)"), UPDATE_NEVER)]
DEFAULT_UPDATE_DAYS = 1
UPDATE_SLACK = 600  # "every day" shouldn't skip a day because yesterday's update finished a little later
STATE_TABLE = ("CREATE TABLE IF NOT EXISTS source_state(source_id INTEGER NOT NULL, key TEXT NOT NULL,"
               " value TEXT NOT NULL, PRIMARY KEY(source_id, key))")
CONTINUE = "__continue__"
FOLDER = "__folder__:"

CHANNEL_SORTS = {
    "number": (tr("Channel number"), "c.num"),
    "name": (tr("Name A–Z"), "c.num"),
    "name_desc": (tr("Name Z–A"), "c.num"),
    "prefix": (tr("Prefix A–Z"), "c.num"),
    "prefix_desc": (tr("Prefix Z–A"), "c.num"),
}
# IMDb's weighted rating: few votes pull toward the average, so 9.5 from 40 votes doesn't beat 8.6 from a million.
IMDB_MIN_VOTES, IMDB_MEAN = 3000, 6.5
IMDB_SCORE = f"(i.votes * i.rating + {IMDB_MIN_VOTES} * {IMDB_MEAN}) / (i.votes + {IMDB_MIN_VOTES})"
VOD_LIST_COLUMNS = ("v.id, v.kind, v.xid, v.num, v.name, v.cat, v.poster, v.year, v.rating, v.url, v.added,"
                    " r.position, r.duration, i.rating AS imdb_rating, i.votes AS imdb_votes")
VOD_LIST_FROM = (" FROM vod v LEFT JOIN resume r ON r.source_id=v.source_id AND r.key=v.kind || ':' || v.xid"
                 " LEFT JOIN imdb i ON i.source_id=v.source_id AND i.kind=v.kind AND i.xid=v.xid")
VOD_SORTS = {
    "default": (tr("Provider order"), "v.num"),
    "name": (tr("Name A–Z"), "v.num"),
    "name_desc": (tr("Name Z–A"), "v.num"),
    "prefix": (tr("Prefix A–Z"), "v.num"),
    "prefix_desc": (tr("Prefix Z–A"), "v.num"),
    # Xtream ids grow as titles are added, so they order items stored before `added` existed.
    "added": (tr("Recently added"), "v.added DESC, CAST(v.xid AS INTEGER) DESC, v.num DESC"),
    # Some panels send vote counts or 0-100 scores as ratings; those don't count.
    "rating": (tr("Highest rated"),
               "CASE WHEN CAST(v.rating AS REAL) <= 10 THEN CAST(v.rating AS REAL) ELSE 0 END DESC,"
                                " v.num"),
    "imdb": (tr("Highest rated (IMDb)"), f"i.rating IS NULL, {IMDB_SCORE} DESC, v.num"),
    "year": (tr("Newest first (year)"), "CAST(v.year AS INTEGER) DESC, v.num"),
    "year_asc": (tr("Oldest first (year)"), "v.year='', CAST(v.year AS INTEGER), v.num"),
}
GROUP_SORTS = {
    "default": tr("Provider order"),
    "name": tr("Name A–Z"),
    "name_desc": tr("Name Z–A"),
    "prefix": tr("Prefix A–Z"),
    "prefix_desc": tr("Prefix Z–A"),
    "count": tr("Most items first"),
    "custom": tr("Custom order"),
}
SORT_TIPS = {
    "name": tr("By name, skipping provider prefixes such as AR| or 4K-TOP -"),
    "prefix": tr("By the full name: prefixes such as 4K|, AR|, US| in order, then the name"),
    "group_prefix": tr("Numbers first, then categories with Arabic names, then the rest by prefix (AFR|, AL|, US| …)"),
    "imdb": tr("IMDb rating; titles with few votes rank lower"),
    "custom": tr("Your own order: drag categories, or right-click one to move it"),
}
SORT_TIPS["name_desc"], SORT_TIPS["prefix_desc"] = SORT_TIPS["name"], SORT_TIPS["prefix"]


TAG_RE = re.compile(r"^(?:[A-Z0-9][A-Z0-9+&/-]{0,11}\s*[-|:]\s+)+")
LEADING_RE = re.compile(r"^[\W_]+")
SEPARATORS_RE = re.compile(r"[\s|:-]+")
DIGITS_RE = re.compile(r"\d+")


def _natural(text):
    return DIGITS_RE.sub(lambda m: m.group().zfill(10), text.casefold())


def _clean(name):
    # NFKC turns the small "ᴿᴬᵂ ⁶⁰ᶠᵖˢ" style tags into plain letters and digits.
    return LEADING_RE.sub("", unicodedata.normalize("NFKC", name)) or name


def title_key(name):
    text = _clean(name)
    return _natural(LEADING_RE.sub("", TAG_RE.sub("", text)) or text)


def prefix_key(name):
    text = _clean(name)
    tag = TAG_RE.match(text)
    if not tag:
        return _natural(text), ""
    return _natural(SEPARATORS_RE.sub(" ", tag.group()).strip()), title_key(text)


# Arabic letters after NFKD. Others of the script (Persian, Urdu, Kurdish) mark a name as not Arabic.
ARABIC_LETTERS = set(map(chr, range(0x0621, 0x063B))) | set(map(chr, range(0x0641, 0x064B)))
ARABIC_SCRIPT_RE = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿ]")
SEARCH_FOLD = str.maketrans({"ى": "ي", "ی": "ي", "ة": "ه", "ک": "ك", "ـ": None})


def search_key(text):
    text = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text))
    text = "".join(ch for ch in text if not unicodedata.combining(ch) and unicodedata.category(ch) != "Cf")
    return " ".join(text.translate(SEARCH_FOLD).casefold().split())


def is_arabic(text):
    letters = [ch for ch in unicodedata.normalize("NFKD", text) if ARABIC_SCRIPT_RE.match(ch) and ch.isalpha()]
    return bool(letters) and all(ch in ARABIC_LETTERS for ch in letters)


def category_prefix_key(name):
    text = _clean(name)
    if text[:1].isdigit():
        return 0, prefix_key(name)
    if is_arabic(text):
        start = next(i for i, ch in enumerate(text) if ARABIC_SCRIPT_RE.match(ch))
        return 1, (_natural(search_key(text[start:])), title_key(text))
    return 2, prefix_key(name)


NAME_SORTS = {"name": title_key, "name_desc": title_key, "prefix": prefix_key, "prefix_desc": prefix_key}


def sort_in_pieces(rows, key, reverse=False, piece=4000):
    """sorted(), without keeping every other thread waiting while it compares 200,000 names in one go."""
    if len(rows) <= piece:
        return sorted(rows, key=key, reverse=reverse)
    first = lambda pair: pair[0]
    pieces = [sorted(((key(r), r) for r in rows[at:at + piece]), key=first, reverse=reverse)
              for at in range(0, len(rows), piece)]
    return [r for _key, r in heapq.merge(*pieces, key=first, reverse=reverse)]


def sort_by_name(rows, sort, column="name"):
    if sort in NAME_SORTS:
        key = NAME_SORTS[sort]
        return sort_in_pieces(rows, lambda r: key(r[column]), sort.endswith("_desc"))
    return rows


def sort_groups(groups, order, positions=None):
    """Category rows (grp, n) in the chosen GROUP_SORTS order. positions: grp -> place, for "custom"."""
    if order in ("prefix", "prefix_desc"):
        return sorted(groups, key=lambda g: category_prefix_key(g["grp"]), reverse=order == "prefix_desc")
    if order in NAME_SORTS:
        return sort_by_name(groups, order, "grp")
    if order == "count":
        return sorted(groups, key=lambda g: -g["n"])
    if order == "custom" and positions:
        end = len(positions)
        ranked = sorted(enumerate(groups), key=lambda e: positions.get(e[1]["grp"], end + e[0]))
        return [g for _i, g in ranked]
    return list(groups)


def finished(position, duration):
    return bool(duration) and position >= duration - WATCHED_TAIL


def up_next(episodes):
    """The episode to continue with: the last one watched if unfinished, otherwise the one after it.

    `episodes` are rows from Library.episodes, in season/episode order. Returns
    (row, resume) where resume is True for a half-watched episode, or None when
    nothing was watched yet or the last watched episode was the final one.
    """
    watched = [(e["watched_at"], i) for i, e in enumerate(episodes) if e["watched_at"] and (
        e["position"] >= STARTED_AFTER or finished(e["position"], e["watched_duration"]))]
    if not watched:
        return None
    _at, i = max(watched)
    e = episodes[i]
    if not finished(e["position"], e["watched_duration"]):
        return e, True
    return (episodes[i + 1], False) if i + 1 < len(episodes) else None


def catchup_ok(channel, programme, now=None):
    now = time.time() if now is None else now
    days = channel["archive_days"]
    return bool(days) and now - days * 86400 + CATCHUP_EDGE <= programme["start"] <= now - CATCHUP_STARTED


def purge_guide(conn, keep_days):
    old = conn.execute("SELECT source_id, epg_key, start FROM programmes INDEXED BY ix_programmes_when WHERE stop<?"
                       " ORDER BY source_id, epg_key, start",  # neighbors share pages: far less to write
                       (int(time.time()) - keep_days * 86400,)).fetchall()
    TURNS.steps(conn, old, lambda some: conn.executemany(
        "DELETE FROM programmes WHERE source_id=? AND epg_key=? AND start=?", some))
    unused = conn.execute("SELECT id FROM epg_titles WHERE id NOT IN (SELECT title_id FROM programmes)").fetchall()
    TURNS.steps(conn, unused, lambda some: conn.executemany("DELETE FROM epg_titles WHERE id=?", some))


def _move_programmes(conn):
    """Libraries from before 1.9: keep the guide, with each title stored once."""
    conn.create_function("search_key", 1, search_key, deterministic=True)
    with conn:
        conn.execute("INSERT OR IGNORE INTO epg_titles(source_id, title, skey)"
                     " SELECT DISTINCT source_id, title, search_key(title) FROM programmes_old")
        conn.execute("INSERT OR REPLACE INTO programmes"
                     " SELECT o.source_id, o.epg_key, o.start, o.stop, t.id, o.descr FROM programmes_old o"
                     " JOIN epg_titles t ON t.source_id=o.source_id AND t.title=o.title")
        conn.execute("DROP TABLE programmes_old")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute(f"PRAGMA wal_autocheckpoint={WINDOW_CHECKPOINT}")
    columns = {r[1] for r in conn.execute("PRAGMA table_info(vod)")}
    if columns and "added" not in columns:
        conn.execute("ALTER TABLE vod ADD COLUMN added INTEGER NOT NULL DEFAULT 0")
    unkeyed = [t for t in ("channels", "vod")
               if (cols := {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}) and "skey" not in cols]
    for table in unkeyed:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN skey TEXT NOT NULL DEFAULT ''")
    columns = {r[1] for r in conn.execute("PRAGMA table_info(channels)")}
    if columns and "archive_days" not in columns:
        conn.execute("ALTER TABLE channels ADD COLUMN stream_id INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE channels ADD COLUMN archive_days INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE sources ADD COLUMN server_tz TEXT NOT NULL DEFAULT ''")
        conn.execute("ALTER TABLE sources ADD COLUMN server_offset INTEGER NOT NULL DEFAULT 0")
        conn.commit()
    columns = {r[1] for r in conn.execute("PRAGMA table_info(channels)")}
    if columns and "catchup_mode" not in columns:
        conn.execute("ALTER TABLE channels ADD COLUMN catchup_mode TEXT NOT NULL DEFAULT ''")
        conn.execute("ALTER TABLE channels ADD COLUMN catchup_source TEXT NOT NULL DEFAULT ''")
        conn.execute("ALTER TABLE sources ADD COLUMN history_at INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE sources ADD COLUMN history_from TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE sources SET updated_at=0")
        conn.commit()
    if "title" in {r[1] for r in conn.execute("PRAGMA table_info(programmes)")}:
        backup = sqlite3.connect(DB_PATH.with_name(BACKUP_NAME))
        conn.backup(backup)
        backup.close()
        conn.execute("DROP INDEX IF EXISTS ix_programmes")
        conn.execute("ALTER TABLE programmes RENAME TO programmes_old")
    conn.executescript(SCHEMA)
    conn.execute("DROP INDEX IF EXISTS ix_programmes_stop")
    if "account" not in {r[1] for r in conn.execute("PRAGMA table_info(sources)")}:
        conn.execute("ALTER TABLE sources ADD COLUMN account TEXT NOT NULL DEFAULT ''")
    if "xid" not in {r[1] for r in conn.execute("PRAGMA table_info(recordings)")}:
        conn.execute("ALTER TABLE recordings ADD COLUMN xid TEXT NOT NULL DEFAULT ''")
    if "locked" not in {r[1] for r in conn.execute("PRAGMA table_info(group_prefs)")}:
        conn.execute("ALTER TABLE group_prefs ADD COLUMN locked INTEGER NOT NULL DEFAULT 0")
    if conn.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
        with conn:
            conn.execute("UPDATE sources SET updated_at=0 WHERE kind='xtream'")
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    protect_sources(conn)
    scrub_backup(DB_PATH.with_name(BACKUP_NAME))
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='programmes_old'").fetchone():
        _move_programmes(conn)
    if unkeyed:
        conn.create_function("search_key", 1, search_key, deterministic=True)
        with conn:
            for table in unkeyed:
                conn.execute(f"UPDATE {table} SET skey=search_key(name)")
    return conn


def get_state(conn, source_id, key, default=""):
    conn.execute(STATE_TABLE)
    row = conn.execute("SELECT value FROM source_state WHERE source_id=? AND key=?", (source_id, key)).fetchone()
    return row[0] if row else default


def set_state(conn, source_id, key, value):
    with TURNS.background(conn):
        conn.execute(STATE_TABLE)
        conn.execute("INSERT OR REPLACE INTO source_state(source_id, key, value) VALUES(?,?,?)",
                     (source_id, key, str(value)))


def save_server(conn, source_id, url, old_base, new_base):
    with TURNS.background(conn):
        conn.execute("UPDATE sources SET url=? WHERE id=?", (vault.protect(url), source_id))
        if new_base != old_base:
            for table in ("channels", "vod", "episodes"):
                conn.execute(f"UPDATE {table} SET url=? || substr(url, ?) WHERE source_id=? AND substr(url, 1, ?)=?",
                             (new_base, len(old_base) + 1, source_id, len(old_base) + 1, old_base + "/"))


def mark_updated(conn, source_id, part, when=None):
    set_state(conn, source_id, f"updated:{part}", int(time.time() if when is None else when))


def part_times(conn, source_id):
    """{part: when it was last updated (epoch, 0 = never)}. Libraries from before 1.16 kept only the channel list's
    and the guide's times, which stand in until each part has its own."""
    row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    keys = row.keys() if row is not None else []
    old = {"live": row["updated_at"] if "updated_at" in keys else 0,
           GUIDE: row["epg_updated_at"] if "epg_updated_at" in keys else 0}
    old["movie"] = old["series"] = old["live"]
    return {part: int(get_state(conn, source_id, f"updated:{part}", old[part]) or 0) for part in PARTS}


def parts_due(conn, policies, opening, now=None):
    """{source id: {parts to update}} by the viewer's schedule. policies: {part: UPDATE_ON_OPEN, a number of days, or
    UPDATE_NEVER}; opening: the app is starting (UPDATE_ON_OPEN parts are due then, and only then). A part never
    loaded is due unless it's set to never, and so is a guide whose filling in of past programs was cut short."""
    now = time.time() if now is None else now
    due = {}
    for source in conn.execute("SELECT id, history_from FROM sources").fetchall():
        times = part_times(conn, source["id"])
        for part in PARTS:
            policy = policies.get(part, DEFAULT_UPDATE_DAYS)
            if policy == UPDATE_NEVER:
                continue
            if not times[part] or (part == GUIDE and source["history_from"]):
                hit = True
            elif policy == UPDATE_ON_OPEN:
                hit = opening
            else:
                hit = now - times[part] >= policy * 86400 - UPDATE_SLACK
            if hit:
                due.setdefault(source["id"], set()).add(part)
    return due


def decrypted(row):
    if row is None:
        return None
    src = dict(row)
    for key in SECRET_FIELDS:
        if key in src:
            src[key] = vault.unprotect(src[key])
    return src


def load_source(conn, source_id):
    return decrypted(conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone())


BACKUP_NAME = "library-before-1.9.db"


def scrub_backup(path):
    """Before 1.13 logins were stored as typed: blank them in the old copy."""
    if not path.exists():
        return
    try:
        b = sqlite3.connect(path)
        try:
            tables = {r[0] for r in b.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            blank = []
            if "sources" in tables:
                cols = {r[1] for r in b.execute("PRAGMA table_info(sources)")} & set(SECRET_FIELDS)
                if cols:
                    blank.append(("sources", cols))
            for table in ("channels", "vod", "episodes"):
                if table in tables and "url" in {r[1] for r in b.execute(f"PRAGMA table_info({table})")}:
                    blank.append((table, {"url"}))
            pending = any(b.execute(f"SELECT 1 FROM {t} WHERE " + " OR ".join(f"{c}<>''" for c in cols)
                                    + " LIMIT 1").fetchone() for t, cols in blank)
            if pending:
                with b:
                    for table, cols in blank:
                        b.execute(f"UPDATE {table} SET " + ", ".join(f"{c}=''" for c in cols))
                b.execute("VACUUM")  # rewrite the file so the old values aren't left in free pages
        finally:
            b.close()
    except sqlite3.Error:
        pass


def protect_sources(conn):
    """Encrypt addresses and logins still stored as plain text (libraries from before 1.13).
    Skipped without a keyring."""
    if not vault.available():
        return
    updates = []
    for row in conn.execute("SELECT id, " + ", ".join(SECRET_FIELDS) + " FROM sources"):
        values = [row[k] for k in SECRET_FIELDS]
        if any(v and not vault.is_protected(v) for v in values):
            updates.append([vault.protect(v) for v in values] + [row["id"]])
    if updates:
        with conn:
            conn.executemany("UPDATE sources SET " + ", ".join(f"{k}=?" for k in SECRET_FIELDS) + " WHERE id=?",
                             updates)


class Library:
    def __init__(self):
        self.conn = connect()
        self.show_hidden = False
        self.unlocked = False

    def _visible(self, column):
        hide = ([] if self.show_hidden else ["hidden=1"]) + ([] if self.unlocked else ["locked=1"])
        if not hide:
            return ""
        return (f" AND {column} NOT IN (SELECT grp FROM group_prefs"
                f" WHERE source_id=:sid AND tab=:tab AND ({' OR '.join(hide)}))")

    def _unlocked_only(self, column):
        if self.unlocked:
            return ""
        return (f" AND {column} NOT IN (SELECT grp FROM group_prefs"
                " WHERE source_id=:sid AND tab=:tab AND locked=1)")

    def sources(self):
        return [decrypted(r) for r in self.conn.execute("SELECT * FROM sources ORDER BY id")]

    def source(self, source_id):
        return load_source(self.conn, source_id)

    def add_source(self, name, kind, url, username="", password="", epg_url="", user_agent=""):
        p = vault.protect
        cur = self.conn.execute(
            "INSERT INTO sources(name, kind, url, username, password, epg_url, user_agent)"
            " VALUES(?,?,?,?,?,?,?)",
            (name, kind, p(url), p(username), p(password), p(epg_url), user_agent),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_source(self, source_id, name, url, username="", password="", epg_url="", user_agent="", **_kind):
        old = self.source(source_id)
        fields = dict(url=url, username=username, password=password, epg_url=epg_url, user_agent=user_agent)
        changed = any(old[k] != v for k, v in fields.items())
        p = vault.protect
        with TURNS.window(self.conn):
            self.conn.execute(
                "UPDATE sources SET name=?, url=?, username=?, password=?, epg_url=?, user_agent=? WHERE id=?",
                (name, p(url), p(username), p(password), p(epg_url), user_agent, source_id))
        return changed

    def remove_source(self, source_id):
        with TURNS.window(self.conn):
            for table in ("channels", "programmes", "epg_titles", "favorites", "vod", "episodes", "vod_favorites",
                          "resume", "continue_hidden", "group_prefs", "imdb", "folders", "folder_groups", "recent",
                          "reminders", "source_state"):
                self.conn.execute(f"DELETE FROM {table} WHERE source_id=?", (source_id,))
            self.conn.execute("DELETE FROM recordings WHERE source_id=? AND status='scheduled'", (source_id,))
            self.conn.execute("DELETE FROM sources WHERE id=?", (source_id,))

    @staticmethod
    def _in_groups(column, groups, args):
        names = {f"g{i}": g for i, g in enumerate(groups)}
        args.update(names)
        return f" AND {column} IN ({','.join(':' + k for k in names) or 'NULL'})"

    def groups(self, source_id):
        return self.conn.execute(
            "SELECT grp, COUNT(*) AS n FROM channels WHERE source_id=?"
            " GROUP BY grp ORDER BY MIN(num)",
            (source_id,),
        ).fetchall()

    def channel_count(self, source_id):
        return self.conn.execute(
            "SELECT COUNT(*) FROM channels c WHERE source_id=:sid" + self._visible("c.grp"),
            {"sid": source_id, "tab": LIVE},
        ).fetchone()[0]

    def size(self):
        """About how many rows a search has to look through: the highest ids, because counting takes a while."""
        return sum(self.conn.execute(f"SELECT MAX(id) FROM {table}").fetchone()[0] or 0
                   for table in ("channels", "vod", "epg_titles"))

    def channels(self, source_id, group=ALL, search=None, sort="number"):
        args = {"sid": source_id, "now": int(time.time()), "tab": LIVE}
        if search:
            where = " AND c.skey LIKE :q" + self._visible("c.grp")
            args["q"] = f"%{search_key(search)}%"
        elif isinstance(group, (list, tuple)):
            where = self._in_groups("c.grp", group, args)
        elif group == FAVORITES:
            where = " AND c.name IN (SELECT name FROM favorites WHERE source_id=:sid)" + self._unlocked_only("c.grp")
        elif group == RECENT:
            where = " AND c.name IN (SELECT name FROM recent WHERE source_id=:sid)" + self._unlocked_only("c.grp")
        elif group == ALL:
            where = self._visible("c.grp")
        else:
            where = " AND c.grp=:grp"
            args["grp"] = group
        rows = self.conn.execute(
            "SELECT c.id, c.num, c.name, c.grp, c.logo, c.url, c.epg_key, c.stream_id, c.archive_days, c.catchup_mode,"
            " c.catchup_source FROM channels c WHERE c.source_id=:sid" + where
            + " ORDER BY " + CHANNEL_SORTS.get(sort, CHANNEL_SORTS["number"])[1], args).fetchall()
        on_now = {r["epg_key"]: r for r in self.conn.execute(
            "WITH keys AS (SELECT DISTINCT c.epg_key FROM channels c WHERE c.source_id=:sid AND c.epg_key<>''" + where
            + ")" + ON_NOW, args)}
        rows = [dict(r, now_title=o["title"], now_start=o["start"], now_stop=o["stop"]) if (o := on_now.get(r["epg_key"]))
                else dict(r, now_title=None, now_start=None, now_stop=None) for r in rows]
        if group == RECENT and not search:
            when = self.recent_times(source_id)
            seen, ordered = set(), []
            for r in sorted(rows, key=lambda r: (-when.get(r["name"], 0), r["num"])):
                if r["name"] not in seen:
                    seen.add(r["name"])
                    ordered.append(r)
            return ordered
        return sort_by_name(rows, sort)

    def recent_times(self, source_id):
        return {r[0]: r[1] for r in self.conn.execute("SELECT name, at FROM recent WHERE source_id=?", (source_id,))}

    def add_recent(self, source_id, name):
        with TURNS.window(self.conn):
            self.conn.execute("INSERT OR REPLACE INTO recent(source_id, name, at) VALUES(?,?,?)",
                              (source_id, name, int(time.time())))
            self.conn.execute("DELETE FROM recent WHERE source_id=? AND name NOT IN (SELECT name FROM recent"
                              " WHERE source_id=? ORDER BY at DESC LIMIT ?)", (source_id, source_id, RECENT_MAX))

    def clear_recent(self, source_id):
        with TURNS.window(self.conn):
            self.conn.execute("DELETE FROM recent WHERE source_id=?", (source_id,))

    def recent_count(self, source_id):
        return self.conn.execute(
            "SELECT COUNT(DISTINCT c.name) FROM channels c WHERE c.source_id=:sid AND c.name IN"
            " (SELECT name FROM recent WHERE source_id=:sid)" + self._unlocked_only("c.grp"),
            {"sid": source_id, "tab": LIVE}).fetchone()[0]

    def reminder_keys(self, source_id):
        return {(r[0], r[1]) for r in self.conn.execute(
            "SELECT epg_key, start FROM reminders WHERE source_id=?", (source_id,))}

    def toggle_reminder(self, source_id, channel_name, programme):
        key = (source_id, programme["epg_key"], programme["start"])
        with TURNS.window(self.conn):
            deleted = self.conn.execute("DELETE FROM reminders WHERE source_id=? AND epg_key=? AND start=?",
                                        key).rowcount
            if not deleted:
                self.conn.execute("INSERT INTO reminders(source_id, epg_key, start, stop, title, channel)"
                                  " VALUES(?,?,?,?,?,?)", (*key, programme["stop"], programme["title"] or "",
                                                           channel_name))
        return not deleted

    def due_reminders(self, now=None):
        """Reminders are taken off the list as they're returned."""
        now = int(time.time() if now is None else now)
        if not self.conn.execute("SELECT 1 FROM reminders WHERE start<=? LIMIT 1", (now + REMINDER_LEAD,)).fetchone():
            return []
        with TURNS.window(self.conn):
            rows = self.conn.execute("SELECT * FROM reminders WHERE start<=? AND start>? ORDER BY start",
                                     (now + REMINDER_LEAD, now - REMINDER_GRACE)).fetchall()
            self.conn.execute("DELETE FROM reminders WHERE start<=?", (now + REMINDER_LEAD,))
        return rows

    def add_recording(self, source_id, kind, channel_name, programme, status="scheduled", xid=""):
        if xid:
            exists = self.conn.execute(
                "SELECT id FROM recordings WHERE source_id=? AND kind=? AND xid=? AND status IN ('scheduled',"
                " 'recording')", (source_id, kind, xid)).fetchone()
        else:
            exists = self.conn.execute(
                "SELECT id FROM recordings WHERE source_id=? AND channel=? AND start=? AND kind=?"
                " AND status IN ('scheduled', 'recording')",
                (source_id, channel_name, programme["start"], kind)).fetchone()
        if exists:
            return None
        with TURNS.window(self.conn):
            cur = self.conn.execute(
                "INSERT INTO recordings(source_id, kind, channel, epg_key, title, start, stop, status, created, xid)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (source_id, kind, channel_name, programme.get("epg_key") or "", programme.get("title") or "",
                 int(programme["start"]), int(programme["stop"]), status, int(time.time()), xid))
        return cur.lastrowid

    def downloaded(self, source_id, kind, xid):
        return self.conn.execute(
            "SELECT * FROM recordings WHERE source_id=? AND kind=? AND xid=? AND status='done' ORDER BY id DESC"
            " LIMIT 1", (source_id, kind, xid)).fetchone()

    def episode(self, source_id, xid):
        return self.conn.execute("SELECT * FROM episodes WHERE source_id=? AND xid=?", (source_id, xid)).fetchone()

    def recording(self, rec_id):
        return self.conn.execute("SELECT * FROM recordings WHERE id=?", (rec_id,)).fetchone()

    def recordings(self):
        return self.conn.execute(
            "SELECT * FROM recordings ORDER BY status NOT IN ('scheduled', 'recording'),"
            " CASE WHEN status IN ('scheduled', 'recording') THEN start ELSE -start END").fetchall()

    def update_recording(self, rec_id, **fields):
        allowed = {k: v for k, v in fields.items() if k in ("status", "path", "size", "error", "stop")}
        if allowed:
            with TURNS.window(self.conn):
                self.conn.execute(f"UPDATE recordings SET {', '.join(f'{k}=?' for k in allowed)} WHERE id=?",
                                  (*allowed.values(), rec_id))

    def delete_recording(self, rec_id):
        with TURNS.window(self.conn):
            self.conn.execute("DELETE FROM recordings WHERE id=?", (rec_id,))

    def scheduled_recordings(self):
        return self.conn.execute("SELECT * FROM recordings WHERE status='scheduled' ORDER BY start").fetchall()

    def find_recording(self, source_id, channel_name, start):
        return self.conn.execute(
            "SELECT * FROM recordings WHERE source_id=? AND channel=? AND start=? AND status IN ('scheduled',"
            " 'recording') ORDER BY id DESC LIMIT 1", (source_id, channel_name, int(start))).fetchone()

    def running_recording(self, source_id, channel_name):
        return self.conn.execute(
            "SELECT * FROM recordings WHERE source_id=? AND channel=? AND status='recording' AND kind='live'"
            " ORDER BY id DESC LIMIT 1", (source_id, channel_name)).fetchone()

    def recording_keys(self, source_id):
        return {(r[0], r[1]) for r in self.conn.execute(
            "SELECT channel, start FROM recordings WHERE source_id=? AND status IN ('scheduled', 'recording')",
            (source_id,))}

    def channel_by_name(self, source_id, name):
        return self.conn.execute("SELECT * FROM channels WHERE source_id=? AND name=? ORDER BY num LIMIT 1",
                                 (source_id, name)).fetchone()

    def guide_block(self, source_id, keys, start, stop):
        out = {k: [] for k in keys if k}
        wanted = list(out)
        for i in range(0, len(wanted), 400):
            chunk = wanted[i:i + 400]
            rows = self.conn.execute(
                "SELECT p.epg_key, p.start, p.stop, t.title, p.descr FROM programmes p JOIN epg_titles t"
                f" ON t.id=p.title_id WHERE p.source_id=? AND p.epg_key IN ({','.join('?' * len(chunk))})"
                " AND p.stop>? AND p.start<? ORDER BY p.epg_key, p.start", (source_id, *chunk, start, stop))
            for r in rows:
                out[r["epg_key"]].append(dict(r))
        return out

    def channel_by_num(self, source_id, num):
        return self.conn.execute(
            "SELECT * FROM channels WHERE source_id=? AND num=?", (source_id, num)
        ).fetchone()

    def schedule(self, source_id, epg_key, start, stop):
        if not epg_key:
            return []
        return self.conn.execute(
            "SELECT p.start, p.stop, t.title, p.descr FROM programmes p JOIN epg_titles t ON t.id=p.title_id"
            " WHERE p.source_id=? AND p.epg_key=? AND p.stop>? AND p.start<? ORDER BY p.start",
            (source_id, epg_key, start, stop),
        ).fetchall()

    def guide_range(self, source_id, epg_key):
        return tuple(self.conn.execute(
            "SELECT MIN(start), MAX(stop) FROM programmes WHERE source_id=? AND epg_key=?", (source_id, epg_key)
        ).fetchone())

    def search_programmes(self, source_id, text):
        args = {"sid": source_id, "now": int(time.time()), "tab": LIVE, "q": f"%{search_key(text)}%",
                "limit": PROGRAMME_MATCHES}
        # Search the index alone: reading the rows here would load every upcoming description.
        return self.conn.execute(
            "WITH found AS MATERIALIZED (SELECT p.source_id, p.epg_key, p.start, p.stop, p.title_id"
            " FROM programmes p INDEXED BY ix_programmes_when WHERE p.stop>:now AND p.source_id=:sid AND p.title_id IN"
            f" ({MATCHING_TITLES}) ORDER BY p.start LIMIT :limit)"
            + PROGRAMME_ROWS + " WHERE 1=1" + self._visible("c.grp")
            + " GROUP BY f.epg_key, f.start ORDER BY f.start, num", args
        ).fetchall()

    def search_catchup(self, source_id, text):
        args = {"sid": source_id, "tab": LIVE, "q": f"%{search_key(text)}%", "limit": PROGRAMME_MATCHES,
                "now": int(time.time()), "edge": CATCHUP_EDGE}
        visible = self._visible("c.grp")
        return self.conn.execute(
            "WITH keys AS MATERIALIZED (SELECT c.epg_key, MAX(c.archive_days) AS days FROM channels c"
            f" WHERE c.source_id=:sid AND c.archive_days>0 AND c.epg_key<>''{visible}"
            " GROUP BY c.epg_key),"
            " found AS MATERIALIZED (SELECT p.source_id, p.epg_key, p.start, p.stop, p.title_id FROM keys k"
            " CROSS JOIN programmes p INDEXED BY ix_programmes_ends ON p.source_id=:sid AND p.epg_key=k.epg_key"
            "  AND p.stop>:now-k.days*86400 AND p.stop<=:now"
            f" WHERE p.start>=:now-k.days*86400+:edge AND p.title_id IN ({MATCHING_TITLES})"
            " ORDER BY p.start DESC LIMIT :limit)"
            + PROGRAMME_ROWS + f" WHERE c.archive_days>0{visible}"
            " GROUP BY f.epg_key, f.start ORDER BY f.start DESC, num", args
        ).fetchall()

    def guide_stats(self):
        return tuple(self.conn.execute("SELECT COUNT(*), MIN(start) FROM programmes").fetchone())

    def clear_guide(self):
        with TURNS.window(self.conn):
            self.conn.execute("DELETE FROM programmes")
            self.conn.execute("DELETE FROM epg_titles")
            self.conn.execute("UPDATE sources SET epg_updated_at=0, history_at=0, history_from=''")

    def favorite_names(self, source_id):
        rows = self.conn.execute("SELECT name FROM favorites WHERE source_id=?", (source_id,))
        return {r[0] for r in rows}

    def toggle_favorite(self, source_id, name):
        with TURNS.window(self.conn):
            deleted = self.conn.execute(
                "DELETE FROM favorites WHERE source_id=? AND name=?", (source_id, name)
            ).rowcount
            if not deleted:
                self.conn.execute(
                    "INSERT INTO favorites(source_id, name) VALUES(?,?)", (source_id, name)
                )
        return not deleted

    def vod_count(self, source_id, kind):
        return self.conn.execute(
            "SELECT COUNT(*) FROM vod v WHERE source_id=:sid AND kind=:tab" + self._visible("v.cat"),
            {"sid": source_id, "tab": kind},
        ).fetchone()[0]

    def vod_groups(self, source_id, kind):
        return self.conn.execute(
            "SELECT cat AS grp, COUNT(*) AS n FROM vod WHERE source_id=? AND kind=?"
            " GROUP BY cat ORDER BY MIN(num)",
            (source_id, kind),
        ).fetchall()

    def vod_items(self, source_id, kind, group=ALL, search=None, sort="default", keys_only=False):
        if group == CONTINUE and not search:
            rows = self.continue_watching(source_id, kind)
            return [(r["id"], r["xid"]) for r in rows] if keys_only else rows
        columns = VOD_LIST_COLUMNS
        if keys_only:
            columns = "v.id, v.xid" + (", v.name" if sort in NAME_SORTS else "")
        sql = [f"SELECT {columns}{VOD_LIST_FROM} WHERE v.source_id=:sid AND v.kind=:tab"]
        args = {"sid": source_id, "tab": kind}
        if search:
            sql.append(" AND v.skey LIKE :q" + self._visible("v.cat"))
            args["q"] = f"%{search_key(search)}%"
        elif isinstance(group, (list, tuple)):
            sql.append(self._in_groups("v.cat", group, args))
        elif group == FAVORITES:
            sql.append(" AND v.xid IN (SELECT xid FROM vod_favorites WHERE source_id=:sid AND kind=:tab)"
                       + self._unlocked_only("v.cat"))
        elif group == ALL:
            sql.append(self._visible("v.cat"))
        else:
            sql.append(" AND v.cat=:grp")
            args["grp"] = group
        sql.append(" ORDER BY " + VOD_SORTS.get(sort, VOD_SORTS["default"])[1])
        rows = sort_by_name(self.conn.execute("".join(sql), args).fetchall(), sort)
        return [(r[0], r[1]) for r in rows] if keys_only else rows

    def vod_rows(self, source_id, ids):
        found = {}
        ids = list(ids)
        for start in range(0, len(ids), 900):  # SQLite's limit on ? in one statement, with room to spare
            chunk = ids[start:start + 900]
            for row in self.conn.execute(f"SELECT {VOD_LIST_COLUMNS}{VOD_LIST_FROM} WHERE v.source_id=? AND v.id IN"
                                         f" ({','.join('?' * len(chunk))})", (source_id, *chunk)):
                found[row["id"]] = row
        return found

    def vod_item(self, source_id, kind, xid):
        return self.conn.execute(
            "SELECT v.*, i.rating AS imdb_rating, i.votes AS imdb_votes, i.tconst AS imdb_id FROM vod v"
            " LEFT JOIN imdb i ON i.source_id=v.source_id AND i.kind=v.kind AND i.xid=v.xid"
            " WHERE v.source_id=? AND v.kind=? AND v.xid=?", (source_id, kind, xid)
        ).fetchone()

    def locked_groups(self, source_id, tab):
        rows = self.conn.execute(
            "SELECT grp FROM group_prefs WHERE source_id=? AND tab=? AND locked=1", (source_id, tab))
        return {r[0] for r in rows}

    def set_groups_locked(self, source_id, tab, groups, locked):
        with TURNS.window(self.conn):
            self.conn.executemany(
                "INSERT INTO group_prefs(source_id, tab, grp, locked) VALUES(?,?,?,?)"
                " ON CONFLICT(source_id, tab, grp) DO UPDATE SET locked=excluded.locked",
                [(source_id, tab, g, int(locked)) for g in groups])

    def any_locked(self):
        return self.conn.execute("SELECT 1 FROM group_prefs WHERE locked=1 LIMIT 1").fetchone() is not None

    def set_account(self, source_id, account_json):
        with TURNS.window(self.conn):
            self.conn.execute("UPDATE sources SET account=? WHERE id=?", (account_json, source_id))

    def hidden_groups(self, source_id, tab):
        rows = self.conn.execute(
            "SELECT grp FROM group_prefs WHERE source_id=? AND tab=? AND hidden=1", (source_id, tab))
        return {r[0] for r in rows}

    def set_groups_hidden(self, source_id, tab, groups, hidden):
        with TURNS.window(self.conn):
            self.conn.executemany(
                "INSERT INTO group_prefs(source_id, tab, grp, hidden) VALUES(?,?,?,?)"
                " ON CONFLICT(source_id, tab, grp) DO UPDATE SET hidden=excluded.hidden",
                [(source_id, tab, g, int(hidden)) for g in groups])

    def group_positions(self, source_id, tab):
        rows = self.conn.execute(
            "SELECT grp, pos FROM group_prefs WHERE source_id=? AND tab=? AND pos IS NOT NULL", (source_id, tab))
        return {r[0]: r[1] for r in rows}

    def save_group_order(self, source_id, tab, groups):
        with TURNS.window(self.conn):
            self.conn.execute("UPDATE group_prefs SET pos=NULL WHERE source_id=? AND tab=?", (source_id, tab))
            self.conn.executemany(
                "INSERT INTO group_prefs(source_id, tab, grp, pos) VALUES(?,?,?,?)"
                " ON CONFLICT(source_id, tab, grp) DO UPDATE SET pos=excluded.pos",
                [(source_id, tab, g, i) for i, g in enumerate(groups)])

    def folders(self, source_id, tab):
        return self.conn.execute(
            "SELECT name, open FROM folders WHERE source_id=? AND tab=? ORDER BY pos, name", (source_id, tab)
        ).fetchall()

    def folder_members(self, source_id, tab):
        rows = self.conn.execute("SELECT grp, folder FROM folder_groups WHERE source_id=? AND tab=?", (source_id, tab))
        return {r[0]: r[1] for r in rows}

    def add_folder(self, source_id, tab, name):
        with TURNS.window(self.conn):
            pos = self.conn.execute("SELECT COALESCE(MAX(pos), -1) + 1 FROM folders WHERE source_id=? AND tab=?",
                                    (source_id, tab)).fetchone()[0]
            self.conn.execute("INSERT OR IGNORE INTO folders(source_id, tab, name, pos) VALUES(?,?,?,?)",
                              (source_id, tab, name, pos))

    def rename_folder(self, source_id, tab, old, new):
        with TURNS.window(self.conn):
            self.conn.execute("UPDATE folders SET name=? WHERE source_id=? AND tab=? AND name=?",
                              (new, source_id, tab, old))
            self.conn.execute("UPDATE folder_groups SET folder=? WHERE source_id=? AND tab=? AND folder=?",
                              (new, source_id, tab, old))

    def delete_folder(self, source_id, tab, name):
        with TURNS.window(self.conn):
            self.conn.execute("DELETE FROM folders WHERE source_id=? AND tab=? AND name=?", (source_id, tab, name))
            self.conn.execute("DELETE FROM folder_groups WHERE source_id=? AND tab=? AND folder=?",
                              (source_id, tab, name))

    def set_folder_open(self, source_id, tab, name, is_open):
        with TURNS.window(self.conn):
            self.conn.execute("UPDATE folders SET open=? WHERE source_id=? AND tab=? AND name=?",
                              (int(is_open), source_id, tab, name))

    def save_folder_order(self, source_id, tab, names):
        with TURNS.window(self.conn):
            self.conn.executemany("UPDATE folders SET pos=? WHERE source_id=? AND tab=? AND name=?",
                                  [(i, source_id, tab, n) for i, n in enumerate(names)])

    def move_to_folder(self, source_id, tab, group, folder):
        with TURNS.window(self.conn):
            if folder is None:
                self.conn.execute("DELETE FROM folder_groups WHERE source_id=? AND tab=? AND grp=?",
                                  (source_id, tab, group))
            else:
                self.conn.execute("INSERT OR REPLACE INTO folder_groups(source_id, tab, grp, folder) VALUES(?,?,?,?)",
                                  (source_id, tab, group, folder))

    def episodes(self, source_id, series_xid):
        return self.conn.execute(
            "SELECT e.*, r.position, r.duration AS watched_duration, r.updated AS watched_at FROM episodes e"
            " LEFT JOIN resume r ON r.source_id=e.source_id AND r.key='episode:' || e.xid"
            " WHERE e.source_id=? AND e.series_xid=? ORDER BY e.season, e.episode",
            (source_id, series_xid),
        ).fetchall()

    def vod_favorites(self, source_id, kind):
        rows = self.conn.execute(
            "SELECT xid FROM vod_favorites WHERE source_id=? AND kind=?", (source_id, kind)
        )
        return {r[0] for r in rows}

    def toggle_vod_favorite(self, source_id, kind, xid):
        with TURNS.window(self.conn):
            deleted = self.conn.execute(
                "DELETE FROM vod_favorites WHERE source_id=? AND kind=? AND xid=?", (source_id, kind, xid)
            ).rowcount
            if not deleted:
                self.conn.execute(
                    "INSERT INTO vod_favorites(source_id, kind, xid) VALUES(?,?,?)", (source_id, kind, xid)
                )
        return not deleted

    def continue_watching(self, source_id, kind):
        hidden = {(r["xid"]): r["at"] for r in self.conn.execute(
            "SELECT xid, at FROM continue_hidden WHERE source_id=? AND kind=?", (source_id, kind))}
        locked = set() if self.unlocked else self.locked_groups(source_id, kind)
        rows = []
        if kind == MOVIE:
            found = self.conn.execute(
                "SELECT v.id, v.kind, v.xid, v.name, v.cat, v.poster, v.year, v.rating, v.url,"
                " r.position, r.duration, r.updated, i.rating AS imdb_rating, i.votes AS imdb_votes FROM resume r"
                " JOIN vod v ON v.source_id=r.source_id AND v.kind='movie' AND v.xid=substr(r.key, 7)"
                " LEFT JOIN imdb i ON i.source_id=v.source_id AND i.kind=v.kind AND i.xid=v.xid"
                " WHERE r.source_id=? AND r.key LIKE 'movie:%' AND r.position>=?"
                " AND (r.duration=0 OR r.position<r.duration-?) ORDER BY r.updated DESC",
                (source_id, STARTED_AFTER, WATCHED_TAIL))
            for r in found:
                if hidden.get(r["xid"], -1) >= r["updated"] or r["cat"] in locked:
                    continue
                row = dict(r)
                left = (r["duration"] - r["position"]) / 60 if r["duration"] else 0
                row["note"] = tr("{n} min left", n=max(1, round(left))) if left else tr("Started")
                rows.append(row)
            return rows
        recent = self.conn.execute(
            "SELECT e.series_xid, MAX(r.updated) AS at FROM resume r"
            " JOIN episodes e ON e.source_id=r.source_id AND e.xid=substr(r.key, 9)"
            " WHERE r.source_id=? AND r.key LIKE 'episode:%' GROUP BY e.series_xid ORDER BY at DESC LIMIT 300",
            (source_id,)).fetchall()
        for rec in recent:
            if hidden.get(rec["series_xid"], -1) >= rec["at"]:
                continue
            show = self.conn.execute(
                "SELECT v.id, v.kind, v.xid, v.name, v.cat, v.poster, v.year, v.rating, v.url,"
                " i.rating AS imdb_rating, i.votes AS imdb_votes FROM vod v"
                " LEFT JOIN imdb i ON i.source_id=v.source_id AND i.kind=v.kind AND i.xid=v.xid"
                " WHERE v.source_id=? AND v.kind='series' AND v.xid=?", (source_id, rec["series_xid"])).fetchone()
            nxt = up_next(self.episodes(source_id, rec["series_xid"])) if show and show["cat"] not in locked else None
            if nxt is None:
                continue
            e, resume = nxt
            row = dict(show) | {"next_xid": e["xid"], "next_season": e["season"], "updated": rec["at"]}
            if resume:
                left = (e["watched_duration"] - e["position"]) / 60 if e["watched_duration"] else 0
                row["note"] = i18n.join([
                    i18n.episode_code(e["season"], e["episode"]),
                    tr("{n} min left", n=max(1, round(left))) if left else ""], " · ")
                row["position"], row["duration"] = e["position"], e["watched_duration"]
            else:
                row["note"] = tr("Next: {episode}", episode=i18n.episode_code(e["season"], e["episode"]))
                row["position"] = row["duration"] = None
            rows.append(row)
        return rows

    def hide_from_continue(self, source_id, kind, xid):
        with TURNS.window(self.conn):
            self.conn.execute("INSERT OR REPLACE INTO continue_hidden(source_id, kind, xid, at) VALUES(?,?,?,?)",
                              (source_id, kind, xid, int(time.time())))

    def resume_position(self, source_id, key):
        row = self.conn.execute(
            "SELECT position, duration FROM resume WHERE source_id=? AND key=?", (source_id, key)
        ).fetchone()
        if row is None or row["position"] < STARTED_AFTER:
            return 0
        if row["duration"] and row["position"] >= row["duration"] - WATCHED_TAIL:
            return 0
        return row["position"]

    def set_episodes_watched(self, source_id, episodes, watched):
        now = int(time.time())
        with TURNS.window(self.conn):
            for n, e in enumerate(episodes):
                key = f"episode:{e['xid']}"
                if not watched:
                    self.conn.execute("DELETE FROM resume WHERE source_id=? AND key=?", (source_id, key))
                    continue
                known = [e[k] for k in ("watched_duration", "duration") if k in e.keys() and e[k]]
                length = float(known[0]) if known else 1.0
                self.conn.execute(
                    "INSERT OR REPLACE INTO resume(source_id, key, position, duration, updated) VALUES(?,?,?,?,?)",
                    (source_id, key, length, length, now - (len(episodes) - 1 - n)))

    def save_resume(self, source_id, key, position, duration):
        with TURNS.window(self.conn):
            self.conn.execute(
                "INSERT OR REPLACE INTO resume(source_id, key, position, duration, updated)"
                " VALUES(?,?,?,?,?)",
                (source_id, key, float(position), float(duration or 0), int(time.time())),
            )

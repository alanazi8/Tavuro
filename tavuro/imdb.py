"""Uses https://developer.imdb.com/non-commercial-datasets/ (personal, non-commercial use only)."""
import array
import bisect
import gzip
import io
import re
import sqlite3
import time
import unicodedata
import urllib.request

from PySide6.QtCore import QThread, Signal

from . import APP_NAME, APP_VERSION, db
from .i18n import tr
from .web import ssl_context

BASE_URL = "https://datasets.imdbws.com/"
DB_PATH = db.data_dir() / "imdb.db"
TITLES_MAX_AGE = 30 * 86400
RATINGS_MAX_AGE = 7 * 86400
MOVIE_TYPES = {"movie", "tvMovie", "video", "tvSpecial"}
SERIES_TYPES = {"tvSeries", "tvMiniSeries"}
MIN_VOTES = 20
NO_YEAR_MIN_VOTES = 500
YEAR_SLACK = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v);
CREATE TABLE IF NOT EXISTS titles(
    tid INTEGER NOT NULL,            -- tconst without "tt"
    key TEXT NOT NULL,               -- match_key of the primary or original title
    year INTEGER,
    series INTEGER NOT NULL,
    rating REAL NOT NULL,
    votes INTEGER NOT NULL
);
"""
INDEXES = """
CREATE INDEX IF NOT EXISTS ix_titles_key ON titles(key);
CREATE INDEX IF NOT EXISTS ix_titles_tid ON titles(tid);
"""

TAG_PIECE_RE = re.compile(r"^[A-Z0-9][A-Z0-9+&/-]{0,11}\s*(?:[|:]\s*|-\s*)")
YEAR_RE = re.compile(r"\(((?:19|20)\d\d)\)")
BRACKETS_RE = re.compile(r"[(\[][^)\]]*[)\]]")
DASH_YEAR_RE = re.compile(r"\s+[-–]\s+(?:19|20)\d\d\s*$")
NON_WORD_RE = re.compile(r"[\W_]+")


class Cancelled(Exception):
    pass


def match_key(title):
    text = unicodedata.normalize("NFKD", title.replace("&", " and "))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return NON_WORD_RE.sub(" ", text.casefold()).strip()


def library_keys(name):
    """'IN-EN - TRON: Ares (2025)' gives 'in en tron ares', 'tron ares', 'ares'."""
    text = db.LEADING_RE.sub("", unicodedata.normalize("NFKC", name))
    year = YEAR_RE.search(text)
    if year and year.start() > 0:
        text = text[:year.start()]
    text = DASH_YEAR_RE.sub("", BRACKETS_RE.sub(" ", text).rstrip())
    keys = []
    while True:
        key = match_key(text)
        if key and key not in keys:
            keys.append(key)
        piece = TAG_PIECE_RE.match(text)
        if not piece or piece.end() >= len(text):
            return keys
        text = text[piece.end():]


def name_year(name):
    year = YEAR_RE.search(name)
    return int(year.group(1)) if year else None


def pick(candidates, series, year):
    same = [c for c in candidates if c[2] == series]
    if not same:
        return None
    if year:
        near = [c for c in same if c[1] and abs(c[1] - year) <= YEAR_SLACK]
        if near:
            return min(near, key=lambda c: (abs(c[1] - year), -c[4]))
        if not series:
            return None
        # Providers often give a series the year of its latest season.
        same = [c for c in same if c[1] and c[1] <= year]
    same.sort(key=lambda c: -c[4])
    if same and same[0][4] >= NO_YEAR_MIN_VOTES and (len(same) == 1 or same[0][4] >= 5 * same[1][4]):
        return same[0]
    return None


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA + INDEXES)
    return conn


def _meta(conn, key, default=0):
    row = conn.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
    return row[0] if row else default


def _set_meta(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO meta(k, v) VALUES(?,?)", (key, value))


def has_titles():
    if not DB_PATH.exists():
        return False
    conn = connect()
    try:
        return bool(_meta(conn, "titles_at"))
    finally:
        conn.close()


class Updater:
    def __init__(self, progress=lambda message: None):
        self.progress = progress
        self.stopped = False

    def _lines(self, name):
        request = urllib.request.Request(BASE_URL + name, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
        with urllib.request.urlopen(request, timeout=30, context=ssl_context()) as response:
            text = io.TextIOWrapper(gzip.GzipFile(fileobj=response), encoding="utf-8", newline="\n")
            next(text, None)
            for i, line in enumerate(text):
                if i % 20000 == 0 and self.stopped:
                    raise Cancelled
                yield line

    def _ratings(self):
        self.progress(tr("IMDb: downloading ratings…"))
        tids, rates, votes = array.array("l"), array.array("f"), array.array("l")
        for line in self._lines("title.ratings.tsv.gz"):
            tconst, rating, count = line.rstrip("\n").split("\t")
            if int(count) >= MIN_VOTES:
                tids.append(int(tconst[2:]))
                rates.append(float(rating))
                votes.append(int(count))
        if any(tids[i] > tids[i + 1] for i in range(len(tids) - 1)):
            order = sorted(range(len(tids)), key=tids.__getitem__)
            tids = array.array("l", (tids[i] for i in order))
            rates = array.array("f", (rates[i] for i in order))
            votes = array.array("l", (votes[i] for i in order))
        return tids, rates, votes

    def _build_titles(self, conn, ratings):
        tids, rates, votes = ratings
        self.progress(tr("IMDb: downloading titles (about 230 MB, once a month)…"))
        conn.execute("DROP TABLE IF EXISTS titles_new")
        conn.execute("CREATE TABLE titles_new AS SELECT * FROM titles WHERE 0")
        rows, count = [], 0
        for line in self._lines("title.basics.tsv.gz"):
            parts = line.split("\t", 6)
            if parts[1] in MOVIE_TYPES:
                series = 0
            elif parts[1] in SERIES_TYPES:
                series = 1
            else:
                continue
            tid = int(parts[0][2:])
            i = bisect.bisect_left(tids, tid)
            if i == len(tids) or tids[i] != tid:
                continue
            year = int(parts[5]) if parts[5].isdigit() else None
            for key in {match_key(parts[2]), match_key(parts[3])}:
                if key:
                    rows.append((tid, key, year, series, round(rates[i], 1), votes[i]))
            count += 1
            if len(rows) >= 50000:
                conn.executemany("INSERT INTO titles_new VALUES(?,?,?,?,?,?)", rows)
                rows.clear()
                self.progress(tr("IMDb: reading titles… {n:,}", n=count))
        conn.executemany("INSERT INTO titles_new VALUES(?,?,?,?,?,?)", rows)
        with conn:
            conn.execute("DROP TABLE titles")
            conn.execute("ALTER TABLE titles_new RENAME TO titles")
            conn.executescript(INDEXES)
            now = int(time.time())
            _set_meta(conn, "titles_at", now)
            _set_meta(conn, "ratings_at", now)
        return count

    def _update_ratings(self, conn, ratings):
        tids, rates, votes = ratings
        with conn:
            conn.execute("CREATE TEMP TABLE IF NOT EXISTS fresh(tid INTEGER PRIMARY KEY, rating REAL, votes INTEGER)")
            conn.execute("DELETE FROM fresh")
            conn.executemany("INSERT INTO fresh VALUES(?,?,?)",
                             ((tids[i], round(rates[i], 1), votes[i]) for i in range(len(tids))))
            conn.execute("UPDATE titles SET rating=fresh.rating, votes=fresh.votes FROM fresh WHERE fresh.tid=titles.tid")
            _set_meta(conn, "ratings_at", int(time.time()))

    def download(self, conn, force=False):
        now = time.time()
        titles_due = force or now - _meta(conn, "titles_at") > TITLES_MAX_AGE
        ratings_due = now - _meta(conn, "ratings_at") > RATINGS_MAX_AGE
        if not titles_due and not ratings_due:
            return False
        ratings = self._ratings()
        if titles_due:
            self._build_titles(conn, ratings)
        else:
            self._update_ratings(conn, ratings)
        return True

    def match(self, lib_conn, imdb_conn):
        self.progress(tr("IMDb: matching titles…"))
        items = lib_conn.execute("SELECT source_id, kind, xid, name, year FROM vod").fetchall()
        wanted = [library_keys(r["name"]) for r in db.TURNS.gently(items)]
        needed = list({k for keys in wanted for k in keys})
        found = {}
        for start in range(0, len(needed), 500):
            db.TURNS.let_window()
            if self.stopped:
                raise Cancelled
            chunk = needed[start:start + 500]
            for key, tid, year, series, rating, votes in imdb_conn.execute(
                    "SELECT key, tid, year, series, rating, votes FROM titles"
                    f" WHERE key IN ({','.join('?' * len(chunk))})", chunk):
                found.setdefault(key, []).append((tid, year, series, rating, votes))
        matches = []
        for row, keys in db.TURNS.gently(zip(items, wanted)):
            series = int(row["kind"] == db.SERIES)
            year = int(row["year"]) if row["year"].isdigit() else name_year(row["name"])
            for key in keys:
                hit = pick(found.get(key, ()), series, year)
                if hit:
                    matches.append((row["source_id"], row["kind"], row["xid"], f"tt{hit[0]:07d}", hit[3], hit[4]))
                    break
        there = {tuple(r)[:3]: tuple(r)[3:] for r in lib_conn.execute(
            "SELECT source_id, kind, xid, tconst, rating, votes FROM imdb")}
        changed = [m for m in matches if there.pop(m[:3], None) != m[3:]]
        db.TURNS.steps(lib_conn, changed, lambda some: lib_conn.executemany(
            "INSERT OR REPLACE INTO imdb VALUES(?,?,?,?,?,?)", some))
        db.TURNS.steps(lib_conn, list(there), lambda some: lib_conn.executemany(
            "DELETE FROM imdb WHERE source_id=? AND kind=? AND xid=?", some))
        return len(matches), len(items)

    def run(self, download=True, force=False):
        imdb_conn = connect()
        lib_conn = db.connect()
        try:
            if download:
                self.download(imdb_conn, force)
            if not _meta(imdb_conn, "titles_at"):
                return ""
            matched, total = self.match(lib_conn, imdb_conn)
            return tr("IMDb ratings found for {matched:,} of {total:,} movies and series", matched=matched, total=total)
        finally:
            lib_conn.close()
            imdb_conn.close()


class ImdbWorker(QThread):
    progress = Signal(str)
    done = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.updater = None
        self._download = False
        self._again = None
        self.finished.connect(self._run_again)

    def request(self, download=True):
        if self.isRunning():
            self._again = download or bool(self._again)
            return
        self._download = download
        self.updater = Updater(self.progress.emit)
        self.start()

    def _run_again(self):
        if self._again is not None:
            download, self._again = self._again, None
            self.request(download)

    def stop(self):
        self._again = None
        if self.updater:
            self.updater.stopped = True

    def run(self):
        try:
            message = self.updater.run(self._download)
        except Cancelled:
            return
        except Exception as e:
            message = tr("IMDb ratings failed: {error}", error=e)
        self.done.emit(message)

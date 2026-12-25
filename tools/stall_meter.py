"""tools\\stall_meter.py: how long the window gets stuck, with a library as big as the biggest providers'.

    stall_meter.py --made-up 1                     58,000 channels, 240,000 titles, 1 million programs (2 = twice that)
    stall_meter.py --library <a library.db>        a copy of a real library; the file itself is only read
    stall_meter.py ... --only use|update           only everyday use, or only what happens during an update
    stall_meter.py ... --json <file>               for comparing two versions

It drives the real window (not shown) with a stand-in for mpv, and measures the time between two turns of the event
loop: for that long the window can't answer. The update comes from a made-up provider on this computer, and nothing
else can be reached. A stall over LIMIT ms fails.
"""
import argparse
import faulthandler
import gzip
import http.server
import json
import os
import random
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape, quoteattr

LIMIT = 100
ACTIONS = {"get_live_categories", "get_live_streams", "get_vod_categories", "get_vod_streams", "get_series_categories",
           "get_series"}


# ---- the made-up provider -------------------------------------------------------------------------------------------
def serve(folder):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            action = parse_qs(url.query).get("action", [""])[0]
            name = "guide.xml.gz" if url.path == "/xmltv.php" else f"{action}.json" if action in ACTIONS else ""
            if url.path == "/player_api.php" and not action:
                now = time.time()
                body = json.dumps({"user_info": {"auth": 1, "status": "Active", "exp_date": str(int(now) + 9_000_000)},
                                   "server_info": {"timezone": "UTC", "timestamp_now": int(now), "time_now":
                                                   time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now))}}).encode()
            elif name:
                body = (Path(folder) / name).read_bytes()
            else:
                body = b"{}"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    print(server.server_port, flush=True)
    server.serve_forever()


def write_answers(folder, channels, movies, series, programmes, guide_ids):
    """channels: (name, category, id, guide id, catch-up days); titles: (id, name, category, year, rating, plot, added)"""
    def categories(rows, at):
        ids = {}
        for r in rows:
            ids.setdefault(r[at], str(len(ids) + 1))
        return ids

    def save(name, data):
        (folder / f"{name}.json").write_text(json.dumps(data), "utf-8")

    def listing(ids):
        return [{"category_id": i, "category_name": name} for name, i in ids.items()]

    live = categories(channels, 1)
    save("get_live_categories", listing(live))
    save("get_live_streams", [
        {"num": i, "name": name, "stream_type": "live", "stream_id": sid, "stream_icon": f"http://logos.invalid/{sid}.png",
         "epg_channel_id": guide, "category_id": live[cat], "tv_archive": int(days > 0), "tv_archive_duration": days}
        for i, (name, cat, sid, guide, days) in enumerate(channels, 1)])
    for rows, kind, id_key, icon, added_key in ((movies, "vod", "stream_id", "stream_icon", "added"),
                                                (series, "series", "series_id", "cover", "last_modified")):
        cats = categories(rows, 2)
        save(f"get_{kind}_categories", listing(cats))
        save("get_vod_streams" if kind == "vod" else "get_series", [
            {"num": i, "name": name, id_key: int(xid), icon: f"http://posters.invalid/{xid}.jpg", "rating": rating,
             "category_id": cats[cat], "year": year, "plot": plot, added_key: str(added), "container_extension": "mkv"}
            for i, (xid, name, cat, year, rating, plot, added) in enumerate(rows, 1)])
    stamp = lambda t: time.strftime("%Y%m%d%H%M%S +0000", time.gmtime(t))
    count = 0
    with gzip.open(folder / "guide.xml.gz", "wt", encoding="utf-8", compresslevel=1) as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv>\n')
        for guide in guide_ids:
            f.write(f"<channel id={quoteattr(guide)}><display-name>{escape(guide)}</display-name></channel>\n")
        for guide, start, stop, title, text in programmes:
            f.write(f'<programme start="{stamp(start)}" stop="{stamp(stop)}" channel={quoteattr(guide)}><title>'
                    f"{escape(title)}</title><desc>{escape(text)}</desc></programme>\n")
            count += 1
        f.write("</tv>\n")
    return count


def made_up(folder, scale):
    rnd = random.Random(11)
    words = ("Harbor North Glass Winter Silver Long Quiet Copper Golden Night River Static Orbit Paper Kingdom Signal "
             "Garden Echo Meridian Lantern Summer Broken Hidden Last First Red Blue Iron Salt City Road Island Storm "
             "أخبار نجوم دراما سهرة الحارة مباراة الليل البحر").split()
    title = lambda n: " ".join(rnd.choice(words) for _ in range(n))
    tags = ["AR", "UK", "US", "FR", "4K", "SPO", "NK", "BE"]
    groups = [f"{rnd.choice(tags)}| {title(2)} {i}" for i in range(int(900 * scale))]
    guide_ids = [f"guide{i}.tv" for i in range(int(9000 * scale))]
    channels = [(f"{rnd.choice(tags)}: {title(2)} {i % 97} ᴴᴰ", groups[i * len(groups) // int(58000 * scale)], i + 1,
                 guide_ids[i % len(guide_ids)] if i % 3 else "", 7 if i % 5 == 0 else 0)
                for i in range(int(58000 * scale))]

    def titles(count, categories):
        names = [f"{rnd.choice(tags)} - {title(1)} {i}" for i in range(categories)]
        return [(i + 1, f"{rnd.choice(tags)} - {title(rnd.randint(1, 4))} ({1960 + i % 66})",
                 names[i * categories // count], str(1960 + i % 66), f"{rnd.random() * 10:.1f}", title(18),
                 1_600_000_000 + i * 300) for i in range(count)]

    movies, series = titles(int(187000 * scale), 420), titles(int(52000 * scale), 260)
    shows = [title(rnd.randint(1, 4)) + f" {i % 40}" for i in range(int(60000 * scale))]
    texts = [title(24) for _ in range(5000)]
    now = int(time.time()) // 1800 * 1800

    def programmes():
        # A million in all with the past days that the library keeps: the feed has 1 day back and 3 ahead.
        for guide in guide_ids:
            t = now - 86400 - rnd.randrange(4) * 900
            while t < now + 3 * 86400:
                stop = t + rnd.choice((1800, 2700, 3600, 3600, 5400))
                yield guide, t, stop, rnd.choice(shows), rnd.choice(texts)
                t = stop
    write_answers(folder, channels, movies, series, programmes(), guide_ids)


def from_library(folder, path):
    conn = sqlite3.connect(path)
    sid = conn.execute("SELECT source_id FROM channels GROUP BY source_id ORDER BY COUNT(*) DESC").fetchone()[0]
    channels = conn.execute("SELECT name, grp, stream_id, tvg_id, archive_days FROM channels WHERE source_id=?"
                            " ORDER BY num", (sid,)).fetchall()
    titles = [conn.execute("SELECT xid, name, cat, year, rating, plot, added FROM vod WHERE source_id=? AND kind=?"
                           " ORDER BY num", (sid, kind)).fetchall() for kind in ("movie", "series")]
    newest = conn.execute("SELECT MAX(start) FROM programmes WHERE source_id=?", (sid,)).fetchone()[0]
    since = min(int(time.time()), newest) - 86400
    guide_ids = [r[0] for r in conn.execute("SELECT DISTINCT epg_key FROM programmes WHERE source_id=?", (sid,))]
    programmes = conn.execute("SELECT p.epg_key, p.start, p.stop, t.title, p.descr FROM programmes p JOIN epg_titles t"
                              " ON t.id=p.title_id WHERE p.source_id=? AND p.start>=?", (sid, since))
    write_answers(folder, channels, *titles, programmes, guide_ids)
    conn.close()
    return sid


# ---- the meter ------------------------------------------------------------------------------------------------------
class Meter:
    def __init__(self, app, trace=True):
        from PySide6.QtCore import QEventLoop, Qt, QTimer
        self.app, self.QEventLoop, self.QTimer = app, QEventLoop, QTimer
        self.results = []
        self.reading = lambda: False
        self.last = time.perf_counter()
        self.gaps, self.where = [], Counter()
        self.timer = QTimer(timerType=Qt.PreciseTimer, interval=2, timeout=self._tick)
        self.timer.start()
        self.main = threading.get_ident()
        if trace:
            threading.Thread(target=self._sample, daemon=True).start()

    def _tick(self):
        now = time.perf_counter()
        self.gaps.append((now - self.last) * 1000)
        self.last = now

    def _sample(self):
        def place(frame):
            found = [f"{Path(f.filename).stem}.{f.name}:{f.lineno}" for f in traceback.extract_stack(frame)
                     if "tavuro" in Path(f.filename).parts or "tavuro" in f.filename.replace("\\", "/").split("/")[-2:-1]]
            return " > ".join(found[-3:])
        while True:
            time.sleep(0.01)
            if (time.perf_counter() - self.last) * 1000 > LIMIT / 2:
                frames = sys._current_frames()
                if self.main in frames:
                    others = [place(f) for t, f in frames.items() if t != self.main]
                    self.where[(place(frames[self.main]) or "Qt", "; ".join(o for o in others if o))] += 1

    def wait(self, ms):
        loop = self.QEventLoop()
        self.QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def run(self, name, action, quiet=250, until=None, limit_s=120, launch=False):
        self.wait(20)
        self.gaps, self.where = [], Counter()
        began = self.last = time.perf_counter()
        self.QTimer.singleShot(0, action)
        busy = began
        while time.perf_counter() - began < limit_s:
            seen = len(self.gaps)
            self.wait(25)
            self._tick()  # the wait can end before the timer reports a stall
            now = time.perf_counter()
            if any(g > 25 for g in self.gaps[seen:]) or self.reading() or until and not until():
                busy = now
            elif (now - busy) * 1000 > quiet:
                break
        gaps = self.gaps
        longest = max(gaps, default=0)
        result = {"name": name, "longest": round(longest), "over": sum(g > LIMIT for g in gaps),
                  "stuck": round(sum(g for g in gaps if g > LIMIT)), "took": round((busy - began) * 1000),
                  "where": [[n * 10, main, others] for (main, others), n in self.where.most_common(9)]}
        self.results.append(result)
        if launch:  # there's no window yet that could be stuck
            self.results.pop()
            print(f"     {name:<46} {result['took'] / 1000:.1f} s until it's ready", flush=True)
            self.launch = result["took"]
            return result
        mark = "ok  " if longest <= LIMIT else "SLOW"
        print(f"{mark} {name:<46} longest {longest:7.0f} ms   stuck {result['stuck']:6} ms in {result['over']:3} stalls"
              f"   took {result['took'] / 1000:6.1f} s", flush=True)
        if longest > LIMIT:
            for ms, main, others in result["where"][:9]:
                print(f"          ~{ms} ms in {main}" + (f"   while {others}" if others else ""), flush=True)
        return result


def everyday_use(meter, win, ui, db):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    key = lambda widget, k, n=1: [QTest.keyClick(widget, k) for _ in range(n)]

    def category(k):
        for i in range(win.categories.count()):
            if win.categories.item(i).data(Qt.UserRole) == k:
                win.categories.setCurrentRow(i)
                return
    biggest = lambda: category(max((win.categories.item(i) for i in range(win.categories.count())
                                    if win.categories.item(i).data(ui.KIND_ROLE) == "group"),
                                   key=lambda it: int(it.text().rsplit("   ", 1)[1].replace(",", ""))).data(Qt.UserRole))

    def sort(k):
        win._set_sort("items", k)

    def expire():
        for r in win.model.rows:
            if r["now_stop"]:
                r["now_stop"] = 1
                break
        win._refresh_now()

    def type_text(text):
        for i in range(1, len(text) + 1):
            meter.QTimer.singleShot(90 * i, lambda t=text[:i]: win.search.setText(t))

    play = lambda: win.play_row(win.model.rows[5], win.model.rows if isinstance(win.model.rows, list)
                                else list(win.model.rows), 5)
    steps = [
        ("Live TV: biggest category", biggest),
        ("Live TV: all channels", lambda: category(db.ALL)),
        ("Live TV: scroll", lambda: key(win.channels_view, Qt.Key_PageDown, 15)),
        ("Live TV: play a channel", play),
        ("Live TV: next channel, 5 times", lambda: [win.zap(1) for _ in range(5)]),
        ("Live TV: add and remove a favorite", lambda: (win._toggle_favorite(), win._toggle_favorite())),
        ("Live TV: a program ends (every few minutes)", expire),
        ("Live TV: sort by name", lambda: sort("name")),
        ("Live TV: sort by number", lambda: sort("number")),
        ("Guide: open", lambda: win.set_live_view(ui.GUIDE)),
        ("Guide: scroll down", lambda: key(win.guide_view, Qt.Key_PageDown, 8)),
        ("Guide: tomorrow", lambda: win.guide_view.scroll_to_time(time.time() + 86400)),
        ("Guide: back to the list", lambda: win.set_live_view("list")),
        ("Movies: open", lambda: win.set_tab(db.MOVIE)),
        ("Movies: all", lambda: category(db.ALL)),
        ("Movies: scroll", lambda: key(win.grid, Qt.Key_PageDown, 15)),
        ("Movies: sort by IMDb rating", lambda: sort("imdb")),
        ("Movies: sort by name", lambda: sort("name")),
        ("Movies: provider order", lambda: sort("default")),
        ("Series: open", lambda: win.set_tab(db.SERIES)),
        ("Series: all", lambda: category(db.ALL)),
        ("Series: continue watching", lambda: category(db.CONTINUE)),
        ("Back to Live TV", lambda: win.set_tab(db.LIVE)),
        ("Search: type 'sport'", lambda: type_text("sport")),
        ("Search: type 'night'", lambda: type_text("night")),
        ("Search: type 'اخبار'", lambda: type_text("اخبار")),
        ("Search: close", lambda: win._leave_search()),
        ("Settings: open and close", win.open_settings),
    ]
    for name, action in steps:
        typed = name.split("'")[1] if "type" in name else ""
        meter.run(name, action, until=(lambda: win.search.text() == typed and not win.search_timer.isActive())
                  if typed else None)


def during_an_update(meter, win, ui, db):
    rows = list(win.model.rows)[:200]
    movie = win.lib.vod_items(win.source_id, db.MOVIE, keys_only=True)[3][1]
    turn = [0]
    actions = [lambda: win.play_row(rows[turn[0] % 200], rows, turn[0] % 200),
               lambda: win._toggle_favorite(rows[7]),
               lambda: win.lib.save_resume(win.source_id, f"movie:{movie}", 60 + turn[0], 6000),
               win._check_reminders,
               lambda: win.categories.setCurrentRow(3 + turn[0] % 12)]

    def act():
        turn[0] += 1
        try:
            actions[turn[0] % len(actions)]()
        except Exception as e:
            print("          ERROR", type(e).__name__, e, flush=True)
            meter.errors = getattr(meter, "errors", 0) + 1

    user = meter.QTimer(interval=700, timeout=act)
    working = lambda: bool(win.importer and win.importer.isRunning()) or win.imdb_worker.isRunning()
    for name, part in (("channels", "live"), ("movies", "movie"), ("series", "series"), ("guide", "guide")):
        user.start()
        meter.run(f"Using it while {name} update", lambda: win.refresh_part(part), quiet=500,
                  until=lambda: not working(), limit_s=600)
        user.stop()
    return {t: win.lib.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("channels", "vod", "programmes")}


def main():
    if sys.argv[1:2] == ["--serve"]:
        serve(sys.argv[2])
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--library")
    ap.add_argument("--made-up", type=float, default=1)
    ap.add_argument("--only", choices=("prepare", "use", "update"))
    ap.add_argument("--past-days", type=int, default=14, help="days of guide to keep")
    ap.add_argument("--trace", action="store_true", help="also say which code the window was stuck in (now and then this crashes Python)")
    ap.add_argument("--json")
    ap.add_argument("--keep", help="folder that keeps the prepared library and provider for the next run")
    args = ap.parse_args()
    faulthandler.enable()
    sys.argv[1:] = ["--native"]  # Windows' own drawing and fonts; the window itself is never shown
    sys.stdout.reconfigure(encoding="utf-8")

    prepared = Path(args.keep or tempfile.mkdtemp(prefix="tavuro-stall-"))
    answers, ready = prepared / "provider", prepared / "library.db"
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ui_shots  # a stand-in for mpv, and a data folder of its own
    from tavuro import db, imdb, logos, sources, ui, updates

    def only_here(address, *a, _connect=socket.create_connection, **k):
        if address[0] != "127.0.0.1":
            raise OSError("the stall meter stays on this computer")
        return _connect(address, *a, **k)
    socket.create_connection = only_here
    db.DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    if not ready.exists():
        answers.mkdir(parents=True, exist_ok=True)
        print("Preparing…", flush=True)
        if args.library:
            source = sqlite3.connect(f"file:{Path(args.library).as_posix()}?mode=ro", uri=True)
            copy = sqlite3.connect(ready)
            source.backup(copy)
            source.close()
            # The real address and login stay out of it.
            copy.execute("UPDATE sources SET url='http://127.0.0.1:1', username='someone', password='made-up', epg_url=''")
            copy.commit()
            copy.close()
            from_library(answers, ready)
            ratings = Path(args.library).with_name("imdb.db")
            if ratings.exists():
                shutil.copy(ratings, prepared / "imdb.db")
        else:
            made_up(answers, args.made_up)
    server = subprocess.Popen([sys.executable, __file__, "--serve", str(answers)], stdout=subprocess.PIPE, text=True)
    base = f"http://127.0.0.1:{int(server.stdout.readline())}"
    try:
        if not ready.exists():
            library = db.Library()
            sid = library.add_source("Home", "xtream", base, "someone", "made-up")
            began = time.perf_counter()
            print(sources.refresh_source(library.conn, sid, lambda _m: None), f"in {time.perf_counter() - began:.0f} s")
            library.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            library.conn.close()
            shutil.copy(db.DB_PATH, ready)
        else:
            shutil.copy(ready, db.DB_PATH)
        if (prepared / "imdb.db").exists():
            shutil.copy(prepared / "imdb.db", imdb.DB_PATH)
        conn = db.connect()
        now = int(time.time())
        with conn:
            old = conn.execute("SELECT id, url FROM sources").fetchall()
            conn.execute("UPDATE sources SET url=?, username='someone', password='made-up', epg_updated_at=?, history_at=?,"
                         " history_from=''", (base, now, now))
            for sid in [r["id"] for r in old]:
                for part in db.PARTS:
                    db.mark_updated(conn, sid, part, now)
        size = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("channels", "vod", "programmes")}
        conn.close()
        print("{channels:,} channels, {vod:,} movies and series, {programmes:,} programs".format(**size), flush=True)

        if args.only == "prepare":
            raise SystemExit
        ui_shots.install_fakes()
        picture = ui_shots.logo_image("Meridian News", 1)
        ready_made = {}

        def pixmap(self, _url):
            size_key = (self._size.width(), self._size.height())
            if size_key not in ready_made:
                ready_made[size_key] = ui_shots.QPixmap.fromImage(picture.scaled(self._size, ui_shots.Qt.KeepAspectRatio))
            return ready_made[size_key]
        logos.LogoCache.get = pixmap
        updates.Updates.start = lambda self: None
        settings = ui_shots.QSettings(ui_shots.QSettings.IniFormat, ui_shots.QSettings.UserScope, "Tavuro", "Tavuro")
        settings.setValue("prefs/play_last_channel", False)
        settings.setValue("prefs/guide_past_days", args.past_days)
        settings.setValue("prefs/imdb", (prepared / "imdb.db").exists())
        for part in db.PARTS:
            settings.setValue(f"prefs/update_{part}", db.UPDATE_NEVER)
        settings.sync()
        ui.IMDB_START_DELAY_MS = 3600_000

        meter = Meter(ui_shots.app, args.trace)

        def not_shown(dialog):
            loop = meter.QEventLoop()
            dialog.setAttribute(ui_shots.Qt.WA_DontShowOnScreen)
            dialog.finished.connect(loop.quit)
            dialog.show()
            meter.QTimer.singleShot(300, dialog.accept)
            loop.exec()
        ui.SettingsDialog.exec = not_shown
        painted = Counter()
        paint = ui.HintListView.paintEvent
        ui.HintListView.paintEvent = lambda view, event: (painted.update(lists=1), paint(view, event))[1]
        searches = {}
        load_search, show_results = ui.MainWindow._load_search, ui.SearchPage.show_results

        def start_search(w):
            searches[w.search.text()] = -time.perf_counter()
            load_search(w)

        def end_search(page, text, *a):
            show_results(page, text, *a)
            if text in searches:
                searches[text] = round((time.perf_counter() + searches[text]) * 1000)
        ui.MainWindow._load_search, ui.SearchPage.show_results = start_search, end_search
        windows = []

        def open_window():
            win = ui.MainWindow()
            win.resize(1600, 900)
            win.setAttribute(ui_shots.Qt.WA_DontShowOnScreen)
            win.show()
            windows.append(win)
        if args.only != "update":
            meter.run("Open the app", open_window, launch=True, until=lambda: windows and windows[0].model.rows)
        else:
            open_window()
            meter.wait(500)
        win = windows[0]
        if hasattr(win, "loader"):  # a list that's still being read counts as not done
            meter.reading = lambda: bool(win.loader._done)
        while meter.reading() or not win.model.rows:
            meter.wait(20)
        if args.only != "update":
            everyday_use(meter, win, ui, db)
        if args.only != "use":
            size = during_an_update(meter, win, ui, db)
            print("After the updates: {channels:,} channels, {vod:,} movies and series, {programmes:,} programs".format(
                **size), flush=True)
        closing = time.perf_counter()
        win._quitting = True
        win.close()
        print(f"Closed in {time.perf_counter() - closing:.1f} s", flush=True)
        print(f"Lists drawn {painted['lists']} times, ms until results: {searches}")
        slow = [r for r in meter.results if r["longest"] > LIMIT]
        print(f"\n{len(slow)} of {len(meter.results)} went over {LIMIT} ms. The longest: "
              f"{max(r['longest'] for r in meter.results):,} ms. Stuck for {sum(r['stuck'] for r in meter.results) / 1000:.1f}"
              f" s in all. {getattr(meter, 'errors', 0)} errors.", flush=True)
        if args.json:
            Path(args.json).write_text(json.dumps({"size": size, "launch": getattr(meter, "launch", None), "results": meter.results}, ensure_ascii=False, indent=1),
                                       "utf-8")
        sys.stdout.flush()
        code = 1 if slow else 0
    except SystemExit:
        code = 0
    except BaseException:
        traceback.print_exc()
        code = 2
    finally:
        server.kill()
        for folder in [ui_shots.DATA] + ([] if args.keep else [prepared]):
            shutil.rmtree(folder, ignore_errors=True)
    sys.stdout.flush()
    if code == 2:
        os._exit(code)
    sys.exit(code)


if __name__ == "__main__":
    main()

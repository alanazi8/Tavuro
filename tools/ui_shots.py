"""tools\\ui_shots.py [out folder] [--size 1920x1080] [--theme dark] [--only live,guide] [--lang ar [--ltr]] [--native]
[--find-cut]"""
import argparse
import math
import os
import random
import sys
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
NATIVE = "--native" in sys.argv
if NATIVE:
    sys.argv.remove("--native")
else:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "darwin":
        os.environ.setdefault("QT_FONT_DPI", "72")  # a Mac's text size; without a screen Qt takes Windows' 96
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
DATA = Path(tempfile.mkdtemp(prefix="tavuro-shots-"))
os.environ["TAVURO_DATA_DIR"] = str(DATA / "data")

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient)
from PySide6.QtWidgets import QApplication

QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(DATA / "settings"))
app = QApplication.instance() or QApplication(sys.argv)
app.setStyle("Fusion")
from tavuro import rtl
rtl.setup(app, sys.argv[sys.argv.index("--lang") + 1] if "--lang" in sys.argv else "en",
          "ltr" if "--ltr" in sys.argv else "")


class FakeMPV:
    def __init__(self, *_a, **_k):
        object.__setattr__(self, "_props", dict(pause=False, mute=False, volume=100, speed=1.0, time_pos=None,
                                                duration=None, osd_dimensions={"w": 1920, "h": 1080}))

    def __getattr__(self, name):
        return self._props.get(name)

    def __setattr__(self, name, value):
        self._props[name] = value

    def __getitem__(self, name):
        return self._props.get(name)

    def __setitem__(self, name, value):
        self._props[name] = value

    def register_key_binding(self, *_a, **_k):
        pass

    def event_callback(self, *_a):
        return lambda f: f

    def observe_property(self, *_a, **_k):
        pass

    def command(self, *_a, **_k):
        return None

    command_async = loadfile = seek = terminate = command


if sys.platform == "win32":  # python-mpv looks for the DLL when it's imported
    os.environ["PATH"] = str(ROOT / "vendor") + os.pathsep + os.environ.get("PATH", "")
    os.add_dll_directory(str(ROOT / "vendor"))
import mpv
mpv.MPV = FakeMPV

from tavuro import db, i18n, logos, player, sources

random.seed(7)
NOW = int(time.time())

CHANNELS = {
    "News": ["Meridian News", "Harbor 24", "Capital Report", "Globe Live", "Northline News HD", "Daybreak World",
             "Civic Channel", "The Wire 360"],
    "Sports": ["Atlas Sports 1 ᵁᴴᴰ", "Atlas Sports 2", "Velocity Motor", "Pitchside", "Courtline Tennis",
               "Fairway Golf", "Summit Fight Night", "Atlas Sports 3"],
    "Movies": ["Silver Reel 1", "Silver Reel 2", "Reel Classics", "Noir Channel", "Premiere 4K ³⁸⁴⁰ᵖ", "Matinee"],
    "Kids": ["Kite Kids", "Little Owls", "Pixel Junior", "Toon Lagoon"],
    "Documentary": ["Field & Forest", "Deep Blue", "Old Worlds", "Orbit Science", "Wild Frontier"],
    "Music": ["Pulse Hits", "Velvet Jazz", "Concert Hall"],
    "AR | عربي": ["المدار نيوز", "نجوم دراما", "أفلام الخليج", "سبورت عربي 1"],
    "Lifestyle": ["Table & Fork", "Home Remade", "Open Road Travel"],
}
SHOWS = {
    "News": ["Morning Briefing", "World Tonight", "Markets Now", "The Debate", "Newsroom Live", "Weather Watch",
             "Breaking: Election Night", "Inside Politics", "Global Desk"],
    "Sports": ["Matchday Live", "Formula Weekend: Qualifying", "Tennis Masters Final", "Golf Open: Round 3",
               "Fight Night Countdown", "Goals of the Week", "Basketball Tonight", "Champions Highlights"],
    "Movies": ["The Long Harbor", "Paper Lanterns", "North of Nowhere", "City of Glass", "The Quiet Year",
               "The Slow Train", "Saltwater", "A Winter Garden"],
    "Kids": ["Bramble & Bee", "Rocket Pals", "The Lighthouse Mice", "Doodle Town", "Captain Pebble"],
    "Documentary": ["Planet of Ice", "The Coral Cities", "Engines of War", "Night Sky Atlas", "Rivers of Africa",
                    "Secrets of the Pyramids"],
    "Music": ["Top 40 Countdown", "Late Jazz Session", "Live at the Hall", "Rewind: 90s"],
    "AR | عربي": ["نشرة الأخبار", "مسلسل الحارة", "سهرة الخميس", "الدوري اليوم", "برنامج الصباح"],
    "Lifestyle": ["The Slow Kitchen", "Weekend Makeover", "Roads of Patagonia", "Street Food Asia"],
}
BLURBS = [
    "Live coverage with reports from around the world and analysis from the studio.",
    "The deciding round, with the title on the line and nothing between the two rivals.",
    "A widowed lighthouse keeper takes in a stranger washed ashore in a storm.",
    "The week's best moments, goals and saves, with interviews from the dressing room.",
    "A journey along the coral reefs of the Indian Ocean, filmed over three years.",
    "Experts debate the questions that matter, with calls from viewers.",
]
MOVIE_CATS = ["4K UHD", "Action", "Drama", "Comedy", "Family", "Thriller", "Sci-Fi", "Arabic Movies"]
MOVIES = [
    ("The Long Harbor", 2024, "7.4"), ("Paper Lanterns", 2023, "6.9"), ("North of Nowhere", 2025, "7.8"),
    ("City of Glass", 2022, "6.5"), ("The Quiet Year", 2024, "8.1"), ("The Slow Train", 2021, "7.1"),
    ("Saltwater", 2025, "6.8"), ("A Winter Garden", 2023, "7.0"), ("Ironclad", 2024, "6.2"),
    ("The Cartographer", 2022, "7.6"), ("Static", 2025, "5.9"), ("Golden Hour", 2023, "7.3"),
    ("Fault Line", 2024, "6.6"), ("The Orchard", 2021, "7.9"), ("Night Ferry", 2025, "7.2"),
    ("Hollow Point", 2022, "6.1"), ("Kingfisher", 2024, "7.7"), ("Glasshouse", 2023, "6.4"),
    ("Dune Road", 2025, "7.0"), ("Small Hours", 2022, "7.5"), ("Echo Park", 2021, "6.7"),
    ("The Archivist", 2024, "8.0"), ("Red Meridian", 2023, "6.3"), ("Copper Sky", 2025, "7.1"),
    ("Undertow", 2024, "6.9"), ("The Pilot", 2022, "7.2"), ("Wildflower", 2023, "7.4"),
    ("Border Lights", 2025, "6.0"), ("Low Tide", 2021, "7.6"), ("The Visitor", 2024, "6.8"),
    ("Starling", 2023, "7.3"), ("Parallel", 2025, "6.5"),
]
SERIES = [("Blackwater Bay", 2023, 3), ("The Firm Ground", 2024, 2), ("Signal Lost", 2025, 1),
          ("Harrow Street", 2022, 4), ("Kings of Sand", 2024, 2), ("Northern Lights", 2023, 2),
          ("Second Shift", 2025, 1), ("The Inheritance", 2021, 3), ("Orbit", 2024, 2), ("Copperhead", 2023, 1),
          ("Small Town Saints", 2022, 3), ("Deep Cover", 2025, 2)]
SERIES_CATS = ["Drama", "Crime", "Comedy", "Sci-Fi", "Arabic Series"]
PALETTES = [("#0f2a44", "#e0a458"), ("#2d1b33", "#ef6f6c"), ("#13302a", "#9ad1a0"), ("#3a1f12", "#f2c14e"),
            ("#101826", "#6fb1fc"), ("#2b2b2b", "#f45b69"), ("#1e3a3a", "#ffd166"), ("#3b0d11", "#f6e8ea"),
            ("#0b3954", "#bfd7ea"), ("#22223b", "#c9ada7"), ("#283618", "#dda15e"), ("#1b263b", "#e0e1dd")]


def _font(px, weight=QFont.Bold, family="Segoe UI"):
    f = QFont(family)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def logo_image(name, i):
    img = QImage(160, 100, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    bg, fg = PALETTES[i % len(PALETTES)]
    style = i % 3
    words = [w for w in name.replace("ᵁᴴᴰ", "").replace("³⁸⁴⁰ᵖ", "").split() if w]
    if style == 0:
        p.setBrush(QColor(fg))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(10, 18, 140, 64), 12, 12)
        p.setPen(QColor(bg))
        p.setFont(_font(26 if len(words[0]) < 8 else 20, QFont.Black))
        p.drawText(QRectF(10, 18, 140, 64), Qt.AlignCenter, words[0].upper()[:9])
    elif style == 1:
        p.setPen(QColor("#ffffff"))
        p.setFont(_font(30, QFont.Black))
        p.drawText(QRectF(0, 8, 160, 50), Qt.AlignCenter, words[0][:10])
        p.setPen(QColor(fg))
        p.setFont(_font(18, QFont.DemiBold))
        p.drawText(QRectF(0, 54, 160, 30), Qt.AlignCenter, " ".join(words[1:])[:14].upper() or "TV")
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(fg))
        p.drawEllipse(QPointF(80, 50), 40, 40)
        p.setPen(QColor(bg))
        p.setFont(_font(34, QFont.Black))
        mono = "".join(w[0] for w in words[:2]).upper()
        p.drawText(QRectF(40, 10, 80, 80), Qt.AlignCenter, mono)
    p.end()
    return img


def poster_image(title, year, i, size=QSize(300, 450)):
    w, h = size.width(), size.height()
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    bg, fg = PALETTES[i % len(PALETTES)]
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor(bg).lighter(150))
    g.setColorAt(1, QColor(bg).darker(160))
    p.fillRect(img.rect(), g)
    rg = QRadialGradient(QPointF(w * (0.3 + 0.4 * ((i * 37) % 10) / 10), h * 0.38), w * 0.7)
    glow = QColor(fg)
    glow.setAlpha(170)
    rg.setColorAt(0, glow)
    rg.setColorAt(1, QColor(0, 0, 0, 0))
    p.fillRect(img.rect(), rg)
    p.setPen(Qt.NoPen)
    shape = i % 4
    p.setBrush(QColor(0, 0, 0, 90))
    if shape == 0:
        path = QPainterPath()
        path.moveTo(0, h * 0.72)
        for x in range(0, w + 20, 20):
            path.lineTo(x, h * 0.62 + math.sin(x / 40 + i) * 18)
        path.lineTo(w, h)
        path.lineTo(0, h)
        p.drawPath(path)
    elif shape == 1:
        p.drawEllipse(QPointF(w * 0.5, h * 0.45), w * 0.28, w * 0.28)
    elif shape == 2:
        for k in range(5):
            p.drawRect(QRectF(w * (0.1 + k * 0.17), h * (0.35 + (k % 2) * 0.1), w * 0.12, h))
    else:
        path = QPainterPath()
        path.moveTo(w * 0.5, h * 0.2)
        path.lineTo(w * 0.95, h * 0.75)
        path.lineTo(w * 0.05, h * 0.75)
        path.closeSubpath()
        p.drawPath(path)
    p.setPen(QColor("#ffffff"))
    p.setFont(_font(int(w * 0.13), QFont.Black, "Georgia" if i % 2 else "Segoe UI"))
    p.drawText(QRectF(w * 0.08, h * 0.68, w * 0.84, h * 0.24), Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap,
               title.upper())
    p.setFont(_font(int(w * 0.05), QFont.DemiBold))
    p.setPen(QColor(255, 255, 255, 180))
    p.drawText(QRectF(0, h * 0.92, w, h * 0.06), Qt.AlignCenter, str(year))
    p.end()
    return img


def frame_image(w=1920, h=1080):
    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    sky = QLinearGradient(0, 0, 0, h)
    sky.setColorAt(0, QColor("#10151c"))
    sky.setColorAt(0.42, QColor("#1d2a36"))
    sky.setColorAt(0.43, QColor("#2b4a6b"))
    sky.setColorAt(1, QColor("#22405e"))
    p.fillRect(img.rect(), sky)
    for k in range(6):
        rg = QRadialGradient(QPointF(w * (0.1 + k * 0.16), h * 0.08), w * 0.12)
        rg.setColorAt(0, QColor(255, 244, 220, 90))
        rg.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(img.rect(), rg)
    court = QPainterPath()
    court.moveTo(w * 0.3, h * 0.47)
    court.lineTo(w * 0.7, h * 0.47)
    court.lineTo(w * 0.92, h * 0.98)
    court.lineTo(w * 0.08, h * 0.98)
    court.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#2f6aa1"))
    p.drawPath(court)
    p.setPen(QPen(QColor(255, 255, 255, 220), max(2, w // 640)))
    p.setBrush(Qt.NoBrush)
    p.drawPath(court)
    p.drawLine(QPointF(w * 0.5, h * 0.47), QPointF(w * 0.5, h * 0.98))
    p.drawLine(QPointF(w * 0.24, h * 0.6), QPointF(w * 0.76, h * 0.6))
    p.setPen(QPen(QColor(230, 230, 230, 200), max(3, w // 480)))
    p.drawLine(QPointF(w * 0.18, h * 0.72), QPointF(w * 0.82, h * 0.72))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 170))
    p.drawRoundedRect(QRectF(w * 0.04, h * 0.06, w * 0.2, h * 0.11), 6, 6)
    p.setPen(QColor("#ffffff"))
    p.setFont(_font(int(h * 0.028), QFont.DemiBold))
    p.drawText(QRectF(w * 0.055, h * 0.065, w * 0.17, h * 0.05), Qt.AlignVCenter | Qt.AlignLeft, "MORENO   6  4  3")
    p.drawText(QRectF(w * 0.055, h * 0.11, w * 0.17, h * 0.05), Qt.AlignVCenter | Qt.AlignLeft, "HALVORSEN  3  6  2")
    p.end()
    return img


PIXMAPS = {}


def seed(folder):
    folder.mkdir(parents=True, exist_ok=True)
    m3u = ["#EXTM3U"]
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', "<tv>"]
    i = 0
    for grp, names in CHANNELS.items():
        for name in names:
            i += 1
            cid = f"ch{i}"
            logo = f"http://logos.example/{cid}.png"
            PIXMAPS[logo] = logo_image(name, i)
            catchup = ' catchup="xc" catchup-days="7"' if grp in ("News", "Sports", "AR | عربي") else ""
            m3u.append(f'#EXTINF:-1 tvg-id="{cid}" tvg-logo="{logo}" group-title="{grp}"{catchup},{name}')
            m3u.append(f"http://stream.example/live/{cid}.ts")
            xml.append(f'<channel id="{cid}"><display-name>{escape(name)}</display-name></channel>')
            shows = SHOWS[grp]
            t = NOW - 2 * 86400 - random.randint(0, 3) * 900
            t -= t % 900
            k = i
            while t < NOW + 2 * 86400:
                length = random.choice((30, 30, 45, 60, 60, 90, 120)) * 60
                title = shows[k % len(shows)]
                k += 1
                start = time.strftime("%Y%m%d%H%M%S +0000", time.gmtime(t))
                stop = time.strftime("%Y%m%d%H%M%S +0000", time.gmtime(t + length))
                desc = random.choice({"News": BLURBS[:1] + BLURBS[5:], "Sports": BLURBS[1:2] + BLURBS[3:4]}.get(grp, BLURBS))
                xml.append(f'<programme start="{start}" stop="{stop}" channel="{cid}"><title>{escape(title)}</title>'
                           f"<desc>{escape(desc)}</desc></programme>")
                t += length
    for j, (title, year, _rating) in enumerate(MOVIES):
        poster = f"http://posters.example/m{j}.png"
        PIXMAPS[poster] = poster_image(title, year, j)
        m3u.append(f'#EXTINF:-1 tvg-type="movie" tvg-logo="{poster}" group-title="{MOVIE_CATS[j % len(MOVIE_CATS)]}"'
                   f",{title} ({year})")
        m3u.append(f"http://stream.example/movie/m{j}.mkv")
    for j, (title, year, seasons) in enumerate(SERIES):
        poster = f"http://posters.example/s{j}.png"
        PIXMAPS[poster] = poster_image(title, year, j + 5)
        for s in range(1, seasons + 1):
            for e in range(1, 9):
                m3u.append(f'#EXTINF:-1 tvg-type="series" tvg-logo="{poster}" '
                           f'group-title="{SERIES_CATS[j % len(SERIES_CATS)]}",{title} S{s:02d} E{e:02d}')
                m3u.append(f"http://stream.example/series/s{j}e{s}{e:02d}.mkv")
    xml.append("</tv>")
    (folder / "demo.m3u").write_text("\n".join(m3u), encoding="utf-8")
    (folder / "demo.xml").write_text("\n".join(xml), encoding="utf-8")

    lib = db.Library()
    sid = lib.add_source("Home", "m3u", str(folder / "demo.m3u"), epg_url=str(folder / "demo.xml"))
    print(sources.refresh_source(lib.conn, sid, lambda _m: None))
    with lib.conn:
        for j, (title, year, rating) in enumerate(MOVIES):
            lib.conn.execute("UPDATE vod SET rating=?, year=?, plot=?, name=? WHERE source_id=? AND kind='movie'"
                             " AND name=?", (rating, str(year), BLURBS[j % len(BLURBS)], title, sid,
                                             f"{title} ({year})"))
        for j, (title, year, _s) in enumerate(SERIES):
            lib.conn.execute("UPDATE vod SET rating=?, year=?, plot=? WHERE source_id=? AND kind='series' AND name=?",
                             (f"{6.5 + (j % 5) * 0.4:.1f}", str(year), BLURBS[(j + 2) % len(BLURBS)], sid, title))
    for name in ("Meridian News", "Atlas Sports 1 ᵁᴴᴰ", "Cinema One", "Deep Blue", "المدار نيوز"):
        lib.toggle_favorite(sid, name)
    for name in ("Harbor 24", "Pitchside", "Meridian News", "Velvet Jazz"):
        lib.add_recent(sid, name)
    movies = lib.vod_items(sid, db.MOVIE)
    for row in movies[:3]:
        lib.toggle_vod_favorite(sid, db.MOVIE, row["xid"])
    lib.save_resume(sid, f"movie:{movies[4]['xid']}", 2400, 6300)
    lib.save_resume(sid, f"movie:{movies[9]['xid']}", 900, 5800)
    for n, show in enumerate(lib.vod_items(sid, db.SERIES)[:4]):
        episode = lib.episodes(sid, show["xid"])[n]
        lib.save_resume(sid, f"episode:{episode['xid']}", 600 + 300 * n, 2700)
    return lib, sid


def install_fakes():
    def get(self, url):
        image = PIXMAPS.get(url)
        if image is None:
            return None
        cached = self._pixmaps.get(url)
        if cached is None:
            cached = self._pixmaps[url] = QPixmap.fromImage(
                image.scaled(self._size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        return cached
    logos.LogoCache.get = get
    frame = frame_image()

    def paint(self, _event):
        p = QPainter(self)
        p.drawImage(self.rect(), frame.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        p.end()
    player.VideoView.paintEvent = paint
    return frame


def settle(ms=250):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def shoot(widget, out, name):
    settle()
    path = out / f"{name}.png"
    widget.grab().save(str(path))
    print("saved", path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=str(ROOT / "shots"))
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--theme", default="dark")
    ap.add_argument("--only", default="")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--accent", default="")
    ap.add_argument("--text-size", type=int, default=100)
    ap.add_argument("--density", default="comfortable")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--ltr", action="store_true", help="Arabic text on the left-to-right screens")
    ap.add_argument("--find-cut", action="store_true", help="list painted text that its box cuts off; fails if any")
    args = ap.parse_args()
    cut = {}
    if args.find_cut:
        import cut_text
        cut = cut_text.watch()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    w, h = (int(v) for v in args.size.lower().split("x"))
    only = set(filter(None, args.only.split(",")))
    want = lambda name: not only or name in only
    name = lambda n: f"{args.prefix}{n}"

    install_fakes()
    settings = QSettings(QSettings.IniFormat, QSettings.UserScope, "Tavuro", "Tavuro")
    settings.setValue("prefs/theme", args.theme)
    if args.accent:
        settings.setValue("prefs/accent", args.accent)
    settings.setValue("prefs/text_scale", args.text_size)
    settings.setValue("prefs/density", args.density)
    settings.setValue("prefs/play_last_channel", False)
    settings.setValue("prefs/imdb", False)
    settings.setValue("prefs/language", args.lang)
    settings.setValue("prefs/layout_direction", "ltr" if args.ltr else "")
    settings.sync()

    from tavuro import ui

    if want("welcome"):
        win = ui.MainWindow()
        win.open_sources = lambda: None
        win.resize(w, h)
        win.setAttribute(Qt.WA_DontShowOnScreen, NATIVE)
        win.show()
        settle(400)
        shoot(win, out, name("welcome"))
        win.closing = True
        win.hide()

    lib, sid = seed(DATA / "files")
    ui.MainWindow._startup = lambda self: None
    win = ui.MainWindow()
    win.resize(w, h)
    win.setAttribute(Qt.WA_DontShowOnScreen, NATIVE)
    win.show()
    settle(500)

    rows = win.model.rows
    pick = next(i for i, r in enumerate(rows) if r["name"] == "Atlas Sports 1 ᵁᴴᴰ")
    if want("live-idle"):
        win.channels_view.setCurrentIndex(win.model.index(pick, 0))
        win.channels_view.setFocus()
        shoot(win, out, name("live-idle"))
    if want("live"):
        win.play_row(rows[pick], list(rows), pick)
        win.player_stack.setCurrentWidget(win.video)
        win.transport.show()
        win.channels_view.setCurrentIndex(win.model.index(pick, 0))
        win.channels_view.setFocus()
        shoot(win, out, name("live"))
    if want("live-picked"):
        from PySide6.QtTest import QTest
        if not win.playing:
            win.play_row(rows[pick], list(rows), pick)
            win.player_stack.setCurrentWidget(win.video)
            win.transport.show()
        now = time.time()
        item = next(win.schedule.item(i) for i in range(win.schedule.count())
                    if win.schedule.item(i).data(Qt.UserRole)["stop"] < now - 3600)
        win.schedule.scrollToItem(item)
        settle(100)
        QTest.mouseClick(win.schedule.viewport(), Qt.LeftButton, pos=win.schedule.visualItemRect(item).center())
        settle(200)
        shoot(win, out, name("live-picked"))
    if want("fullscreen"):
        from tavuro import banner
        frame = frame_image(w, h)
        for label, data in (("fullscreen", win._banner_content()), ("fullscreen-movie", {
                "live": False, "logo": "http://posters.example/m2.png", "name": "North of Nowhere",
                "title": "North of Nowhere", "subtitle": "2025", "position": 2410.0, "duration": 6300.0,
                "paused": False, "ends_at": time.time() + 3890, "has_next": None, "volume": 100, "muted": False,
                "seek_run": None, "audio": "English", "subs": "Off"}), ("fullscreen-seek", {
                "live": False, "logo": "http://posters.example/m2.png", "name": "North of Nowhere",
                "title": "North of Nowhere", "subtitle": "2025", "position": 2440.0, "duration": 6300.0,
                "paused": False, "ends_at": time.time() + 3860, "has_next": None, "volume": 100, "muted": False,
                "seek_run": 30.0, "audio": "English", "subs": "Off"})):
            if data is None:
                continue
            logo = win.posters.get(data["logo"]) if not data["live"] else win.logos.get(data["logo"])
            info = {"w": 3840, "h": 2160, "fps": 50, "channels": 6}
            img, _hits = banner.render_banner(dict(data, hover=None), w, h, info, logo)
            shot = frame.copy()
            p = QPainter(shot)
            p.drawImage(0, h - img.height(), img)
            clock = banner.render_clock(w, data["live"], data.get("ends_at"))
            p.drawImage(0 if rtl.mirrored() else w - clock.width(), 0, clock)
            p.end()
            path = out / f"{name(label)}.png"
            shot.save(str(path))
            print("saved", path)
    if want("guide") or want("guide-later"):
        win.set_live_view(ui.GUIDE)
        settle(300)
        shoot(win, out, name("guide"))
        if want("guide-later") or not only:
            win.guide_view.scroll_to_time(ui.day_bounds(1)[0] + 9 * 3600)
            settle(200)
            shoot(win, out, name("guide-later"))
            win.guide_view.go_now()
        win.set_live_view("list")
    if want("categories"):
        sid = win.source_id
        win.lib.add_folder(sid, ui.LIVE, "Family")
        win.lib.move_to_folder(sid, ui.LIVE, "Kids", "Family")
        win.lib.set_folder_open(sid, ui.LIVE, "Family", False)
        win._reload_categories()
        shoot(win, out, name("categories"))
        for n, text in enumerate(("o", "kid", "zzz"), 1):
            win.category_search.setText(text)
            settle(100)
            shoot(win, out, name(f"categories-{n}"))
        win.category_search.clear()
    if want("movies"):
        win.set_tab(db.MOVIE)
        settle(300)
        win.grid.setCurrentIndex(win.vod_model.index(2, 0))
        win.grid.setFocus()
        shoot(win, out, name("movies"))
    if want("series"):
        win.set_tab(db.SERIES)
        settle(300)
        win.grid.setCurrentIndex(win.vod_model.index(0, 0))
        win.grid.setFocus()
        shoot(win, out, name("series"))
        win._open_series(win.vod_model.rows[0])
        settle(300)
        shoot(win, out, name("episodes"))
    for shot, tab in (("watching-movies", db.MOVIE), ("watching-series", db.SERIES)):
        if want(shot):
            win.set_tab(tab)
            settle(200)
            win.categories.setCurrentItem(win.categories.findItems(i18n.tr("Continue watching"), Qt.MatchContains)[0])
            settle(300)
            shoot(win, out, name(shot))
    if want("search"):
        win.set_tab(ui.LIVE)
        win.search.setText("night")
        win._on_search_changed()
        settle(400)
        shoot(win, out, name("search"))
        for kind in (db.CATCHUP, db.MOVIE):
            win.search_page.see_all(kind)
            settle(400)
            shoot(win, out, name(f"search-all-{kind}"))
            win.search_page.close_all()
        win.search.clear()
        settle(200)
    if want("settings"):
        QTimer.singleShot(400, lambda: (shoot(app.activeModalWidget() or win, out, name("settings")),
                                        (app.activeModalWidget() or win).close()))
        win.open_settings()
    for shot, page_name in (("settings-video", "Video"), ("settings-player", "Player"),
                            ("settings-look", "Appearance"), ("settings-backup", "Backup"), ("settings-ratings", "Ratings"),
                            ("settings-updates", "Updates")):
        if want(shot):
            def open_page(shot=shot, page_name=page_name):
                dialog = app.activeModalWidget() or win
                dialog.tabs.show_page(i18n.tr(page_name))
                QTimer.singleShot(200, lambda: (shoot(dialog, out, name(shot)), dialog.close()))
            QTimer.singleShot(400, open_page)
            win.open_settings()
    if want("playlists"):
        QTimer.singleShot(400, lambda: (shoot(app.activeModalWidget() or win, out, name("playlists")),
                                        (app.activeModalWidget() or win).close()))
        win.open_sources()
    if want("recordings"):
        QTimer.singleShot(400, lambda: (shoot(app.activeModalWidget() or win, out, name("recordings")),
                                        (app.activeModalWidget() or win).close()))
        win.open_recordings()
    if want("update-card"):
        from unittest import mock
        from tavuro import updates
        with mock.patch.object(updates, "can_install", return_value=True):
            win.update_card.show_found({"version": "9.9.9", "size": 69_000_000, "sha256": ""})
        shoot(win, out, name("update-card"))
        win.update_card.hide()
    if want("form"):
        form = ui.SourceForm("xtream", win)
        QTimer.singleShot(400, lambda: (shoot(form, out, name("form")), form.close()))
        form.exec()
    if want("help"):
        QTimer.singleShot(400, lambda: (shoot(app.activeModalWidget() or win, out, name("help")),
                                        (app.activeModalWidget() or win).close()))
        win.show_help()
    if want("apply"):  # Settings with another language picked, waiting for Apply
        def pick():
            box = win.settings_dialog.combos["language"]
            box.setCurrentIndex(box.findData("en" if args.lang == "ar" else "ar"))
            shoot(win.settings_dialog, out, name("apply"))
            box.setCurrentIndex(box.findData(args.lang))
            win.settings_dialog.close()
        QTimer.singleShot(400, pick)
        win.open_settings()
    if want("notice"):
        QTimer.singleShot(400, lambda: (shoot(app.activeModalWidget() or win, out, name("notice")),
                                        (app.activeModalWidget() or win).close()))
        ui.HelpDialog(win).show_notice()
    win.closing = True
    print("data folder:", DATA)
    for (place, text), (high, wide) in cut.items():
        print(f"CUT {place} {i18n.MARKS_RE.sub('', text)!r}: {high} px too tall, {wide} px too wide")
    if cut:
        sys.exit(f"{len(cut)} painted texts are cut off")


if __name__ == "__main__":
    main()

"""Run by test_window.py: Settings › Layout hides tabs at the top. Search still finds everything, and one tab stays."""
import os
import runpy
import sys
import traceback
from pathlib import Path
from unittest import mock

sys.argv = ["ui_shots.py", "unused", *sys.argv[1:]]
shots = runpy.run_path(str(Path(__file__).resolve().parent.parent / "tools" / "ui_shots.py"))

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from tavuro import REPOSITORY, common, db, help as help_page, settings, ui, updates

shots["install_fakes"]()
shots["seed"](shots["DATA"] / "files")
startup, ui.MainWindow._startup = ui.MainWindow._startup, lambda self: None
app = QApplication.instance()
ALL = ["live", "guide", "movie", "series"]


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def open_window(hidden=(), **saved):
    store = ui.rtl.app_settings()
    prefs = dict(settings.DEFAULTS, **{f"tab_{place}": False for place in hidden})
    settings.save_prefs(store, prefs)
    for key, value in {"tab": "live", "live_view": "list", **saved}.items():
        store.setValue(key, value)
    store.sync()
    window = ui.MainWindow()
    window.show()
    app.processEvents()
    return window


def buttons(window):
    return dict(zip(ALL, (window.tab_buttons[db.LIVE], window.guide_button, window.tab_buttons[db.MOVIE],
                          window.tab_buttons[db.SERIES])))


def shown(window):
    return [place for place, button in buttons(window).items() if button.isVisible()]


def on(window, place):
    """This page is the one on screen, with its tab marked."""
    page = {"live": window.channels_view, "guide": window.guide_view}.get(place, window.grid)
    assert window._place() == place, (window._place(), place)
    assert window.middle.currentWidget() is page and page.isVisible(), place
    assert [k for k, b in buttons(window).items() if b.isChecked()] == [place]


def in_settings(window, *steps):
    def act():
        try:
            for step in steps:
                step(window.settings_dialog)
                app.processEvents()
            window.settings_dialog.accept()
        except BaseException:  # Settings would stay open, and this would never end
            traceback.print_exc()
            os._exit(1)
    QTimer.singleShot(50, act)
    window.open_settings(settings.tr("Layout"))


def click(*places):
    def step(dialog):
        for place in places:
            box = dialog.tab_boxes[f"tab_{place}"]
            QTest.mouseClick(box, Qt.LeftButton, pos=box.rect().center())
    return step


# All four are on to begin with. Hiding the one on screen shows the first that's left, and it's all kept.
window = open_window()
assert shown(window) == ALL
on(window, "live")
in_settings(window, click("live"), lambda d: on(window, "guide"), click("guide"), lambda d: on(window, "movie"))
assert shown(window) == ["movie", "series"] and window.categories.count() and window.vod_model.rows
kept = settings.load_prefs(ui.rtl.app_settings())
assert [k for k in settings.TAB_KEYS if kept[k]] == ["tab_movie", "tab_series"]

# Keys don't open what's hidden, and still open the rest.
window.activateWindow()
wait(50)
assert app.activeWindow() is window
for keys, place in ((Qt.Key_1, "movie"), (Qt.Key_G, "movie"), (Qt.Key_3, "series"), (Qt.Key_G, "series"), (Qt.Key_2, "movie")):
    QTest.keyClick(window, keys, Qt.ControlModifier)
    app.processEvents()
    on(window, place)

# Search finds channels and programs as before; See all, playing and coming back work.
window.search.setText("night")
window._on_search_changed()
page = window.search_page
assert all(page.shown_rows(kind) for kind in (db.LIVE, db.EPG, db.CATCHUP, db.MOVIE))
page.see_all(db.LIVE)
assert page.currentWidget() is page.all_page and page.all_model.rows
page.grid.activated.emit(page.all_model.index(0))
assert window._playing_kind() == db.LIVE
assert page.close_all() and window.searching and shown(window) == ["movie", "series"]
window._leave_search()
app.processEvents()
on(window, "movie")
assert window._playing_kind() == db.LIVE  # it plays on

# A tab hidden while a search is open: the search stays.
window.search.setText("night")
window._on_search_changed()
in_settings(window, click("movie"))
assert window.searching and window.search.text() == "night" and page.isVisible() and page.shown_rows(db.LIVE)
window._leave_search()
app.processEvents()
on(window, "series")


# The last one can't be turned off; the others can come back, and the defaults bring back all.
def last(dialog):
    boxes = dialog.tab_boxes
    assert [k for k, box in boxes.items() if not box.isEnabled()] == ["tab_series"]
    click("series")(dialog)
    assert boxes["tab_series"].isChecked() and window.prefs["tab_series"]


in_settings(window, last, click("guide"), lambda d: click("series")(d), lambda d: on(window, "guide"))
assert shown(window) == ["guide"]
in_settings(window, lambda d: d._restore())
assert shown(window) == ALL
window._quitting = True
window.close()

# At the start: never on a hidden tab, whichever was open last.
for hidden, tab, view, place in (((), "live", "guide", "guide"), (("guide",), "live", "guide", "live"),
                                 (("live",), "live", "list", "guide"), (("live", "guide"), "live", "guide", "movie"),
                                 (("movie",), "movie", "list", "live"), (("live", "guide", "movie"), "movie", "list", "series"),
                                 (("live",), "series", "list", "series"), (ALL, "live", "list", "live")):
    window = open_window(hidden, tab=tab, live_view=view, channel="Meridian News")
    on(window, place)
    assert shown(window) == ([p for p in ALL if p not in hidden] or ALL), hidden
    with mock.patch.object(window, "_play_by_name") as play, mock.patch.object(window, "_auto_update"), \
            mock.patch.object(window.updates, "start"):
        startup(window)
        wait(50)
    assert play.called == bool({"live", "guide"} & set(shown(window))), hidden  # the last channel
    window._quitting = True
    window.close()

# The version, in Settings and in the help window, opens the page on GitHub.
opened = []
with mock.patch.object(common.QDesktopServices, "openUrl", side_effect=lambda url: opened.append(url.toString())):
    dialog = settings.SettingsDialog(dict(settings.DEFAULTS))
    dialog.findChild(QPushButton, "Link").click()
    page = help_page.HelpDialog()
    about = page.about
    assert about.text().count("<a ") == 1
    about.linkActivated.emit(REPOSITORY)
assert opened == [REPOSITORY] * 2 == ["https://github.com/alanazi8/Tavuro"] * 2
assert updates.RELEASES == f"{REPOSITORY}/releases"
print("all good")
sys.stdout.flush()
os._exit(0)

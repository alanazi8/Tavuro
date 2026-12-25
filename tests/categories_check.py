"""Run by test_window.py: the search box above the categories hides the others in place, and changes nothing else."""
import runpy
import sys
import time
from pathlib import Path
from unittest import mock

sys.argv = ["ui_shots.py", "unused", *sys.argv[1:]]
shots = runpy.run_path(str(Path(__file__).resolve().parent.parent / "tools" / "ui_shots.py"))

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView, QApplication

from tavuro import db, ui

shots["install_fakes"]()
shots["seed"](shots["DATA"] / "files")
ui.MainWindow._startup = lambda self: None
app = QApplication.instance()
window = ui.MainWindow()
window.show()
box, tree, lib, sid = window.category_search, window.categories, window.lib, window.source_id


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def shown():
    items = [tree.item(i) for i in range(tree.count())]
    return [item.data(Qt.UserRole).removeprefix(db.FOLDER) for item in items if not item.isHidden()]


def typed(text):
    box.clear()
    QTest.keyClicks(box, text)
    app.processEvents()
    return shown()


def use(names):
    """These categories, whatever the playlist has."""
    window._group_counts[sid, db.LIVE] = [{"grp": name, "n": 3} for name in names]
    window._reload_categories(load=False)


NAMES = ["Sports 4K", "asporting", "News", "AR| HBO 4K", "UK| MOVIES ᵁᴴᴰ ³⁸⁴⁰ᵖ", "AR| أطفال", "Kids", "Transport"]
use(NAMES)
everything = shown()
chosen = window.groups[db.LIVE]

with mock.patch.object(window, "_load_current") as load, mock.patch.object(lib, "save_group_order") as order, \
        mock.patch.object(window, "_set_history") as history:
    assert typed("s") != everything, "it starts with the first letter"
    assert typed("SPO") == typed("spo") == ["Sports 4K", "asporting", "Transport"], shown()
    assert typed("4k") == ["Sports 4K", "AR| HBO 4K"], shown()
    assert typed("uhd") == typed("3840") == ["UK| MOVIES ᵁᴴᴰ ³⁸⁴⁰ᵖ"], shown()
    assert typed("ar hbo") == ["AR| HBO 4K"], shown()
    box.setText("اطفال")
    assert shown() == ["AR| أطفال"], shown()
    assert window.groups[db.LIVE] == chosen and tree.currentItem().data(Qt.UserRole) == chosen
    assert box.completer() is None and window.middle.currentWidget() is not window.search_page
    assert tree.dragDropMode() == QAbstractItemView.NoDragDrop
    assert typed("nothing has this") == [] and window.no_categories.isVisible()
    use(NAMES + ["Nothing has this one"])  # an update while something is typed
    assert shown() == ["Nothing has this one"] and not window.no_categories.isVisible()
    QTest.keyClick(box, Qt.Key_Escape)
    assert box.text() == "" and tree.dragDropMode() == QAbstractItemView.InternalMove
    use(NAMES)
    assert shown() == everything
    wait(200)
    assert not load.called and not order.called and not history.called

# What's in a closed folder is found, and the folder closes again.
lib.add_folder(sid, db.LIVE, "Mine")
lib.move_to_folder(sid, db.LIVE, "Kids", "Mine")
lib.move_to_folder(sid, db.LIVE, "News", "Mine")
lib.set_folder_open(sid, db.LIVE, "Mine", False)
window._reload_categories(load=False)
assert "Kids" not in shown()
assert typed("kid") == ["Mine", "Kids"], shown()
assert typed("mine") == ["Mine"], shown()
box.clear()
assert "Kids" not in shown() and "Mine" in shown()

# Enter goes to the first one that's left, and it stays chosen without the search.
typed("kid")
QTest.keyClick(box, Qt.Key_Return)
assert window.groups[db.LIVE] == "Kids", "the folder around it is not what was found"
window._reload_categories(load=False)
assert window.groups[db.LIVE] == "Kids", "a refresh of the list went back to the folder"
box.clear()
assert window.groups[db.LIVE] == tree.currentItem().data(Qt.UserRole) == "Kids" and "News" in shown()

typed("spo")
QTest.keyClick(box, Qt.Key_Down)
assert window.groups[db.LIVE] == "Sports 4K"
QTest.keyClick(tree, Qt.Key_Down)
assert window.groups[db.LIVE] == "asporting", "the arrows skip what's hidden"
window.set_tab(db.MOVIE)
assert box.text() == "" and len(shown()) > 3

# With more categories than any provider has.
window.set_tab(db.LIVE)
use([f"{'AR UK US FR'.split()[i % 4]}| {'Sports Movies Kids News Transport'.split()[i % 5]} {i}" for i in range(3000)])
slowest = 0
for text in ("s", "sp", "spo", "spor", "spo", "sp", "s", ""):
    began = time.perf_counter()
    box.setText(text)
    app.processEvents()
    took = (time.perf_counter() - began) * 1000
    slowest = max(slowest, took)
    print(f"{text!r}: {len(shown())} left, {took:.0f} ms")
assert slowest < 1000, slowest
print("all good")
sys.stdout.flush()
window._quitting = True
window.close()

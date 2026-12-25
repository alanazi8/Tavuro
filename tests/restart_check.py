"""Run by test_window.py: Settings in the real window saves the language only with Apply, which asks about the restart on
top of Settings, and only once."""
import os
import runpy
import sys
import traceback
from pathlib import Path
from unittest import mock

sys.argv = ["ui_shots.py", "unused", *sys.argv[1:]]
shots = runpy.run_path(str(Path(__file__).resolve().parent.parent / "tools" / "ui_shots.py"))

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from tavuro import ui

shots["install_fakes"]()
shots["seed"](shots["DATA"] / "files")
ui.MainWindow._startup = lambda self: None
window = ui.MainWindow()
window._restart = mock.Mock()


def run(steps, answers, language="en", close=lambda dialog: dialog.accept()):
    """Settings opens, `steps` run in it; returns who asked, and whether Settings was still open after each answer."""
    window.settings_dialog, window._quitting = None, False
    window._restart.reset_mock()
    window.prefs.update(language=language, layout_direction="")
    ui.save_prefs(window.settings, window.prefs)
    parents, still_open = [], []

    def question(parent, *_text):
        parents.append(parent)
        return answers.pop(0)

    def act():
        dialog = window.settings_dialog
        try:
            for step in steps:
                step(dialog)
                still_open.append(dialog.isVisible())
            close(dialog)
        except BaseException:  # Settings would stay open, and this would never end
            traceback.print_exc()
            os._exit(1)

    QTimer.singleShot(50, act)
    with mock.patch.object(ui.QMessageBox, "question", side_effect=question):
        window.open_settings()
    return parents, still_open


def pick(key, value):
    return lambda dialog: dialog.combos[key].setCurrentIndex(dialog.combos[key].findData(value))


def arabic(dialog):
    assert not dialog.apply_button.isEnabled()
    pick("language", "ar")(dialog)
    assert dialog.apply_button.isEnabled()
    assert saved() == ("en", "") and window.prefs["language"] == "en"  # not before Apply


def saved():
    prefs = ui.load_prefs(window.settings)
    return prefs["language"], prefs["layout_direction"]


def shows(language, can_apply):
    def check(dialog):
        assert dialog.combos["language"].currentData() == language, dialog.combos["language"].currentData()
        assert dialog.apply_button.isEnabled() == can_apply
    return check


def press(dialog):
    dialog.apply_button.click()


parents, still_open = run([arabic, press], [QMessageBox.Yes])
assert isinstance(parents[0], ui.SettingsDialog) and len(parents) == 1, parents
assert still_open == [True, False] and window._restart.call_count == 1 and saved() == ("ar", "")

parents, still_open = run([arabic, press], [QMessageBox.No])
assert len(parents) == 1 and still_open == [True, True] and not window._restart.called  # not asked again on closing
assert saved() == ("ar", "")  # for the next start

# Back to the language on screen: saved too, with nothing to restart for.
parents, _ = run([shows("ar", True), pick("language", "en"), shows("en", True), press, shows("en", False)], [], "ar")
assert not parents and not window._restart.called and saved() == ("en", "")

for close in (lambda d: d.accept(), lambda d: d.close(), lambda d: QTest.keyClick(d, Qt.Key_Escape)):  # Close, X, Esc
    theme = "light" if window.prefs["theme"] == "dark" else "dark"
    parents, _ = run([arabic, pick("layout_direction", "ltr"), pick("theme", theme)], [], close=close)
    assert not parents and not window._restart.called and saved() == ("en", ""), saved()
    assert ui.load_prefs(window.settings)["theme"] == window.prefs["theme"] == theme  # the rest stays changed
    run([shows("en", False)], [])

parents, _ = run([lambda d: d._restore(), shows("", True)], [])
assert not parents and saved() == ("en", "") and window.prefs["theme"] == "dark"
run([lambda d: d._restore(), press], [])
assert saved() == ("", "")

parents, _ = run([lambda d: d.combos["theme"].setCurrentIndex(1)], [])
assert not parents and not window._restart.called

window.recorders[1] = mock.Mock()
with mock.patch.object(ui.QMessageBox, "information") as told:
    parents, _ = run([arabic, press], [])
assert not parents and told.call_count == 1 and not window._restart.called
window.recorders.clear()
window.closing = True
print("all good")

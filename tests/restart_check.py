"""Run by test_window.py: Settings in the real window asks about the restart on top of itself, and only once."""
import runpy
import sys
from pathlib import Path
from unittest import mock

sys.argv = ["ui_shots.py", "unused", *sys.argv[1:]]
shots = runpy.run_path(str(Path(__file__).resolve().parent.parent / "tools" / "ui_shots.py"))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

from tavuro import ui

shots["install_fakes"]()
shots["seed"](shots["DATA"] / "files")
ui.MainWindow._startup = lambda self: None
window = ui.MainWindow()
window._restart = mock.Mock()


def run(steps, answers):
    """Settings opens, `steps` run in it; returns who asked, and whether Settings was still open after each answer."""
    window.settings_dialog, window._quitting = None, False
    window._restart.reset_mock()
    window.prefs["language"] = "en"
    parents, still_open = [], []

    def question(parent, *_text):
        parents.append(parent)
        return answers.pop(0)

    def act():
        dialog = window.settings_dialog
        for step in steps:
            step(dialog)
            still_open.append(dialog.isVisible())
        dialog.accept()

    QTimer.singleShot(50, act)
    with mock.patch.object(ui.QMessageBox, "question", side_effect=question):
        window.open_settings()
    return parents, still_open


def arabic(dialog):
    assert not dialog.apply_button.isEnabled()
    dialog.combos["language"].setCurrentIndex(dialog.combos["language"].findData("ar"))
    assert dialog.apply_button.isEnabled()


def press(dialog):
    dialog.apply_button.click()


parents, still_open = run([arabic, press], [QMessageBox.Yes])
assert isinstance(parents[0], ui.SettingsDialog) and len(parents) == 1, parents
assert still_open == [True, False] and window._restart.call_count == 1

parents, still_open = run([arabic, press], [QMessageBox.No])
assert len(parents) == 1 and still_open == [True, True] and not window._restart.called  # not asked again on closing

parents, _ = run([arabic], [QMessageBox.Yes])
assert parents == [window] and window._restart.call_count == 1  # closed without Apply

parents, _ = run([lambda d: d.combos["theme"].setCurrentIndex(1)], [])
assert not parents and not window._restart.called

window.recorders[1] = mock.Mock()
with mock.patch.object(ui.QMessageBox, "information") as told:
    parents, _ = run([arabic, press], [])
assert not parents and told.call_count == 1 and not window._restart.called
window.recorders.clear()
window.closing = True
print("all good")

"""tools\\preview_cards.py [--lang ar [--ltr]]: the update cards in the real window, with made-up channels, to judge their look.

A small window beside it switches between them. Nothing is downloaded or installed, and your own playlists and settings
aren't touched.
"""
import itertools
import runpy
import sys
from pathlib import Path

flags = sys.argv[1:]
sys.argv = ["ui_shots.py", "preview", "--native", *flags]
shots = runpy.run_path(str(Path(__file__).with_name("ui_shots.py")))

from unittest import mock

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from tavuro import i18n, ui, updates

INFO = {"version": "9.9.9", "size": 69_000_000, "sha256": ""}


def main():
    shots["install_fakes"]()
    settings = updates.rtl.app_settings()
    settings.setValue("prefs/imdb", False)
    shots["seed"](shots["DATA"] / "files")
    ui.MainWindow._startup = lambda self: None
    window = ui.MainWindow()
    window.setWindowTitle("Preview")
    window.show()
    card = window.update_card
    for signal in (card.updateRequested, card.installRequested, card.skipRequested, card.cancelRequested):
        signal.disconnect()

    def found(installed):
        with mock.patch.object(updates, "can_install", return_value=installed):
            card.show_found(INFO)

    percent = itertools.cycle(range(1, 101))
    timer = QTimer(window, interval=60, timeout=lambda: card.show_progress(next(percent)))

    def downloading():
        card.info = INFO
        card.show_progress(1)
        timer.start()
    choices = [
        ("New version (installed app)", lambda: found(True)), ("New version (portable, zip, Mac)", lambda: found(False)),
        ("Downloading", downloading), ("Ready to restart", lambda: card.show_ready(None, INFO)),
        ("Something went wrong", lambda: card.show_failed("no internet connection")),
        ("Reminder, to compare", lambda: window.toast.show_reminder(
            "Tennis Masters Final", i18n.join(["Atlas Sports 1", ui.tr("starts at {time}", time="20:00")], "  ·  "), window.screen().availableGeometry())),
        ("Settings › Updates", lambda: window.open_settings(ui.tr("Updates")))]
    panel = QWidget(window, Qt.Tool)
    panel.setWindowTitle("Preview")
    layout = QVBoxLayout(panel)
    layout.addWidget(QLabel("Pick a card. Resize the big window to try other sizes."))
    for text, show in choices:
        layout.addWidget(QPushButton(text, clicked=lambda _=False, run=show: (timer.stop(), card.hide(), run())))
    panel.show()
    area = window.screen().availableGeometry()
    panel.move(area.left() + 60, area.top() + 140)
    found(True)
    return window, panel


if __name__ == "__main__":
    keep = main()
    sys.exit(shots["app"].exec())

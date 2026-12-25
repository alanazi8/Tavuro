"""Run by test_window.py: a change in Settings shows right away, applies only what it's about, and leaves nothing behind."""
import runpy
import sys
from pathlib import Path
from unittest import mock

sys.argv = ["ui_shots.py", "unused", *sys.argv[1:]]
shots = runpy.run_path(str(Path(__file__).resolve().parent.parent / "tools" / "ui_shots.py"))

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from tavuro import ui

shots["install_fakes"]()
shots["seed"](shots["DATA"] / "files")
ui.MainWindow._startup = lambda self: None
app = QApplication.instance()
window = ui.MainWindow()
window.show()


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def settings(act):
    failed = []

    def run():
        try:
            act(window.settings_dialog)
        except BaseException as e:
            failed.append(e)
        window.settings_dialog.accept()
    QTimer.singleShot(50, run)
    window.open_settings()
    wait(50)
    if failed:
        raise failed[0]


def one_box(dialog):
    video = mock.Mock(wraps=window.video.set_video_options)
    with mock.patch.object(app, "setStyleSheet") as restyle, \
            mock.patch.object(window, "_reload_categories") as reload, \
            mock.patch.object(window.video, "set_video_options", video):
        dialog.clock.click()
        assert window.prefs["show_clock"] is dialog.clock.isChecked() is window.banner.show_clock
        assert not video.called
        dialog.smooth.click()
        assert video.call_count == 1 and window.video.smooth_motion is dialog.smooth.isChecked()
        wait(100)
        assert not restyle.called and not reload.called, "a checkbox restyled the whole app"


def look(dialog):
    before = app.styleSheet()
    box = dialog.combos["theme"]
    box.setCurrentIndex(box.findData("light"))
    assert app.styleSheet() == before, "the choice has to show before the window is busy with the colors"
    wait(150)
    assert ui.THEME.name == "light" and app.styleSheet() != before
    box.setCurrentIndex(box.findData("dark"))
    wait(150)
    assert app.styleSheet() == before
    with mock.patch.object(app, "setStyleSheet") as restyle:
        box = dialog.combos["poster"]
        box.setCurrentIndex(box.findData("large"))
        wait(150)
        assert ui.THEME.poster_name == "large" and window.posters._size == ui.THEME.poster
        assert not restyle.called, "the size of the posters isn't in the style sheet"


settings(one_box)
settings(look)


def opened_and_closed(name, show):
    """The first time also makes parts that stay, like the arrows of a table."""
    counts = []
    for _ in range(3):
        QTimer.singleShot(50, lambda: (app.activePopupWidget() or app.activeModalWidget()).close())
        show()
        wait(80)
        counts.append(len(app.allWidgets()))
    assert counts[1] == counts[2], f"{name}: parts of closed ones are still there, {counts}"


window.set_tab(ui.LIVE)
window.play_row(window.model.rows[0], list(window.model.rows), 0)
for name, show in {"settings": window.open_settings, "playlists": window.open_sources,
                   "recordings": window.open_recordings, "help": window.show_help,
                   "subtitles": window.open_subtitle_settings, "sorting": window._show_group_sort_menu,
                   "the video's menu": window._video_menu}.items():
    opened_and_closed(name, show)
# What reports to an open window finds none now.
window._update_times()
window._on_version_status("")
wait(300)
print("all good")
sys.stdout.flush()
window._quitting = True
window.close()

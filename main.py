import os
import sys


def _bundle_dir():
    # PyInstaller unpacks next to the exe (sys._MEIPASS); in development libmpv lives in vendor/.
    if hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")


def main():
    if sys.platform == "win32":
        dll_dir = _bundle_dir()
        os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")
        os.add_dll_directory(dll_dir)
    elif sys.platform.startswith("linux") and not os.environ.get("QT_QPA_PLATFORM"):
        # mpv draws into an X11 window; under Wayland that means XWayland.
        os.environ["QT_QPA_PLATFORM"] = "xcb"

    import locale
    from PySide6.QtGui import QIcon, QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    if sys.platform == "darwin":
        # macOS draws video through OpenGL (see player.py); mpv's renderer needs a modern core profile,
        # which has to be asked for before the application starts.
        fmt = QSurfaceFormat()
        fmt.setVersion(4, 1)
        fmt.setProfile(QSurfaceFormat.CoreProfile)
        QSurfaceFormat.setDefaultFormat(fmt)

    from streampilot import APP_NAME, APP_VERSION, diagnostics, system
    diagnostics.setup(system.data_dir(), APP_VERSION)  # logs, freeze and crash reports (Help › Open logs folder)
    from streampilot.ui import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    app.setWindowIcon(QIcon(os.path.join(base, "assets", "streampilot.ico")))
    app.setStyle("Fusion")
    # libmpv requires the C numeric locale; Qt may have changed it.
    locale.setlocale(locale.LC_NUMERIC, "C")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

import os
import sys


def _bundle_dir():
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
    elif sys.platform == "darwin" and hasattr(sys, "_MEIPASS"):
        # The packaged app has its own libmpv. Without this only Homebrew's is found, or none.
        from ctypes.macholib import dyld
        dyld.DEFAULT_LIBRARY_FALLBACK.insert(0, sys._MEIPASS)

    import locale
    from PySide6.QtGui import QIcon, QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    if sys.platform == "darwin":
        # mpv's macOS renderer needs a core profile, which has to be requested before the application starts.
        fmt = QSurfaceFormat()
        fmt.setVersion(4, 1)
        fmt.setProfile(QSurfaceFormat.CoreProfile)
        QSurfaceFormat.setDefaultFormat(fmt)

    from tavuro import APP_NAME, APP_VERSION, diagnostics, system
    system.move_old_data()
    diagnostics.setup(system.data_dir(), APP_VERSION)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    from tavuro import rtl
    rtl.copy_old_settings()
    saved = rtl.app_settings()
    rtl.setup(app, saved.value("prefs/language", "") or "", saved.value("prefs/layout_direction", "") or "")
    from tavuro.ui import MainWindow
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    if not (sys.platform == "darwin" and hasattr(sys, "_MEIPASS")):  # the packaged Mac app has its own, larger icon
        app.setWindowIcon(QIcon(os.path.join(base, "assets", "tavuro.ico")))
    app.setStyle("Fusion")
    # libmpv requires the C numeric locale; Qt may have changed it.
    locale.setlocale(locale.LC_NUMERIC, "C")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

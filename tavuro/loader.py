"""Reads long lists in the background, so the window keeps answering while a big playlist loads."""
import threading

from PySide6.QtCore import QThread, Signal

from . import db, diagnostics


FAILED = object()


class ListLoader(QThread):
    """Each kind of list has a slot, and only the newest request in a slot counts: the one before is dropped, or cut
    short when it's already running. `work` gets a Library of its own; `done` runs in the window's thread."""
    _loaded = Signal(str, int, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ready = threading.Condition()
        self._waiting, self._newest, self._done = {}, {}, {}
        self._running = None
        self._library = None
        self._stopping = False
        self._loaded.connect(self._deliver)

    def request(self, slot, library, work, done):
        with self._ready:
            self._newest[slot] = number = self._newest.get(slot, 0) + 1
            self._done[slot] = done
            self._waiting[slot] = (number, work, library.show_hidden, library.unlocked)
            if self._running == slot:
                self._library.conn.interrupt()
            self._ready.notify()
        if not self.isRunning():
            self.start()

    def forget(self, slot):
        """What was asked for in this slot isn't needed any more."""
        with self._ready:
            if self._done.pop(slot, None) is None:
                return
            self._newest[slot] += 1
            self._waiting.pop(slot, None)
            if self._running == slot:
                self._library.conn.interrupt()

    def busy(self, slot):
        return slot in self._done

    def stop(self):
        with self._ready:
            self._stopping = True
            self._done.clear()
            if self._running is not None:
                self._library.conn.interrupt()
            self._ready.notify()
        self.wait()

    def _deliver(self, slot, number, found):
        if number == self._newest.get(slot) and slot in self._done:
            done = self._done.pop(slot)
            if found is not FAILED:
                done(found)

    def run(self):
        library = db.Library()
        try:
            while True:
                with self._ready:
                    while not self._waiting and not self._stopping:
                        self._ready.wait()
                    if self._stopping:
                        return
                    slot = next(iter(self._waiting))
                    number, work, library.show_hidden, library.unlocked = self._waiting.pop(slot)
                    self._running, self._library = slot, library
                try:
                    found = work(library)
                except Exception as e:  # also when it was cut short, which nobody waits for
                    found = FAILED
                    if self._newest[slot] == number and not self._stopping:
                        diagnostics.log.error("Reading a list failed: %s", e)
                finally:
                    with self._ready:
                        self._running = None
                self._loaded.emit(slot, number, found)
        finally:
            library.conn.close()

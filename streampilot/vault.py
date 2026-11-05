"""Secrets at rest: logins encrypted for this Windows account (DPAPI), and parental-control PIN hashes.

library.db is the one file a viewer might copy or back up, so the addresses and logins in it are encrypted with
the Windows Data Protection API: only the same Windows account on the same PC can read them back. Elsewhere (tests,
development on another OS) values are stored as they are.
"""
import base64
import hashlib
import hmac
import os
import sys

PREFIX = "dpapi:"
ENTROPY = b"StreamPilot library secrets v1"
PIN_ITERATIONS = 200_000


class _Dpapi:
    """CryptProtectData / CryptUnprotectData through ctypes (no extra packages)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        self.ctypes, self.Blob = ctypes, Blob
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.protect_fn, self.unprotect_fn = crypt32.CryptProtectData, crypt32.CryptUnprotectData
        for fn in (self.protect_fn, self.unprotect_fn):
            fn.restype = wintypes.BOOL
        self.kernel32.LocalFree.argtypes = [ctypes.c_void_p]

    def _blob(self, data):
        buf = self.ctypes.create_string_buffer(data, len(data))
        return self.Blob(len(data), self.ctypes.cast(buf, self.ctypes.POINTER(self.ctypes.c_char))), buf

    def _run(self, fn, data):
        ctypes = self.ctypes
        src, _keep = self._blob(data)
        entropy, _keep2 = self._blob(ENTROPY)
        out = self.Blob()
        CRYPTPROTECT_UI_FORBIDDEN = 0x1
        if not fn(ctypes.byref(src), None, ctypes.byref(entropy), None, None, CRYPTPROTECT_UI_FORBIDDEN,
                  ctypes.byref(out)):
            raise OSError(ctypes.get_last_error(), "DPAPI call failed")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            self.kernel32.LocalFree(out.pbData)

    def protect(self, data):
        return self._run(self.protect_fn, data)

    def unprotect(self, data):
        return self._run(self.unprotect_fn, data)


def _default_backend():
    if sys.platform != "win32":
        return None
    try:
        return _Dpapi()
    except (OSError, AttributeError):
        return None


backend = _default_backend()  # tests swap in their own


def available():
    return backend is not None


def protect(text):
    """Encrypt for this Windows account; unchanged when empty, already encrypted or when DPAPI isn't there."""
    if not text or text.startswith(PREFIX) or backend is None:
        return text
    try:
        return PREFIX + base64.b64encode(backend.protect(text.encode("utf-8"))).decode("ascii")
    except OSError:  # never lose a login over this: keep it as typed
        return text


def unprotect(text):
    """The plain value. Something encrypted by another Windows account or PC reads as "" (re-enter it)."""
    if not text or not text.startswith(PREFIX):
        return text
    if backend is None:
        return ""
    try:
        return backend.unprotect(base64.b64decode(text[len(PREFIX):])).decode("utf-8")
    except (OSError, ValueError):
        return ""


def is_protected(text):
    return bool(text) and text.startswith(PREFIX)


# Parental control PIN: only a salted, slow hash is stored.

def hash_pin(pin):
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PIN_ITERATIONS)
    return f"pbkdf2${PIN_ITERATIONS}${salt.hex()}${digest.hex()}"


def check_pin(pin, stored):
    try:
        scheme, iterations, salt, digest = (stored or "").split("$")
        if scheme != "pbkdf2":
            return False
        mine = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt), int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(mine.hex(), digest)

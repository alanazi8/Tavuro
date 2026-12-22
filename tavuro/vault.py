"""DPAPI on Windows; elsewhere AES-GCM with a key in the login keyring, or as typed without one."""
import base64
import hashlib
import hmac
import os
import sys

from . import APP_NAME, OLD_NAME

PREFIX = "dpapi:"
KEYRING_PREFIX = "kr1:"
PREFIXES = (PREFIX, KEYRING_PREFIX)
KEYRING_KEY = "library-key"
ENTROPY = b"StreamPilot library secrets v1"  # the old name stays: saved logins open only with it
PIN_ITERATIONS = 200_000
# A stored hash names its own iteration count: past this many, a check would freeze the window.
MAX_PIN_ITERATIONS = 1_000_000


class _Dpapi:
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


class _KeyringAesGcm:
    prefix = KEYRING_PREFIX

    def __init__(self, store=None):
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if store is None:
            import keyring as store
        self.InvalidTag = InvalidTag
        key = store.get_password(APP_NAME, KEYRING_KEY)
        if not key:
            key = (store.get_password(OLD_NAME, KEYRING_KEY)
                   or base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii"))
            store.set_password(APP_NAME, KEYRING_KEY, key)
        self.aead = AESGCM(base64.b64decode(key))

    def protect(self, data):
        nonce = os.urandom(12)
        return nonce + self.aead.encrypt(nonce, data, ENTROPY)

    def unprotect(self, data):
        try:
            return self.aead.decrypt(data[:12], data[12:], ENTROPY)
        except self.InvalidTag as e:
            raise OSError("wrong key") from e


def _default_backend():
    try:
        return _Dpapi() if sys.platform == "win32" else _KeyringAesGcm()
    except Exception:
        return None


_UNSET = object()
backend = _UNSET


def _backend():
    global backend
    if backend is _UNSET:
        backend = _default_backend()
    return backend


def _prefix(b):
    return getattr(b, "prefix", PREFIX)


def available():
    return _backend() is not None


def protect(text):
    if not text or is_protected(text):
        return text
    b = _backend()
    if b is None:
        return text
    try:
        return _prefix(b) + base64.b64encode(b.protect(text.encode("utf-8"))).decode("ascii")
    except OSError:  # never lose a login over this: keep it as typed
        return text


def unprotect(text):
    """'' when it was encrypted by another user, PC or keyring."""
    if not is_protected(text):
        return text
    b = _backend()
    if b is None or not text.startswith(_prefix(b)):
        return ""
    try:
        return b.unprotect(base64.b64decode(text[len(_prefix(b)):])).decode("utf-8")
    except (OSError, ValueError):
        return ""


def is_protected(text):
    return bool(text) and text.startswith(PREFIXES)


def hash_pin(pin):
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PIN_ITERATIONS)
    return f"pbkdf2${PIN_ITERATIONS}${salt.hex()}${digest.hex()}"


def _pin_parts(stored):
    try:
        scheme, iterations, salt, digest = (stored if isinstance(stored, str) else "").split("$")
        iterations, salt = int(iterations), bytes.fromhex(salt)
        bytes.fromhex(digest)
    except ValueError:
        return None
    if scheme != "pbkdf2" or not 1 <= iterations <= MAX_PIN_ITERATIONS or len(salt) != 16 or len(digest) != 64:
        return None
    return iterations, salt, digest


def is_pin_hash(stored):
    return _pin_parts(stored) is not None


def check_pin(pin, stored):
    parts = _pin_parts(stored)
    if parts is None:
        return False
    iterations, salt, digest = parts
    mine = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(mine.hex(), digest.lower())

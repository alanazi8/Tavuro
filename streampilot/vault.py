"""Secrets at rest: logins encrypted for this user, and parental-control PIN hashes.

library.db is the one file a viewer might copy or back up, so the addresses and logins in it are encrypted:
- Windows: with the Data Protection API (DPAPI), so only the same Windows account on the same PC can read them.
- Linux and macOS: with AES-GCM, under a key kept in the login keyring / Keychain (the `keyring` and
  `cryptography` packages). Without them, or without a keyring (a bare server), values are stored as they are.
"""
import base64
import hashlib
import hmac
import os
import sys

PREFIX = "dpapi:"            # DPAPI
KEYRING_PREFIX = "kr1:"      # AES-GCM with the key in the keyring
PREFIXES = (PREFIX, KEYRING_PREFIX)
KEYRING_SERVICE, KEYRING_KEY = "StreamPilot", "library-key"
ENTROPY = b"StreamPilot library secrets v1"
PIN_ITERATIONS = 200_000
# A stored PIN hash names its own iteration count, and a restored backup can bring any stored value: past this
# many a check would freeze the window, so such a value opens nothing.
MAX_PIN_ITERATIONS = 1_000_000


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


class _KeyringAesGcm:
    """AES-256-GCM with a random key stored in the user's keyring (GNOME Keyring, KWallet, macOS Keychain)."""

    prefix = KEYRING_PREFIX

    def __init__(self, store=None):
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if store is None:
            import keyring as store
        self.InvalidTag = InvalidTag
        key = store.get_password(KEYRING_SERVICE, KEYRING_KEY)
        if not key:
            key = base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")
            store.set_password(KEYRING_SERVICE, KEYRING_KEY, key)
        self.aead = AESGCM(base64.b64decode(key))

    def protect(self, data):
        nonce = os.urandom(12)
        return nonce + self.aead.encrypt(nonce, data, ENTROPY)

    def unprotect(self, data):
        try:
            return self.aead.decrypt(data[:12], data[12:], ENTROPY)
        except self.InvalidTag as e:  # another key: another user or PC, or a reset keyring
            raise OSError("wrong key") from e


def _default_backend():
    try:
        return _Dpapi() if sys.platform == "win32" else _KeyringAesGcm()
    except Exception:  # noqa: BLE001 - no packages, no keyring daemon, a locked keyring: store as typed
        return None


_UNSET = object()
backend = _UNSET  # found on first use (opening the keyring can ask to unlock it); tests swap in their own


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
    """Encrypt for this user; unchanged when empty, already encrypted or when there's nothing to encrypt with."""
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
    """The plain value. Something encrypted by another user, PC or keyring reads as "" (re-enter it)."""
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


# Parental control PIN: only a salted, slow hash is stored.

def hash_pin(pin):
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PIN_ITERATIONS)
    return f"pbkdf2${PIN_ITERATIONS}${salt.hex()}${digest.hex()}"


def _pin_parts(stored):
    """(iterations, salt, digest) of a stored PIN hash in the form hash_pin writes, or None."""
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
    """Whether a value (from a backup, say) is a PIN hash this app can check without hanging."""
    return _pin_parts(stored) is not None


def check_pin(pin, stored):
    parts = _pin_parts(stored)
    if parts is None:
        return False
    iterations, salt, digest = parts
    mine = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(mine.hex(), digest.lower())

"""The key that signs Tavuro's updates. Installed copies accept only updates signed with it.

    tools\\release_key.py new                      make the key, once
    tools\\release_key.py restore <backup file>    put it back, on a new computer or Windows account
    tools\\release_key.py sign <setup.exe> <version> <update.json>    package.ps1 does this for each release

The working copy is locked to this Windows account. The backup is not: it belongs on a USB stick or in a password
manager, never in the repository or on GitHub.
"""
import base64
import ctypes
import hashlib
import json
import re
import sys
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

FOLDER = Path.home() / "Tavuro release key"
KEY = FOLDER / "key.locked"
BACKUP = FOLDER / "BACKUP - keep this safe.txt"
SOURCE = ROOT / "tavuro" / "updates.py"


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name, data):
    crypt32, kernel32 = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32")
    given, out = _Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_char))), _Blob()
    if not getattr(crypt32, name)(ctypes.byref(given), None, None, None, None, 1, ctypes.byref(out)):
        sys.exit("Windows couldn't unlock the key: it belongs to another account or computer. Use the backup: "
                 "tools\\release_key.py restore <backup file>")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel32.LocalFree(out.data)


def public_text(key):
    return base64.b64encode(key.public_key().public_bytes_raw()).decode()


def keys_in_app():
    return re.search(r'PUBLIC_KEYS = \((.*?)\)', SOURCE.read_text("utf-8"), re.S)[1]


def save(key):
    KEY.write_bytes(_dpapi("CryptProtectData", key.private_bytes_raw()))


def new():
    if KEY.exists() or BACKUP.exists():
        sys.exit(f"There is a key already in {FOLDER}. A new one would cut off every installed copy from updates.")
    FOLDER.mkdir(exist_ok=True)
    key = Ed25519PrivateKey.generate()
    save(key)
    BACKUP.write_text(
        "Tavuro's update key. SECRET.\n\n"
        "Whoever has the line below can make updates that every installed Tavuro accepts.\n"
        "Move this file to a USB stick, or paste the line into a password manager, and delete it from this computer.\n"
        "Never put it on GitHub, in an email or in a chat.\n\n"
        "To put the key back on a new computer:  tools\\release_key.py restore <this file>\n\n"
        f"KEY {base64.b64encode(key.private_bytes_raw()).decode()}\n", encoding="utf-8")
    text = SOURCE.read_text("utf-8")
    SOURCE.write_text(text.replace('PUBLIC_KEYS = ("",)', f'PUBLIC_KEYS = ("{public_text(key)}",)'), encoding="utf-8",
                      newline="\n")
    print(f"Made. Its public half is in {SOURCE.name}.\nBack this file up, then delete it here: {BACKUP}")


def restore(path):
    found = re.search(r"^KEY (\S{44})$", Path(path).read_text("utf-8"), re.M)
    if not found:
        sys.exit("That file has no key in it")
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(found[1]))
    if public_text(key) not in keys_in_app():
        sys.exit("That key isn't the one Tavuro checks updates with")
    FOLDER.mkdir(exist_ok=True)
    save(key)
    print("The key is back")


def sign(setup, version, out):
    from tavuro import updates
    if not KEY.exists():
        sys.exit(f"No update key in {FOLDER}: tools\\release_key.py restore <backup file>")
    key = Ed25519PrivateKey.from_private_bytes(_dpapi("CryptUnprotectData", KEY.read_bytes()))
    data = Path(setup).read_bytes()
    signed = json.dumps({"app": "Tavuro", "version": version, "size": len(data),
                         "sha256": hashlib.sha256(data).hexdigest()})
    signature = base64.b64encode(key.sign(updates.SIGNED_AS + signed.encode())).decode()
    text = json.dumps({"signed": signed, "signature": signature}, indent=2) + "\n"
    info = updates.read_info(text)  # as the app will
    if Path(setup).name != updates.setup_name(version) or not updates.matches(Path(setup), info):
        sys.exit("The signed information doesn't fit that installer")
    Path(out).write_text(text, encoding="utf-8", newline="\n")
    print(f"Signed the update to {version}")


if __name__ == "__main__":
    commands = {"new": (new, 0), "restore": (restore, 1), "sign": (sign, 3)}
    run, count = commands.get(sys.argv[1] if len(sys.argv) > 1 else "", (None, 0))
    if run is None or len(sys.argv) != count + 2:
        sys.exit(__doc__)
    run(*sys.argv[2:])

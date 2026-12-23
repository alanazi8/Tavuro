"""tools/licenses_mac.py <list of binaries> <folder>: the license texts and exact sources for the Mac app.

installer/Tavuro-mac.spec runs it. It stops the build if the app holds a library that nothing here covers.
"""
import json
import re
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from licenses import PACKAGES, ROOT, package_texts

LICENSE_NAMES = re.compile(r"(licen[sc]e|copying|copyright|notice|unlicense)", re.I)
PIP_PARTS = ("PySide6", "shiboken6", "cryptography", "_cffi_backend")


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, cwd=ROOT).stdout.strip()


def main():
    binaries, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
    cellar = Path(run("brew", "--cellar")).resolve()
    python = Path(sys.base_prefix).resolve()
    formulas, unknown = {}, []
    for name, source in binaries:
        path = Path(source).resolve()
        if path.is_relative_to(cellar):
            formula, keg = path.relative_to(cellar).parts[:2]
            formulas[formula] = cellar / formula / keg
        elif not path.is_relative_to(python) and not name.startswith(PIP_PARTS):
            unknown.append(source)
    if unknown:
        sys.exit(f"No license is known for: {unknown}")

    shutil.rmtree(out, ignore_errors=True)
    texts = out / "licenses"
    texts.mkdir(parents=True)
    for name in ("LICENSE", "THIRD-PARTY-NOTICES.md"):
        shutil.copy(ROOT / name, out)
    for name in ("LGPL-3.0.txt", "Python-incorporated-software.txt", "Fluent-icons-LICENSE.txt"):
        shutil.copy(ROOT / "licenses" / name, texts)
    shutil.copy(next(python.rglob("LICENSE.txt")), texts / "Python-LICENSE.txt")
    package_texts(texts, (*PACKAGES, "keyring"))

    lines, missing = [], []
    for info in json.loads(run("brew", "info", "--json=v2", "--formula", *sorted(formulas)))["formulae"]:
        name, keg = info["name"], formulas[info["name"]]
        found = [p for p in keg.iterdir() if p.is_file() and LICENSE_NAMES.search(p.name)]
        if not found:
            missing.append(f"{name} ({info['license']})")
        for p in found:
            shutil.copy(p, texts / f"{name}-{p.name}{'' if p.suffix in ('.txt', '.md') else '.txt'}")
        recipe = f"https://github.com/Homebrew/homebrew-core/blob/{info['tap_git_head']}/{info['ruby_source_path']}"
        lines.append(f"{name} {keg.name} ({info['license']})\n  {info['urls']['stable']['url']}\n  built with {recipe}")
    if missing:
        sys.exit(f"These came without their license text: {missing}")

    app_version = re.search(r'APP_VERSION = "(.+)"', (ROOT / "tavuro" / "__init__.py").read_text("utf-8"))[1]
    qt, py = version("PySide6-Essentials"), sys.version.split()[0]
    (out / "SOURCES.txt").write_text(f"""The source code of Tavuro {app_version} for Mac and of everything in it

You may have, change and share all of it: see LICENSE, THIRD-PARTY-NOTICES.md and the licenses folder. These links lead
to the exact versions used here. If one stops working, ask on the project's page for a copy.

Tavuro (GPL 3 or later)
  https://github.com/alanazi8/Tavuro/tree/{run("git", "rev-parse", "HEAD")}
Qt {qt} (LGPL 3)
  https://download.qt.io/official_releases/qt/{'.'.join(qt.split('.')[:2])}/{qt}/single/
Qt for Python {qt}: PySide6 and Shiboken (LGPL 3)
  https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{qt}-src/
Python {py}
  https://github.com/python/cpython/tree/v{py}
cryptography {version("cryptography")}, with OpenSSL
  https://github.com/pyca/cryptography/tree/{version("cryptography")}
cffi {version("cffi")}
  https://github.com/python-cffi/cffi/tree/v{version("cffi")}
keyring {version("keyring")}
  https://github.com/jaraco/keyring/tree/v{version("keyring")}
python-mpv {version("mpv")}
  https://github.com/jaseg/python-mpv/tree/v{version("mpv")}
tzdata {version("tzdata")}
  https://github.com/python/tzdata/tree/{version("tzdata")}
PyInstaller {version("pyinstaller")} (the program that starts the app)
  https://github.com/pyinstaller/pyinstaller/tree/v{version("pyinstaller")}

The video player mpv and its libraries, built by Homebrew:

""" + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"Licenses: {len(binaries)} files covered, {len(formulas)} from Homebrew, {len(list(texts.iterdir()))} texts")


if __name__ == "__main__":
    main()

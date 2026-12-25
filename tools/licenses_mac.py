"""tools/licenses_mac.py <list of files> <folder>: the license texts and exact sources for the Mac app.

installer/Tavuro-mac.spec runs it. It stops the build if the app holds a library or Python package that nothing here
covers.
"""
import json
import re
import shutil
import subprocess
import sys
import sysconfig
from importlib.metadata import distributions, version
from pathlib import Path

from licenses import PACKAGES, ROOT, package_texts

LICENSE_NAMES = re.compile(r"(licen[sc]e|copying|copyright|notice|gpl-)", re.I)
QT = {"PySide6_Essentials", "shiboken6"}  # they come without a license text: it's licenses/LGPL-3.0.txt
LISTED = {*PACKAGES, "keyring"}  # SOURCES.txt names these itself


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, cwd=ROOT).stdout.strip()


def python_license():
    path = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    if "PYTHON SOFTWARE FOUNDATION LICENSE" not in path.read_text("utf-8"):
        sys.exit(f"Not Python's license: {path}")
    return path


def package_owners():
    """Which Python package each installed file belongs to."""
    return {Path(f.locate()).resolve(): d.name for d in distributions() for f in d.files or ()}


def license_files(name, keg, license_name):
    """The license texts that Homebrew installed with a library, as {file name: text}."""
    found = {p.name: p.read_bytes() for p in keg.iterdir() if p.is_file() and LICENSE_NAMES.search(p.name)
             and p.suffix != ".cfg"}
    if not found and license_name == "blessing":  # SQLite is in the public domain; its header says so
        notice = re.match(r"/\*.*?\*{20,}", (keg / "include/sqlite3.h").read_text("utf-8"), re.S)
        if notice and "disclaims copyright" in notice[0]:
            found["public-domain"] = notice[0].encode()
    return found


def source_address(name, keg):
    """The source code that this copy was built from. "brew info" would tell the newest version's instead."""
    packages = json.loads((keg / "sbom.spdx.json").read_text("utf-8"))["packages"]
    address = next((p["downloadLocation"] for p in packages if p["name"] == name), "")
    if not address.startswith("https://") or "ghcr.io/" in address:
        sys.exit(f"Homebrew doesn't say where the source code of {name} is: {address!r}")
    return address


def main():
    files, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
    cellar = Path(run("brew", "--cellar")).resolve()
    python = Path(sys.base_prefix).resolve()
    owners = package_owners()
    formulas, packages, unknown = {}, set(), []
    for name, source in files:
        path = Path(source).resolve()
        if path in owners:
            packages.add(owners[path])
        elif path.is_relative_to(cellar):
            formula, keg = path.relative_to(cellar).parts[:2]
            formulas[formula] = cellar / formula / keg
        elif not path.is_relative_to(python) and path != ROOT / "main.py" and not path.is_relative_to(ROOT / "tavuro"):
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
    shutil.copy(python_license(), texts / "Python-LICENSE.txt")
    packages = (packages | LISTED) - QT
    package_texts(texts, sorted(packages))
    others = "\n".join(f"{p} {version(p)}\n  https://pypi.org/project/{p}/{version(p)}/#files"
                       for p in sorted(packages - LISTED))

    recipes = out / "recipes"
    recipes.mkdir()
    lines, missing = [], []
    for info in json.loads(run("brew", "info", "--json=v2", "--formula", *sorted(formulas)))["formulae"]:
        name, keg = info["name"], formulas[info["name"]]
        found = license_files(name, keg, info["license"])
        if not found:
            missing.append(f"{name} ({info['license']})")
        for file, text in found.items():
            ending = "" if file.lower().endswith((".txt", ".md")) else ".txt"
            (texts / f"{name}-{file}{ending}").write_bytes(text)
        shutil.copy(keg / ".brew" / f"{name}.rb", recipes)
        lines.append(f"{name} {keg.name} ({info['license']})\n  {source_address(name, keg)}\n"
                     f"  built with recipes/{name}.rb")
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
{others}

The video player mpv and its libraries, built by Homebrew. The recipes folder has the steps it used, with any changes it
made to the source code:

""" + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"Licenses: {len(files)} files covered, {len(formulas)} parts from Homebrew, {len(packages | QT)} Python packages, "
          f"{len(list(texts.iterdir()))} texts")


if __name__ == "__main__":
    main()

"""tools\\licenses.py <built app folder>: puts the license texts and the list of exact sources next to the built app.

build.ps1 runs it. It stops the build if the app holds a library no entry here covers, so the notices stay complete.
"""
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
from importlib.metadata import distribution, version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Which files of the build belong to which part of THIRD-PARTY-NOTICES.md.
PARTS = {
    "libmpv": r"libmpv-2\.dll",
    "Qt for Python": r"(PySide6|shiboken6)/.*(Qt|qt|q[a-z0-9]+\.dll|pyside6|[Ss]hiboken).*",
    "Mesa": r"PySide6/opengl32sw\.dll",
    "Microsoft runtime": r"(.*/)?(MSVCP140.*|VCRUNTIME140.*|ucrtbase|api-ms-win-.*)\.dll",
    "OpenSSL": r"lib(crypto|ssl)-3.*\.dll",
    "libffi": r"libffi-8\.dll",
    "SQLite": r"sqlite3\.dll",
    "cryptography": r"cryptography/.*",
    "cffi": r"_cffi_backend\..*",
    "Python": r"python3\d*\.dll|[a-z_0-9]+\.pyd",
}
PACKAGES = ("cryptography", "cffi", "mpv", "tzdata", "pyinstaller")
# In the package's "licenses" folder, or next to its other details in packages made with older tools.
PACKAGE_LICENSE = re.compile(r"[^/]+\.dist-info/(licenses/(?!licenses/).+|(LICEN[CS]E|COPYING|NOTICE)[^/]*)")


def package_texts(out, packages):
    for package in packages:
        texts = [f for f in distribution(package).files if PACKAGE_LICENSE.fullmatch(f.as_posix())]
        if not texts:
            sys.exit(f"{package} came without its license text")
        for f in texts:
            shutil.copy(f.locate(), out / f"{package}-{f.name}{'' if f.suffix else '.txt'}")


def openssl_versions(internal):
    import pefile
    found = []
    for path in sorted(internal.glob("libcrypto-3*.dll")):
        pe = pefile.PE(str(path), fast_load=True)
        pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        texts = {k: v for group in pe.FileInfo for info in group if hasattr(info, "StringTable")
                 for table in info.StringTable for k, v in table.entries.items()}
        found.append(texts[b"FileVersion"].decode())
    from cryptography.hazmat.backends.openssl import backend
    return [*found, backend.openssl_version_text().split()[1]]


def main():
    app = Path(sys.argv[1])
    internal, out = app / "_internal", app / "licenses"
    names = [p.relative_to(internal).as_posix() for p in internal.rglob("*") if p.suffix.lower() in (".dll", ".pyd")]
    unknown = [n for n in names if not any(re.fullmatch(p, n) for p in PARTS.values())]
    if unknown:
        sys.exit(f"Not in THIRD-PARTY-NOTICES.md or tools/licenses.py: {unknown}")

    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "licenses", out)
    shutil.copy(ROOT / "vendor" / "libmpv-licenses.txt", out)
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", out / "Python-LICENSE.txt")
    package_texts(out, PACKAGES)

    git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    app_version = re.search(r'APP_VERSION = "(.+)"', (ROOT / "tavuro" / "__init__.py").read_text("utf-8"))[1]
    qt, python = version("PySide6-Essentials"), sys.version.split()[0]
    openssl = "\n".join(f"  https://github.com/openssl/openssl/tree/openssl-{v}"
                        for v in dict.fromkeys(openssl_versions(internal)))
    (app / "SOURCES.txt").write_text(f"""The source code of Tavuro {app_version} and of everything in this folder

You may have, change and share all of it: see LICENSE, THIRD-PARTY-NOTICES.md and the licenses folder. These links lead
to the exact versions used here. If one stops working, ask on the project's page for a copy.

Tavuro (GPL 3 or later)
  https://github.com/alanazi8/Tavuro/tree/{git("rev-parse", "HEAD")}
  (also the "Source code" download on the page of release {app_version})
Qt {qt} (LGPL 3)
  https://download.qt.io/official_releases/qt/{'.'.join(qt.split('.')[:2])}/{qt}/single/
Qt for Python {qt}: PySide6 and Shiboken (LGPL 3)
  https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{qt}-src/
Mesa 11.2.2 with LLVM 3.6.2 (opengl32sw.dll, comes with Qt)
  https://gitlab.freedesktop.org/mesa/mesa/-/tree/mesa-11.2.2
  https://github.com/llvm/llvm-project/tree/llvmorg-3.6.2
Python {python}, with libffi and SQLite {sqlite3.sqlite_version}
  https://github.com/python/cpython/tree/v{python}
  https://github.com/python/cpython-source-deps
OpenSSL
{openssl}
cryptography {version("cryptography")}
  https://github.com/pyca/cryptography/tree/{version("cryptography")}
cffi {version("cffi")}
  https://github.com/python-cffi/cffi/tree/v{version("cffi")}
python-mpv {version("mpv")}
  https://github.com/jaseg/python-mpv/tree/v{version("mpv")}
tzdata {version("tzdata")}
  https://github.com/python/tzdata/tree/{version("tzdata")}
PyInstaller {version("pyinstaller")} (the program that starts the app)
  https://github.com/pyinstaller/pyinstaller/tree/v{version("pyinstaller")}

{(ROOT / "vendor" / "libmpv-sources.txt").read_text("utf-8")}""", encoding="utf-8", newline="\r\n")
    print(f"Licenses: {len(names)} libraries covered, {len(list(out.iterdir()))} texts, Python's OpenSSL {ssl.OPENSSL_VERSION}")


if __name__ == "__main__":
    main()

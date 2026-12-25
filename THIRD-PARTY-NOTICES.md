# Third-party notices

Tavuro is Copyright (C) 2026 alanazi8 and contributors. It is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License or (at your option) any later version. See [LICENSE](LICENSE).

Tavuro is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

## Bundled in the Windows release

The app's `licenses` folder has the full license texts, and `SOURCES.txt` next to the app links the exact source of every part, for the version it was built with.

| Component | License | Text in `licenses` |
|---|---|---|
| **mpv** (libmpv-2.dll), built by [mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake) | GPL-2.0-or-later as built | `libmpv-licenses.txt` |
| **FFmpeg** (inside libmpv-2.dll) | GPL-3.0-or-later as built | `libmpv-licenses.txt` |
| **mpv-osd-symbols** (mpv's icon font, inside libmpv-2.dll), with icons from Microsoft's [Fluent UI System Icons](https://github.com/microsoft/fluentui-system-icons) | mpv's own; the Fluent icons MIT | `libmpv-licenses.txt`, `Fluent-icons-LICENSE.txt` |
| The other libraries inside libmpv-2.dll: libass, libplacebo, x264, x265, dav1d, FreeType, HarfBuzz, Rubber Band, libbluray, libdvdnav, libdvdread, libdvdcss, libzvbi, OpenSSL and others | Each its own (GPL, LGPL, MIT, BSD, Apache-2.0 and similar) | `libmpv-licenses.txt` |
| **Qt** and **Qt for Python** (PySide6, Shiboken) | LGPL-3.0 | `LGPL-3.0.txt`, with the GPL in `LICENSE`; the parts inside Qt: https://doc.qt.io/qt-6/licenses-used-in-qt.html |
| **Mesa** with **LLVM** (opengl32sw.dll, comes with Qt) | MIT; University of Illinois/NCSA | `Mesa-LICENSE.txt`, `LLVM-LICENSE.txt` |
| **Python**, with bzip2, Expat, libmpdec, zlib, Zstandard and others | PSF License; each its own | `Python-LICENSE.txt`, `Python-incorporated-software.txt` |
| **liblzma** (xz, inside Python) | 0BSD, earlier public domain | |
| **libffi** | MIT | `Python-LICENSE.txt` |
| **SQLite** | Public domain | |
| **OpenSSL** (three copies: Python's, one Qt can use, and the one inside cryptography) | Apache-2.0 | `cryptography-LICENSE.APACHE` |
| **cryptography** (backups) | Apache-2.0 or BSD-3-Clause | `cryptography-LICENSE.APACHE`, `cryptography-LICENSE.BSD` |
| **cffi** | MIT | `cffi-LICENSE.txt` |
| **python-mpv** | GPL-2.0-or-later or LGPL-2.1-or-later | `mpv-LICENSE.GPL`, `mpv-LICENSE.LGPL` |
| **tzdata** | Apache-2.0; the data is in the public domain | `tzdata-LICENSE.txt` |
| **PyInstaller** bootloader | GPL-2.0-or-later with an exception that allows bundling | `pyinstaller-COPYING.txt` |
| **Microsoft Visual C++ and Universal C runtime** (MSVCP140, VCRUNTIME140, ucrtbase, api-ms-win-*) | Microsoft's own terms for redistributable files | `Python-LICENSE.txt` has the conditions |

Because libmpv and FFmpeg are GPL builds, a distributed Tavuro binary as a whole is covered by the GPL. Whoever passes the app on has to offer its source too: each release has it as GitHub's "Source code" download, and `SOURCES.txt` covers the rest. You may replace the Qt libraries, or libmpv, in the app's `_internal` folder with your own builds.

Versions 2.0.0 to 2.2.0 use the libmpv build of 2026-11-05.

## Used on Linux and macOS (installed with pip, not bundled)

The same Python packages, and on top of them:

| Component | License | Source |
|---|---|---|
| **keyring** | MIT | https://github.com/jaraco/keyring |

On Linux, libmpv comes from the system's own package (for example `libmpv2`), under its distribution's license terms. On macOS it comes from Homebrew; the Mac app has it inside, and its `SOURCES.txt` lists every part.

## Data

**IMDb ratings** (optional, on by default): Information courtesy of IMDb (https://www.imdb.com). Used with permission. The IMDb datasets are for **personal and non-commercial use** only (https://developer.imdb.com/non-commercial-datasets/). Anyone who distributes Tavuro commercially, or with paid features, must remove this feature or license the data.

## Fonts

Tavuro uses the system's own fonts (Segoe UI on Windows, Helvetica Neue on macOS, Noto Sans / Cantarell / DejaVu Sans on Linux). The only font it bundles is mpv's icon font, listed above, which has no letters.

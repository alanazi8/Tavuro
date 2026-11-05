# Third-party notices

StreamPilot is Copyright (C) 2026 alanazi8 and contributors. It is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License or (at your option) any later version. See [LICENSE](LICENSE).

StreamPilot is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

## Bundled in the Windows release

| Component | License | Source |
|---|---|---|
| **mpv** (libmpv-2.dll) | GPL-2.0-or-later as built (mpv is LGPL-2.1-or-later only in its LGPL configuration) | https://github.com/mpv-player/mpv; Windows builds from https://github.com/shinchiro/mpv-winbuild-cmake |
| **FFmpeg** (inside libmpv-2.dll) | GPL as built by mpv-winbuild-cmake (FFmpeg itself is LGPL-2.1-or-later with optional GPL parts) | https://ffmpeg.org/download.html |
| Other libraries inside libmpv-2.dll (libass, libplacebo, HarfBuzz, FreeType, dav1d, zlib and others) | Each under its own license (LGPL, MIT, BSD, ISC, zlib, FTL) | Listed by mpv-winbuild-cmake for each build |
| **Qt** via **PySide6** | LGPL-3.0 | https://code.qt.io/, https://download.qt.io/official_releases/QtForPython/ |
| **python-mpv** | GPL-2.0-or-later or LGPL-2.1-or-later | https://github.com/jaseg/python-mpv |
| **tzdata** | Apache-2.0 | https://github.com/python/tzdata |
| **Python** | PSF License | https://www.python.org/ |
| **PyInstaller** bootloader | GPL-2.0-or-later with an exception that allows bundling | https://github.com/pyinstaller/pyinstaller |

Because libmpv and FFmpeg are GPL builds, a distributed StreamPilot binary as a whole is covered by the GPL. StreamPilot's own source is on GitHub. The exact mpv-winbuild-cmake build in each release is named in `libmpv-release.txt` next to the app (written by `tools/update_libmpv.ps1`), and its sources can be had from that project. A maintainer publishing builds should also attach, or link to, the matching mpv and FFmpeg sources in the release.

## Used on Linux and macOS (installed with pip, not bundled)

| Component | License | Source |
|---|---|---|
| **keyring** | MIT | https://github.com/jaraco/keyring |
| **cryptography** | Apache-2.0 or BSD-3-Clause | https://github.com/pyca/cryptography |

On Linux, libmpv comes from the system's own package (for example `libmpv2`), under its distribution's license terms.

## Data

**IMDb ratings** (optional, on by default): information courtesy of IMDb (https://www.imdb.com), used with permission. The IMDb datasets are for **personal and non-commercial use** only (https://developer.imdb.com/non-commercial-datasets/). Anyone who distributes StreamPilot commercially, or with paid features, must remove this feature or license the data.

## Fonts

StreamPilot uses the system's own fonts (Segoe UI on Windows, Helvetica Neue on macOS, Noto Sans / Cantarell / DejaVu Sans on Linux) and bundles none.

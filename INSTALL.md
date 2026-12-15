# Installing StreamPilot

StreamPilot runs on **Windows 10 and 11, 64-bit**: download the ready-made app, or build it yourself from this source. It also runs from source on **macOS** (see [macOS](#macos)) and **Linux** (see [Linux](#linux)).

## Download the app

The [Releases](../../releases) page has three Windows downloads (none needs administrator rights), a Mac zip (see [macOS](#macos)), and a short `HOW TO INSTALL.txt` that says which to pick. Each zip has a `START HERE.txt` with the steps.

**Installer (recommended): `StreamPilot-<version>-setup.exe`**

1. Run it. It installs for your Windows account only, into `%LOCALAPPDATA%\Programs\StreamPilot`, and adds StreamPilot to the Start menu (and, if you tick it, the desktop).
2. To update, run a newer installer: it replaces the app and keeps your playlists and settings.
3. To uninstall: Windows Settings › Apps › StreamPilot.

**Zip: `StreamPilot-<version>-windows-x64.zip`**

The same app without an installer. Unzip it to a folder in your own user folder (for example `%LOCALAPPDATA%\Programs\StreamPilot`), keep everything in the `StreamPilot` folder together, and run `StreamPilot.exe`. Your playlists and settings go to `%APPDATA%\StreamPilot`, like the installed app, so you can replace the folder with a newer zip and keep them.

**Portable: `StreamPilot-<version>-portable-windows-x64.zip`**

1. Unzip it anywhere, even a USB stick. Keep everything in the `StreamPilot` folder together: the `.exe` needs the `_internal` folder next to it.
2. Run `StreamPilot.exe`. Everything it saves goes into a `data` folder beside it, and nothing is written to the PC. To remove it, delete the folder.
3. The `portable.txt` file is what makes it portable. Delete it and the copy keeps its data in `%APPDATA%\StreamPilot`, like the installed app.

Saved logins are encrypted for your Windows account, so a portable copy taken to another PC asks for them again.

**"Windows protected your PC"**: the app isn't code-signed, so Windows SmartScreen warns the first time. Click **More info** › **Run anyway**. If you'd rather not, build it from source instead.

### First steps

1. On the welcome page, click **Add Xtream Codes account** (server address, username and password from your provider) or **Add M3U playlist** (a URL or a local file). Later, **Playlists** in the top bar adds more.
2. The channels, movies, series and TV guide load in the background. The first load of a big playlist can take a minute.
3. Pick a category and a channel. Enter plays it, Enter again goes fullscreen. **TV Guide** (Ctrl+G) shows every channel on a timeline. F1 shows the shortcuts.

### Updating

**Before updating to 1.13 or later**, back up `%APPDATA%\StreamPilot\library.db`. On first start these versions encrypt the saved logins in it for your Windows account, and reload Xtream playlists once.

Close StreamPilot, then unzip the new version over the old folder (or into a new folder and delete the old one). Your playlists and settings aren't in that folder, so they're kept.

### Uninstalling

1. Installed: Windows Settings › Apps › StreamPilot › Uninstall. Portable: delete the `StreamPilot` folder (its data goes with it).
2. The installed app keeps your data when uninstalled. To remove it too, delete `%APPDATA%\StreamPilot` (paste it into the Explorer address bar) and the registry key `HKEY_CURRENT_USER\Software\StreamPilot` (with `regedit`).

## Building from source

You need:

- **Python 3.14**, 64-bit, from [python.org](https://www.python.org/downloads/windows/). It's what StreamPilot is built and tested with. Python 3.12 or 3.13 may work but haven't been tested.
- **PowerShell** (built into Windows).
- An internet connection for the downloads below (about 250 MB of Python packages and a 30 MB libmpv download).

In PowerShell, in the folder you cloned or downloaded:

```powershell
# 1. Create a virtual environment and install the packages
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Download libmpv (the video player) into vendor\
.\tools\update_libmpv.ps1

# 3. Run the tests (optional)
$env:PATH = "$PWD\vendor;$env:PATH"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t tests

# 4. Build the app
.\build.ps1
```

The app is then in `dist\StreamPilot\StreamPilot.exe`.

To make the release files, install [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install --id JRSoftware.InnoSetup -e --scope user`) and run `.\tools\package.ps1`. It builds the app and writes six files to `release\`: the installer, the zip, the portable zip, the Mac zip (made from the last commit, so commit first), a "HOW TO INSTALL" sheet to share with them, and `SHA256SUMS.txt` with a fingerprint of each, to check a download against.

If PowerShell refuses to run the scripts ("running scripts is disabled on this system"), allow them for this window only, then run the step again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

During development you can run it without building: `.\.venv\Scripts\python.exe main.py`.

### Why libmpv isn't in the repository

`libmpv-2.dll` is about 115 MB, over GitHub's 100 MB limit for a file in a repository. `tools\update_libmpv.ps1` downloads it from the [shinchiro/mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake/releases) releases (the `mpv-dev-x86_64` package), checks it against the SHA-256 that GitHub publishes, and puts it in `vendor\`. The ready-made app on the Releases page already includes it.

## macOS

StreamPilot runs from source on macOS 14 or later, Apple Silicon or Intel. Running it this way needs no Apple
signing: nothing is downloaded as an app, so macOS doesn't block it as "from an unidentified developer".

1. Install [Homebrew](https://brew.sh) if you don't have it.
2. Get the code: `git clone https://github.com/alanazi8/TV-Pilot.git`, or download the ZIP from the green **Code**
   button on GitHub and unzip it.
3. In Terminal, in that folder, run:

   ```bash
   bash run-macos.sh
   ```

The first run installs Python 3.13 and mpv with Homebrew and the app's Python packages (a few minutes, about
350 MB). Later runs start the app straight away. Run the same command each time you want to open it.

On a Mac:

- The menu bar and Dock say **Python**, because the app runs from source rather than as a packaged app.
- **Data** is in `~/Library/Application Support/StreamPilot`. Logins are encrypted with a key in your **login
  keychain**: the first time, macOS asks whether "python" may use it. Click **Always Allow**.
- **Dolby Vision profile 5** titles (some 4K series and films) open in mpv's own fullscreen window, which shows
  their colors correctly. Space pauses, the arrow keys seek, moving the mouse shows mpv's controls, and **Q** or
  closing the window brings you back to StreamPilot, with your place saved. Everything else plays inside
  StreamPilot. See [docs/MACOS-DOLBY-VISION.md](docs/MACOS-DOLBY-VISION.md) for why.
- To update: `git pull` in the folder (or download the ZIP again), then `bash run-macos.sh`.

## Linux

StreamPilot runs from source on Linux desktops (tested on Ubuntu 24.04 under X11). Under Wayland it runs through XWayland automatically, because mpv draws into an X11 window.

1. Install Python 3.12 or newer, venv, and the system's libmpv:

   ```bash
   sudo apt install python3-venv libmpv2 libxcb-cursor0      # Debian, Ubuntu, Mint
   sudo dnf install python3 mpv-libs                         # Fedora
   sudo pacman -S python mpv                                 # Arch
   ```

2. Create a virtual environment and install the packages:

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

3. Run it:

   ```bash
   .venv/bin/python main.py
   ```

To run the tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -t tests`.

On Linux:

- **Data** (library, caches) is in `~/.local/share/StreamPilot`, or `$XDG_DATA_HOME/StreamPilot`. Settings are in `~/.config/StreamPilot`. `STREAMPILOT_DATA_DIR` points it somewhere else.
- **Logins** are encrypted with a key kept in your login keyring (GNOME Keyring or KWallet, through the `keyring` package). Without a keyring, for example on a bare server, they're stored as typed, as on 1.12.
- **Video** uses the graphics card (OpenGL or Vulkan, with VA-API or NVDEC decoding). On a machine without a working graphics driver, such as a virtual machine, it falls back to plain X11 output, which is slower but shows a picture.
- There's no packaged app yet. Flatpak and AppImage are planned.

## Keeping libmpv up to date

libmpv decodes everything your provider sends, so its updates matter for security as well as stability. About once a month, with StreamPilot closed:

```powershell
.\tools\update_libmpv.ps1 -Check   # is there a newer build?
.\tools\update_libmpv.ps1          # install it (vendor\ and dist\StreamPilot\)
.\tools\update_libmpv.ps1 -Rollback   # go back to the previous one if something misbehaves
```

After updating, play a channel and a movie and try seeking before relying on it.

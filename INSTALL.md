# Installing StreamPilot

StreamPilot runs on **Windows 10 and 11, 64-bit**. There are two ways to get it: download the ready-made app, or build it yourself from this source.

## Download the app

1. Open the [Releases](../../releases) page and download `StreamPilot-<version>-windows-x64.zip`.
2. Unzip it to a folder of your choice, for example `C:\Apps\StreamPilot`. Keep everything in the `StreamPilot` folder together: the `.exe` needs the `_internal` folder next to it.
3. Run `StreamPilot.exe`. You can pin it to the taskbar or make a desktop shortcut to it.

No installer, administrator rights or extra downloads are needed.

**"Windows protected your PC"**: the app isn't code-signed, so Windows SmartScreen may warn the first time. Click **More info** › **Run anyway**. If you'd rather not, build it from source instead.

### First steps

1. On the welcome page, click **Add Xtream Codes account** (server address, username and password from your provider) or **Add M3U playlist** (a URL or a local file). Later, **Playlists** in the top bar adds more.
2. The channels, movies, series and TV guide load in the background. The first load of a big playlist can take a minute.
3. Pick a category and a channel. Enter plays it, Enter again goes fullscreen. **TV Guide** (Ctrl+G) shows every channel on a timeline. F1 shows the shortcuts.

### Updating

**Before updating to 1.13 or later**, back up `%APPDATA%\StreamPilot\library.db`. On first start these versions encrypt the saved logins in it for your Windows account, and reload Xtream playlists once.

Close StreamPilot, then unzip the new version over the old folder (or into a new folder and delete the old one). Your playlists and settings aren't in that folder, so they're kept.

### Uninstalling

1. Delete the `StreamPilot` folder.
2. To remove your data too, delete `%APPDATA%\StreamPilot` (paste it into the Explorer address bar) and the registry key `HKEY_CURRENT_USER\Software\StreamPilot` (with `regedit`).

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

The app is then in `dist\StreamPilot\StreamPilot.exe`. To share it, zip the whole `dist\StreamPilot` folder.

If PowerShell refuses to run the scripts ("running scripts is disabled on this system"), allow them for this window only, then run the step again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

During development you can run it without building: `.\.venv\Scripts\python.exe main.py`.

### Why libmpv isn't in the repository

`libmpv-2.dll` is about 115 MB, over GitHub's 100 MB limit for a file in a repository. `tools\update_libmpv.ps1` downloads it from the [shinchiro/mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake/releases) releases (the `mpv-dev-x86_64` package), checks it against the SHA-256 that GitHub publishes, and puts it in `vendor\`. The ready-made app on the Releases page already includes it.

## Keeping libmpv up to date

libmpv decodes everything your provider sends, so its updates matter for security as well as stability. About once a month, with StreamPilot closed:

```powershell
.\tools\update_libmpv.ps1 -Check   # is there a newer build?
.\tools\update_libmpv.ps1          # install it (vendor\ and dist\StreamPilot\)
.\tools\update_libmpv.ps1 -Rollback   # go back to the previous one if something misbehaves
```

After updating, play a channel and a movie and try seeking before relying on it.

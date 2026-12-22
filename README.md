**English** | [العربية](README.ar.md)

# Tavuro

An IPTV player for Windows, macOS and Linux: M3U playlists and Xtream Codes accounts, a TV guide with catch-up, recording, and movies and series with resume. In English and Arabic.

It comes with no channels or content. Add your own playlist or account from a provider you're entitled to use. Press **F1** in the app for the shortcuts.

Built with help from [Claude](https://claude.com), Anthropic's AI assistant.

## Install

**Windows 10 or 11, 64-bit:** get the installer, zip or portable zip from [Releases](../../releases). The app isn't code-signed, so Windows warns the first time: **More info** › **Run anyway**.

**macOS 14 or later:** install [Homebrew](https://brew.sh), then run `bash run-macos.sh` in this folder, each time you want to open the app.

**Linux:** install Python 3.12 or newer and libmpv, then:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

## Language

The app starts in your computer's language if that is English or Arabic. To change it: **Settings** › **Appearance** › **Language**. Arabic runs the screens from right to left; **Layout direction**, just below, can keep them left to right with Arabic text.

The Arabic texts are in [tavuro/translations/ar.json](tavuro/translations/ar.json): English first, then the translation. Change only the Arabic, then restart the app.

## Build on Windows

Needs Python 3.14, 64-bit, and the [GitHub CLI](https://cli.github.com) signed in (it notes the exact source of each libmpv for the GPL).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\tools\update_libmpv.ps1          # -Check: is there a newer one?  -Rollback: undo
.\build.ps1                        # dist\Tavuro\Tavuro.exe
.\tools\package.ps1                # release files (needs Inno Setup 6)
```

Tests, with `vendor` on the `PATH`: `.\.venv\Scripts\python.exe -m unittest discover -s tests -t tests`

libmpv decodes everything a provider sends, so update it about once a month.

## Your data

There is no telemetry. The app asks GitHub once a day whether there is a new version, and sends nothing about you (Settings › Updates can turn that off). Everything stays in `%APPDATA%\Tavuro`, `~/Library/Application Support/Tavuro` or `~/.local/share/Tavuro`, with account logins encrypted (stored as typed on Linux without a login keyring).

**Don't share `library.db`:** M3U channel addresses are stored as the provider wrote them, which often includes your login.

Ideas not built yet are in [TODO.md](TODO.md).

## License

[GPL 3 or later](LICENSE), with bundled software listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). Ratings are for personal and non-commercial use: Information courtesy of IMDb (https://www.imdb.com). Used with permission.

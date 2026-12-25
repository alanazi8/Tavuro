<p align="center">
  <img src="docs/images/logo.png" width="112" alt="Tavuro logo">
</p>

<h1 align="center">Tavuro: free IPTV player for Windows, Mac and Linux</h1>

<p align="center">
  A free IPTV player for the subscription you already have.<br>
  Live TV, a TV guide with catch-up, recording, movies and series.
</p>

<p align="center">
  <strong><a href="../../releases/latest/download/Tavuro-Setup.exe">Download for Windows</a></strong>
  · <a href="../../releases/latest/download/Tavuro-Portable.zip">Portable, no install</a>
  · <a href="../../releases/latest/download/Tavuro-Mac.zip">Mac</a>
  · <a href="../../releases">All versions</a>
  · <a href="https://alanazi8.github.io/Tavuro/">Website</a>
</p>

<p align="center">
  Windows 10 and 11 · macOS 15 or later · Linux<br>
  <strong>English</strong> · <a href="README.ar.md">العربية</a>
</p>

![Live TV in Tavuro](docs/images/live-en.png)

**See it in 35 seconds** (with sound):

https://github.com/user-attachments/assets/8dcfca5f-5380-4388-ab49-aecd00bfa31c

## Start here

1. Download Tavuro for [Windows](../../releases/latest/download/Tavuro-Setup.exe), open the file and follow the steps. On a [Mac](../../releases/latest/download/Tavuro-Mac.zip), unzip it and drag Tavuro into Applications.
2. Add your provider: an **Xtream Codes account** (server, username and password) or an **M3U playlist** (a link or a file).
3. Pick a channel and press <kbd>Enter</kbd>. Press it again for fullscreen, or <kbd>F1</kbd> for all the shortcuts.

Tavuro comes with no channels. You need your own playlist or account, from a provider you're entitled to use.

## What it does

- **Live TV:** categories, favorites, your own folders and fast search.
- **TV guide:** every channel on a timeline, with catch-up for programs you missed and reminders for the next ones.
- **Movies and series:** posters, ratings, and resume where you stopped.
- **Recording:** record now or schedule it from the guide. Downloads for movies and episodes.
- **Picture and sound:** 4K, HDR, subtitles and audio tracks, or your favorite player such as VLC.
- **Lightweight**, even in 4K.
- **Yours to set up:** themes, text size, a parental PIN, and a backup to move everything to another computer.
- **Fully in Arabic too**, with screens that run from right to left.

| TV guide | Movies |
|---|---|
| ![The TV guide](docs/images/guide-en.png) | ![Movies](docs/images/movies-en.png) |

The channels and movies in these pictures are made up.

## Questions

<details>
<summary><strong>Why does Windows warn me the first time?</strong></summary>

<br>

Tavuro isn't signed with a paid certificate, so Windows says "Windows protected your PC". Click **More info**, then **Run anyway**. Download it only from the [releases page](../../releases).

</details>

<details>
<summary><strong>Which file do I need?</strong></summary>

<br>

- **Tavuro-Setup.exe** is the one for most people.
- **Tavuro-Portable.zip** runs without installing, from any folder or a USB stick. It keeps its playlists and settings in its own folder.
- **Tavuro-Mac.zip** is for a Mac with an M1 or newer and macOS 15 or later. Unzip it and drag Tavuro into Applications. For an older Mac, see [Mac and Linux](#mac-and-linux).

You never need `update.json`: the app reads it to find new versions.

</details>

<details>
<summary><strong>How do I get new versions?</strong></summary>

<br>

A small card in the app tells you. If you used the installer, one click updates it. The portable, Mac and Linux copies open the download page. You can change how often it looks, or turn it off, in **Settings** › **Updates**.

</details>

<details>
<summary><strong>How do I change the language?</strong></summary>

<br>

**Settings** › **Appearance** › **Language**, then **Apply**. The app starts in your computer's language if that is English or Arabic. **Layout direction**, just below, can keep the screens left to right with Arabic text.

</details>

<details>
<summary><strong>Where is my data, and what does the app send?</strong></summary>

<br>

Everything stays on your computer, and account logins are encrypted (on Linux without a login keyring they're stored as typed). There is no telemetry. The app asks GitHub once a day whether there is a new version, and sends nothing about you.

- Windows: `%APPDATA%\Tavuro`
- macOS: `~/Library/Application Support/Tavuro`
- Linux: `~/.local/share/Tavuro`

**Don't share `library.db`:** M3U channel addresses are stored as the provider wrote them, which often includes your login.

</details>

## Mac and Linux

<details>
<summary><strong>The Mac app doesn't open</strong></summary>

<br>

Tavuro isn't signed with a paid Apple certificate, so the first time macOS says "Tavuro" Not Opened. Click **Done** (not the blue **Move to Trash**), then open **System Settings** › **Privacy & Security**, scroll down and click **Open Anyway**.

</details>

<details>
<summary><strong>Intel Macs and macOS 14</strong></summary>

<br>

**Not sure which Mac you have?** Open the Apple menu at the top of the screen and choose **About This Mac**. It shows the chip and the macOS version.

- **M1 or newer with macOS 14:** update to macOS 15 or later for free, then use the normal Mac app. That's the easiest way.
- **Intel:** the Mac app doesn't run on it, but you can try the older way below. Homebrew, which it needs, [no longer supports these Macs](https://docs.brew.sh/Support-Tiers), so the first setup can take hours and may not work.

**The older way:**

1. Install [Homebrew](https://brew.sh): copy the command from its page, paste it into the **Terminal** app and press <kbd>Return</kbd>.
2. Download **Source code (zip)** at the bottom of the [releases page](../../releases/latest), and double-click it to unzip it.
3. In Terminal, type `cd` and a space, drag the Tavuro folder into the Terminal window, and press <kbd>Return</kbd>.
4. Paste this and press <kbd>Return</kbd>:

```bash
bash run-macos.sh
```

The first time, it downloads everything it needs, and then Tavuro opens. Keep the Terminal window open while you watch: closing it closes Tavuro. To open it again later, repeat steps 3 and 4. There are [more details here](installer/mac-start-here.txt).

</details>

<details>
<summary><strong>Linux</strong></summary>

<br>

Install Python 3.12 or newer and libmpv, then:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

</details>

## For developers

<details>
<summary><strong>Project structure</strong></summary>

<br>

```text
Tavuro/
├── main.py             # starts the app
├── tavuro/             # the app itself
│   ├── ui.py           # main window
│   ├── player.py       # video playback
│   ├── guide.py        # TV guide
│   ├── vod.py          # movies and series
│   ├── sources.py      # M3U and Xtream Codes
│   ├── db.py           # saved library
│   └── translations/   # languages
├── tests/              # automatic tests
├── tools/              # build and release scripts
├── installer/          # Windows installer
└── docs/               # website and pictures
```

</details>

<details>
<summary><strong>Build on Windows</strong></summary>

<br>

Needs Python 3.14, 64-bit, and the [GitHub CLI](https://cli.github.com) signed in (it notes the exact source of each libmpv for the GPL).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\tools\update_libmpv.ps1          # -Check: is there a newer one?  -Rollback: undo
.\build.ps1                        # dist\Tavuro\Tavuro.exe
.\tools\package.ps1                # release files (needs Inno Setup 6)
```

Tests: `.\tools\test.ps1`, in PowerShell 7.

libmpv decodes everything a provider sends, so update it about once a month.

</details>

<details>
<summary><strong>Add your language, or fix a translation</strong></summary>

<br>

Each language is one file in [tavuro/translations](tavuro/translations), and you don't need to know how to program. The [short guide](tavuro/translations/README.md) has the steps: copy the template, write your words next to the English, and open a pull request with that one file. Whatever isn't translated yet shows in English.

</details>

## Legal notice

Tavuro is a media player only. It doesn't include, provide, sell or link to any channels, streams or subscriptions. You're responsible for what you add to it and for having the right to watch it. Please don't use it to watch content without permission. Tavuro isn't affiliated with any TV provider.

- Recording and downloading are for your own use, where the law and your provider allow it.
- Tavuro doesn't host any content, so a request to remove something has to go to whoever hosts it.
- Channel names, logos and other trademarks belong to their owners.

I made this app to be useful and to do good, and I don't condone using it for anything that displeases God.

## License

[GPL 3 or later](LICENSE), with bundled software listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). Ratings are for personal and non-commercial use: Information courtesy of IMDb (https://www.imdb.com). Used with permission.

Built with help from [Claude](https://claude.com), Anthropic's AI assistant.

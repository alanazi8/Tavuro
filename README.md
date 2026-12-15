# StreamPilot

A fast, keyboard-friendly IPTV player for Windows (and Linux, from source). It plays M3U playlists and Xtream Codes accounts, shows an XMLTV TV guide with catch-up, and browses movies and series (VOD) with resume.

> **StreamPilot is only a player.** It comes with no channels, playlists or content of any kind. You add your own playlist or account from a provider you're entitled to use.

## Features

- **TV Guide grid**: every channel's programmes on a timeline with a now-line, like a TV box's guide. Play what's on, watch past programmes from the archive, or set reminders, all from the grid.
- **Reminders** for upcoming programmes, with a pop-up that offers to switch to the channel.
- **Recently watched** channels, a **sleep timer**, and **parental control** (PIN-locked categories).
- **Live TV** with an XMLTV guide: what's on now and next, a full-day schedule per channel with earlier and later days, and past programmes kept for 1, 3, 7 or 14 days.
- **Catch-up**: watch past programmes on channels whose provider keeps an archive (Xtream Codes accounts, and M3U playlists with catch-up tags), with seeking, previous/next programme and Go live.
- **Movies and series** with posters, details, resume, Continue watching and automatic next episode.
- **Search everywhere** in one view: channels, the TV guide, catch-up, movies and series, with Arabic-aware matching.
- **Your own order**: sort, hide and drag categories, group them into folders, favorites.
- **Smooth playback** with libmpv/FFmpeg and hardware decoding (D3D11), automatic reconnects, an optional **live TV buffer** (Settings › Player: play live channels 2 to 60 seconds behind so a slow connection doesn't freeze the picture at the key moment), a volume boost up to 200%, audio and subtitle track choice, and subtitle styling.
- **Optional IMDb ratings** from IMDb's free datasets.

## Install

Download the zip from the [Releases](../../releases) page, unzip it anywhere and run `StreamPilot.exe`. See [INSTALL.md](INSTALL.md) for details, including how to build it from source.

## Getting started

On first launch a welcome page offers **Add Xtream Codes account** (server, username and password from your provider) and **Add M3U playlist** (a URL or a file). Later, **Playlists** in the top bar lists each playlist as a card with its type, channel, movie and series counts, when it was last updated and, for Xtream accounts, the expiry date and connections in use (amber when expiry is near). To change one, select it there and press **Edit…** (or double-click it): the form shows what's saved, with **Show** to check the password. Changing the address, login, guide or user agent loads the playlist again; a new name alone doesn't. A new playlist loads in full once, in the background. After that, see **Updates** below.

### Updates

A playlist has four parts that update separately: **Live TV channels**, the **TV guide**, **Movies** and **Series**. On a slow connection you never have to download everything at once.

- **The update button** (the circular arrow in the top bar, or **F5**) updates the part you're looking at: the channels on Live TV, the guide on TV Guide, and the movies or series on those tabs. Its arrow lists the other parts and **Update everything** (**Shift+F5**).
- **Settings › Updates** sets how often each part updates by itself: every time the app opens, every day (the default), every 2 to 7 days, or **never** (manual updates only). It shows when each part was last updated, with an **Update now** button for each and **Update everything now**.
- **Playlists › Update now** updates everything in the selected playlist.

While the app is open, the schedule is checked every hour. M3U playlists keep channels, movies and series in one file, so updating any of those three updates all of them. The guide updates on its own either way.

## Using StreamPilot

### TV Guide

**TV Guide** (next to Live TV, or Ctrl+G; G in fullscreen) shows the selected category's channels down the side and their programmes across a timeline, with a red line at the present and a bar showing how far into each current programme you are. ↑ ↓ move between channels, ← → between programmes (← at the very start goes to the categories), PgUp/PgDn a page, Home back to now. Shift+wheel (or a sideways wheel) scrolls through time. The highlighted programme's details show under the player.

Enter (or double-click) on a programme that's **on now** plays the channel (again for fullscreen); on a **past** one marked ⟲ it plays it from the provider's archive; on a **later** one it sets a reminder (⏰), and again cancels it. Right-click for the same choices plus favorites. The schedule under the player and the TV guide row in Search have **Remind me** in their right-click menus too.

When a reminded programme is about to start, a small window appears in the corner of the screen (on top of fullscreen video too) with **Watch**; W does the same. Reminders missed while the app was closed still show for 10 minutes after the start.

### Recently watched, sleep timer and parental control

**Recently watched** sits under Favorites in Live TV and lists the last 30 channels played, newest first. Right-click it to clear it.

**Sleep timer**: right-click the video › Sleep timer stops playback after 15 minutes to 2 hours, with a warning a minute before.

**Parental control**: Settings › Parental control sets a PIN (at least 4 digits). Then right-click a category › Lock category. Locked categories show 🔒 and need the PIN to open; until it's entered, their channels, movies and series stay out of All, Favorites, Recently watched, Continue watching, search and channel numbers. Once entered, everything stays open until the app closes, or right-click a category › Lock again now. After three wrong PINs there's a 30-second pause. Only a salted PBKDF2 hash of the PIN is stored. **Play the last channel when StreamPilot starts** (Settings › Player) can be turned off too.

**Xtream accounts** show their expiry date and connections in use in **Playlists**, and the status bar warns a week before an account expires.

**Movies** and **Series** tabs sit next to Live TV. For Xtream accounts they come from `get_vod_streams` / `get_series`, each updating on its own schedule (see Updates). Episodes (`get_series_info`) and movie details (`get_vod_info`) load the first time you open them and are cached. For M3U playlists, entries tagged `tvg-type="movie"`/`"series"`, or with `/movie/` / `/series/` URLs or video-file URLs, go to the same tabs. Movies and episodes remember where you stopped.

If a provider call fails, the real error (for example `get_vod_streams: HTTP 500 Internal Server Error`) is shown in the status bar.

**Continue watching** is the first category in Movies and Series. It lists half-watched movies, and series with an unfinished episode or a next one (also across seasons), most recent first. The play button on a series card's corner carries on with the next episode (or starts a new series at episode 1); a double-click or Enter opens its episodes. Right-click to remove an item. It comes back when you watch that title again.

**Watched somewhere else?** In a series' episodes, click the circle at the end of a row, or right-click › **Mark as watched** (and **Mark as not watched**). Marking an episode while earlier ones aren't asks whether to mark those too; tick **Remember my choice** to stop asking, and Settings › Player › **Marking an episode watched** changes it later.

**Sorting** uses the two buttons next to search, which show the current order, for example "Categories: Custom" and "Channels: A–Z". The **Categories** button orders the category list (provider order, name, prefix, most items, or your custom order). The second button orders the list in each tab: channels by number, name or prefix; movies and series by provider order, name, prefix, recently added, rating or year. **Name** sorts skip provider prefixes such as `4K-TOP - `, `AR| ` or `US| ` and sort by the real name. **Prefix** sorts keep them, so `4K|` and `8K|` come first, then `AFR|`, `AL|`, `AR|`… with each prefix's entries in name order. For categories, **Prefix A–Z** puts names that start with a number first, then every category with Arabic words in its name (Persian, Urdu and Kurdish ones are not counted), then the rest. Numbers sort numerically. Each tab remembers its choice. Continue watching always stays most-recent-first.

**Categories** can be hidden: right-click one and pick **Hide category**. Hidden categories also drop out of All and search. **Show hidden categories** (in the right-click menu and the Categories menu) brings them back, greyed out, so they can be unhidden. To arrange categories yourself, drag them, or right-click one and pick Move to top / up / down / bottom. This switches the categories to **Custom order**, which is saved per tab. Continue watching, Favorites, Recently watched and All stay on top. The round knob on the category list's right edge hides the list, and brings it back.

**Folders** group categories you pick yourself, for example an "Arabic music" folder holding "اغاني طرب كلاسيك" and "اغاني عربية". Right-click a category › **Move to folder** › **New folder…** (or an existing folder). Folders always sit right after Continue watching, Favorites and All, each followed by its categories while it is open; click a folder's arrow (or double-click it) to open or close it. Selecting a folder lists everything in its categories together. Right-click a folder to rename, delete (its categories go back to the list) or reorder it, and a category in a folder › **Take out of** to move it back. Folders are stored on this PC, per playlist and tab, and never change anything at the provider. Categories in folders still appear in All and search.

**IMDb ratings** (Settings › Ratings, on by default) add a yellow IMDb badge next to the provider's ★ rating on posters and in the details, and a **Highest rated (IMDb)** sort, where titles with few votes rank lower. The ratings come from IMDb's free datasets (information courtesy of IMDb, www.imdb.com, for personal and non-commercial use). It downloads about 240 MB once in the background (20 seconds after the app starts), then about 9 MB a week (the title list monthly). The data is reduced to `imdb.db` (about 45 MB). Movies and series are matched by name and year, so some aren't found.

The provider's own rating is shown only when it is a score from 0 to 10. A few provider entries have a year, a vote count or a genre in the rating field; those are ignored.

In the windowed player, a bar under the video shows a round play/pause button (and a round **next episode** button for series), the seek bar (movies and episodes), the volume slider, badges for resolution, frame rate and audio channels, the **Audio** and **Subtitles** menus and a round fullscreen button.

The **volume slider** goes from 0 to 200%. The middle of the bar is 100%: up to there it is white, and past it the bar turns yellow, orange and then red as the sound is boosted (useful for quiet channels; very high boost can distort). Click or drag the bar, or scroll on it; dragging near the middle snaps to 100%. Click the speaker to mute. The same slider is in the fullscreen banner, and + − / the mouse wheel still work.

In fullscreen, an info banner shows the logo, a round play/pause button (live channels too), now/next programmes with a progress bar and minutes left (or the movie's seek bar), the channel number and name, and the same badges. It has clickable play/pause, next episode (series), mute, volume, Audio, Subtitles and **Exit fullscreen** controls; the seek bar and the volume slider can be clicked or dragged.

**Next episode** appears only for series. It goes to the next episode, and from the last episode of a season to the first episode of the next season; when an episode ends, the next one starts by itself (Settings › auto-play) in the same way. The episode list follows along to the new season. It hides after a few seconds and comes back on channel change, mouse movement or any key. Subtitles move up while it is shown.

Audio and subtitle tracks embedded in a stream can be picked from those menus, with A / S in fullscreen, or by right-clicking the video. A picked language stays selected for the next episode or channel until the app closes. Preferred languages can be set in Settings.

**Video decoding** (Settings › Player) is **Hardware** by default: the graphics card's built-in video decoder (D3D11VA) plays 4K and HEVC smoothly with little CPU use, and falls back to software by itself for codecs the card can't decode. **Software** decodes on the processor; use it only if a stream shows green or broken frames. When a stream starts, the status bar shows how long it took and how much of that was the server opening the file, the download speed and the decoder in use. Right-click the video › **Playback info** shows the same on the video.

**Settings** (Ctrl+, or the gear in the top bar) lists its pages down the side: Appearance, Layout, Player, TV guide, Ratings and Parental control. It has the theme (Dark, Midnight, Slate, Light), accent color, text size, player position (left or right), poster size, channel list density, banner hide delay, clock, auto-play of the next episode and the next catch-up programme, preferred audio and subtitle languages, subtitle size, subtitle position (moves them up or down), an optional subtitle background (a black or white box, with its opacity; off by default), video decoding, whether the last channel plays at startup, how many days of past programmes to keep, and the parental-control PIN. Changes apply immediately. The Subtitles menu while watching starts with **Subtitle settings…**, a small window with just the subtitle options that leaves fullscreen as it is.

### Search

**Search** looks everywhere at once, whichever tab you are on. Typing switches to a **Search** view (a Search tab appears next to Series) with a row each for **Live TV:**, **TV guide:**, **Catch-up:**, **Movies:** and **Series:**, each scrolling sideways (mouse wheel over a row, or ← →). ↓ from the search box goes to the results, ↑ ↓ move between the rows, and the details of the highlighted result show under the player. Enter plays a channel or movie, or opens a series (Esc goes back to the results). Esc in the search box, clearing it, or clicking Live TV / Movies / Series returns to that tab exactly as you left it. Each row shows up to 500 results with the total in its heading, in that tab's sort order.

The **TV guide** row lists programmes airing now or later whose title matches, soonest first, each with its channel, day and time. Enter on one that's airing plays its channel; a later one shows when it airs. The **Catch-up** row lists finished programmes the provider's archive still holds, newest first, and Enter plays one. Details show under the player, and that day opens in the schedule. Hourly filler entries such as "TimeShift 23" are left out of both rows.

Search ignores case, accents and invisible marks, and treats Arabic letter variants as the same (أ/إ/آ/ا, ى/ي, ة/ه, tashkeel, and the "presentation form" characters some providers use). Clicking the search box shows your recent searches, one list shared by every tab; pick one with the mouse or the arrow keys. Click the ✕ at the end of a row (or press Delete) to remove it.

### TV guide and catch-up

**The schedule under the player** covers a whole day. **‹ Earlier** and **Later ›** move between the days stored for that channel, **Today** comes back, and clicking a programme shows its description. Past programmes are greyed out.

**Catch-up** plays past programmes on channels whose provider keeps an archive. Xtream Codes accounts say which channels have one. M3U playlists do with `catchup` (`default`, `append`, `shift`, `flussonic` or `xc`), `catchup-days` and `catchup-source` tags, on a channel or on the `#EXTM3U` line, or `timeshift`/`tvg-rec`; a plain playlist whose URLs look like an Xtream server's is checked with that server. These channels show **⟲ catch-up N days** in their info, and programmes still in the archive are marked ⟲ in the schedule. Double-click one, or click it and press **Watch from start**; Watch from start also works for something that's on now, while a double-click on what's on now plays the channel live. The seek bar, ← → and ↑ ↓ work as for movies, though a jump outside what's buffered takes a couple of seconds and lands on the minute. PgUp/PgDn (or the ▶| button) go to the previous and next programme, and **Go live** or L returns to the channel. The next programme starts by itself (Settings › Player), and on reaching the present the channel goes live.

**Past programmes** are kept for 1, 3, 7 (the default) or 14 days (Settings › TV guide). Each guide update replaces what the feed covers and keeps anything older, so history builds up day by day: providers' guides usually reach only about a day back. After a break of more than 20 hours, and once at the start, catch-up channels on Xtream accounts are filled in from the provider's own listing, which takes a few minutes in the background. Other channels keep a gap for the days the app didn't run. Settings shows how much is stored, and **Clear TV guide** deletes it and reloads the current guide.

## Shortcuts

| Key | Action |
|---|---|
| Ctrl+1 / 2 / 3 | Live TV / Movies / Series |
| Ctrl+G (G in fullscreen) | TV Guide |
| W | Watch the programme a reminder just announced |
| ↑ ↓, ← → | Move through lists, switch between categories and channels |
| Enter or double-click | Play the channel (again for fullscreen), play a movie, open a series |
| F / F11 | Fullscreen |
| Esc / Backspace, double-click, or the Exit fullscreen button | Leave fullscreen |
| ↑ ↓, PgUp PgDn (fullscreen) | Previous / next channel |
| 0–9 | Jump to a channel number |
| L | Last channel; in catch-up, back to live |
| I | Channel info |
| M (fullscreen) | Mute |
| Space, or a click on the fullscreen picture | Pause |
| A / S (fullscreen) | Next audio track / next subtitle track (or off) |
| + − or mouse wheel | Volume |
| Ctrl+D | Toggle favorite |
| Ctrl+F | Search channels, the TV guide, catch-up, movies and series (Esc goes back) |
| F5 | Update what's on show: channels, TV guide, movies or series |
| Shift+F5 | Update everything |
| F1 | Shortcuts and help |
| Ctrl+, | Settings |

Movies, episodes and catch-up in fullscreen: ← → seek 10 s (3–30 s in Settings › Player), Shift+← → seek 1 minute, ↑ ↓ volume, click or drag the banner's bar to seek, Home to start over, Enter for the banner (again to pause), PgUp/PgDn (or the ▶| button) for the previous/next episode or programme, carrying on into the next season. The next episode starts automatically (this can be turned off in Settings).

## Look and feel

StreamPilot looks like a TV box rather than a dashboard: warm dark neutrals so logos, posters and the picture bring the colour, an amber accent (the studio's cue light) for what's on, playing or picked, and red only for LIVE and recording. The row the keyboard is on is lit like a TV's highlight, so it's easy to follow from across the room. Times, channel numbers and the small labels use Bahnschrift, Windows' DIN face, like a TV guide. Every channel logo sits on a dark plate, so white logos show in every theme. The theme (Dark, Midnight, Slate, Light), the accent and the text size are in Settings › Appearance.

The app draws its own line icons in the theme's colors, so it looks the same on every PC and stays sharp at any text size. Empty lists say how to fill them, movies and series without a poster get a drawn placeholder, and while nothing plays the player shows the keys that start something. With nothing playing in Movies or Series, the details of the selected title take the whole right-hand column. [docs/DESIGN.md](docs/DESIGN.md) explains the system behind the look.

## What's new

See [CHANGELOG.md](CHANGELOG.md). [docs/REVIEW.md](docs/REVIEW.md) and [docs/UI-REVIEW.md](docs/UI-REVIEW.md) explain what was changed and why, and what's planned next.

## Why it stays smooth

- **Playback:** libmpv (FFmpeg) with hardware decoding (D3D11), a deep demuxer cache, FFmpeg auto-reconnect, a 12-second stall watchdog (plus the live buffer, when one is set), and automatic retry with backoff when a stream drops.
- **Browsing:** everything you browse is read from a local SQLite library, never fetched live. The channel list is virtualized, so only visible rows are drawn. Logos load asynchronously, newest request first.
- **Imports:** playlist and guide downloads run on a background thread. Large XMLTV files are streamed and parsed incrementally.

## Safety

What a provider or playlist can't do:

- Only `http` and `https` streams reach the player; anything else in a playlist is blocked with a message.
- A guide address named inside a playlist must be a web address. Only a guide address you typed yourself can be a local file.
- mpv loads no config files or scripts, and accepts only web protocols.
- Names, titles and descriptions are shown as plain text, never as HTML.
- Playlist addresses, logins and guide addresses are encrypted in `library.db` with Windows' own data protection (DPAPI), so only your Windows account on this PC can read them. Xtream channel, movie and episode addresses are stored without the login, which is put back only when something plays.
- Logos and posters must be PNG, JPEG, GIF or WebP, up to 10 MB. API responses stop at 1 GB, downloads at 2 GB, and unpacked playlists and guides at 4 GB.

These limit what bad data can do but can't rule out a flaw in the video decoder itself, so keep libmpv current (see [INSTALL.md](INSTALL.md#keeping-libmpv-up-to-date)).

## Privacy

Everything stays on your PC. StreamPilot has no account, no telemetry and no server of its own. It connects only to:

- the playlist, guide and stream addresses you add (your provider),
- IMDb's dataset server, if IMDb ratings are on,
- GitHub, only when you run the libmpv update tool.

Your playlists, logins, favorites, folders, hidden categories, guide and resume points are kept in `%APPDATA%\StreamPilot` (on Linux `~/.local/share/StreamPilot`, with settings in `~/.config/StreamPilot`) (`library.db`, `imdb.db` when IMDb ratings are on, plus logo and poster caches). Settings such as the theme and window layout are in the registry under `HKEY_CURRENT_USER\Software\StreamPilot`. Playlist addresses, logins and guide addresses in `library.db` are encrypted for your Windows account (DPAPI), or on Linux with a key in your login keyring, and Xtream stream addresses are stored without the login. Copying `library.db` to another PC or Windows account therefore means entering the logins again (Playlists › Edit…). M3U playlists' channel addresses are stored as the provider wrote them, which for many providers includes the login, so still don't share that file. The parental-control PIN is kept only as a salted hash, in the registry.

## Building from source

See [INSTALL.md](INSTALL.md#building-from-source).

## License

StreamPilot is free software under the [GNU General Public License, version 3 or later](LICENSE). It comes with no warranty. The Windows build bundles GPL builds of mpv and FFmpeg; see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) for every component's license and where its source is.

## Third-party software

StreamPilot is written in Python and uses:

- [mpv](https://mpv.io/) through libmpv, which includes [FFmpeg](https://ffmpeg.org/); the Windows builds come from [shinchiro/mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake)
- [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/)
- [python-mpv](https://github.com/jaseg/python-mpv)
- [tzdata](https://github.com/python/tzdata) for time zones
- [PyInstaller](https://pyinstaller.org/) to build the Windows app
- IMDb ratings: information courtesy of IMDb (https://www.imdb.com), used with permission for personal and non-commercial use

Each of these has its own license.

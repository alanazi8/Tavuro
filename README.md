# StreamPilot

A fast, keyboard-friendly IPTV player for Windows. It plays M3U playlists and Xtream Codes accounts, shows an XMLTV TV guide with catch-up, and browses movies and series (VOD) with resume.

> **StreamPilot is only a player.** It comes with no channels, playlists or content of any kind. You add your own playlist or account from a provider you're entitled to use.

## Features

- **Live TV** with an XMLTV guide: what's on now and next, a full-day schedule per channel with earlier and later days, and past programmes kept for 1, 3, 7 or 14 days.
- **Catch-up**: watch past programmes on channels whose provider keeps an archive (Xtream Codes accounts, and M3U playlists with catch-up tags), with seeking, previous/next programme and Go live.
- **Movies and series** with posters, details, resume, Continue watching and automatic next episode.
- **Search everywhere** in one view: channels, the TV guide, catch-up, movies and series, with Arabic-aware matching.
- **Your own order**: sort, hide and drag categories, group them into folders, favorites.
- **Smooth playback** with libmpv/FFmpeg and hardware decoding (D3D11), automatic reconnects, a volume boost up to 200%, audio and subtitle track choice, and subtitle styling.
- **Optional IMDb ratings** from IMDb's free datasets.

## Install

Download the zip from the [Releases](../../releases) page, unzip it anywhere and run `StreamPilot.exe`. See [INSTALL.md](INSTALL.md) for details, including how to build it from source.

## Getting started

On first launch, click **Playlists** to add an M3U URL or file, or an Xtream Codes server with your username and password. To change one later, select it there and press **Edit…** (or double-click it): the form shows what's saved, with **Show** to check the password. Changing the address, login, guide or user agent loads the playlist again; a new name alone doesn't. The channel list and guide download in the background. After that, the app refreshes them automatically every 12 hours, or whenever you press **F5**.

## Using StreamPilot

**Movies** and **Series** tabs sit next to Live TV. For Xtream accounts they come from `get_vod_streams` / `get_series` and sync in the background with the channel list. Episodes (`get_series_info`) and movie details (`get_vod_info`) load the first time you open them and are cached. For M3U playlists, entries tagged `tvg-type="movie"`/`"series"`, or with `/movie/` / `/series/` URLs or video-file URLs, go to the same tabs. Movies and episodes remember where you stopped.

If a provider call fails, the real error (for example `get_vod_streams: HTTP 500 Internal Server Error`) is shown in the status bar.

**Continue watching** is the first category in Movies and Series. It lists half-watched movies, and series with an unfinished episode or a next one (also across seasons), most recent first. Enter on a series there plays the next episode; right-click to remove an item. It comes back when you watch that title again.

**Sorting** uses the two buttons next to search, which show the current order, for example "Categories: Custom" and "Channels: A–Z". The **Categories** button orders the category list (provider order, name, prefix, most items, or your custom order). The second button orders the list in each tab: channels by number, name or prefix; movies and series by provider order, name, prefix, recently added, rating or year. **Name** sorts skip provider prefixes such as `4K-TOP - `, `AR| ` or `US| ` and sort by the real name. **Prefix** sorts keep them, so `4K|` and `8K|` come first, then `AFR|`, `AL|`, `AR|`… with each prefix's entries in name order. For categories, **Prefix A–Z** puts names that start with a number first, then every category with Arabic words in its name (Persian, Urdu and Kurdish ones are not counted), then the rest. Numbers sort numerically. Each tab remembers its choice. Continue watching always stays most-recent-first.

**Categories** can be hidden: right-click one and pick **Hide category**. Hidden categories also drop out of All and search. **Show hidden categories** (in the right-click menu and the Categories menu) brings them back, greyed out, so they can be unhidden. To arrange categories yourself, drag them, or right-click one and pick Move to top / up / down / bottom. This switches the categories to **Custom order**, which is saved per tab. Continue watching, Favorites and All stay on top. The tab in the middle of the category list's right edge hides the list, and brings it back.

**Folders** group categories you pick yourself, for example an "Arabic music" folder holding "اغاني طرب كلاسيك" and "اغاني عربية". Right-click a category › **Move to folder** › **New folder…** (or an existing folder). Folders always sit right after Continue watching, Favorites and All, each followed by its categories while it is open; click a folder's arrow (or double-click it) to open or close it. Selecting a folder lists everything in its categories together. Right-click a folder to rename, delete (its categories go back to the list) or reorder it, and a category in a folder › **Take out of** to move it back. Folders are stored on this PC, per playlist and tab, and never change anything at the provider. Categories in folders still appear in All and search.

**IMDb ratings** (Settings › Ratings, on by default) add a yellow IMDb badge next to the provider's ★ rating on posters and in the details, and a **Highest rated (IMDb)** sort, where titles with few votes rank lower. The ratings come from IMDb's free datasets (information courtesy of IMDb, www.imdb.com, for personal and non-commercial use). It downloads about 240 MB once in the background (20 seconds after the app starts), then about 9 MB a week (the title list monthly). The data is reduced to `imdb.db` (about 45 MB). Movies and series are matched by name and year, so some aren't found.

The provider's own rating is shown only when it is a score from 0 to 10. A few provider entries have a year, a vote count or a genre in the rating field; those are ignored.

In the windowed player, a bar under the video shows a round play/pause button (and a round **next episode** button for series), the seek bar (movies and episodes), the volume slider, badges for resolution, frame rate and audio channels, the **Audio** and **Subtitles** menus and a round fullscreen button.

The **volume slider** goes from 0 to 200%. The middle of the bar is 100%: up to there it is white, and past it the bar turns yellow, orange and then red as the sound is boosted (useful for quiet channels; very high boost can distort). Click or drag the bar, or scroll on it; dragging near the middle snaps to 100%. Click the speaker to mute. The same slider is in the fullscreen banner, and + − / the mouse wheel still work.

In fullscreen, an info banner shows the logo, a round play/pause button (live channels too), now/next programmes with a progress bar and minutes left (or the movie's seek bar), the channel number and name, and the same badges. It has clickable play/pause, next episode (series), mute, volume, Audio, Subtitles and **Exit fullscreen** controls; the seek bar and the volume slider can be clicked or dragged.

**Next episode** appears only for series. It goes to the next episode, and from the last episode of a season to the first episode of the next season; when an episode ends, the next one starts by itself (Settings › auto-play) in the same way. The episode list follows along to the new season. It hides after a few seconds and comes back on channel change, mouse movement or any key. Subtitles move up while it is shown.

Audio and subtitle tracks embedded in a stream can be picked from those menus, with A / S in fullscreen, or by right-clicking the video. A picked language stays selected for the next episode or channel until the app closes. Preferred languages can be set in Settings.

**Video decoding** (Settings › Player) is **Hardware** by default: the graphics card's built-in video decoder (D3D11VA) plays 4K and HEVC smoothly with little CPU use, and falls back to software by itself for codecs the card can't decode. **Software** decodes on the processor; use it only if a stream shows green or broken frames. When a stream starts, the status bar shows how long it took and how much of that was the server opening the file, the download speed and the decoder in use. Right-click the video › **Playback info** shows the same on the video.

**Settings** (Ctrl+,) has the theme (Dark, Midnight, Slate, Light), accent color, text size, player position (left or right), poster size, channel list density, banner hide delay, clock, auto-play of the next episode and the next catch-up programme, preferred audio and subtitle languages, subtitle size, subtitle position (moves them up or down), an optional subtitle background (a black or white box, with its opacity; off by default), video decoding, and how many days of past programmes to keep. Changes apply immediately. The Subtitles menu while watching starts with **Subtitle settings…**, a small window with just the subtitle options that leaves fullscreen as it is.

### Search

**Search** looks everywhere at once, whichever tab you are on. Typing switches to a **Search** view (a Search tab appears next to Series) with a row each for **Live TV:**, **TV guide:**, **Catch-up:**, **Movies:** and **Series:**, each scrolling sideways (mouse wheel over a row, or ← →). ↓ from the search box goes to the results, ↑ ↓ move between the rows, and the details of the highlighted result show under the player. Enter plays a channel or movie, or opens a series (Esc goes back to the results). Esc in the search box, clearing it, or clicking Live TV / Movies / Series returns to that tab exactly as you left it. Each row shows up to 500 results with the total in its heading, in that tab's sort order.

The **TV guide** row lists programmes airing now or later whose title matches, soonest first, each with its channel, day and time. Enter on one that's airing plays its channel; a later one shows when it airs. The **Catch-up** row lists finished programmes the provider's archive still holds, newest first, and Enter plays one. Details show under the player, and that day opens in the schedule. Hourly filler entries such as "TimeShift 23" are left out of both rows.

Search ignores case, accents and invisible marks, and treats Arabic letter variants as the same (أ/إ/آ/ا, ى/ي, ة/ه, tashkeel, and the "presentation form" characters some providers use). Clicking the search box shows your recent searches, one list shared by every tab; pick one with the mouse or the arrow keys. Click the ✕ at the end of a row (or press Delete) to remove it.

### TV guide and catch-up

**The schedule under the player** covers a whole day. **‹ Earlier** and **Later ›** move between the days stored for that channel, **Today** comes back, and clicking a programme shows its description. Past programmes are greyed out.

**Catch-up** plays past programmes on channels whose provider keeps an archive. Xtream Codes accounts say which channels have one. M3U playlists do with `catchup` (`default`, `append`, `shift`, `flussonic` or `xc`), `catchup-days` and `catchup-source` tags, on a channel or on the `#EXTM3U` line, or `timeshift`/`tvg-rec`; a plain playlist whose URLs look like an Xtream server's is checked with that server. These channels show **⟲ catch-up N days** in their info, and programmes still in the archive are marked ⟲ in the schedule. Double-click one, or click it and press **Watch from start**; this also works for something that's on now. The seek bar, ← → and ↑ ↓ work as for movies, though a jump outside what's buffered takes a couple of seconds and lands on the minute. PgUp/PgDn (or the ▶| button) go to the previous and next programme, and **Go live** or L returns to the channel. The next programme starts by itself (Settings › Player), and on reaching the present the channel goes live.

**Past programmes** are kept for 1, 3, 7 (the default) or 14 days (Settings › TV guide). Each guide update replaces what the feed covers and keeps anything older, so history builds up day by day: providers' guides usually reach only about a day back. After a break of more than 20 hours, and once at the start, catch-up channels on Xtream accounts are filled in from the provider's own listing, which takes a few minutes in the background. Other channels keep a gap for the days the app didn't run. Settings shows how much is stored, and **Clear TV guide** deletes it and reloads the current guide.

## Shortcuts

| Key | Action |
|---|---|
| Ctrl+1 / 2 / 3 | Live TV / Movies / Series |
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
| F5 | Refresh playlists and guide |
| Ctrl+, | Settings |

Movies, episodes and catch-up in fullscreen: ← → seek 10 s, ↑ ↓ seek 1 minute, click or drag the banner's bar to seek, Home to start over, Enter for the banner (again to pause), PgUp/PgDn (or the ▶| button) for the previous/next episode or programme, carrying on into the next season. The next episode starts automatically (this can be turned off in Settings).

## Why it stays smooth

- **Playback:** libmpv (FFmpeg) with hardware decoding (D3D11), a deep demuxer cache, FFmpeg auto-reconnect, a 12-second stall watchdog, and automatic retry with backoff when a stream drops.
- **Browsing:** everything you browse is read from a local SQLite library, never fetched live. The channel list is virtualized, so only visible rows are drawn. Logos load asynchronously, newest request first.
- **Imports:** playlist and guide downloads run on a background thread. Large XMLTV files are streamed and parsed incrementally.

## Safety

What a provider or playlist can't do:

- Only `http` and `https` streams reach the player; anything else in a playlist is blocked with a message.
- A guide address named inside a playlist must be a web address. Only a guide address you typed yourself can be a local file.
- mpv loads no config files or scripts, and accepts only web protocols.
- Names, titles and descriptions are shown as plain text, never as HTML.
- Logos and posters must be PNG, JPEG, GIF or WebP, up to 10 MB. API responses stop at 1 GB, downloads at 2 GB, and unpacked playlists and guides at 4 GB.

These limit what bad data can do but can't rule out a flaw in the video decoder itself, so keep libmpv current (see [INSTALL.md](INSTALL.md#keeping-libmpv-up-to-date)).

## Privacy

Everything stays on your PC. StreamPilot has no account, no telemetry and no server of its own. It connects only to:

- the playlist, guide and stream addresses you add (your provider),
- IMDb's dataset server, if IMDb ratings are on,
- GitHub, only when you run the libmpv update tool.

Your playlists, logins, favorites, folders, hidden categories, guide and resume points are kept in `%APPDATA%\StreamPilot` (`library.db`, `imdb.db` when IMDb ratings are on, plus logo and poster caches). Settings such as the theme and window layout are in the registry under `HKEY_CURRENT_USER\Software\StreamPilot`. Logins are stored as plain text in `library.db`, like most IPTV players, so don't share that file.

## Building from source

See [INSTALL.md](INSTALL.md#building-from-source).

## Third-party software

StreamPilot is written in Python and uses:

- [mpv](https://mpv.io/) through libmpv, which includes [FFmpeg](https://ffmpeg.org/); the Windows builds come from [shinchiro/mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake)
- [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/)
- [python-mpv](https://github.com/jaseg/python-mpv)
- [tzdata](https://github.com/python/tzdata) for time zones
- [PyInstaller](https://pyinstaller.org/) to build the Windows app
- IMDb ratings: information courtesy of IMDb (https://www.imdb.com), used with permission for personal and non-commercial use

Each of these has its own license.

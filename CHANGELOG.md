# Changelog

## 2.0.1: security fixes

From a second security audit. Playlists, channels and accounts on plain http work as before: only addresses that aren't web addresses at all (files, network shares, ftp and the like) are refused.

- **Another player gets web addresses only.** With MPC-HC, MPC-BE, VLC or another program chosen in Settings › Video, a playlist entry that names a file, a network share or a player's own address type (such as VLC's `screen://`) is refused, as StreamPilot's own player already did. On Windows, even looking at a network-share address could send your Windows sign-in to someone else's computer.
- **Recording follows web addresses only.** A stream's list of qualities can no longer send the recorder to a file, a network share or an ftp server.
- **Names show as written.** Channel, category, program and playlist names in questions, the PIN prompt and tooltips can no longer carry formatting or pictures (a picture from a network share could reach out in the same way).
- **Xtream accounts try https first.** An account whose address was saved without `http://` or `https://` is tried over https once, and keeps it when it works. A server that only answers over http is saved as `http://`, and the status line says that the login is sent unencrypted.
- **Backups.** The parental-control PIN is now sealed with the logins under the backup's password; older backups kept its hash readable, so make a new backup and delete the old ones if that matters to you. A backup can no longer freeze StreamPilot with extreme encryption settings or a PIN that takes forever to check, and a playlist whose address points to a shared folder on another computer isn't restored (add it again yourself if you trust it). Backups made by this version need this version or later to restore.
- **TV guide.** A guide built to use up memory (tags that open and never close) is stopped like any other oversized guide.
- **cryptography** 44.0.0 → 51.0.1, with fixes for the OpenSSL it ships, among others.

## 2.0.0: a new look

- **Made for watching TV.** Warm dark themes instead of slate blue, with amber, the studio's cue light, as the default accent (Settings › Appearance has the others). Red means LIVE or recording and nothing else.
- **You can see where you are.** The row or program the keyboard is on is lit like a TV box's highlight. With the focus elsewhere it keeps a soft fill and a small accent mark.
- **Guide-style type.** Times, channel numbers and labels are set in Bahnschrift (DIN), titles in Segoe UI Variable Display.
- **Channel list.** Logos sit on a dark plate so white ones show. Each channel shows what's on and how long it has left, as a number and a short bar, instead of a line under every row. Categories lose the icon on every row and get their counts lined up on the right.
- **Under the player.** The program on now as a headline, its progress line and the time left, and the day's schedule with NOW marked. ‹ and › move between days.
- **TV guide.** The time now is a red tag on the ruler. The part of each program that has already aired is tinted, and the program you're on is lit.
- **Movies and series.** Posters lift and get a light ring when selected, with year and ratings on one line under them. The details sit over a soft wash of the poster's own colors. With nothing playing, the empty player makes way for the details.
- **Fullscreen.** The banner reads top to bottom: the channel, the program in large type, one progress line, then one row of controls. The clock shows the date above the time.
- **The schedule under the player.** Click a program and it opens in place, with its times, its description and what a double-click does. Double-click plays what's on now, plays an earlier program from the archive, or sets a reminder for a later one; it used to do nothing on a program that's on now, and the list could jump between the two clicks. The archive and reminder marks sit next to the time. With nothing on now, the empty space above the schedule closes up.
- **TV guide.** The day it shows is in large type in the corner, amber when it isn't today. Scroll away from the present and a red **Back to now** pill appears on the time ruler, pointing the way.
- **Panel dividers** are a hairline with a round knob, like a before / after slider; the one by the categories hides and shows them.
- **Two more themes:** Cinema (warm, a theater with the lights down) and Graphite (a softer dark for a bright room). Midnight's grays are warmer.
- **Settings** text wraps to the window: no more scrolling sideways on the Video page. Each video setting now has one short line under it saying what it does, instead of a block of notes; Picture quality says what "High" changes (finer resizing and less banding, for more graphics-card work).
- **Less memory, faster big lists.** A long movie or series list is read from the library a page at a time as you scroll, instead of all at once: All movies on a 187,000-film playlist takes about 20 MB instead of 170 MB, and opens in a third of the time. Posters kept in memory: 200 instead of 500 (the rest stay on disk), about 40 MB less.
- **Fixed:** going back from Picture quality High to Standard didn't fully restore mpv's own color scaling, and the log showed "Invalid value for option cscale" at every start.
- **Skipping in fullscreen** shows how far you've moved (+0:30) on the seek bar at the playhead, where it used to sit over the title.
- **Series cards** get a play button on the poster's corner: it carries on where you stopped, or with the next episode (a series you haven't started begins at episode 1). A double-click on the card, or Enter, opens its episodes and seasons.
- **Tags you can tell apart.** In fullscreen, the provider's tags (VIP, UHD, 3840P) stay with the channel's name as quiet text, and what the player measured (FHD, 30 FPS, STEREO) shows as solid chips at the other end of the row. Under the video those chips are solid too, and they stay when the player gets narrow: the other buttons shorten first, then the chips get smaller, and in a very narrow player they move to a line of their own.
- **Leaving fullscreen is clean again.** The window shows at its real size straight away, and the lists catch up a moment later; on a big playlist it used to flash a small window for up to a second. Lists also paint faster: icons and fonts are made once, not on every row.
- **Live TV buffer** (Settings › Player): play live channels 2 to 60 seconds behind, so a slow or uneven connection has time to catch up before the picture stops. A channel waits for that much before it starts, and after a stall it refills the whole buffer. While it fills, a **Buffering · 3 of 5 s** card sits over the picture (in the small player and fullscreen), so a wait for the buffer doesn't look like a broken stream; a stall that lasts more than a moment shows it too. A new buffer applies to the channel playing straight away; movies, episodes and catch-up aren't affected.
- **Mark episodes watched** when you saw them somewhere else: click the circle at the end of an episode's row, or right-click it. Marking one while earlier episodes aren't asks whether to mark those too, with **Remember my choice**; Settings › Player › Marking an episode watched changes the answer later. Up next and Continue watching follow.
- **Welcome page** with two clear choices, each saying what it needs. **Search** results are compact cards. A new app icon to match.

## 1.17.0: recording, downloads, a Mac version, and a better picture

- **Recording.** Right-click a program in the TV guide, a channel's schedule or search › **Record**: it starts a minute early and runs three minutes past the end. Record what's on now from the video's menu or the **Record** button next to LIVE, or a channel without a guide for 30 minutes to 3 hours or a time you choose. A program still in the archive can be **downloaded from the archive**. The **Recordings** button lists everything, to play (with resume), stop or delete. The computer is kept awake while recordings wait or run.
- **Downloads.** Right-click a movie or episode › **Download**, a whole season, or every episode of a series. One at a time, continuing where it stopped if the connection drops; a stopped download can be resumed.
- **System tray.** Settings › Recording can keep StreamPilot running in the tray when its window closes. Quitting with recordings waiting asks first.
- **Backup and restore.** Settings › Backup saves your playlists, logins (encrypted with a password you choose), favorites, folders, category settings, resume points, reminders and settings in one file, to restore on this or another computer.
- **Settings › Video.** HDR on HDR screens, **Smooth motion** (no judder on 24 fps films), **Picture quality: High** (sharper scaling, less banding), **NVIDIA RTX Video Super Resolution**, and playing movies, episodes or live TV in **MPC-HC, MPC-BE, VLC** or another player.
- **Player.** Playback speed (0.5×–2×, or [ and ]), picture shape (fit, fill, stretch, 16:9, 4:3), loading a subtitle file (.srt and others), a click pauses outside fullscreen too. In fullscreen, ↑ ↓ change the volume in movies and episodes, Shift+← → jump a minute, and the skip length is a setting (3–30 seconds); the banner shows how far your skips have moved, like `[+1:20]`.
- **Search.** Each row has its own sort (year, date added, name, rating, IMDb, time, channel) and an arrow that hides it. The IMDb badge in a movie's details opens its IMDb page.
- **Mac.** StreamPilot now runs on macOS from the same code (Windows, Mac and Linux): unzip and run `run-macos.sh`. Dolby Vision titles play in mpv's own window with the right colors and the same keys.
- **Easier on the eyes.** Buttons and boxes have visible edges, text on the accent color is readable with every accent, selection looks the same in every list, the provider's tiny tags (ᵁᴴᴰ ³⁸⁴⁰ᵖ) show as badges, the sort buttons sit above their lists, and the category list lines up. Panel dividers drag smoothly. Password boxes have an eye to show what's typed.

## 1.16.3: an installer, a portable copy, and two more security fixes

- **Installer**: `StreamPilot-<version>-setup.exe` installs for your Windows account only (no administrator prompt) into `%LOCALAPPDATA%\Programs\StreamPilot`, with a Start-menu entry, an optional desktop shortcut and an uninstaller. Updating keeps your playlists and settings.
- **Portable copy**: the zip now keeps everything it saves, settings included, in a `data` folder next to `StreamPilot.exe`, and writes nothing to the PC. It runs from any folder or a USB stick. The `portable.txt` file inside switches this on.

- **The old upgrade backup no longer holds your logins.** `library-before-1.9.db`, made when a library from before 1.9 was upgraded, kept playlist addresses, usernames and passwords as typed, next to the encrypted library. They're now removed from it (the old TV guide it keeps is untouched), including from backups older versions already made, the next time the app starts.
- **A playlist can't send the app to any number of servers.** When a plain M3U playlist uses Xtream-style addresses, the app asks those servers about catch-up. It now asks at most the 3 with the most channels, and closing the app stops it straight away (it used to finish every one first).

## 1.16.2: security fixes

- **A login only goes to its own server.** If you switched playlists while something was playing, last channel (L), changing channel, episode autoplay or going back to live from catch-up could send the newly selected Xtream account's username and password to the other provider's server. Each of these now uses the login of the playlist the channel came from. A login is also only ever put into addresses on that account's own server, so a playlist that copies the address format, or rows left from before you edited an account's address, get no login.
- **Audio and subtitle languages from a stream can't change player settings.** Only real language codes (such as `en`, `eng`, `pt-BR`) are remembered from a track. A preferred audio language plus a picked one now both work; before, mpv dropped the subtitle preference.
- **Impossible dates from a provider are ignored.** A TV-guide program timed before 1970 or after the year 3000 is skipped, and such an account expiry date counts as unknown. Merely wrong times (an hour off, wrong time zone) are kept as before, and film or series years aren't affected. Dates are also shown in a way that can't fail, so a bad value can no longer stop Settings or Playlists from opening.
- **A crafted playlist, TV guide or Xtream answer can't freeze the app or fill memory:**
  - Playlist lines are read in time proportional to their length (a long line used to freeze the app for minutes or hours).
  - Playlists are capped at 1,000,000 entries, and Xtream answers at 1,000,000 entries and 512 MB (was 1 GB).
  - TV guides are read with flat memory whatever their layout, up to 200,000 channels.
  - Closing the app stops a playlist or guide that is still being read.

## 1.16.1: smaller touches

- **Fullscreen info can hide sooner.** Settings › Player › Hide fullscreen info adds Instantly when the mouse stops, After 1 second and After 2 seconds.
  - **Instantly** still gives you 1.5 seconds to read after a channel change.
  - The banner now always stays up while you're using it: dragging the seek or volume bar, with a menu open, or with the pointer on it.
- **Help (F1)** is a wide, short window: shortcuts in cards with key caps, and a box to find one.
- **Panel dividers** are visible: a line and a grip that light up under the mouse.

## 1.16.0: updates on your schedule, one part at a time

- **Live TV channels, the TV guide, movies and series now update separately**, each on its own schedule. A slow connection never has to download everything at once.
- **Settings › Updates** has a schedule for each part: every time the app opens, every day (the default), every 2 to 7 days, or never (manual only). Each part shows when it was last updated and has an Update now button. There's also Update everything now.
- **The top-bar update button (F5)** updates the part you're looking at. Its arrow menu has the other parts and Update everything (Shift+F5).
- **Playlists › Update now** updates everything in the selected playlist.
- The schedule is checked every hour while the app runs. Before, everything updated together every 12 hours, and only when the app started.
- M3U playlists remember the TV-guide address they give, so the guide can update without downloading the playlist again.

## 1.15.0: license, safer downloads, Linux

- **License**: StreamPilot is now GPL-3.0-or-later (`LICENSE`), with `THIRD-PARTY-NOTICES.md` for mpv, FFmpeg, Qt and the rest. Both, and the name of the libmpv build, ship next to the app. Help shows the license.
- **Downloads can't hang any more.** Playlist and guide downloads stop after 20 minutes, Xtream API answers after 5, and anything after 30 seconds with no data at all. Closing the app stops a running download instead of waiting for it. Before, a server sending a trickle of data could keep a refresh, and closing the app, waiting indefinitely.
- **Linux** (from source):
  - data in `~/.local/share/StreamPilot`;
  - logins encrypted with a key in the login keyring;
  - system fonts;
  - mpv's usual Linux video output, falling back to plain X11 without a GPU driver;
  - XWayland under Wayland.

  See INSTALL.md.
- When nothing plays, the how-to card is now a normal panel in front of the player. mpv has nothing to draw on until something plays, so the 1.14.0 card never showed.

## 1.14.0: UI polish

- **Icons**: a drawn icon set in the theme's colors replaces emoji and symbol characters, which looked different on every PC. The icons are on the tabs, top bar, search box, categories, menus, Settings, the details panel and the TV guide.
- **Welcome page** on first launch, with Add Xtream Codes account and Add M3U playlist.
- **Empty lists explain themselves**, and while nothing plays the player shows a short how-to.
- **Settings** pages are listed down the side, with icons, instead of in tabs that didn't fit.
- **Playlists** shows each playlist as a card: type, counts, last update, and Xtream expiry and connections.
- **Details panel**: Play and Favorite sit right under the text, and titles without a poster get a drawn placeholder.
- **Top bar**: the app's mark, icon buttons for Refresh, Settings and Help, and a busy bar while loading.
- Fixed: a failure while drawing an icon could crash the app.

## 1.13.0: TV guide, reminders, parental control, encrypted logins

- **TV Guide grid** (Ctrl+G): every channel on a timeline with a now-line. Play what's on, watch past programs from the archive, or set reminders.
- **Reminders** for upcoming programs, with a pop-up that offers to switch (W).
- **Recently watched** channels category.
- **Parental control**: PIN-locked categories.
- **Sleep timer** (right-click the video).
- **Xtream account info**: the expiry date and connections in use, with a warning a week before expiry.
- **Setting** to turn off playing the last channel at startup.
- **Security**: logins and playlist addresses are encrypted with Windows DPAPI, and Xtream stream addresses are stored without the login.

## 1.12.1

The baseline this work started from.

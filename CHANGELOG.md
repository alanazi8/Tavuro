# Changelog

## 1.16.3: an installer, a portable copy, and two more security fixes

- **Installer**: `StreamPilot-<version>-setup.exe` installs for your Windows account only (no administrator prompt) into `%LOCALAPPDATA%\Programs\StreamPilot`, with a Start-menu entry, an optional desktop shortcut and an uninstaller. Updating keeps your playlists and settings.
- **Portable copy**: the zip now keeps everything it saves, settings included, in a `data` folder next to `StreamPilot.exe`, and writes nothing to the PC. It runs from any folder or a USB stick. The `portable.txt` file inside switches this on.

- **The old upgrade backup no longer holds your logins.** `library-before-1.9.db`, made when a library from before 1.9 was upgraded, kept playlist addresses, usernames and passwords as typed, next to the encrypted library. They're now removed from it (the old TV guide it keeps is untouched), including from backups older versions already made, the next time the app starts.
- **A playlist can't send the app to any number of servers.** When a plain M3U playlist uses Xtream-style addresses, the app asks those servers about catch-up. It now asks at most the 3 with the most channels, and closing the app stops it straight away (it used to finish every one first).

## 1.16.2: security fixes

- **A login only goes to its own server.** If you switched playlists while something was playing, last channel (L), changing channel, episode autoplay or going back to live from catch-up could send the newly selected Xtream account's username and password to the other provider's server. Each of these now uses the login of the playlist the channel came from. A login is also only ever put into addresses on that account's own server, so a playlist that copies the address format, or rows left from before you edited an account's address, get no login.
- **Audio and subtitle languages from a stream can't change player settings.** Only real language codes (such as `en`, `eng`, `pt-BR`) are remembered from a track. A preferred audio language plus a picked one now both work; before, mpv dropped the subtitle preference.
- **Impossible dates from a provider are ignored.** A TV-guide programme timed before 1970 or after the year 3000 is skipped, and such an account expiry date counts as unknown. Merely wrong times (an hour off, wrong time zone) are kept as before, and film or series years aren't affected. Dates are also shown in a way that can't fail, so a bad value can no longer stop Settings or Playlists from opening.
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

- **TV Guide grid** (Ctrl+G): every channel on a timeline with a now-line. Play what's on, watch past programmes from the archive, or set reminders.
- **Reminders** for upcoming programmes, with a pop-up that offers to switch (W).
- **Recently watched** channels category.
- **Parental control**: PIN-locked categories.
- **Sleep timer** (right-click the video).
- **Xtream account info**: the expiry date and connections in use, with a warning a week before expiry.
- **Setting** to turn off playing the last channel at startup.
- **Security**: logins and playlist addresses are encrypted with Windows DPAPI, and Xtream stream addresses are stored without the login.

## 1.12.1

The baseline this work started from.

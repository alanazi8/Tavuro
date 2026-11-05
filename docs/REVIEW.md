# StreamPilot review (1.12.1 → 1.13.0)

The 1.12.1 code base was already in good shape:

- The browsing is local-first: everything comes from SQLite, so the UI never waits on the network.
- The import path is hardened. It has size caps and gzip-bomb limits, refuses local guide paths named inside a playlist, and only lets http and https reach mpv, through a protocol whitelist.
- Descriptions are shown as plain text, and images are checked by their magic bytes before they're decoded.
- There are tests for the hard parts: the guide query plans, catch-up URLs and M3U parsing.

This review compares the app with TiviMate on Google TV, then lists what 1.13.0 changes and what's left.

## What 1.13.0 adds

### Missing TiviMate features

| Feature | Before | Now |
|---|---|---|
| **TV Guide grid** (TiviMate's main screen) | Only a per-channel day list under the player | A full EPG timeline (`streampilot/guide.py`): channels down the side, time across, a now-line, progress on airing shows, ⟲ catch-up and ⏰ reminder marks. You can drive it with the keyboard or the mouse. It's virtualised: only the visible rows and hours (plus a margin) are read, so it stays fast with thousands of channels. Enter plays live, plays catch-up or sets a reminder, depending on the programme's time. |
| **Programme reminders** | None | Remind me from the guide, the schedule and Search. A corner pop-up stays on top of fullscreen video, with Watch and the W key. Reminders missed while the app was closed still show for 10 minutes. |
| **Recently watched** | Only "last channel" (L) | A pinned category holding the last 30 channels, newest first. |
| **Parental control** | None | PIN-locked categories, kept out of All, Favorites, Recent, Continue watching, search and channel numbers. The PIN is stored as a PBKDF2 hash with a salt, and wrong attempts are rate-limited. |
| **Sleep timer** | None | Right-click the video › Sleep timer, from 15 minutes to 2 hours, with a warning a minute before. |
| **Account info** | None | The Xtream expiry date and connections in use show in Playlists, with a warning a week before expiry. |
| **Startup channel** | Always auto-played | A setting (Settings › Player). |

### Security

1. **Logins were stored as plain text.** That covered the `sources` table and every Xtream channel, movie and episode URL (`/live/<user>/<pass>/id.ts`), so a copied `library.db` leaked the account thousands of times over.
   - Addresses, usernames, passwords and guide URLs are now encrypted with Windows DPAPI (`streampilot/vault.py`, using ctypes with no new dependency). Only the same Windows account on the same PC can read them back.
   - Xtream stream URLs are now stored with `{sp-user}`/`{sp-pass}` placeholders. `sources.stream_address()` puts the login back only at play time.
   - Existing libraries are encrypted when they're opened. Xtream sources refresh once on first launch so their stored URLs get rewritten.
2. **"Copy stream URL"** now says when the copied address contains the login.
3. **The PIN** is never stored. Only `pbkdf2$200000$salt$hash` goes in the registry, and it's checked in constant time.

## Recommended next steps (not done in this change)

### Security and robustness
- ~~**Overall download deadline.**~~ Done in 1.15.0. `sources.download()` has a 60 s *per-read* timeout only. A server that trickles bytes can keep the importer running indefinitely, and `closeEvent` waits for the importer, so the app can hang on exit. Add a total deadline and check `stopped()` inside the download loop.
- **M3U stream URLs** still hold whatever login the provider embedded. They could use the same placeholder scheme when they match `XTREAM_STREAM_RE`.
- **Code-sign** the release builds. SmartScreen warnings teach users to click through. Also consider verifying the libmpv download against a pinned hash, not only GitHub's published one.
- **CI.** The test suite runs on Linux with the distro's `libmpv2` and `QT_QPA_PLATFORM=offscreen`, which is verified. A GitHub Actions job on `windows-latest` plus `ubuntu-latest` would catch regressions on every push.

### TiviMate parity
- **Recording** (TiviMate Premium): mpv's `stream-record` property or a background ffmpeg copy, with a "Recordings" category, scheduled from the guide the same way reminders are.
- **Multi-view** (2 to 4 channels at once): several `VideoView`s in a grid, with audio following the focused one.
- **Guide time-shift per playlist** (± hours) and **several EPG URLs** per playlist, merged.
- **Per-channel edits**: rename, hide a single channel, custom channel numbers, override a logo.
- **Mini player** while browsing in fullscreen-style "TV mode", and a 10-foot UI (bigger focus rings, remote-friendly navigation) for HTPC use.
- **Backup and restore** of playlists, favorites, folders and settings to one file. Logins should be re-encrypted on import.
- **Update check** against GitHub Releases (opt-in, so the privacy promise holds).

### UX polish
- On 1366 px-wide screens the player panel's minimum width (about 640 px, mostly the transport bar) squeezes the lists. Let the transport bar wrap or shrink.
- Help is an HTML message box. A searchable shortcuts overlay (F1) would read better.
- The Add playlist form could have a **Test connection** button that runs `Xtream.login()` and shows the account info before saving.
- Import errors show only in the status bar for a minute. A small, persistent "last refresh" panel in Playlists would make failures easier to notice.

### Code health
- `ui.py` is about 3,300 lines. Splitting it into live, VOD, search and guide controllers would make features like these cheaper to add and test.

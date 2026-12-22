# Ideas not built yet

## Watching
- **Multi-view:** 2 to 4 channels at once in a grid, with sound from the focused one.
- **Mini player** while browsing, and a TV mode for remotes: stronger focus rings, and a side panel for Audio and Subtitles instead of popup menus.
- **Short fades** (about 120 ms) when switching tabs.

## Channels and guide
- **Per-channel edits:** rename, hide, renumber, or change the logo.
- **Guide per playlist:** shift it by hours, and merge several guide addresses.
- **Guide logos** that follow the list density setting. They are a fixed size now.

## Playlists
- **Test connection** button in the Add playlist form.
- **Last error** shown on each playlist. The date of the last update is already there.

## Security and releases
- **M3U logins:** channel addresses in `library.db` still hold the login the provider wrote in them. Addresses that match `XTREAM_STREAM_RE` could use the same placeholder as Xtream accounts.
- **Code signing**, so Windows stops warning on install.
- **Pinned libmpv hash**, instead of trusting only the one GitHub publishes.
- **Update check** against GitHub Releases, off by default.
- **Tests on every push** with GitHub Actions, on Windows and Linux.

## Accessibility and code
- **Screen readers** can't read the painted lists (channels, guide, posters).
- **Split `ui.py`** (over 5,500 lines) into live, movies and series, search, and guide.

## Dolby Vision inside the Mac app
Profile 5 titles open in mpv's own window, because StreamPilot's OpenGL picture shows them purple.

- **Check first:** has mpv added Vulkan or Metal to its render API, or window embedding on macOS? Either would solve this.
- **Not tried yet:** FFmpeg's `libplacebo` filter, set only for these titles:
  `vf=libplacebo=apply_dolbyvision=1:colorspace=bt2020nc:color_primaries=bt2020:color_trc=smpte2084`
- **It needs** an FFmpeg built with libplacebo and Vulkan (MoltenVK), which Homebrew's isn't. See [libmpv-darwin-build](https://github.com/Predidit/libmpv-darwin-build) or [MPVKit](https://github.com/karelrooted/MPVKit). It may also need `hwdec=videotoolbox-copy`.
- **Risks:** a much bigger Mac build to maintain, its GPL terms, 4K speed, and weaker HDR conversion.
- **Already failed:** embedding mpv's window hangs, and a second libmpv inside the app never gets the keyboard.

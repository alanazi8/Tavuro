# UI review (1.13.0 → 1.14.0)

This is a critique of every main screen, made from screenshots of the app running with a seeded library, and what 1.14.0 changes in response. The bar is TiviMate on Google TV: calm, legible from a distance, and consistent.

## What was wrong

| Area | Problem | Why it mattered |
|---|---|---|
| **Icons** | There was no icon system. Unicode and emoji glyphs (★ ▶ 🕘 🔒 ⟲ ⏰) stood in for icons, and the top-bar buttons were text only. | Emoji render differently on every Windows version, and some not at all: "Recently watched" showed a stray dot instead of a clock. The colour emoji (⏰) clashed with the flat theme. |
| **First run** | With no playlist, the app showed three empty dark panels and a black player. | A new user had nothing to act on once the Playlists dialog closed. |
| **Empty lists** | An empty Favorites, Continue watching or category showed a blank panel. | It looked broken, and nothing explained how to fill it. |
| **Idle player** | It was a black rectangle. | It wasted the largest area on screen. |
| **Settings** | Seven tabs overflowed a 500 px dialog, so "Parental control" sat behind scroll arrows. | People couldn't find the page. |
| **Playlists dialog** | Each playlist was one dot-separated line, cut off at "updated 05 Nov 07…", with a horizontal scrollbar. | The account state (expiry, connections) and the playlist type were hard to read. |
| **Movie and series details** | The buttons were pinned to the bottom of the panel with a large gap above them, and there was no poster placeholder. | The main action was far from what it acts on, and titles without art left a hole. |
| **Poster grid** | Placeholders were flat grey boxes holding only the title. | Rows of art-less titles looked unfinished. |
| **Top bar** | Refresh, Settings and Help were full text buttons, and the long search hint was cut off. | These secondary actions competed with the tabs. |
| **Refresh feedback** | Progress showed only as status-bar text. | It was easy to miss that a load was running. |

## What 1.14.0 changes

- **Icon set** (`streampilot/icons.py`)
  - 25 line icons on a 24-unit grid, painted with QPainter in the theme's colours, so they're identical on every PC and crisp at every text size.
  - They're used on the tabs (Live TV, TV Guide, Movies, Series, Search), the toolbar, the search box, the pinned categories, locked categories, the context menus, the Settings pages, the detail buttons and the TV-guide marks (catch-up and reminder).
  - Selected rows and highlighted menu entries switch to a contrasting colour. Light theme keeps it dark, so it doesn't disappear on the pale selection.
- **Brand mark**: an accent-coloured play badge next to the name, which follows the accent setting.
- **Top bar**: Playlists stays as icon and text. Refresh, Settings and Help are icon buttons with tooltips that name their shortcuts. The search hint is shorter.
- **Welcome page**: with no playlist, the whole window shows the mark, one sentence, and two clear actions: **Add Xtream Codes account** (primary) and **Add M3U playlist**. It also notes that logins are encrypted.
- **Empty-state hints**: empty lists show an icon, a title and the next step. For example: "No favorite channels yet. Select a channel and press Ctrl+D…".
- **Idle player card**: while nothing plays, the player shows the mark and a short how-to. It's drawn through mpv's overlay, the same way as the banner.
- **Settings**: a sidebar with icons replaces the tabs, each page has a heading, and the dialog is larger.
- **Playlists**: each playlist is a card showing its name, a type pill, counts and when it was last updated. Xtream accounts also show expiry and connections in use, highlighted amber when expiry is near. When there are no playlists the dialog explains why it's empty. The Add buttons have icons and the primary one is highlighted. Remove now says what goes with the playlist.
- **Details panel**: the buttons sit directly under the text. Play is the accent-coloured primary button, and Favorite shows a filled or outline star. A drawn placeholder appears when there's no poster.
- **Poster placeholders**: a gradient, a film or series icon, and the title.
- **Category list**: every entry's name lines up, whether or not it has an icon.
- **Busy indicator**: a thin animated bar in the top bar while playlists and guides load.

## Still worth doing

- **Player on small screens**: below about 1400 px wide, the player's controls bar (about 640 px minimum) squeezes the lists. It should let the badges wrap, or move the Audio and Subtitles buttons into an overflow menu.
- **Focus rings for TV-style use**: keyboard focus is shown only by the accent fill on lists. Buttons need a clear focus ring if the app is used with a remote or air-mouse.
- **Channel logos in the guide**: the 56×34 logo box is small next to TiviMate's. Make it follow the "Channel list" density setting.
- **Motion**: switching between tabs, the guide and details is instant. A 120 ms fade or slide would make the changes easier to follow.
- **Accessibility**:
  - Icon-only buttons have accessible names, but painted lists (channels, guide, posters) don't expose their text to screen readers.
  - Contrast of the dim text on Slate should be checked against WCAG AA.
- **Fullscreen menus**: they use the same icons now. A TiviMate-style side panel for Audio and Subtitles would suit a remote better than popup menus.

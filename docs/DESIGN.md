# StreamPilot's look

StreamPilot is a TV player, so it should look like the good ones: a box under a TV, a broadcast control room. The
pictures bring the colour: channel logos, posters, the video. The interface stays quiet around them. These are the
rules the interface keeps, and where each one lives in the code.

## Colour

| Token | Dark | Use |
|---|---|---|
| `bg` | `#0e0e0f` | the window; the lists of content (channels, posters, episodes) |
| `panel` | `#131314` | side panels: categories, the guide's channel column, cards |
| `input`, `raise_` | `#1b1b1d`, `#262629` | text fields; tonal buttons |
| `hover2`, `selected` | `#232326`, `#2c2c30` | under the mouse; picked while the focus is elsewhere |
| `text`, `dim`, `faint` | `#f2f0eb`, `#a29e96`, `#87827b` | three levels of text, every one at least 4.5:1 on every background it sits on |
| `spot`, `spot_ink` | `#f2f0eb`, `#141414` | the focus spotlight (below) |
| `tile` | `#1f1f22` | the plate every channel logo sits on, in every theme |
| `accent` | amber `#f2a93b` | state: progress, the tab you're on, what's playing, switches that are on |

The neutrals are warm, not slate blue: the old palette was the default dark dashboard, and it fought the
pictures. **Amber** is the default accent because it's the studio's cue light and the colour of old hi-fi and VCR
displays; the others (blue, teal, green, orange, red, pink, purple) are still in Settings › Appearance. **Red is
only LIVE and recording**, the tally light. Text on the accent is black or white, whichever reads better on it.

Every theme has the same tokens, and `Theme.apply` derives the rest so contrast holds with any accent (judged on
the colour as stored, rounded to whole RGB steps): `tests/test_ui.py` checks every theme with every accent.

- **Dark**: the studio, the default.
- **Cinema**: a theatre with the house lights down, brown-black with warm paper text.
- **Graphite**: the same warm greys a few steps up, for a bright room.
- **Midnight**: true black for OLED screens, its greys leaning warm like the rest.
- **Light**: warm paper.
- **Slate**: cool blue-grey, kept for those who chose it; it's the look the redesign moved away from.

Purple stays in the accent list for the same reason; no theme or default uses it.

## Focus is a spotlight

The row or cell the keyboard is on turns light with dark ink (`spot` / `spot_ink`), like the highlight on a TV box.
It's the one bright thing on the screen, so you always know where you are, from the sofa too. With the focus in
another list, the picked row keeps a soft fill and a short accent tick, so you can still see what's picked. Under
the mouse: a faint fill. One function draws this for every painted list: `row_look()` in `common.py`.

Posters can't turn light, so the poster you're on gets a light ring and lifts on a soft shadow instead.

Logos sit on a dark plate (`paint_logo()`), the same in every theme. Most providers' logos are white, and they
would vanish on a light row (or on the Light theme) without it.

## Type

Three voices, from `system.py`, resolved by weight in `fonts.py`:

- **Text**: Segoe UI Variable Text (Segoe UI on Windows 10).
- **Titles**: Segoe UI Variable Display, tighter at large sizes: the programme on now, a film's title, the tabs.
- **Numbers and labels**: Bahnschrift, Windows' DIN face, like the numbers on a TV guide or a broadcast graphic:
  channel numbers, times, counts, durations, key caps, and the small capital labels (CATEGORIES, ON NOW, SCHEDULE,
  NEXT) that name each part of a screen.

Windows lists the variable Segoe UI's semibold as a family of its own, so asking Qt for semibold would round up to
bold; `fonts.resolve()` picks the semibold family where the system splits it out. On a Mac the numbers are DIN
Alternate, which only comes in bold: `fonts.resolve()` keeps it for bold text and uses Avenir Next for lighter text.

Painted lists ask for the same few fonts and icons on every row, every frame: `Theme.font()` keeps each font it
makes (callers get a copy), and `icons.pixmap()` draws each icon once per size and colour.

## Hierarchy

- Navigation is words, not boxes: the tabs are text with an accent bar under the current one. Toolbar buttons are
  ghosts (no frame until the mouse is on them).
- One primary button per place, in the spotlight colours: Play, Add. The rest are tonal.
- Each list has a header: what it lists and how many (CHANNELS 41) on the left, how it's sorted on the right.
- Under the player: the channel, then what's on now as a headline with its progress line and the time left, then
  the day's schedule with NOW marked. With nothing on now, that block folds away and the schedule moves up.
- **Nothing moves under the mouse.** A programme clicked in the schedule opens in place, growing downwards: its
  times, its description and what a double-click does there (watch it, watch it from the start, set a reminder).
  The block above stays on what's on now, so a double-click lands on the row it started on. A row open before it
  closes once a double-click can no longer land, with the list scrolled to keep the picked row where it is.
- Marks sit next to what they describe: in the schedule, ⟲ (in the archive) and the bell come straight after the
  time, not at the far edge of the row.
- Panel dividers are a hairline with a round knob, like the divider of a before / after slider: ‹ › to drag, one
  chevron to hide or show the categories. The knob lights up under the mouse and stays lit while the categories
  are hidden, so the way back is easy to find.
- The TV guide says which day it shows in the corner, in large type, amber when it isn't today. When the red line
  of the present is off screen, a red **Back to now** pill on the ruler points to it (Home does the same).
- Movies and series: with nothing playing there's no empty player; the details take the column, over a soft wash of
  the poster's own colours.
- A series card has a light round play button on its poster's bottom-right corner, half on the poster and half
  off, on the card under the mouse and the picked one. It carries on watching (or starts at the first episode);
  a double-click or Enter on the card opens its episodes. The button stays inside the card's own cell, clear of the
  next poster and of the title.
- **Two kinds of tags, two looks.** What the provider wrote in a channel's name (VIP, UHD, 3840P) is part of the
  name: outlined badges in the lists, quiet text next to the name elsewhere. What the player measured in the stream
  (FHD, 30 FPS, STEREO) is a solid chip: warm grey under the video, light at the right end of the fullscreen
  banner's top row, apart from the name. A narrow player never drops them: the track buttons shorten and go,
  the chips get smaller, and last they move to a line of their own (`Transport._apply_fit`).
- Rows carry only what helps a choice: a channel shows what's on and how long it has left, as a number and a short
  bar; the ruled line under every row and the icon on every category are gone.

## Fullscreen

The banner reads top to bottom in one glance: the channel in small capitals with its badges, the programme in large
type, one progress line with the times, then one row of controls (a filled play / pause, what's next, the volume,
the track buttons). The clock in the corner is the time in the DIN face, with the date above and LIVE below.
While ← → skip through a film, the knob on the seek bar becomes how far the skips have moved (+0:30), right at the
playhead, on the bar's own row.

While the stream waits for its cache (a live buffer filling, or a stall that lasts), a card in the middle of
the picture says so: a ring filling in the accent, "Buffering", and 3 of 5 s. It's an mpv overlay, so it shows
in the small player and fullscreen alike (`banner.render_buffering`).

## Checking a change

`tools/ui_shots.py` makes screenshots of every screen from an invented library (invented channels, logos, posters
and guide), in a temporary folder that never touches your own library or settings:

```
.venv\Scripts\python.exe tools\ui_shots.py shots
.venv\Scripts\python.exe tools\ui_shots.py shots --native                      # Windows' own font engine
.venv\Scripts\python.exe tools\ui_shots.py shots --theme light --text-size 130 --density compact --only live,guide
```

Look at Dark and Light, and at 130% text, before calling a change done.

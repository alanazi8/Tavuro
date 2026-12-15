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

Every theme (Dark, Midnight, Slate, Light) has the same tokens, and `Theme.apply` derives the rest so contrast
holds with any accent: `tests/test_ui.py` checks every theme with every accent.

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
bold; `fonts.resolve()` picks the semibold family where the system splits it out.

## Hierarchy

- Navigation is words, not boxes: the tabs are text with an accent bar under the current one. Toolbar buttons are
  ghosts (no frame until the mouse is on them).
- One primary button per place, in the spotlight colours: Play, Add. The rest are tonal.
- Each list has a header: what it lists and how many (CHANNELS 41) on the left, how it's sorted on the right.
- Under the player: the channel, then what's on now as a headline with its progress line and the time left, then
  the day's schedule with NOW marked.
- Movies and series: with nothing playing there's no empty player; the details take the column, over a soft wash of
  the poster's own colours.
- Rows carry only what helps a choice: a channel shows what's on and how long it has left, as a number and a short
  bar; the ruled line under every row and the icon on every category are gone.

## Fullscreen

The banner reads top to bottom in one glance: the channel in small capitals with its badges, the programme in large
type, one progress line with the times, then one row of controls (a filled play / pause, what's next, the volume,
the track buttons). The clock in the corner is the time in the DIN face, with the date above and LIVE below.

## Checking a change

`tools/ui_shots.py` makes screenshots of every screen from an invented library (invented channels, logos, posters
and guide), in a temporary folder that never touches your own library or settings:

```
.venv\Scripts\python.exe tools\ui_shots.py shots
.venv\Scripts\python.exe tools\ui_shots.py shots --native                      # Windows' own font engine
.venv\Scripts\python.exe tools\ui_shots.py shots --theme light --text-size 130 --density compact --only live,guide
```

Look at Dark and Light, and at 130% text, before calling a change done.

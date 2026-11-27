# Dolby Vision on macOS

Status: Dolby Vision **profile 5** titles play in mpv's own window on macOS (correct colours); everything else
plays inside StreamPilot. This note records why, what was tried, and the option left to try for playing Dolby
Vision inside the app as well.

## The problem

Profile 5 (common on Apple TV+ and other 4K WEB releases) stores colour in Dolby's own IPTPQc2 form. A player
that doesn't convert it shows a purple and green picture. In mpv the conversion is done by **libplacebo**, which
is what mpv's `gpu-next` renderer uses. On Windows StreamPilot uses `gpu-next` and these titles look right.

## Why the Mac is different

| Approach | Result |
|---|---|
| Embed mpv's window in ours (`wid`), as on Windows | Not possible: mpv's current macOS outputs (cocoa-cb, macvk) don't embed into another app's view, and creating the player that way from the main thread hangs. mpv opens its own window instead. |
| mpv's render API into a Qt OpenGL widget (what StreamPilot uses) | Works for everything, but only with mpv's older `gpu` renderer: `gpu-next` needs Vulkan on macOS ([mpv#12993](https://github.com/mpv-player/mpv/issues/12993)) and the render API offers OpenGL, D3D11 and software only. macOS OpenGL is 4.1, and libplacebo didn't start on it (mpv 0.42, libplacebo 7.387). Result: profile 5 shows purple. |
| mpv's own window, `--vo=gpu-next --gpu-context=macvk` (Vulkan through MoltenVK) | Correct colours. Tested on an M4 MacBook Air, Homebrew mpv 0.42. |

Apple's own apps (TV, QuickTime) use AVFoundation, which has Apple's licensed Dolby Vision support, but it
doesn't play MKV, which most IPTV movies and episodes are, so it can't replace mpv.

## What StreamPilot does now (option 1)

`streampilot/player.py`:

- macOS plays through the render API (`VideoView` is a `QOpenGLWidget`, `vo=libmpv`).
- When `video-params` reports `colormatrix = dolbyvision`, `_hand_off_dolby_vision()` stops the in-app player
  and continues the same title, from the same position, in the **mpv app** (Homebrew's `mpv` program) in its own
  fullscreen window (`--vo=gpu-next --gpu-context=macvk`), with mpv's own keys and controls.
- It's a separate program on purpose (`_DolbyVisionWindow`). A second libmpv inside our process was tried first:
  its window showed the right colours but never got the keyboard (macOS beeped on every key), because only as an
  app of its own does mpv receive key events, and it needs our main thread at moments, which risks hangs.
- StreamPilot talks to it over mpv's JSON IPC socket, in a temporary folder only this account can open. The stream
  address (which can contain the provider login) goes over that socket, never on the command line, which other
  accounts can see. The app reads `time-pos` and `duration` every half second, for resuming.
- Closing the window or pressing Q emits `handedBack` (playback stops, the position is saved for resuming).
  Reaching the end (mpv reports `end-file` with reason `eof`) emits `finished`, so episode autoplay continues.
- Without the mpv program (`brew install mpv`), the title keeps playing in the app, with a note about the colours.

## Option 3, not tried yet: convert Dolby Vision before OpenGL draws it

FFmpeg's **`libplacebo` video filter** can apply the Dolby Vision RPU and output ordinary BT.2020/PQ HDR, which
mpv's `gpu` renderer can then tone-map inside StreamPilot's window (`vf=libplacebo` on Dolby Vision titles only).

What it needs:

1. **An FFmpeg built with libplacebo and Vulkan** (MoltenVK). Homebrew's FFmpeg doesn't include the filter
   (`ffmpeg -filters | grep placebo` printed nothing), so the Mac build would bundle its own FFmpeg and libmpv,
   built for example with [libmpv-darwin-build](https://github.com/Predidit/libmpv-darwin-build) or taken from
   [MPVKit](https://github.com/karelrooted/MPVKit), and checked for `--enable-libplacebo --enable-vulkan`.
2. In `player.py`, instead of handing off: on `colormatrix = dolbyvision`, set the filter for that file, e.g.
   `vf=libplacebo=apply_dolbyvision=1:colorspace=bt2020nc:color_primaries=bt2020:color_trc=smpte2084`, and drop it
   for the next title.
3. Hardware decoding: the filter needs frames it can upload to Vulkan; with VideoToolbox decoding mpv may have to
   copy frames back (`hwdec=videotoolbox-copy`) for these titles. Check smoothness at 4K on Apple Silicon.

Risks: a much heavier Mac build (our own FFmpeg, libplacebo, MoltenVK, kept up to date), GPL licensing of that
build, performance at 4K, and HDR tone-mapping quality in the older renderer compared with `gpu-next`.

Worth re-checking first, as it would make all of this unnecessary: whether a newer mpv adds a Vulkan or Metal
backend to the render API (`include/mpv/render.h`, `MPV_RENDER_API_TYPE_*`), or `wid` embedding for macOS again.

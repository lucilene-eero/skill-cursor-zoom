---
name: cursor-zoom-demo
description: Record Cursorful / Screen Studio-style demo videos of a website or local web app — scripted browser actions with a visible animated cursor, click ripples, smooth auto-zoom on each click/typing area, and optional gradient background with rounded corners. Also adds auto-zoom to an existing recording given click times. Use when the user asks to record a demo, walkthrough, tutorial video, or "vídeo com zoom no cursor", or to add zoom effects to a screen recording. Local only (Playwright + system Chrome + ffmpeg); nothing is uploaded.
---

# Cursor Zoom Demo

Two scripts in `~/.claude/skills/cursor-zoom-demo/scripts/`:

1. `record.mjs`: drives Google Chrome through a list of steps and records the viewport. It draws a fake cursor and click ripples (headless recordings have no real cursor) and writes `raw.mp4` (2x Retina capture, CRF 12) + `events.json` (normalized click positions and timestamps).
2. `autozoom.py`: reads `events.json`, zooms into each click/typing area with ease-in-out, pans between nearby actions, and zooms out after. Optional `--bg` frames the video on a color or gradient with rounded corners. Exports MP4 (H.264), and GIF with `--gif`.

## Workflow

1. Work out the flow with the user: URL, what to click, and what to type. Use the chrome-devtools MCP (`take_snapshot`) or read the app's code to find stable selectors. Prefer ids, `name=`, `data-testid` and roles over brittle CSS.
2. Write `steps.json` in a work dir (default `~/Downloads/demos/<slug>/`):
   ```json
   {"steps":[
     {"action":"goto","url":"http://localhost:3000"},
     {"action":"click","selector":"text=Sign up"},
     {"action":"fill","selector":"input[name=email]","text":"demo@example.com"},
     {"action":"press","key":"Enter","hold":1500},
     {"action":"scroll","y":600},
     {"action":"focus","selector":"#pricing","ms":2000},
     {"action":"click","text":"Get started","zoom":false}
   ]}
   ```
   Actions: `goto{url}`, `click`/`hover`/`focus{selector|text}`, `fill{selector,text,delay?}`, `press{key}`, `scroll{y}`, `wait{ms}`, `waitFor{selector|text}`. Per-step `hold` (ms pause after, default 600) and `zoom:false`. Selectors are Playwright locators (CSS, `text=…`, `role=button[name="…"]`).
3. Record (run from the skill dir so `playwright-core` resolves):
   ```bash
   cd ~/.claude/skills/cursor-zoom-demo && node scripts/record.mjs <dir>/steps.json <dir> [--width 1440 --height 770] [--headed]
   ```
   If a selector fails, fix it and re-run. A full re-run is cheap.
4. Render:
   ```bash
   python3 ~/.claude/skills/cursor-zoom-demo/scripts/autozoom.py <dir>/raw.mp4 <dir>/events.json <dir>/demo.mp4 \
     [--zoom 1.8] [--bg "#1e1b4b,#7c3aed"] [--gif]
   ```
   **Cursorful look (default choice for demos):** add `--window`. It draws a macOS browser window (traffic lights, back/forward, URL pill, shadow) on a wallpaper and zooms the whole composition. The URL bar follows the navigations logged by `record.mjs`. Options: `--full-url` (host+path, default host only), `--url example.com` (fixed or for hand-written events), `--theme light`, `--bg "c0,c1"` or `--bg-image wall.jpg` (default: purple/red macOS-like gradient), `--aspect 16:9|none`. Recording at the default 1440x770 makes the window fill a 16:9 canvas nicely.

   **Cursor follow (default):** while zoomed, the camera follows the recorded cursor path with a dead zone and a spring, like Cursorful. `--deadzone 0.45` sets how far the cursor can drift before the camera moves, `--stiffness 7` sets how snappy it is (higher = snappier), and `--no-follow` switches back to jumping between click targets. Hand-written events without `mouse` samples fall back to target-to-target pans.

   Tuning: `--zoom` (depth), `--ramp` (zoom in/out duration), `--lead` / `--hold` (time before/after a click), `--merge` (gap under which zooms merge into a pan), `--pad`, `--radius`.
5. Verify before handing off. Build a contact sheet and look at it with Read:
   ```bash
   ffmpeg -v error -y -i demo.mp4 -vf "fps=1,scale=480:-1,tile=4x3" -frames:v 1 sheet.png
   ```
   Then give the user the path (`open <dir>/demo.mp4` to preview).

## Existing recordings (e.g. Cursorful / QuickTime exports)

There's no cursor log, so write `events.json` by hand with the times and positions to zoom on, then run `autozoom.py` the same way. Get width and height with `ffprobe`, and pick positions from frames extracted at the right times:
```json
{"width":1920,"height":1080,"trimStart":0,"events":[
  {"t":3.2,"type":"click","x":0.71,"y":0.12,"zoom":true},
  {"t":8.0,"type":"focus","x":0.5,"y":0.6,"zoom":true,"dur":2.0}]}
```

## Notes

- Quality: capture is CDP screencast JPEG at true 2x device pixels (needs the `--force-device-scale-factor` launch flag, because `deviceScaleFactor` alone still emits 1x frames; ~35 fps, acked immediately), assembled to 60 fps `raw.mp4`. The final render is 60 fps, 1920 wide, bt709/tv-range tagged like Cursorful exports. For fullscreen playback on Retina screens, offer `--max-width 0` (keeps the ~3500 px canvas, ~2.5x the file size). The cursor switches between arrow, hand and I-beam based on the CSS cursor under it.

- Uses the installed Google Chrome (`channel: 'chrome'`) with a fresh, logged-out profile. Pages that need a login should be recorded on localhost or a dev environment with test credentials, never with real user or production credentials.
- Recordings stay on disk. Don't upload them anywhere unless the user asks.
- ffmpeg's expression parser fails on very long expressions (~4k chars), so the follow camera is sent per frame through `sendcmd` to `crop@cam`.
- The ffmpeg in this setup is v9, which uses `-/filter_complex <file>` (`-filter_complex_script` was removed).
- Rendering is fast (~1–3 s per 10 s of 1440p video). The `--bg` mode is slower.

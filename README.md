# cursor-zoom

A Claude Code skill that records Screen Studio-style demo videos of a website or local web app. It drives Chrome through scripted steps, draws an animated cursor with click ripples, auto-zooms on each click or typing area, follows the cursor while zoomed, and can frame the result in a macOS browser window on a wallpaper.

![Demo: searching Wikipedia](docs/demo/demo.gif)

[Full-quality MP4](docs/demo/demo.mp4)

Prompt used for this recording:

> Use /cursor-zoom to record a demo of en.wikipedia.org: search for "Screencast", open the article, scroll down a bit and hover over a link in the first paragraph. Use the browser window frame and also export a GIF.

From that prompt, Claude wrote these [steps](docs/demo/steps.json), recorded the browser and rendered the zoomed video.

Everything runs locally (Playwright + system Google Chrome + ffmpeg). Nothing is uploaded.

## Install

```bash
git clone https://github.com/lucilene-eero/skill-cursor-zoom.git ~/.claude/skills/cursor-zoom
cd ~/.claude/skills/cursor-zoom && npm install
```

Requirements: Node.js, Python 3, ffmpeg, Google Chrome.

## Use

In Claude Code, run `/cursor-zoom` or ask something like "record a demo of localhost:3000 with cursor zoom".

Or run the scripts directly:

```bash
# 1. Record: writes raw.mp4 + events.json
cd ~/.claude/skills/cursor-zoom
node scripts/record.mjs docs/demo/steps.json ~/Downloads/demos/wiki

# 2. Render with auto-zoom and the browser window frame
python3 scripts/autozoom.py ~/Downloads/demos/wiki/raw.mp4 ~/Downloads/demos/wiki/events.json \
  ~/Downloads/demos/wiki/demo.mp4 --window --gif
```

`steps.json` supports `goto`, `click`, `hover`, `focus`, `fill`, `press`, `scroll`, `wait` and `waitFor`. See [SKILL.md](SKILL.md) for every action and render option (zoom depth, follow camera, backgrounds, themes, aspect ratio). It also covers adding zoom to an existing recording.

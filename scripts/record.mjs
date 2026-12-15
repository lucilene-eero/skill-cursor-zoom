#!/usr/bin/env node
// Records a scripted browser demo with a visible fake cursor + click ripples,
// and logs every cursor action with timestamps for autozoom.py.
//
// Usage: node record.mjs <steps.json> <out_dir> [--width 1440 --height 900 --headed]
//
// steps.json: { "steps": [ {"action": "goto", "url": "https://..."}, ... ] }
// Actions:
//   goto {url}                 navigate (waits for load)
//   click {selector|text}      move cursor smoothly to the element, then click
//   hover {selector|text}      move cursor to the element
//   fill {selector, text}      click the field, then type text like a human
//   press {key}                keyboard key, e.g. "Enter"
//   scroll {y}                 smooth wheel scroll by y px (negative = up)
//   wait {ms}                  pause
//   waitFor {selector|text}    wait until visible
//   focus {selector|text, ms}  zoom on an element without clicking (hold for ms)
// Optional per-step: "zoom": false (no zoom for this click), "hold": ms after the action.

import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

const args = process.argv.slice(2);
if (args.length < 2) {
  console.error('usage: node record.mjs <steps.json> <out_dir> [--width W --height H --scale 2 --headed]');
  process.exit(1);
}
const [stepsFile, outDir] = args;
const opt = (name, def) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : def;
};
const W = Number(opt('width', 1440));
const H = Number(opt('height', 770)); // 770 + 40px bar ≈ 16:9 window
const headed = args.includes('--headed');
const SCALE = Number(opt('scale', 2)); // device pixel ratio: 2 = Retina-sharp capture

const spec = JSON.parse(fs.readFileSync(stepsFile, 'utf8'));
const steps = spec.steps ?? spec;
fs.mkdirSync(outDir, { recursive: true });
const rawDir = path.join(outDir, '.raw');
fs.rmSync(rawDir, { recursive: true, force: true });

const CURSOR_JS = `
(() => {
  if (window.__czd) return; window.__czd = true;
  const install = () => {
    const c = document.createElement('div');
    c.id = '__czd_cursor';
    const SV = {
      arrow: ['<svg width="38" height="38" viewBox="0 0 24 24"><path d="M4 2 L4 19 L8.5 14.8 L11.6 21.5 L14.4 20.3 L11.4 13.7 L17.5 13.7 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>', '-4px,-2px'],
      hand: ['<svg width="38" height="38" viewBox="0 0 24 24"><path d="M9 11V4.5a1.5 1.5 0 0 1 3 0V10m0-1.5a1.5 1.5 0 0 1 3 0V10.5m0-1a1.5 1.5 0 0 1 3 0V15c0 3.3-2.4 6-5.6 6h-1.2c-1.9 0-3.4-.8-4.5-2.3L4.4 15.3a1.5 1.5 0 0 1 2.3-1.9L9 15.5V11" fill="#fff" stroke="#111" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/></svg>', '-13px,-2px'],
      text: ['<svg width="38" height="38" viewBox="0 0 24 24"><path d="M8 3.5c2 0 3.2.6 4 1.6.8-1 2-1.6 4-1.6M8 20.5c2 0 3.2-.6 4-1.6.8 1 2 1.6 4 1.6M12 5.1v13.8M10 12h4" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round"/><path d="M8 3.5c2 0 3.2.6 4 1.6.8-1 2-1.6 4-1.6M8 20.5c2 0 3.2-.6 4-1.6.8 1 2 1.6 4 1.6M12 5.1v13.8M10 12h4" fill="none" stroke="#111" stroke-width="1.6" stroke-linecap="round"/></svg>', '-19px,-19px'],
    };
    let kind = '';
    const setKind = k => { if (k === kind) return; kind = k; c.innerHTML = SV[k][0]; c.style.transform = 'translate(' + SV[k][1] + ')'; };
    const kindAt = el => {
      if (!el || el.nodeType !== 1) return 'arrow';
      const cur = getComputedStyle(el).cursor;
      if (cur === 'pointer') return 'hand';
      if (cur === 'text' || el.isContentEditable || /^(INPUT|TEXTAREA)$/.test(el.tagName) && !/^(button|submit|checkbox|radio|range|color|file)$/.test(el.type)) return 'text';
      return 'arrow';
    };
    setKind('arrow');
    Object.assign(c.style, {position:'fixed', left:'0', top:'0', zIndex:'2147483647', pointerEvents:'none',
      filter:'drop-shadow(0 2px 3px rgba(0,0,0,.35))', transition:'scale .12s'});
    document.documentElement.appendChild(c);
    const pos = JSON.parse(sessionStorage.getItem('__czd_pos') || '[-100,-100]');
    c.style.left = pos[0] + 'px'; c.style.top = pos[1] + 'px';
    addEventListener('mousemove', e => {
      c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px';
      setKind(kindAt(e.target));
      sessionStorage.setItem('__czd_pos', JSON.stringify([e.clientX, e.clientY]));
    }, true);
    addEventListener('mousedown', e => {
      c.style.scale = '0.85';
      const r = document.createElement('div');
      Object.assign(r.style, {position:'fixed', left:(e.clientX-22)+'px', top:(e.clientY-22)+'px', width:'44px', height:'44px',
        borderRadius:'50%', background:'rgba(80,140,255,.35)', border:'2px solid rgba(80,140,255,.8)',
        zIndex:'2147483646', pointerEvents:'none', transition:'transform .45s ease-out, opacity .45s ease-out', transform:'scale(.3)'});
      document.documentElement.appendChild(r);
      requestAnimationFrame(() => { r.style.transform = 'scale(1.4)'; r.style.opacity = '0'; });
      setTimeout(() => r.remove(), 600);
    }, true);
    addEventListener('mouseup', () => { c.style.scale = '1'; }, true);
  };
  if (document.documentElement) install(); else addEventListener('DOMContentLoaded', install);
})();`;

// --force-device-scale-factor makes CDP screencast emit device pixels (deviceScaleFactor alone still yields 1x frames)
const browser = await chromium.launch({ channel: 'chrome', headless: !headed, args: [`--force-device-scale-factor=${SCALE}`] });
const context = await browser.newContext({
  viewport: { width: W, height: H },
  deviceScaleFactor: SCALE,
});
await context.addInitScript(CURSOR_JS);
const page = await context.newPage();
const t0 = Date.now();
const now = () => (Date.now() - t0) / 1000;
const sleep = ms => new Promise(r => setTimeout(r, ms));

// High-quality capture: CDP screencast frames (JPEG q95 at SCALE x) instead of
// Playwright's recordVideo (1x, ~1 Mbps VP8), assembled with real timestamps.
fs.mkdirSync(rawDir, { recursive: true });
const frames = [];
const cdp = await context.newCDPSession(page);
const pendingWrites = [];
cdp.on('Page.screencastFrame', ({ data, metadata, sessionId }) => {
  cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {}); // ack first: don't throttle capture
  const file = path.join(rawDir, `f${String(frames.length).padStart(6, '0')}.jpg`);
  frames.push({ file, t: metadata.timestamp ? metadata.timestamp * 1000 - t0 : Date.now() - t0 });
  pendingWrites.push(fs.promises.writeFile(file, Buffer.from(data, 'base64')));
});
await cdp.send('Page.startScreencast', { format: 'jpeg', quality: Number(opt('jpeg', 92)), maxWidth: W * SCALE, maxHeight: H * SCALE, everyNthFrame: 1 });

const events = [];
let trimStart = null;
let mouse = { x: W / 2, y: H / 2 };
page.on('framenavigated', f => {
  if (f === page.mainFrame() && f.url() !== 'about:blank' && events.at(-1)?.url !== f.url())
    events.push({ t: +now().toFixed(3), type: 'nav', url: f.url(), x: 0.5, y: 0.5 });
});

const locate = s => (s.selector ? page.locator(s.selector) : page.getByText(s.text, { exact: s.exact ?? false })).first();

async function moveTo(x, y) {
  const dist = Math.hypot(x - mouse.x, y - mouse.y);
  const n = Math.max(12, Math.min(60, Math.round(dist / 18)));
  for (let i = 1; i <= n; i++) {
    const k = i / n, e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2; // easeInOutQuad
    const px = mouse.x + (x - mouse.x) * e, py = mouse.y + (y - mouse.y) * e;
    await page.mouse.move(px, py);
    events.push({ t: +now().toFixed(3), type: 'mouse', x: +(px / W).toFixed(4), y: +(py / H).toFixed(4) });
    await sleep(12);
  }
  mouse = { x, y };
}

async function target(s) {
  const loc = locate(s);
  await loc.waitFor({ state: 'visible', timeout: s.timeout ?? 15000 });
  await loc.scrollIntoViewIfNeeded();
  const b = await loc.boundingBox();
  return { loc, x: b.x + b.width / 2, y: b.y + b.height / 2, box: b };
}

const log = (type, x, y, extra = {}) =>
  events.push({ t: +now().toFixed(3), type, x: +(x / W).toFixed(4), y: +(y / H).toFixed(4), ...extra });

for (const [i, s] of steps.entries()) {
  console.log(`[${i + 1}/${steps.length}] ${s.action} ${s.url ?? s.selector ?? s.text ?? s.key ?? s.y ?? s.ms ?? ''}`);
  switch (s.action) {
    case 'goto':
      await page.goto(s.url, { waitUntil: 'load' });
      await sleep(400);
      if (trimStart === null) trimStart = Math.max(0, now() - 0.2);
      break;
    case 'click':
    case 'hover':
    case 'focus': {
      const t = await target(s);
      log('move_start', mouse.x, mouse.y);
      await moveTo(t.x, t.y);
      if (s.action === 'click') {
        await sleep(120);
        log('click', t.x, t.y, { zoom: s.zoom ?? true });
        await page.mouse.down(); await sleep(70); await page.mouse.up();
      } else if (s.action === 'focus') {
        log('focus', t.x, t.y, { zoom: true, dur: (s.ms ?? 1500) / 1000 });
        await sleep(s.ms ?? 1500);
      } else log('hover', t.x, t.y, { zoom: s.zoom ?? false });
      break;
    }
    case 'fill': {
      const t = await target(s);
      await moveTo(t.x, t.y);
      log('click', t.x, t.y, { zoom: s.zoom ?? true });
      await page.mouse.down(); await sleep(70); await page.mouse.up();
      const start = now();
      await page.keyboard.type(s.text, { delay: s.delay ?? 55 });
      events.push({ t: +start.toFixed(3), type: 'type', x: +(t.x / W).toFixed(4), y: +(t.y / H).toFixed(4),
        zoom: s.zoom ?? true, dur: +(now() - start).toFixed(3) });
      break;
    }
    case 'press':
      await page.keyboard.press(s.key);
      log('key', mouse.x, mouse.y, { zoom: false, key: s.key });
      break;
    case 'scroll': {
      const total = s.y ?? 600, n = 20;
      log('scroll', mouse.x, mouse.y, { zoom: false, dy: total });
      for (let k = 0; k < n; k++) { await page.mouse.wheel(0, total / n); await sleep(25); }
      break;
    }
    case 'wait':
      await sleep(s.ms ?? 1000);
      break;
    case 'waitFor':
      await locate(s).waitFor({ state: 'visible', timeout: s.timeout ?? 15000 });
      break;
    default:
      throw new Error(`unknown action: ${s.action}`);
  }
  await sleep(s.hold ?? 600);
}
await sleep(800);
const total = now();
try { await cdp.send('Page.stopScreencast'); } catch {}
await sleep(200);
await Promise.all(pendingWrites);
await context.close();
await browser.close();

if (!frames.length) throw new Error('no frames captured');
frames.sort((a, b) => a.t - b.t);
const lines = [];
for (let i = 0; i < frames.length; i++) {
  const end = i + 1 < frames.length ? frames[i + 1].t : total * 1000;
  const start = i === 0 ? 0 : frames[i].t;
  lines.push(`file '${frames[i].file}'`, `duration ${Math.max(0.001, (end - start) / 1000).toFixed(4)}`);
}
lines.push(`file '${frames.at(-1).file}'`);
const list = path.join(rawDir, 'frames.txt');
fs.writeFileSync(list, lines.join('\n'));
const rawPath = path.join(outDir, 'raw.mp4');
const ff = spawnSync('ffmpeg', ['-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', list,
  '-vf', `scale=${W * SCALE}:${H * SCALE}:flags=lanczos:in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p`,
  '-r', '60', '-fps_mode', 'cfr', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '10',
  '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'iec61966-2-1', '-color_range', 'tv', rawPath], { stdio: 'inherit' });
if (ff.status !== 0) throw new Error('ffmpeg failed assembling frames');
fs.rmSync(rawDir, { recursive: true, force: true });
const ts = trimStart ?? 0;
const meta = {
  width: W * SCALE, height: H * SCALE, trimStart: +ts.toFixed(3), duration: +(total - ts).toFixed(3),
  events: events.map(e => ({ ...e, t: +(e.t - ts).toFixed(3) }))
    .map(e => (e.type === 'nav' && e.t < 0 ? { ...e, t: 0 } : e)).filter(e => e.t >= 0),
};
fs.writeFileSync(path.join(outDir, 'events.json'), JSON.stringify(meta, null, 2));
console.log(`captured ${frames.length} frames (${(frames.length / total).toFixed(1)} fps avg)`);
console.log(`raw video: ${rawPath}\nevents:    ${path.join(outDir, 'events.json')}`);

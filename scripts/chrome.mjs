#!/usr/bin/env node
// Renders the static "macOS browser window on a wallpaper" layer as a PNG.
// The video is later overlaid at (contentX, contentY) with size (W, H).
// Usage: node chrome.mjs '<json>'
//   json: {out, CW, CH, winX, winY, W, H, barH, radius, url, bg, bgImage, theme}
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';

const o = JSON.parse(process.argv[2]);
const k = o.barH / 40; // scale every bar element relative to a 40px bar
const px = v => `${(v * k).toFixed(2)}px`;
const dark = (o.theme ?? 'dark') === 'dark';

let bgCss;
if (o.bgImage) {
  const ext = path.extname(o.bgImage).slice(1).toLowerCase().replace('jpg', 'jpeg');
  const b64 = fs.readFileSync(o.bgImage).toString('base64');
  bgCss = `url(data:image/${ext};base64,${b64}) center/cover no-repeat`;
} else if (o.bg) {
  const c = o.bg.split(',').map(s => s.trim());
  bgCss = c.length === 1 ? c[0] : `linear-gradient(135deg, ${c.join(', ')})`;
} else {
  // default: soft macOS-like wallpaper
  bgCss = `radial-gradient(ellipse at 15% 85%, #c2185b 0%, transparent 55%),
           radial-gradient(ellipse at 85% 90%, #e53935 0%, transparent 50%),
           radial-gradient(ellipse at 70% 10%, #3949ab 0%, transparent 55%),
           radial-gradient(ellipse at 20% 15%, #5e35b1 0%, transparent 60%),
           linear-gradient(160deg, #1a1446, #3b1d5e 50%, #6a1b4d)`;
}

const bar = dark
  ? { bg: '#2c2c2f', pill: '#3b3b3f', text: '#e8e8ea', icon: '#a1a1a6', border: 'rgba(255,255,255,.10)' }
  : { bg: '#ececee', pill: '#ffffff', text: '#2b2b2e', icon: '#6e6e73', border: 'rgba(0,0,0,.12)' };

const chev = d => `<svg width="${px(14)}" height="${px(14)}" viewBox="0 0 24 24" fill="none" stroke="${bar.icon}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
const html = `<!doctype html><html><head><style>
  html,body{margin:0;width:${o.CW}px;height:${o.CH}px;overflow:hidden}
  body{background:${bgCss};font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",sans-serif}
  .win{position:absolute;left:${o.winX}px;top:${o.winY}px;width:${o.W}px;height:${o.H + o.barH}px;border-radius:${o.radius}px;
       background:#000;box-shadow:0 ${px(24)} ${px(70)} rgba(0,0,0,.55),0 0 0 1px ${bar.border};overflow:hidden}
  .bar{height:${o.barH}px;background:${bar.bg};display:flex;align-items:center;padding:0 ${px(14)};box-sizing:border-box;gap:${px(8)};
       border-bottom:1px solid ${bar.border}}
  .dot{width:${px(12)};height:${px(12)};border-radius:50%}
  .nav{display:flex;gap:${px(10)};margin-left:${px(14)};margin-right:${px(10)}}
  .pill{flex:0 0 ${(o.W * 0.42).toFixed(0)}px;height:${px(26)};background:${bar.pill};border-radius:${px(8)};display:flex;align-items:center;
        padding:0 ${px(10)};box-sizing:border-box;color:${bar.text};font-size:${px(13)};gap:${px(8)}}
  .pill .u{flex:1;text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .fav{width:${px(16)};height:${px(16)};border-radius:${px(4)};background:linear-gradient(135deg,#6366f1,#8b5cf6)}
</style></head><body><div class="win"><div class="bar">
  <div class="dot" style="background:#ff5f57"></div><div class="dot" style="background:#febc2e"></div><div class="dot" style="background:#28c840"></div>
  <div class="nav">${chev('M15 18l-6-6 6-6')}${chev('M9 18l6-6-6-6')}</div>
  <div class="pill"><div class="fav"></div><div class="u">${String(o.url ?? '').replace(/[<>&]/g, '')}</div>
    <svg width="${px(13)}" height="${px(13)}" viewBox="0 0 24 24" fill="none" stroke="${bar.icon}" stroke-width="2.4" stroke-linecap="round"><path d="M21 12a9 9 0 1 1-2.6-6.4M21 4v5h-5"/></svg></div>
</div></div></body></html>`;

const browser = await chromium.launch({ channel: 'chrome' });
const page = await browser.newPage({ viewport: { width: o.CW, height: o.CH } });
await page.setContent(html);
await page.screenshot({ path: o.out });
await browser.close();

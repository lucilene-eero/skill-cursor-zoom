#!/usr/bin/env python3
"""Cursorful-style auto zoom: zooms smoothly into each click/typing area of a
recording and pans between them, then (optionally) frames the result on a
background with rounded corners. Stdlib only; needs ffmpeg on PATH.

Usage:
  autozoom.py <raw video> <events.json> <out.mp4> [options]

Options:
  --zoom 1.8         zoom factor while focused
  --ramp 0.6         seconds for zoom in / out
  --lead 0.5         start zooming this long before the click
  --hold 1.4         stay zoomed this long after the click (typing extends it)
  --merge 1.5        gap (s) under which consecutive zooms merge into one pan
  --fps 60
  --bg "#1e1b4b,#7c3aed"   one color or "c0,c1" gradient; enables framing
  --pad 0.06         padding around the frame (fraction of width) when --bg is set
  --radius 18        corner radius (px) when --bg is set
  --gif              also export a GIF next to the mp4
  --no-follow        disable cursor following while zoomed (default: follow, with
                     --deadzone 0.45 and spring --stiffness 7)
  --max-width 1920   final width (render happens at source res, then downscales; 0 = keep)
  --crf 16           x264 quality
  --window           Cursorful-style macOS browser window (traffic lights + URL bar) on a
                     wallpaper; URL follows navigations logged by record.mjs (or --url).
                     Combine with --bg "c0,c1" or --bg-image wall.jpg, --theme light, --aspect 16:9

events.json is produced by record.mjs, or written by hand:
  {"width":1440,"height":900,"trimStart":0,"duration":12.3,
   "events":[{"t":2.1,"type":"click","x":0.42,"y":0.31,"zoom":true}, ...]}
  x/y are normalized 0..1. Types with zoom: click, focus (dur), type (dur), hover (zoom:true).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))


def parse():
    p = argparse.ArgumentParser()
    p.add_argument("video")
    p.add_argument("events")
    p.add_argument("out")
    p.add_argument("--zoom", type=float, default=1.8)
    p.add_argument("--ramp", type=float, default=0.6)
    p.add_argument("--lead", type=float, default=0.5)
    p.add_argument("--hold", type=float, default=1.4)
    p.add_argument("--merge", type=float, default=1.5)
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--bg", default=None)
    p.add_argument("--pad", type=float, default=0.06)
    p.add_argument("--radius", type=int, default=18)
    p.add_argument("--gif", action="store_true")
    p.add_argument("--no-follow", dest="follow", action="store_false",
                   help="don't follow the cursor while zoomed (jump/pan between click targets only)")
    p.add_argument("--deadzone", type=float, default=0.45,
                   help="cursor may move this fraction of the half-view from centre before the camera moves")
    p.add_argument("--stiffness", type=float, default=7.0, help="camera spring frequency; higher = snappier")
    p.add_argument("--follow-hz", type=float, default=20, help="camera keyframe rate")
    p.add_argument("--max-width", type=int, default=1920, help="downscale final video to this width (0 = keep)")
    p.add_argument("--crf", type=int, default=16, help="x264 quality (lower = better/larger)")
    p.add_argument("--window", action="store_true", help="macOS browser window frame with URL bar on a wallpaper")
    p.add_argument("--url", default=None, help="URL shown in the bar (default: navigations from events.json)")
    p.add_argument("--full-url", action="store_true", help="show host+path instead of host only")
    p.add_argument("--theme", default="dark", choices=["dark", "light"])
    p.add_argument("--bg-image", default=None, help="wallpaper image for --window")
    p.add_argument("--aspect", default="16:9", help="canvas aspect for --window, or 'none'")
    return p.parse_args()


def build_keyframes(events, a):
    """Return (zoom_kf, cx_kf, cy_kf): lists of (t, value), times strictly increasing."""
    zev = [e for e in events if e.get("zoom") and e["type"] in ("click", "focus", "type", "hover")]
    zev.sort(key=lambda e: e["t"])
    # windows [start, end, x, y, t]
    wins = []
    for e in zev:
        start = max(0.0, e["t"] - a.lead)
        end = e["t"] + e.get("dur", 0) + a.hold
        if e["type"] == "type" and wins:  # typing continues the preceding click on the field
            wins[-1][1] = max(wins[-1][1], end)
            continue
        wins.append([start, end, e["x"], e["y"], e["t"]])
    # group into segments
    segs = []
    for w in wins:
        if segs and w[0] - segs[-1]["end"] < a.merge:
            segs[-1]["end"] = max(segs[-1]["end"], w[1])
            segs[-1]["pts"].append(w)
        else:
            segs.append({"start": w[0], "end": w[1], "pts": [w]})

    zk, xk, yk = [(0.0, 1.0)], [(0.0, 0.5)], [(0.0, 0.5)]
    for s in segs:
        zin = max(s["start"] - a.ramp, zk[-1][0] + 0.01)
        s["zin"] = zin
        zk += [(zin, 1.0), (s["start"], a.zoom), (s["end"], a.zoom), (s["end"] + a.ramp, 1.0)]
    zk = dedupe(zk)

    path = sorted([(e["t"], e["x"], e["y"]) for e in events if e["type"] in ("mouse", "click", "hover", "focus", "move_start")])
    if a.follow and len(path) > 2:
        xk, yk = follow_cursor(path, segs, zk, a)
        return zk, xk, yk

    # fallback (no cursor path, e.g. hand-written events): jump to each target, pan between them
    for s in segs:
        zin, first = s["zin"], s["pts"][0]
        xk += [(zin, first[2])]
        yk += [(zin, first[3])]
        for p in s["pts"][1:]:
            pan_end = p[4]
            pan_start = max(pan_end - 0.55, xk[-1][0] + 0.01)
            xk += [(pan_start, xk[-1][1]), (pan_end, p[2])]
            yk += [(pan_start, yk[-1][1]), (pan_end, p[3])]
    return dedupe(zk), dedupe(xk), dedupe(yk)


def smooth_eval(kf, t):
    """Evaluate smoothstep keyframes in Python (same curve as expr())."""
    if t <= kf[0][0]:
        return kf[0][1]
    for (t0, v0), (t1, v1) in zip(kf, kf[1:]):
        if t0 <= t < t1:
            u = (t - t0) / (t1 - t0)
            return v0 + (v1 - v0) * u * u * (3 - 2 * u)
    return kf[-1][1]


def cursor_at(path, t, i):
    """Linear interpolation of the cursor path; i is a moving index hint."""
    while i + 1 < len(path) and path[i + 1][0] <= t:
        i += 1
    if i + 1 >= len(path) or t <= path[0][0]:
        p = path[min(i, len(path) - 1)] if t > path[0][0] else path[0]
        return p[1], p[2], i
    (t0, x0, y0), (t1, x1, y1) = path[i], path[i + 1]
    u = 0 if t1 == t0 else (t - t0) / (t1 - t0)
    return x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, i


def follow_cursor(path, segs, zk, a):
    """Simulate a camera that follows the cursor while zoomed (Cursorful-style):
    dead zone around the view centre, critically damped spring, clamped to the frame.
    Returns linear keyframes sampled at --follow-hz."""
    dt = 1.0 / 120
    hz = a.follow_hz
    w = a.stiffness  # spring natural frequency (rad/s)
    cx = cy = 0.5
    vx = vy = 0.0
    xk, yk = [(0.0, 0.5, "lin")], [(0.0, 0.5, "lin")]
    t_end = (segs[-1]["end"] + a.ramp + 0.2) if segs else 0
    t, i, next_sample = 0.0, 0, 0.0
    while t <= t_end:
        z = smooth_eval(zk, t)
        mx, my, i = cursor_at(path, t, i)
        seg = next((s for s in segs if s["zin"] - 0.05 <= t <= s["end"] + a.ramp + 0.05), None)
        half = 0.5 / max(z, 1.0)
        if seg is None or z < 1.01:
            # unzoomed: centre is irrelevant, so pre-aim at the next zoom target (invisible jump)
            nxt = next((s for s in segs if s["zin"] - 0.05 > t), seg)
            tx, ty = (nxt["pts"][0][2], nxt["pts"][0][3]) if nxt else (mx, my)
            cx, cy, vx, vy = tx, ty, 0.0, 0.0
        else:
            if t < seg["start"]:
                tx, ty = seg["pts"][0][2], seg["pts"][0][3]  # zooming in: aim at the click
            else:
                dz = a.deadzone * half
                tx = cx if abs(mx - cx) <= dz else mx - dz * (1 if mx > cx else -1)
                ty = cy if abs(my - cy) <= dz else my - dz * (1 if my > cy else -1)
            ax = w * w * (tx - cx) - 2 * w * vx
            ay = w * w * (ty - cy) - 2 * w * vy
            vx += ax * dt; vy += ay * dt
            cx += vx * dt; cy += vy * dt
        cx = min(max(cx, half), 1 - half)
        cy = min(max(cy, half), 1 - half)
        if t >= next_sample:
            xk.append((t, cx, "lin")); yk.append((t, cy, "lin"))
            next_sample += 1.0 / hz
        t += dt
    return dedupe(xk), dedupe(yk)


def dedupe(kf):
    out = []
    for k in kf:
        t, v = k[0], k[1]
        if out and t <= out[-1][0]:
            t = out[-1][0] + 0.001
        out.append((round(t, 3), round(v, 4)) + tuple(k[2:]))
    return out


def expr(kf):
    """Piecewise interpolation as an ffmpeg expression in t: smoothstep, or linear
    for keyframes tagged "lin" (dense samples from the cursor-follow simulation)."""
    parts = []
    for k0, k1 in zip(kf, kf[1:]):
        (t0, v0), (t1, v1) = k0[:2], k1[:2]
        if v0 == v1:
            seg = f"{v0}"
        elif len(k0) > 2:
            seg = f"({v0}+{round(v1 - v0, 4)}*(t-{t0})/{round(t1 - t0, 3)})"
        else:
            s = f"(t-{t0})/{round(t1 - t0, 3)}"
            seg = f"({v0}+{round(v1 - v0, 4)}*({s})*({s})*(3-2*({s})))"
        parts.append(f"gte(t,{t0})*lt(t,{t1})*{seg}")
    parts.append(f"gte(t,{kf[-1][0]})*{kf[-1][1]}")
    return "+".join(parts)


def run(cmd):
    print("+ " + " ".join(cmd[:6]) + (" ..." if len(cmd) > 6 else ""), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stderr[-3000:])
        sys.exit(r.returncode)


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def even(v):
    v = int(round(v))
    return v + (v % 2)


def lin_eval(kf, t, hint=[0]):
    i = hint[0] if hint[0] < len(kf) and kf[hint[0]][0] <= t else 0
    while i + 1 < len(kf) and kf[i + 1][0] <= t:
        i += 1
    hint[0] = i
    if i + 1 >= len(kf):
        return kf[-1][1]
    (t0, v0), (t1, v1) = kf[i][:2], kf[i + 1][:2]
    return v0 + (v1 - v0) * (t - t0) / (t1 - t0)


def zoom_filters(OW, OH, zk, xk, yk, fps, tmp):
    """Per-frame upscale by Z, then crop an OWxOH window centred on (X,Y), clamped.
    Sparse keyframes become ffmpeg expressions. Dense cursor-follow keyframes are too long
    for ffmpeg's expression parser, so they're sent per frame to crop via sendcmd."""
    Z = expr(zk)
    scale = f"scale=w='2*trunc({OW}*({Z})/2)':h='2*trunc({OH}*({Z})/2)':eval=frame:flags=bicubic"
    if not (len(xk[0]) > 2):
        X, Y = expr(xk), expr(yk)
        return (f"{scale},crop=w={OW}:h={OH}:x='clip(({X})*iw-{OW}/2,0,iw-{OW})'"
                f":y='clip(({Y})*ih-{OH}/2,0,ih-{OH})',setsar=1")
    cmd = os.path.join(tmp, "camera.cmd")
    t_last = max(xk[-1][0], zk[-1][0]) + 0.2
    hx, hy = [0], [0]
    with open(cmd, "w") as f:
        for k in range(int(t_last * fps) + 2):
            t = k / fps
            z = smooth_eval(zk, t)
            iw, ih = 2 * int(OW * z / 2), 2 * int(OH * z / 2)
            x = min(max(lin_eval(xk, t, hx) * iw - OW / 2, 0), iw - OW)
            y = min(max(lin_eval(yk, t, hy) * ih - OH / 2, 0), ih - OH)
            f.write(f"{max(0.0, t - 0.002):.4f} crop@cam x {x:.1f}, crop@cam y {y:.1f};\n")
    return f"sendcmd=f={cmd},{scale},crop@cam=w={OW}:h={OH}:x=0:y=0,setsar=1"


def corner_mask(path, W, H, R, top=True):
    c = [f"(lt(X,{R})*gt(Y,H-{R})*gt(hypot({R}-X,Y-(H-{R})),{R}))",
         f"(gt(X,W-{R})*gt(Y,H-{R})*gt(hypot(X-(W-{R}),Y-(H-{R})),{R}))"]
    if top:
        c += [f"(lt(X,{R})*lt(Y,{R})*gt(hypot({R}-X,{R}-Y),{R}))",
              f"(gt(X,W-{R})*lt(Y,{R})*gt(hypot(X-(W-{R}),{R}-Y),{R}))"]
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=black:s={W}x{H}",
         "-vf", f"format=gray,geq=lum='255*not({'+'.join(c)})'", "-frames:v", "1", path])


def display_url(u, full):
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    p = urlparse(u)
    host = p.netloc
    return host + (p.path.rstrip("/") if full else "")


def window_mode(a, meta, W, H, tmp, inputs, duration):
    k = W / 1440
    barH = even(40 * k)
    R = even(12 * k)
    WH = H + barH
    pad = even(max(W, WH) * a.pad)
    CW, CH = W + 2 * pad, WH + 2 * pad
    if a.aspect and a.aspect != "none":
        aw, ah = (float(v) for v in a.aspect.split(":"))
        ar = aw / ah
        if CW / CH < ar:
            CW = even(CH * ar)
        else:
            CH = even(CW / ar)
    winX, winY = (CW - W) // 2, (CH - WH) // 2
    cX, cY = winX, winY + barH

    # URL timeline
    if a.url:
        navs = [(0.0, a.url)]
    else:
        navs = [(max(0.0, e["t"]), e["url"]) for e in meta.get("events", []) if e["type"] == "nav"] or [(0.0, "")]
    timeline = []
    for t, u in navs:
        d = display_url(u, a.full_url)
        if not timeline or timeline[-1][1] != d:
            timeline.append((round(t, 3), d))
    timeline[0] = (0.0, timeline[0][1])

    bases = []
    for i, (t, d) in enumerate(timeline):
        out = os.path.join(tmp, f"base{i}.png")
        cfg = dict(out=out, CW=CW, CH=CH, winX=winX, winY=winY, W=W, H=H, barH=barH, radius=R, url=d,
                   bg=a.bg, bgImage=os.path.abspath(a.bg_image) if a.bg_image else None, theme=a.theme)
        run(["node", os.path.join(HERE, "chrome.mjs"), json.dumps(cfg)])
        bases.append(out)
    mask = os.path.join(tmp, "mask.png")
    corner_mask(mask, W, H, R, top=False)

    # map event coordinates from video space to canvas space, then build zoom
    evs = []
    for e in meta.get("events", []):
        e = dict(e)
        e["x"] = (cX + e["x"] * W) / CW
        e["y"] = (cY + e["y"] * H) / CH
        evs.append(e)
    zk, xk, yk = build_keyframes(evs, a)
    zoom = zoom_filters(CW, CH, zk, xk, yk, a.fps, tmp)

    extra = ["-framerate", str(a.fps), "-loop", "1", "-i", mask]
    for b in bases:
        extra += ["-framerate", str(a.fps), "-loop", "1", "-i", b]
    g = [f"[0:v]fps={a.fps},setpts=PTS-STARTPTS,scale={W}:{H},format=rgba[v0]",
         "[1:v]format=gray[m]", "[v0][m]alphamerge=shortest=1[vr]", "[2:v]format=rgba[b0]"]
    for i in range(1, len(bases)):
        g.append(f"[b{i-1}][{i+2}:v]overlay=0:0:enable='gte(t,{timeline[i][0]})'[b{i}]")
    last = f"b{len(bases)-1}"
    g.append(f"[{last}][vr]overlay={cX}:{cY}:shortest=1:eof_action=endall,{zoom},format=yuv420p[v]")
    print(f"canvas {CW}x{CH}, urls: {[d for _, d in timeline]}")
    return ";".join(g), extra


def main():
    a = parse()
    meta = json.load(open(a.events))
    W, H = meta["width"], meta["height"]
    W, H = W - W % 2, H - H % 2
    zk, xk, yk = build_keyframes(meta.get("events", []), a)

    tmp = tempfile.mkdtemp(prefix="autozoom_")
    script = os.path.join(tmp, "graph.txt")
    zoom_chain = f"fps={a.fps},setpts=PTS-STARTPTS," + zoom_filters(W, H, zk, xk, yk, a.fps, tmp)
    inputs = ["-ss", str(meta.get("trimStart", 0)), "-i", a.video]
    if "duration" in meta:
        inputs = ["-ss", str(meta.get("trimStart", 0)), "-t", str(meta["duration"]), "-i", a.video]

    duration = meta.get("duration") or (probe_duration(a.video) - meta.get("trimStart", 0))
    meta["duration"] = round(duration, 3)
    inputs = ["-ss", str(meta.get("trimStart", 0)), "-t", str(meta["duration"]), "-i", a.video]

    if a.window:
        graph, extra_inputs = window_mode(a, meta, W, H, tmp, inputs, duration)
    elif not a.bg:
        graph = f"[0:v]{zoom_chain},format=yuv420p[v]"
        extra_inputs = []
    else:
        pad = int(W * a.pad) // 2 * 2
        CW, CH = W + 2 * pad, H + 2 * pad
        R = a.radius
        mask = os.path.join(tmp, "mask.png")
        corner = (
            f"(lt(X,{R})*lt(Y,{R})*gt(hypot({R}-X,{R}-Y),{R}))+"
            f"(gt(X,W-{R})*lt(Y,{R})*gt(hypot(X-(W-{R}),{R}-Y),{R}))+"
            f"(lt(X,{R})*gt(Y,H-{R})*gt(hypot({R}-X,Y-(H-{R})),{R}))+"
            f"(gt(X,W-{R})*gt(Y,H-{R})*gt(hypot(X-(W-{R}),Y-(H-{R})),{R}))"
        )
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=black:s={W}x{H}",
             "-vf", f"format=gray,geq=lum='255*not({corner})'", "-frames:v", "1", mask])
        cols = [c.strip() for c in a.bg.split(",")]
        bgfile = os.path.join(tmp, "bg.png")
        if len(cols) == 1:
            src = f"color=c={cols[0]}:s={CW}x{CH}"
        else:
            src = f"gradients=s={CW}x{CH}:c0={cols[0]}:c1={cols[1]}:x0=0:y0=0:x1={CW}:y1={CH}:n=2:speed=0"
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", src, "-frames:v", "1", bgfile])
        extra_inputs = ["-framerate", str(a.fps), "-loop", "1", "-i", mask, "-framerate", str(a.fps), "-loop", "1", "-i", bgfile]
        graph = (
            f"[0:v]{zoom_chain},format=rgba[z];"
            f"[1:v]format=gray[m];[z][m]alphamerge=shortest=1[r];"
            f"[2:v]format=rgba[b];[b][r]overlay={pad}:{pad}:shortest=1:eof_action=endall,format=yuv420p[v]"
        )
    size = f"'min(iw,{a.max_width})':-2" if a.max_width else "iw:ih"
    graph = graph.replace("format=yuv420p[v]",
                          f"scale={size}:flags=lanczos:out_range=tv:out_color_matrix=bt709,format=yuv420p[v]")
    with open(script, "w") as f:
        f.write(graph)

    run(["ffmpeg", "-y", "-v", "error", *inputs, *extra_inputs, "-/filter_complex", script,
         "-map", "[v]", "-t", str(meta["duration"]), "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "iec61966-2-1", "-color_range", "tv", "-movflags", "+faststart",
         "-an", a.out])
    print(f"video: {a.out}")
    if a.gif:
        gif = os.path.splitext(a.out)[0] + ".gif"
        run(["ffmpeg", "-y", "-v", "error", "-i", a.out, "-vf",
             "fps=15,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse", gif])
        print(f"gif:   {gif}")


if __name__ == "__main__":
    main()

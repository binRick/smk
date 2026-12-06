#!/usr/bin/env python3
"""Compose a verified native replay with its actual model explanations. Run on mini."""

import argparse
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
BG = "#0a1320"
WHITE = "#f2f6fc"
MUTED = "#9fb2c8"
AMBER = "#ffd06a"
CYAN = "#73e3f1"


def font(n):
    return ImageFont.truetype(FONT, n)


def words(d, s, x, y, width, size, color=WHITE, max_lines=8):
    f = font(size)
    lines = []
    line = ""
    for word in str(s).split():
        nxt = (line + " " + word).strip()
        if d.textlength(nxt, font=f) > width and line:
            lines.append(line)
            line = word
        else:
            line = nxt
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,") + "…"
    for line in lines:
        d.text((x, y), line, font=f, fill=color)
        y += size + 8
    return y


def clock(cs):
    return f"{cs // 6000:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def panel(d, p, k, x, color):
    name = "ASTRA" if "astra" in p["model"] else "SOL"
    words(d, name, x, 190, 350, 61, color)
    words(d, f"{p['driver_label']} / {p['side']}", x, 267, 350, 32, p["color"])
    c = p.get("current") or {}
    stats = p["stats"]
    words(d, "MODEL’S RECORDED CHOICE", x, 345, 350, 21, MUTED)
    words(
        d,
        c.get("say") or "Waiting for the first decision.",
        x,
        385,
        350,
        29,
        max_lines=6,
    )
    words(d, f"Decision {c.get('decision', '—')}", x, 626, 350, 25, MUTED)
    seconds = c.get("seconds")
    words(
        d,
        f"Thought: {seconds:.2f} seconds" if seconds is not None else "Thought: —",
        x,
        665,
        350,
        26,
    )
    if k.get("balloons") is not None:
        line = f"BALLOONS  {k['balloons']} / 3"
    else:
        line = f"LAP {k.get('lap', '—')} / 5   PLACE {k.get('place', '—')} / 2"
    words(d, line, x, 729, 350, 26, color)
    words(d, "NEXT 12 GAME FRAMES", x, 797, 350, 22, MUTED)
    short = {
        "accel": "B",
        "brake": "Y",
        "left": "L",
        "right": "R",
        "hop": "H",
        "item": "A",
        "up": "U",
        "down": "D",
    }
    for i, held in enumerate(p.get("plan", [])[:12]):
        xx = x + (i % 6) * 58
        yy = 835 + (i // 6) * 53
        d.rounded_rectangle(
            (xx, yy, xx + 52, yy + 45),
            7,
            fill="#233247" if held else "#111d2d",
            outline="#40526b",
        )
        label = "".join(short.get(b, "?") for b in held) or "–"
        f = font(19 if len(label) <= 3 else 15)
        tw = d.textlength(label, font=f)
        d.text((xx + 26 - tw / 2, yy + 10), label, font=f, fill=color)
    words(d, f"Late {stats['late']}  Broken {stats['broken']}", x, 974, 350, 23, MUTED)


def overlay(state, path, label):
    im = Image.new("RGBA", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle((448, 112, 1471, 1007), fill=(0, 0, 0, 0))
    d.rectangle((0, 0, 960, 9), fill=AMBER)
    d.rectangle((960, 0, 1920, 9), fill=CYAN)
    words(d, "ASTRA vs SOL", 40, 30, 490, 49)
    words(d, label, 565, 39, 925, 31, MUTED)
    words(d, clock(state["header"]["race_time_cs"]), 1604, 31, 290, 45, AMBER)
    left, right = state["panels"]["left"], state["panels"]["right"]
    panel(d, left, state["karts"][left["side"]], 40, AMBER)
    panel(d, right, state["karts"][right["side"]], 1530, CYAN)
    words(d, "MARIO / P1 • TOP VIEW", 470, 79, 600, 23, "#ff928a")
    words(d, "LUIGI / P2 • BOTTOM VIEW", 1070, 79, 600, 23, "#80e29b")
    words(
        d,
        "NORMAL GAME SPEED • MODEL THINKING WAITS REMOVED",
        448,
        1028,
        1060,
        22,
        MUTED,
    )
    im.save(path)


def render(folder, label):
    folder = Path(folder).resolve()
    m = json.loads((folder / "timeline.json").read_text())
    assert m["verified"]
    O = folder / "overlays"
    O.mkdir(exist_ok=True)
    entries = []
    for i, t in enumerate(m["timeline"]):
        duration = (
            m["timeline"][i + 1]["at"] if i + 1 < len(m["timeline"]) else m["duration"]
        ) - t["at"]
        if duration <= 0:
            continue
        path = O / f"{i:05}.png"
        overlay(t["state"], path, label)
        entries.append((path, duration))
    concat = folder / "overlays.txt"
    concat.write_text(
        "".join(f"file '{p}'\nduration {duration:.9f}\n" for p, duration in entries)
        + f"file '{entries[-1][0]}'\n"
    )
    filters = "[0:v]fps=30,scale=1024:896:flags=neighbor,pad=1920:1080:448:112:color=0x0a1320[g];[g][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(folder / "game.mp4"),
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat),
            "-filter_complex",
            filters,
            "-map",
            "[v]",
            "-map",
            "0:a",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "19",
            "-c:a",
            "copy",
            "-t",
            str(m["duration"]),
            "-movflags",
            "+faststart",
            str(folder / "broadcast.mp4"),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-ss",
            str(min(8, m["duration"] / 2)),
            "-i",
            str(folder / "broadcast.mp4"),
            "-frames:v",
            "1",
            str(folder / "preview.png"),
        ],
        check=True,
    )
    print("RENDERED", folder / "broadcast.mp4", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--label", required=True)
    a = p.parse_args()
    render(a.folder, a.label)

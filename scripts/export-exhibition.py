#!/usr/bin/env python3
"""Replay-verify a tape and export its native game video, audio and broadcast timeline.

The emulator stays on this Mac; video encoding/muxing happens on mini. No ROM or core is sent.
Run with PYTHONPATH=. uv run python scripts/export-exhibition.py LEG --config CONFIG --out ABS_FOLDER
"""

import argparse
import json
import shlex
import subprocess
import wave
from pathlib import Path

from referee.config import load_config
from referee.emulator import Emulator
from referee.tape import TapeReader
from replay.rerun import rerun


def export(leg, config, out, host="mini"):
    cfg = load_config(Path(config))
    leg = Path(leg).resolve()
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    reader = TapeReader(leg)
    emu = Emulator(cfg)
    game = out / "game-silent.mp4"

    def remote(command):
        subprocess.run(["ssh", host, command], check=True)

    remote("mkdir -p " + shlex.quote(str(out)))
    cmd = [
        "/opt/homebrew/bin/ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{emu.width}x{emu.height}",
        "-framerate",
        repr(emu.fps),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p",
        str(game),
    ]
    proc = subprocess.Popen(["ssh", host, shlex.join(cmd)], stdin=subprocess.PIPE)
    timeline = []
    last = None
    frames = 0
    wav = out / "game.wav"
    try:
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(round(emu.sample_rate))
            for f in rerun(leg, cfg, emu):
                key = (
                    f.state["tape"]["decision"],
                    f.state["tape"]["frame_index"] is None,
                )
                if key != last:
                    timeline.append({"at": frames / emu.fps, "state": f.state})
                    last = key
                proc.stdin.write(emu.frame_rgb())
                w.writeframes(f.audio)
                frames += 1
        proc.stdin.close()
        if proc.wait() != 0 or not frames:
            raise RuntimeError("encoder produced no complete video")
        subprocess.run(
            ["rsync", "-a", str(wav), host + ":" + str(out) + "/"], check=True
        )
        final = out / "game.mp4"
        cmd = [
            "/opt/homebrew/bin/ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(game),
            "-i",
            str(wav),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            str(final),
        ]
        remote(shlex.join(cmd))
        manifest = {
            "verified": True,
            "frames": frames,
            "fps": emu.fps,
            "duration": frames / emu.fps,
            "width": emu.width,
            "height": emu.height,
            "meta": reader.meta,
            "result": reader.result(),
            "timeline": timeline,
        }
        (out / "timeline.json").write_text(json.dumps(manifest))
        subprocess.run(
            ["rsync", "-a", str(out / "timeline.json"), host + ":" + str(out) + "/"],
            check=True,
        )
        subprocess.run(
            ["rsync", "-a", host + ":" + str(final), str(out) + "/"], check=True
        )
        print(
            json.dumps(
                {
                    "verified": True,
                    "frames": frames,
                    "duration": frames / emu.fps,
                    "video": str(final),
                }
            ),
            flush=True,
        )
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        emu.close()


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("leg", type=Path)
    a.add_argument("--config", required=True, type=Path)
    a.add_argument("--out", required=True, type=Path)
    a.add_argument("--encoder-host", default="mini")
    v = a.parse_args()
    export(v.leg, v.config, v.out, v.encoder_host)

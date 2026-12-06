"""python -m analysis on a synthetic leg tape (and a real dummy one with the ROM)."""
import json
import os
import subprocess
import sys

import pytest

from analysis.charts import course_points
from referee.config import load_config
from referee.facts import KART_FIELDS, TELEMETRY_FIELDS
from referee.tape import TapeWriter

ROOT = load_config().root


def cli(*args, env=None):
    return subprocess.run([sys.executable, "-m", "analysis", *args], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **(env or {})})


def make_leg(leg_dir, course="mario_circuit_1", mode="race", frames=48):
    meta = {"mode": mode, "course": course, "leg_id": leg_dir.name, "telemetry_fields": list(TELEMETRY_FIELDS)}
    w = TapeWriter(leg_dir, meta, start_state=b"S")
    rows = []
    for f in range(frames):
        d = {"frame": f, "race_time_cs": f * 2}
        for i, s in enumerate(("p1", "p2")):
            kart = {"x": 100 * f + i * 7, "y": (f * 13) % 50 + i, "heading": 0, "speed": 20 + f % 5 + i, "lap": 1 + f // 24,
                    "place": 1 + (f // 12 + i) % 2, "coins": 0, "item": None, "balloons": 3 - f // 20 if mode == "battle" else None,
                    "state": "driving", "finished": False}
            d.update({f"{s}_{k}": kart[k] for k in KART_FIELDS})
        rows.append([d[k] for k in TELEMETRY_FIELDS])
    w.append_telemetry(rows)
    for n in range(1, frames // 12 + 1):
        ans = {s: {"status": "late" if s == "P2" and n == 1 else "ok", "seconds": 1.0 + n, "say": ""} for s in ("P1", "P2")}
        w.append({"type": "decision", "decision": n, "frame_start": (n - 1) * 12, "answers": ans,
                  "frame_hashes": ["h"] * 12})
    return leg_dir


@pytest.mark.parametrize("mode,chart", [("race", "place.png"), ("battle", "balloons.png")])
def test_leg_writes_analysis_and_charts(tmp_path, mode, chart):
    course = "mario_circuit_1" if mode == "race" else "battle_course_1"
    leg = make_leg(tmp_path / "ep1" / "ep1-leg1", course, mode)
    make_leg(tmp_path / "ep2" / "ep2-leg1", course, mode)  # another leg on the course: course shape
    p = cli(str(leg))
    assert p.returncode == 0, p.stderr
    a = json.loads((leg / "analysis" / "analysis.json").read_text())
    assert a["laps"]["P1"] == [48] and a["think_s"]["P2"]["late"] == 1
    assert a["top_speed"]["P1"] == 24 and a["place_timeline"][0] == [0, 1, 2]
    for name in ("lines.png", "speed.png", chart, "think.png"):
        png = leg / "analysis" / name
        assert png.read_bytes()[:4] == b"\x89PNG" and png.stat().st_size > 1000


def test_course_points_finds_every_leg_recursively(tmp_path):
    make_leg(tmp_path / "a" / "x" / "leg1", frames=12)
    make_leg(tmp_path / "b" / "leg2", frames=24)
    make_leg(tmp_path / "c" / "leg3", course="donut_plains_1", frames=12)
    assert len(course_points(tmp_path, "mario_circuit_1")) == (12 + 24) * 2
    assert course_points(tmp_path, "ghost_valley_1") == []


def test_episode_and_series_roll_up_per_entrant(tmp_path):
    for no in (1, 2):
        ep = tmp_path / f"ep{no}"
        legs = []
        for n, (p1, p2) in enumerate((("claude", "chatgpt"), ("chatgpt", "claude")), 1):
            make_leg(ep / f"ep{no}-leg{n}")
            legs.append({"leg_id": f"ep{no}-leg{n}", "leg_no": n, "P1": p1, "P2": p2})
        (ep / "episode.json").write_text(json.dumps({"legs": legs}))
    p = cli("--episode", str(tmp_path / "ep1"))
    assert p.returncode == 0, p.stderr
    ep1 = json.loads((tmp_path / "ep1" / "analysis" / "episode.json").read_text())
    assert ep1["claude"]["legs"] == 2 and ep1["claude"]["late"] == 1 and ep1["chatgpt"]["late"] == 1
    assert cli("--series", str(tmp_path)).returncode == 0
    series = json.loads((tmp_path / "analysis" / "series.json").read_text())
    assert series["claude"]["legs"] == 4 and series["claude"]["late"] == 2


def test_usage_error():
    assert cli().returncode == 2


@pytest.mark.rom
def test_dummy_leg_tape(tmp_path):
    cfg = load_config()
    toml = (cfg.root / "smk.toml").read_text()
    toml = (toml.replace('"cores/snes9x_libretro.dylib"', f'"{cfg.core_path}"')
            .replace('states = "states"', f'states = "{cfg.states_dir}"')
            .replace('start_states = "states"', f'start_states = "{cfg.states_dir}"')
            .replace('tapes = "tapes"', f'tapes = "{tmp_path / "tapes"}"')
            .replace('renders = "renders"', f'renders = "{tmp_path / "renders"}"')
            .replace("race_cap_frames = 28800", "race_cap_frames = 600"))
    (tmp_path / "smk.toml").write_text(toml)
    out = tmp_path / "practice"
    p = subprocess.run([sys.executable, "-m", "referee", "practice", "--p1", "dummy:cruise", "--p2", "dummy:random:3",
                        "--mode", "race", "--course", "mario_circuit_1", "--out", str(out)], cwd=cfg.root,
                       capture_output=True, text=True,
                       env={**os.environ, "SMK_CONFIG": str(tmp_path / "smk.toml"), "PYTHONPATH": str(cfg.root)})
    assert p.returncode == 0, p.stderr
    leg = out / "practice-leg1"
    assert cli(str(leg)).returncode == 0
    assert (leg / "analysis" / "analysis.json").exists() and (leg / "analysis" / "lines.png").stat().st_size > 1000

"""End to end with dummy players: practice leg -> tape -> replay verify -> video clip -> analysis, race and battle."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from referee.config import load_config

pytestmark = [pytest.mark.rom, pytest.mark.video]

TIMEOUT_S = 900  # a short leg plus a short render take about a minute; a hang fails instead of stalling the suite
SHORT_CAP = 900  # game frames of race time: the smoke legs stop at about 15 s of race instead of 8 or 3 minutes
# P1 pops all three of P2's balloons on Battle Course 1 (P2 idle): found by a search with save states, checked frame by
# frame through to the end of the battle. Played from the start state, one decision block of 12 frames at a time.
THREE_POPS = Path(__file__).parent / "data" / "battle_course_1_three_pops.script"


def _config(tmp_path: Path, short: bool) -> Path:
    """smk.toml (with short race and battle caps when short), its relative paths made absolute (the copy lives in
    tmp_path)."""
    cfg = load_config()
    toml = ((cfg.root / "smk.toml").read_text()
            .replace('"cores/snes9x_libretro.dylib"', f'"{cfg.core_path}"')
            .replace('states = "states"', f'states = "{cfg.states_dir}"')
            .replace('start_states = "states"', f'start_states = "{cfg.states_dir}"')
            .replace('tapes = "tapes"', f'tapes = "{tmp_path / "tapes"}"')
            .replace('renders = "renders"', f'renders = "{tmp_path / "renders"}"')
            )
    if short:
        toml = (toml.replace("race_cap_frames = 28800", f"race_cap_frames = {SHORT_CAP}")
                .replace("battle_cap_frames = 10800", f"battle_cap_frames = {SHORT_CAP}"))
        assert toml.count(f"_cap_frames = {SHORT_CAP}") == 2
    path = tmp_path / "smk.toml"
    path.write_text(toml)
    return path


def _run(module: str, *args, config: Path):
    cfg = load_config()
    return subprocess.run([sys.executable, "-m", module, *map(str, args)], cwd=cfg.root, capture_output=True, text=True,
                          timeout=TIMEOUT_S,
                          env={**os.environ, "SMK_CONFIG": str(config), "PYTHONPATH": str(cfg.root)})


def _has_audio(path: Path) -> bool:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return any(s["codec_type"] == "audio" for s in json.loads(out)["streams"])


def _leg(tmp_path: Path, p1: str, p2: str, mode: str, course: str, short: bool = True) -> tuple[Path, dict]:
    """Play one practice leg, verify its tape, render a clip and analyse it; (leg folder, result)."""
    config = _config(tmp_path, short)
    p = _run("referee", "practice", "--p1", p1, "--p2", p2, "--mode", mode, "--course", course,
             "--out", tmp_path / "ep", config=config)
    assert p.returncode == 0, p.stdout + p.stderr
    leg = tmp_path / "ep" / "practice-leg1"
    result = json.loads((leg / "result.json").read_text())
    assert result["status"] == "complete"
    v = _run("replay", "verify", leg, config=config)
    assert v.returncode == 0 and v.stdout.startswith("OK"), v.stdout + v.stderr
    clip = tmp_path / "clip.mp4"
    # a short clip keeps the test quick; the whole leg renders the same way
    rr = _run("replay", "render", leg, "--out", clip, "--from", 1, "--to", 20, config=config)
    assert rr.returncode == 0, rr.stdout + rr.stderr
    assert clip.exists() and _has_audio(clip)
    a = _run("analysis", leg, config=config)
    assert a.returncode == 0, a.stdout + a.stderr
    assert any((leg / "analysis").glob("*.png")) and any((leg / "analysis").glob("*.json"))
    return leg, result


def test_race_leg(tmp_path):
    _, r = _leg(tmp_path, "dummy:cruise", "dummy:random:7", "race", "mario_circuit_1")
    assert r["end"] == "race_cap" and r["winner"] in ("P1", "P2", None)


def test_battle_leg(tmp_path):
    _, r = _leg(tmp_path, "dummy:random:1", "dummy:random:2", "battle", "battle_course_1")
    assert r["end"] == "battle_cap" and r["balloons"]["P1"] in (1, 2, 3) and r["balloons"]["P2"] in (1, 2, 3)


def test_battle_leg_to_the_last_balloon(tmp_path):
    """The balloon count is derived (a popped flag plus a counter that reads 1 before the first pop): through the
    referee, P2's balloons go 3, 2, 1, 0 and the battle ends there with P1 the winner."""
    leg, r = _leg(tmp_path, f"dummy:script:{THREE_POPS}:P1", "dummy:idle", "battle", "battle_course_1",
                  short=False)  # the real 3-minute cap: the battle is over after 2719 frames
    assert r["end"] == "battle_over" and r["winner"] == "P1" and r["balloons"] == {"P1": 3, "P2": 0}
    seen = []
    for line in (leg / "records.jsonl").read_text().splitlines():
        rec = json.loads(line)
        if rec["type"] == "decision":
            b = (rec["facts"]["p1"]["balloons"], rec["facts"]["p2"]["balloons"])
            if not seen or seen[-1] != b:
                seen.append(b)
    assert seen == [(3, 3), (3, 2), (3, 1)]  # the last pop ends the leg on the frame it happens

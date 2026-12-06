import json
import os
import shutil
import subprocess
import sys

import pytest

from referee.config import load_config
from referee.tape import TapeReader, shots_dir
from replay.rerun import ReplayMismatch, rerun, verify

pytestmark = pytest.mark.rom


def make_leg(tmp_path_factory, name: str, mode: str, course: str, cap_frames: int):
    """A short leg of two random dummies on the real game, made with the CLI and a copy of smk.toml with small caps."""
    cfg = load_config()
    tmp = tmp_path_factory.mktemp(name)
    toml = (cfg.root / "smk.toml").read_text()
    toml = (toml.replace('"cores/snes9x_libretro.dylib"', f'"{cfg.core_path}"')  # relative paths made absolute
            .replace('states = "states"', f'states = "{cfg.states_dir}"')
            .replace('start_states = "states"', f'start_states = "{cfg.states_dir}"')
            .replace('tapes = "tapes"', f'tapes = "{tmp / "tapes"}"')
            .replace('renders = "renders"', f'renders = "{tmp / "renders"}"')
            .replace("race_cap_frames = 28800", f"race_cap_frames = {cap_frames}")
            .replace("battle_cap_frames = 10800", f"battle_cap_frames = {cap_frames}"))
    (tmp / "smk.toml").write_text(toml)
    out = tmp / "practice"
    p = subprocess.run([sys.executable, "-m", "referee", "practice", "--p1", "dummy:random:1", "--p2", "dummy:random:2",
                        "--mode", mode, "--course", course, "--out", str(out)], cwd=cfg.root, capture_output=True,
                       text=True, env={**os.environ, "SMK_CONFIG": str(tmp / "smk.toml"), "PYTHONPATH": str(cfg.root)})
    assert p.returncode == 0, p.stderr
    return out / "practice-leg1"


@pytest.fixture(scope="module")
def race_leg(tmp_path_factory):
    return make_leg(tmp_path_factory, "race", "race", "mario_circuit_1", 300)


@pytest.fixture(scope="module")
def battle_leg(tmp_path_factory):
    return make_leg(tmp_path_factory, "battle", "battle", "battle_course_1", 300)


@pytest.fixture(scope="module")
def mid_decision_leg(tmp_path_factory):
    return make_leg(tmp_path_factory, "mid", "race", "mario_circuit_1", 305)


def _decisions(leg_dir) -> list[dict]:
    return [r for r in TapeReader(leg_dir).effective_records() if r["type"] == "decision"]


def _tape_frames(leg_dir) -> int:
    return sum(len(r["frame_hashes"]) for r in TapeReader(leg_dir).effective_records() if "frame_hashes" in r)


def _check_verify(leg, cfg, emu, end):
    assert TapeReader(leg).result()["end"] == end
    if shots_dir(leg).is_dir():
        shutil.rmtree(shots_dir(leg))  # the players' copies are not part of the tape
    rep = verify(leg, cfg, emu)
    assert rep.ok and rep.mismatch is None and rep.decisions == len(_decisions(leg)) > 5
    assert rep.frames == _tape_frames(leg) == len(TapeReader(leg).telemetry())


def test_verify_race_leg(emu, cfg, race_leg):
    _check_verify(race_leg, cfg, emu, "race_cap")


def test_verify_battle_leg(emu, cfg, battle_leg):
    _check_verify(battle_leg, cfg, emu, "battle_cap")


def test_verify_leg_ending_mid_decision(emu, cfg, mid_decision_leg):
    last = _decisions(mid_decision_leg)[-1]
    assert len(last["frame_hashes"]) < cfg.frames_per_decision  # the leg ended inside its last decision
    rep = verify(mid_decision_leg, cfg, emu)
    assert rep.ok and rep.decisions == len(_decisions(mid_decision_leg))


def test_verify_detects_telemetry_mismatch(emu, cfg, race_leg, tmp_path):
    bad = tmp_path / "bad"
    shutil.copytree(race_leg, bad)
    path = bad / "telemetry.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    k = len(rows) // 2
    rows[k][2] += 1  # one value of one frame's row: the emulator still plays the same frames
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    rep = verify(bad, cfg, emu)
    assert not rep.ok and isinstance(rep.mismatch, ReplayMismatch)
    assert rep.mismatch.frame_n == rows[k][0] and "telemetry" in str(rep.mismatch) and rep.frames == k


def test_verify_detects_tampered_buttons(emu, cfg, race_leg, tmp_path):
    bad = tmp_path / "tampered"
    shutil.copytree(race_leg, bad)
    path = bad / "records.jsonl"
    recs = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    target = _decisions(bad)[5]
    rec = next(r for r in recs if r["type"] == "decision" and r["decision"] == target["decision"])
    rec["applied"]["P1"] = [["left", "accel"] for _ in rec["applied"]["P1"]]
    path.write_text("".join(json.dumps(r) + "\n" for r in recs))
    rep = verify(bad, cfg, emu)
    assert not rep.ok and rep.mismatch.frame_n > target["frame_start"]


def test_replay_states_match_the_live_screen_shape(emu, cfg, battle_leg):
    frames = list(rerun(battle_leg, cfg, emu))
    s = frames[-1].state
    meta = TapeReader(battle_leg).meta
    assert s["mode"] == "replay" and s["tape"]["decisions_total"] == len(_decisions(battle_leg))
    assert s["course"]["id"] == "battle_course_1" and s["header"]["label"] == meta["header_label"]
    assert s["karts"]["P1"]["balloons"] is not None and s["header"]["race_time_cs"] > 0
    assert all(f.png and f.audio and len(f.audio) % 4 == 0 for f in frames)
    assert [f.n for f in frames] == list(range(frames[0].n, frames[0].n + len(frames)))

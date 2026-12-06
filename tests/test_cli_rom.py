"""The command line: a practice race to a short cap on the real game, and the series scoreboard."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from referee.config import load_config


def cli(*args, env=None):
    return subprocess.run([sys.executable, "-m", "referee", *args], cwd=load_config().root, capture_output=True,
                          text=True, env={**os.environ, **(env or {})})


@pytest.mark.rom
def test_practice_cruise_race(tmp_path):
    cfg = load_config()
    toml = (cfg.root / "smk.toml").read_text()
    toml = (toml.replace(  # relative paths made absolute: the copy lives in tmp_path
        '"cores/snes9x_libretro.dylib"', f'"{cfg.core_path}"')
            .replace('states = "states"', f'states = "{cfg.states_dir}"')
            .replace('start_states = "states"', f'start_states = "{cfg.states_dir}"')
            .replace('tapes = "tapes"', f'tapes = "{tmp_path / "tapes"}"')
            .replace('renders = "renders"', f'renders = "{tmp_path / "renders"}"')
            .replace("race_cap_frames = 28800", "race_cap_frames = 600"))
    short = tmp_path / "smk.toml"
    short.write_text(toml)
    out = tmp_path / "practice"
    p = cli("practice", "--p1", "dummy:cruise", "--p2", "dummy:idle", "--mode", "race", "--course", "mario_circuit_1",
            "--out", str(out), env={"SMK_CONFIG": str(short), "PYTHONPATH": str(cfg.root)})  # the copy's folder is the dummies' cwd
    assert p.returncode == 0, p.stderr
    r = json.loads((out / "practice-leg1" / "result.json").read_text())
    assert r["end"] == "race_cap" and r["winner"] == "P1"


def _episode(root: Path, no: int, mode: str, course: str, winners: list[str]):
    """A finished fake episode folder: leg 1 has claude in P1, leg 2 chatgpt; winners are the sides that won."""
    legs = []
    for n, (p1, p2, w) in enumerate((("claude", "chatgpt", winners[0]), ("chatgpt", "claude", winners[1])), 1):
        legs.append({"leg_id": f"ep{no}-leg{n}", "leg_no": n, "P1": p1, "P2": p2,
                     "result": {"leg_id": f"ep{no}-leg{n}", "status": "complete", "winner": w, "end": "finish",
                                "time_cs": {"P1": 9000, "P2": 9000}, "finished": {}, "balloons": {"P1": None, "P2": None},
                                "decisions": 5, "paused_reason": None, "paused_player": None}})
    d = root / f"ep{no}"
    d.mkdir(parents=True)
    (d / "episode.json").write_text(json.dumps({"format": 1, "no": no, "mode": mode, "course": course,
                                                 "entrants": {"claude": "x", "chatgpt": "y"}, "practice_legs": None,
                                                 "legs": legs}))


def test_series_prints_scoreboard(tmp_path):
    _episode(tmp_path, 1, "race", "mario_circuit_1", ["P1", "P2"])  # claude wins both legs
    _episode(tmp_path, 2, "race", "donut_plains_1", ["P2", "P1"])  # chatgpt wins both
    _episode(tmp_path, 3, "race", "ghost_valley_1", ["P1", "P1"])  # a leg each, equal times: a draw
    p = cli("series", "--tapes", str(tmp_path))
    assert p.returncode == 0, p.stderr
    lines = p.stdout.splitlines()
    assert "ep1 race   mario_circuit_1  complete  legs claude 2-0 chatgpt  winner: claude" in lines
    assert "ep2 race   donut_plains_1   complete  legs claude 0-2 chatgpt  winner: chatgpt" in lines
    assert "ep3 race   ghost_valley_1   complete  legs claude 1-1 chatgpt  winner: draw" in lines
    assert "ep4 battle bowser_castle_1" not in p.stdout and any(l.startswith("ep8 battle") and l.endswith("pending") for l in lines)
    assert "episodes won: claude 1, chatgpt 1 (race 1-1, battle 0-0)" in lines
    assert "legs won: claude 3, chatgpt 3" in lines and "leader: level" in lines


def test_episode_refuses_non_entrants_and_unknown_episode():
    p = cli("episode", "1", "--claude", "dummy:idle", "--chatgpt", "dummy:idle")
    assert p.returncode == 1 and "refused:" in p.stderr and "dummy" in p.stderr
    p = cli("episode", "99", "--claude", "dummy:idle", "--chatgpt", "dummy:idle")
    assert p.returncode == 1 and "no episode 99" in p.stderr


def test_practice_refuses_a_course_of_the_other_mode():
    p = cli("practice", "--p1", "dummy:idle", "--p2", "dummy:idle", "--mode", "battle", "--course", "mario_circuit_1")
    assert p.returncode == 1 and "race course" in p.stderr

@pytest.mark.rom
def test_practice_pauses_with_exit_2_and_prints_the_resume_command(tmp_path):
    out = tmp_path / "p"
    p = cli("practice", "--p1", "dummy:down", "--p2", "dummy:idle", "--mode", "race", "--course", "mario_circuit_1",
            "--out", str(out))
    assert p.returncode == 2 and f"resume with: uv run python -m referee resume {out}" in p.stdout
    assert "P1" in p.stdout

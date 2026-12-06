import json
import subprocess

import pytest

from replay.rerun import rerun
from replay.video import render_video
from referee.tape import TapeReader
from tests.test_replay import battle_leg, make_leg  # noqa: F401  (fixture)

pytestmark = [pytest.mark.rom, pytest.mark.video]


@pytest.fixture(scope="module")
def short_leg(tmp_path_factory):
    return make_leg(tmp_path_factory, "short", "race", "mario_circuit_1", 120)


def _probe(path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_render_frame_count(emu, cfg, short_leg, tmp_path):
    tape_frames = sum(len(r["frame_hashes"]) for r in TapeReader(short_leg).effective_records() if "frame_hashes" in r)
    out = render_video(short_leg, tmp_path / "r.mp4", cfg, emu)
    p = _probe(out)
    v = next(s for s in p["streams"] if s["codec_type"] == "video")
    a = [s for s in p["streams"] if s["codec_type"] == "audio"]
    num, den = v["avg_frame_rate"].split("/")
    assert (v["width"], v["height"]) == (1920, 1080) and abs(int(num) / int(den) - emu.fps) < 0.05
    assert int(v["nb_frames"]) == tape_frames
    assert len(a) == 1 and int(a[0]["sample_rate"]) == 48000
    assert abs(float(p["format"]["duration"]) - tape_frames / emu.fps) < 0.1
    assert abs(float(a[0]["duration"]) - float(v["duration"])) < 0.1


def test_render_decision_range(emu, cfg, battle_leg, tmp_path):  # noqa: F811
    first, last = 2, 4
    frames = [f for f in rerun(battle_leg, cfg, emu)
              if f.state["tape"]["frame_index"] is not None and first <= f.state["tape"]["decision"] <= last]
    out = render_video(battle_leg, tmp_path / "r.mp4", cfg, emu, start_decision=first, end_decision=last)
    v = next(s for s in _probe(out)["streams"] if s["codec_type"] == "video")
    assert len(frames) == (last - first + 1) * cfg.frames_per_decision and int(v["nb_frames"]) == len(frames)

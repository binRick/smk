import hashlib

import numpy as np
import pytest
from PIL import Image

from referee.menus import COURSES, available_courses, boot_script, boot_state_path, boot_to_start, start_state_path

# The frame on screen in each start state (first 16 hex digits of its rgb24 SHA-1, as Emulator.step_raw reports).
# Pinned after looking at renders/menus.png: each course's grid, Mario (P1) and Luigi (P2), Lakitu holding the
# signal with no light on yet.
START_FRAMES = {
    "mario_circuit_1": "f1b09b7246d1d40e",
    "donut_plains_1": "efa474a60d4441eb",
    "ghost_valley_1": "425742298614f1f5",
    "bowser_castle_1": "8b8610066aa034b0",
    "battle_course_1": "8f29cfe391c87119",
    "battle_course_2": "36eb28db36237242",
    "battle_course_3": "7de2e8b415b46dca",
    "battle_course_4": "28b1aa4dc6de991f",
}


def test_courses():
    assert COURSES == {
        "mario_circuit_1": "race", "donut_plains_1": "race", "ghost_valley_1": "race", "bowser_castle_1": "race",
        "battle_course_1": "battle", "battle_course_2": "battle", "battle_course_3": "battle",
        "battle_course_4": "battle",
    }
    assert set(START_FRAMES) == set(COURSES)


def test_paths(cfg):
    assert start_state_path(cfg, "race", "mario_circuit_1") == cfg.start_states / "start-race-mario_circuit_1.state"
    assert boot_state_path(cfg, "battle", "battle_course_2") == cfg.states_dir / "start-battle-battle_course_2.state"


def test_wrong_mode_refused():
    with pytest.raises(KeyError):
        boot_script("battle", "mario_circuit_1")
    with pytest.raises(KeyError):
        boot_script("race", "rainbow_road")


def test_scripts_differ_per_course():
    scripts = {boot_script(mode, course) for course, mode in COURSES.items()}
    assert len(scripts) == len(COURSES)


def test_available_courses(cfg, tmp_path):
    import dataclasses

    c = dataclasses.replace(cfg, start_states_dir=tmp_path)
    assert available_courses(c) == []
    start_state_path(c, "battle", "battle_course_3").write_bytes(b"x")
    start_state_path(c, "race", "donut_plains_1").write_bytes(b"x")
    assert available_courses(c) == ["donut_plains_1", "battle_course_3"]


@pytest.fixture(scope="module")
def booted(emu):
    """Each course's start state, booted once for the module."""
    return {course: boot_to_start(emu, mode, course) for course, mode in COURSES.items()}


def _frame(emu, state: bytes) -> np.ndarray:
    emu.load_state(state)
    return np.frombuffer(emu.frame_rgb(), dtype=np.uint8).reshape(emu.height, emu.width, 3)


@pytest.mark.rom
@pytest.mark.parametrize("course", list(COURSES))
def test_boot_is_deterministic(emu, booted, course):
    assert boot_to_start(emu, COURSES[course], course) == booted[course]


@pytest.mark.rom
def test_start_frames(emu, cfg, booted):
    frames = {course: _frame(emu, state) for course, state in booted.items()}
    # A contact sheet for a person to check: race courses on top, battle courses below.
    h, w, _ = frames["mario_circuit_1"].shape
    sheet = Image.new("RGB", (4 * w, 2 * h))
    for i, f in enumerate(frames.values()):
        sheet.paste(Image.fromarray(f), ((i % 4) * w, (i // 4) * h))
    cfg.renders_dir.mkdir(parents=True, exist_ok=True)
    sheet.save(cfg.renders_dir / "menus.png")
    got = {course: hashlib.sha1(f.tobytes()).hexdigest()[:16] for course, f in frames.items()}
    assert got == START_FRAMES


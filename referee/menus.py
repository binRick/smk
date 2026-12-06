"""Scripted menu paths from power-on to the start of each course, and their start states.

The path, found with `referee shot` (frame numbers count from power-on; each press is held 4 frames):

- Title screen: "PUSH B" from about frame 240; B (accel) at frame 300 opens the 1P GAME / 2P GAME menu.
- 2P GAME: down, B. The mode menu opens: MARIOKART GP / MATCH RACE / BATTLE MODE.
- Mode: down once (Match Race) or twice (Battle Mode), B, then B on "IS THIS OK? (YES)".
  Match Race has no engine class screen: "IS THIS OK?" leads straight to driver select and the game uses its
  fixed Match Race class. (Only Mario Kart GP asks for a class.)
- Driver select: P1's cursor starts on Mario (top row, first), P2's on Luigi (bottom row, first), so neither
  cursor moves. P1 presses B, then P2; each then confirms "1P OK?" / "2P OK?" with B.
  Same driver: the game does not let both pick the same driver. The two cursors never share a portrait: moving
  P2's cursor left from Peach skips Mario (under P1's cursor) and wraps to Toad. Drivers stay Mario (P1) and
  Luigi (P2) either way.
- Course select (P1 drives it):
  - Match Race: the cursor is on MUSHROOM CUP, whose courses are Mario Circuit 1, Donut Plains 1, Ghost Valley 1,
    Bowser Castle 1, Mario Circuit 2. Right moves into the course list, down picks the course, B shows the course
    map with "IS THIS OK? YES", B confirms. Match Race is 5 laps.
  - Battle Mode: the cursor is on BATTLE COURSE 1; down picks the course, B loads its map (about 60 frames)
    and shows "IS THIS OK? YES", B confirms. Each player has 3 balloons.

The start state: after the last confirm the screen fades to black, the course loads, and it fades back in.
Lakitu starts lowering the signal during that fade-in; the first red light comes on about 200 frames after it.
The start state is taken on the first frame at full brightness after the fade-in: the shadow of the PPU
brightness register (INIDISP, WRAM $7E:0161) reads 0x0F again after being dark (0x80 forced blank, then
1..14). That frame is the same for every course whatever its load time, it is before the first light (so the
players get the whole countdown, rocket starts included), and it is found from RAM, not from a frame count.
Players hold no buttons from the last confirm to the start state.
"""
from pathlib import Path
from typing import Literal

from referee.config import Config
from referee.devtools import parse_script, run_script
from referee.emulator import Emulator

Mode = Literal["race", "battle"]

COURSES: dict[str, Mode] = {
    "mario_circuit_1": "race",
    "donut_plains_1": "race",
    "ghost_valley_1": "race",
    "bowser_castle_1": "race",
    "battle_course_1": "battle",
    "battle_course_2": "battle",
    "battle_course_3": "battle",
    "battle_course_4": "battle",
}

# Rows in each menu's course list, from the top.
_COURSE_ROW = {
    "mario_circuit_1": 0, "donut_plains_1": 1, "ghost_valley_1": 2, "bowser_castle_1": 3,
    "battle_course_1": 0, "battle_course_2": 1, "battle_course_3": 2, "battle_course_4": 3,
}
_MODE_ROW = {"race": 1, "battle": 2}  # MARIOKART GP, MATCH RACE, BATTLE MODE

_PRESS = "4:{b}|-;26:-|-"  # P1 taps a button and lets go, 30 frames in all
_DOWN = _PRESS.format(b="down")

# Title (B at frame 300), then "2P GAME"; the mode menu is open by frame 440.
_TO_MODE = "300:-|-;4:accel|-;56:-|-;4:down|-;30:-|-;4:accel|-;42:-|-"
# Mode chosen (B), then "IS THIS OK? YES" (B); driver select is up by frame 640.
_CONFIRM_MODE = "4:accel|-;56:-|-;4:accel|-;126:-|-"
# P1 picks Mario, P2 picks Luigi, P1 then P2 confirm; course select is up 200 frames later.
_DRIVERS = "4:accel|-;26:-|-;4:-|accel;46:-|-;4:accel|-;26:-|-;4:-|accel;226:-|-"
# The course map loads (up to about 60 frames on the battle courses) before "IS THIS OK? YES".
_CONFIRM_COURSE = "4:accel|-;146:-|-;4:accel|-"

_FADE_IN_LIMIT = 900  # frames from the last confirm; the course has always faded in well before this
_INIDISP = 0x0161  # WRAM shadow of the PPU brightness register: 0x80 forced blank, 0x00-0x0F brightness


class BootError(RuntimeError):
    pass


def boot_script(mode: Mode, course: str) -> str:
    """The input script from power-on to the last confirm for this course."""
    if COURSES[course] != mode:
        raise KeyError(f"{course} is not a {mode} course")
    choose_mode = ";".join([_DOWN] * _MODE_ROW[mode])
    pick = ([_PRESS.format(b="right")] if mode == "race" else []) + [_DOWN] * _COURSE_ROW[course]
    return ";".join(s for s in (_TO_MODE, choose_mode, _CONFIRM_MODE, _DRIVERS, *pick, _CONFIRM_COURSE) if s)


def _wait_for_fade_in(emu: Emulator) -> None:
    """Step with no buttons until the screen has gone dark and come back to full brightness."""
    dark = False
    for _ in range(_FADE_IN_LIMIT):
        emu.step_raw(0, 0)
        v = emu.ram()[_INIDISP]
        if v != 0x0F:
            dark = True
        elif dark:
            return
    raise BootError(f"the course did not fade in within {_FADE_IN_LIMIT} frames of the last confirm")


def boot_to_start(emu: Emulator, mode: Mode, course: str) -> bytes:
    """Power on, play the menu script for this course and return the savestate on the first frame of the
    countdown (the first full-brightness frame after the course fades in)."""
    script = parse_script(boot_script(mode, course))
    emu.power_on()
    run_script(emu, script)
    _wait_for_fade_in(emu)
    return emu.save_state()


def start_state_path(cfg: Config, mode: Mode, course: str) -> Path:
    """The official start state of a course, read only (smk.toml [dirs] start_states)."""
    return cfg.start_states / f"start-{mode}-{course}.state"


def boot_state_path(cfg: Config, mode: Mode, course: str) -> Path:
    """Where `referee boot` writes a start state: this setup's own states folder ([dirs] states)."""
    return cfg.states_dir / f"start-{mode}-{course}.state"


def available_courses(cfg: Config) -> list[str]:
    """The courses that have a start state."""
    return [c for c, mode in COURSES.items() if start_state_path(cfg, mode, c).exists()]

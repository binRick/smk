"""The RAM map against the real game: start states, GO, laps to the finish, items, balloons, kart states."""
from pathlib import Path

import pytest

from referee.devtools import parse_script, run_script
from referee.facts import Phase, accepts_input, read_facts
from referee.menus import COURSES

pytestmark = pytest.mark.rom

GO = 307  # frames from the start state to GO (the same on every course)
# Recorded by a greedy driver (both karts): P1 wins Mario Circuit 1 in 6441 frames from the start state.
FIVE_LAPS = (Path(__file__).parent / "data" / "mario_circuit_1_five_laps.script").read_text().strip()
# P1 drives to an item box (it lands on a red shell), steers at P2 and fires; the shell pops one of P2's balloons.
BATTLE_POP = ("314:-|-;20:accel+left|-;175:accel|-;300:-|-;158:accel+right|-;12:accel|-;22:accel+left|-;52:accel|-;"
              "4:item|-;120:-|-")  # fmt: skip


def at(emu, state: bytes, script: str, on_frame=None) -> bytes:
    emu.load_state(state)
    run_script(emu, parse_script(script), on_frame)
    return emu.ram()


def facts(emu, course: str):
    return read_facts(emu.ram(), COURSES[course], course)


@pytest.mark.parametrize("course", list(COURSES))
def test_start_state_facts(emu, start_state, course):
    emu.load_state(start_state(course))
    f = facts(emu, course)
    assert f.phase == Phase.COUNTDOWN and f.race_time_cs == 0
    assert (f.p1.driver, f.p2.driver) == ("mario", "luigi")
    assert f.p1.speed == f.p2.speed == 0
    assert f.p1.state == f.p2.state == "driving" and f.p1.item is None and f.p2.item is None
    if COURSES[course] == "race":
        assert f.laps_total == 5 and f.p1.lap == f.p2.lap == 1 and (f.p1.place, f.p2.place) == (1, 2)
        assert f.p1.coins == f.p2.coins == 3 and f.p1.balloons is None
        assert f.p1.y == f.p2.y and f.p1.x != f.p2.x  # side by side on the grid
    else:
        assert f.laps_total is None and f.p1.balloons == f.p2.balloons == 3 and f.p1.lap is None
        assert f.p1.y > f.p2.y  # P1 starts south of P2, facing it
        assert (f.p1.heading, f.p2.heading) == (0, 32768)


@pytest.mark.parametrize("course", ["mario_circuit_1", "battle_course_1"])
def test_go_after_the_countdown(emu, start_state, course):
    phases = []
    at(emu, start_state(course), f"{GO + 20}:-|-", lambda n: phases.append(facts(emu, course).phase))
    assert phases[GO - 2] == Phase.COUNTDOWN and phases[GO - 1] == Phase.RACING
    assert set(phases[: GO - 1]) == {Phase.COUNTDOWN} and set(phases[GO - 1 :]) == {Phase.RACING}
    assert 0 < facts(emu, course).race_time_cs < 50


def test_countdown_input_counts(emu, start_state):
    """Accel during the countdown changes the start: from frame 182-185 a rocket start, before 182 a stall."""

    def speed_after_go(from_frame: int) -> int:
        at(emu, start_state("mario_circuit_1"), f"{from_frame}:-|-;{GO + 61 - from_frame}:accel|-")
        return facts(emu, "mario_circuit_1").p1.speed

    stall, rocket, plain = speed_after_go(100), speed_after_go(183), speed_after_go(GO)
    assert rocket > 2 * plain and stall < plain
    assert accepts_input(Phase.COUNTDOWN)


def test_driving_moves_the_kart(emu, start_state):
    s = start_state("mario_circuit_1")
    start = read_facts(at(emu, s, "1:-|-"), "race", "mario_circuit_1")
    ahead = read_facts(at(emu, s, f"{GO}:-|-;120:accel|-"), "race", "mario_circuit_1")
    assert ahead.p1.y < start.p1.y and ahead.p1.speed > 0 and ahead.p2.y == start.p2.y
    left = read_facts(at(emu, s, f"{GO}:-|-;60:accel|-;60:accel+left|-"), "race", "mario_circuit_1")
    assert left.p1.x < ahead.p1.x and 32768 < left.p1.heading < 65536 - 1000  # turned left of north


def test_five_laps_to_the_finish(emu, start_state):
    """Laps count 1 to 5; P1 finishes first and that ends the race (P2 is on lap 5, not finished)."""
    seen = []

    def on_frame(n):
        f = facts(emu, "mario_circuit_1")
        if not seen or (f.p1.lap, f.phase) != seen[-1][1:]:
            seen.append((n, f.p1.lap, f.phase))

    at(emu, start_state("mario_circuit_1"), FIVE_LAPS, on_frame)
    assert [lap for _, lap, phase in seen if phase == Phase.RACING] == [1, 2, 3, 4, 5]
    f = facts(emu, "mario_circuit_1")
    assert f.phase == Phase.OVER and f.p1.finished and f.p1.state == "finished" and f.p1.lap == 5
    assert not f.p2.finished and f.p2.lap == 5 and f.p1.place == 1 and f.p2.place == 2
    over = next(n for n, _, phase in seen if phase == Phase.OVER)
    assert 6400 < over < 6460


def test_item_roulette_then_held(emu, start_state):
    """P2 (the greedy driver) runs over an item box at frame 866 of the race: roulette, then a mushroom."""
    items = []
    at(emu, start_state("mario_circuit_1"), FIVE_LAPS.split(";", 1)[0] + ";" + ";".join(FIVE_LAPS.split(";")[1:40]),
       lambda n: items.append(facts(emu, "mario_circuit_1").p2.item))  # fmt: skip
    seq = [i for k, i in enumerate(items) if k == 0 or items[k - 1] != i]
    assert seq == [None, "roulette", "mushroom"]


def test_shell_pops_a_balloon(emu, start_state):
    f = read_facts(at(emu, start_state("battle_course_1"), BATTLE_POP), "battle", "battle_course_1")
    assert (f.p1.balloons, f.p2.balloons) == (3, 2) and f.phase == Phase.RACING and f.p1.item is None


def test_fall_and_rescue(emu, start_state):
    """Steering off the Ghost Valley 1 boards: the kart falls, Lakitu brings it back, and it loses two coins."""
    states = []
    at(emu, start_state("ghost_valley_1"), f"{GO}:-|-;60:accel+left|-;300:accel|-",
       lambda n: states.append(facts(emu, "ghost_valley_1").p1.state))  # fmt: skip
    seq = [s for k, s in enumerate(states) if k == 0 or states[k - 1] != s]
    assert seq == ["driving", "fallen", "rescued", "driving"]
    assert facts(emu, "ghost_valley_1").p1.coins == 1


def test_hop_and_spin_out(emu, start_state):
    s = start_state("mario_circuit_1")
    hop = []
    at(emu, s, f"{GO}:-|-;150:accel|-;2:accel+hop|-;30:accel|-", lambda n: hop.append(facts(emu, "mario_circuit_1").p1.state))
    assert hop[GO + 150 :].count("airborne") == 17
    # Drifting left for too long spins the kart out.
    f = read_facts(at(emu, s, f"{GO}:-|-;150:accel|-;160:accel+hop+left|-"), "race", "mario_circuit_1")
    assert f.p1.state == "spun_out"

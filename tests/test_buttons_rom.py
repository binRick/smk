"""The button mapping (accel=B, brake=Y, item=A, hop=R) checked in the game."""
import pytest

from referee.facts import read_facts
from tests.test_facts_rom import GO, at

pytestmark = pytest.mark.rom


def p1(ram: bytes, mode: str = "race", course: str = "mario_circuit_1"):
    return read_facts(ram, mode, course).p1


def test_accel_raises_speed(emu, start_state):
    s = start_state("mario_circuit_1")
    assert p1(at(emu, s, f"{GO}:-|-")).speed == 0
    assert p1(at(emu, s, f"{GO}:-|-;120:accel|-")).speed > 0


def test_brake_after_accel_lowers_speed(emu, start_state):
    s = start_state("mario_circuit_1")
    cruising = p1(at(emu, s, f"{GO}:-|-;120:accel|-")).speed
    braking = p1(at(emu, s, f"{GO}:-|-;120:accel|-;30:brake|-")).speed
    coasting = p1(at(emu, s, f"{GO}:-|-;120:accel|-;30:-|-")).speed
    assert braking < coasting < cruising


def test_item_uses_the_held_item(emu, start_state):
    """In Battle Course 1, P1 drives over an item box and holds a feather; the item button uses it."""
    s = start_state("battle_course_1")
    script = f"{GO + 1}:-|-;20:accel+left|-;175:accel|-;300:-|-"
    assert p1(at(emu, s, script), "battle", "battle_course_1").item == "feather"
    assert p1(at(emu, s, script + ";4:item|-;30:-|-"), "battle", "battle_course_1").item is None


def test_hop_leaves_the_ground(emu, start_state):
    s = start_state("mario_circuit_1")
    assert p1(at(emu, s, f"{GO}:-|-;60:accel|-;2:accel+hop|-;4:accel|-")).state == "airborne"

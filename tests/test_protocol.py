import json
from pathlib import Path

import pytest

from referee import protocol
from referee.facts import Facts, Kart, Phase, accepts_input


@pytest.fixture
def sample_facts():
    def kart(driver, place):
        return Kart(driver, 100, 200, 3, 40, 2, place, 5, "banana", None, "driving", False)

    return Facts("race", "donut_plains_1", 5, 1234, Phase.RACING, kart("mario", 1), kart("luigi", 2))


def test_decide_fields(sample_facts):
    m = protocol.decide(6, "ep1-leg2", 1, 2, "P1", "mario", Path("/t/frames/000006.png"), sample_facts)
    assert set(m) == {"type", "decision", "attempt", "last_retained_decision", "leg_id", "episode", "leg", "mode",
                      "course", "side", "driver", "screenshot", "facts"}
    assert m["type"] == "decide" and m["decision"] == 6 and m["attempt"] == 1 and m["last_retained_decision"] == 0
    assert (m["leg_id"], m["episode"], m["leg"]) == ("ep1-leg2", 1, 2)
    assert (m["mode"], m["course"]) == ("race", "donut_plains_1")
    assert m["screenshot"] == "/t/frames/000006.png" and m["facts"]["phase"] == "racing"
    assert m["facts"]["p2"]["place"] == 2
    json.dumps(m)


def test_decide_resume_counters(sample_facts):
    m = protocol.decide(9, "l", 1, 1, "P2", "luigi", Path("/s.png"), sample_facts, attempt=2, last_retained_decision=7)
    assert m["attempt"] == 2 and m["last_retained_decision"] == 7 and m["driver"] == "luigi"


def test_hello_carries_mode_and_course(cfg):
    h = protocol.hello("claude", "P1", "mario", "race", "donut_plains_1", cfg)
    assert h["course"] == "donut_plains_1" and h["mode"] == "race" and h["driver"] == "mario"
    assert h["buttons"] == ["left", "right", "up", "down", "accel", "brake", "item", "hop"]
    assert h["frames_per_decision"] == 12
    json.dumps(h)


def test_other_messages_are_json_ready():
    assert protocol.leg_over("g", None) == {"type": "leg_over", "leg_id": "g", "winner": None}
    assert protocol.bye() == {"type": "bye"}
    json.dumps(protocol.leg_over("g", "P1"))


def test_accepts_input():
    assert [accepts_input(p) for p in Phase] == [True, True, False]

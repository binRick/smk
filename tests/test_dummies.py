import random

from referee import dummies
from referee.buttons import GAME_BUTTONS


def test_cruise_holds_accel_only():
    r = dummies.cruise(3, 12)
    assert r["decision"] == 3 and r["frames"] == [["accel"]] * 12


def test_random_draws_only_steering_accel_item_hop():
    r = dummies.random_reply(1, 2000, random.Random(0))
    frames = r["frames"]
    assert len(frames) == 2000 and all(b in GAME_BUTTONS for f in frames for b in f)
    assert all(not ({"up", "down", "brake"} & set(f)) and not ({"left", "right"} <= set(f)) for f in frames)
    assert 0.85 < sum("accel" in f for f in frames) / 2000 < 0.95
    assert 0 < sum("item" in f for f in frames) < 200 and 0 < sum("hop" in f for f in frames) < 200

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


def test_script_buttons_cut_a_script_into_decision_blocks(tmp_path):
    path = tmp_path / "s.script"
    path.write_text("5:accel+left|-;10:item|accel\n")
    p1 = dummies.script_buttons(path, "P1", 12)
    assert p1 == {1: [["accel", "left"]] * 5 + [["item"]] * 7, 2: [["item"]] * 3}
    assert dummies.script_buttons(path, "P2", 12) == {1: [[]] * 5 + [["accel"]] * 7, 2: [["accel"]] * 3}


def test_script_spec_runs_the_script_dummy(cfg):
    from referee.player import player_command

    cmd, _ = player_command("dummy:script:tests/data/x.script:P1", cfg)
    assert cmd[-6:] == ["--kind", "script", "--script", "tests/data/x.script", "--side", "P1"]

"""Episode scoring, seats and resume (dummy players on a FakeEmulator), and the series scoreboard."""
import asyncio
import dataclasses
import json
from pathlib import Path

import pytest

from referee import episode as ep_mod
from referee.config import EpisodeDef, load_config
from referee.episode import (EpisodeState, episode_outcome, episode_state, practice_state, resume_episode,
                             run_episode, series_scoreboard)
from tests.scenarios import FakeEmulator, Timeline, fake_start_state

C, G = "claude", "chatgpt"


def leg(p1, winner, *, t=None, balloons=None, status="complete"):
    """A leg with entrant p1 in P1; winner is a side. t: the winner's finish time; balloons: (P1's, P2's) left."""
    p2 = G if p1 == C else C
    b = dict(zip(("P1", "P2"), balloons)) if balloons else {"P1": None, "P2": None}
    times = {"P1": t or 0, "P2": t or 0}
    return {"P1": p1, "P2": p2, "result": {"leg_id": "x", "status": status, "winner": winner, "end": None,
                                            "time_cs": times, "finished": {}, "balloons": b}}


def test_two_nil():
    o = episode_outcome("race", [leg(C, "P1", t=9000), leg(G, "P2", t=9500)])  # claude wins both (P1, then P2)
    assert o["winner"] == C and o["legs_won"] == {C: 2, G: 0} and o["tiebreak"] is None


def test_one_all_race_time_tiebreak():
    o = episode_outcome("race", [leg(C, "P1", t=9000), leg(G, "P1", t=8800)])
    assert o["winner"] == G and o["tiebreak"] == "time" and o["total_time_cs"] == {C: 9000, G: 8800}


def test_one_all_battle_popped_tiebreak():
    # leg 1: claude (P1) 2 left, chatgpt 0: claude popped 3, chatgpt popped 3-2=1. Leg 2: chatgpt (P1) 1 left,
    # claude 0: chatgpt popped 3, claude popped 3-1=2.
    o = episode_outcome("battle", [leg(C, "P1", balloons=(2, 0)), leg(G, "P1", balloons=(1, 0))])
    assert o["legs_won"] == {C: 1, G: 1}
    assert o["popped"] == {C: 3 + 2, G: 1 + 3}
    assert o["winner"] == C and o["tiebreak"] == "popped"


def test_tiebreak_equal_is_draw():
    o = episode_outcome("race", [leg(C, "P1", t=9000), leg(G, "P1", t=9000)])
    assert o["winner"] is None and o["tiebreak"] is None
    b = episode_outcome("battle", [leg(C, "P1", balloons=(1, 0)), leg(G, "P1", balloons=(1, 0))])
    assert b["winner"] is None and b["tiebreak"] is None


def test_win_plus_draw_wins_on_legs():
    o = episode_outcome("battle", [leg(C, "P1", balloons=(1, 0)), leg(G, None, balloons=(2, 2))])
    assert o["winner"] == C and o["legs_won"] == {C: 1, G: 0} and o["tiebreak"] is None


def test_two_draws_battle():
    o = episode_outcome("battle", [leg(C, None, balloons=(2, 1)), leg(G, None, balloons=(1, 1))])
    # claude popped 3-1 (leg 1) and 3-1 (leg 2, as P2) = 4; chatgpt popped 3-2 and 3-1 = 3
    assert o["legs_won"] == {C: 0, G: 0} and o["popped"] == {C: 4, G: 3}
    assert o["winner"] == C and o["tiebreak"] == "popped"


def test_race_cap_win_counts_cap_time():
    cap = 28800 * 100 // 60
    o = episode_outcome("race", [leg(C, "P1", t=cap), leg(G, "P1", t=cap - 500)])
    assert o["total_time_cs"][C] == cap and o["winner"] == G and o["tiebreak"] == "time"


def test_paused_legs_do_not_count():
    o = episode_outcome("race", [leg(C, "P1", t=9000), leg(G, None, status="paused")])
    assert o["winner"] == C and o["legs_won"] == {C: 1, G: 0}


@pytest.fixture(scope="module")
def start(tmp_path_factory) -> Path:
    return fake_start_state(tmp_path_factory.mktemp("fake-start"))


@pytest.fixture
def cfg():
    return load_config()


P1_FINISHES = {150: {"p1_lap": 133, "p1_place": 0, "p2_place": 2}}


def fake(events=None) -> FakeEmulator:
    return FakeEmulator(Timeline("race", events=events))


def test_seats_swap(cfg):
    s = episode_state(cfg, 3, "players/claude", "players/chatgpt")
    one = s.next_leg()
    assert (one.leg_id, one.p1.player, one.p2.player) == ("ep3-leg1", C, G)
    assert (one.p1.driver, one.p2.driver) == ("mario", "luigi")
    assert one.header_label == "EPISODE 3 · GHOST VALLEY 1 · LEG 1" and one.mode == "race"
    assert (one.p1.spec, one.p2.spec) == ("players/claude", "players/chatgpt")
    s.record(_result(one.leg_id, "P1", 9000))
    two = s.next_leg()
    assert (two.leg_id, two.p1.player, two.p2.player) == ("ep3-leg2", G, C)
    assert (two.p1.driver, two.p2.driver) == ("mario", "luigi")
    assert (two.p1.spec, two.p2.spec) == ("players/chatgpt", "players/claude")
    assert two.score == (0, 1)  # in seat order: chatgpt (P1) has no legs, claude (P2) has one
    s.record(_result(two.leg_id, "P2", 9100))
    assert s.next_leg() is None  # legs are never replayed


def _result(leg_id, winner, t):
    from referee.leg import LegResult
    return LegResult(leg_id, "complete", winner, "finished", {"P1": t, "P2": t}, {"P1": True, "P2": False},
                     {"P1": None, "P2": None}, 10, None, None)


def test_a_complete_leg_is_never_rewritten(cfg):
    s = episode_state(cfg, 1, "dummy:idle", "dummy:idle")
    s.record(_result("ep1-leg1", "P1", 9000))
    s.record(_result("ep1-leg1", "P2", 1))
    assert s.legs[0]["result"]["winner"] == "P1"
    with pytest.raises(ValueError, match="not the next leg"):
        s.record(_result("ep1-leg1-x", "P1", 1))


def test_practice_has_no_swap(cfg):
    s = practice_state(cfg, "dummy:idle", "dummy:idle", "race", "mario_circuit_1", 2)
    a = s.next_leg()
    s.record(_result(a.leg_id, "P1", 100))
    b = s.next_leg()
    assert (a.leg_id, b.leg_id) == ("practice-leg1", "practice-leg2")
    assert (a.p1.driver, b.p1.driver, b.p2.driver) == ("mario", "mario", "luigi")
    assert (a.p1.player, b.p1.player) == ("dummy-p1", "dummy-p1")


def test_resume_continues_paused_leg(cfg, start, tmp_path, monkeypatch):
    monkeypatch.setattr(ep_mod, "start_state_path", lambda c, m, course: start)
    s = episode_state(cfg, 1, "dummy:down", "dummy:idle")
    out = asyncio.run(run_episode(cfg, tmp_path, s, emu=fake(P1_FINISHES)))
    assert out.paused()["leg_id"] == "ep1-leg1" and out.next_leg().leg_id == "ep1-leg1"
    on_disk = EpisodeState.load(cfg, tmp_path)
    assert on_disk.paused()["result"]["paused_player"] == "P1"
    on_disk.specs["claude"] = "dummy:idle"  # the operator fixed the player
    on_disk.save(tmp_path)
    done = asyncio.run(resume_episode(cfg, tmp_path, emu=fake(P1_FINISHES)))
    assert done.over() and done.paused() is None
    assert [g["result"]["status"] for g in done.legs] == ["complete", "complete"]
    assert any(json.loads(l)["type"] == "resume" for l in (tmp_path / "ep1-leg1" / "records.jsonl").read_text().splitlines())
    assert done.outcome()["legs_won"] == {C: 1, G: 1}  # P1 wins both fake legs: claude leg 1, chatgpt leg 2


def _write_episode(cfg, root, no, legs):
    s = episode_state(cfg, no, "dummy:idle", "dummy:idle")
    s.legs = legs
    s.save(root / f"ep{no}")


def test_series_leader_by_episodes_then_legs(cfg, tmp_path):
    cfg = dataclasses.replace(cfg, episodes=[EpisodeDef(1, "race", "mario_circuit_1"), EpisodeDef(2, "race", "donut_plains_1"),
                                             EpisodeDef(3, "battle", "battle_course_1"), EpisodeDef(4, "race", "ghost_valley_1")])
    assert series_scoreboard(cfg, tmp_path)["leader"] is None
    # ep1: claude 2-0; ep2: 1-1, chatgpt faster
    _write_episode(cfg, tmp_path, 1, [_entry(1, C, "P1", t=9000), _entry(2, G, "P2", t=9000)])
    _write_episode(cfg, tmp_path, 2, [_entry(1, C, "P1", t=9000), _entry(2, G, "P1", t=8000)])
    sb = series_scoreboard(cfg, tmp_path)
    assert sb["won"] == {C: 1, G: 1} and sb["legs_won"] == {C: 3, G: 1} and sb["leader"] == C  # level on episodes
    assert sb["won_race"] == {C: 1, G: 1} and sb["won_battle"] == {C: 0, G: 0}
    assert [e["status"] for e in sb["episodes"]] == ["complete", "complete", "pending", "pending"]
    assert sb["episodes"][1]["winner"] == G and sb["episodes"][1]["tiebreak"] == "time"
    # ep3 (battle): chatgpt 2-0 -> chatgpt leads on episodes despite fewer legs? 2-1 episodes, legs 3-3
    _write_episode(cfg, tmp_path, 3, [_entry(1, C, "P2", mode="battle"), _entry(2, G, "P1", mode="battle")])
    sb = series_scoreboard(cfg, tmp_path)
    assert sb["won"] == {C: 1, G: 2} and sb["won_battle"] == {C: 0, G: 1} and sb["leader"] == G


def _entry(no, p1, winner, t=9000, mode="race"):
    from referee.leg import LegResult
    p2 = G if p1 == C else C
    bal = {"P1": 1, "P2": 0} if mode == "battle" and winner == "P1" else {"P1": 0, "P2": 1} if mode == "battle" else {"P1": None, "P2": None}
    r = LegResult(f"x-leg{no}", "complete", winner, "finished", {"P1": t, "P2": t}, {"P1": True, "P2": False}, bal, 5, None, None)
    from dataclasses import asdict
    return {"leg_id": r.leg_id, "leg_no": no, "P1": p1, "P2": p2, "result": asdict(r)}


def test_scoreboard_survives_a_bad_episode_json(cfg, tmp_path):
    cfg = dataclasses.replace(cfg, episodes=[EpisodeDef(1, "race", "mario_circuit_1"), EpisodeDef(2, "race", "donut_plains_1"),
                                             EpisodeDef(3, "battle", "battle_course_1")])
    _write_episode(cfg, tmp_path, 1, [_entry(1, C, "P1", t=9000), _entry(2, G, "P2", t=9000)])
    (tmp_path / "ep2").mkdir()
    (tmp_path / "ep2" / "episode.json").write_text('{"format": 2, "no"')  # truncated
    (tmp_path / "ep3").mkdir()
    (tmp_path / "ep3" / "episode.json").write_text('{"format": 0}')  # an old format
    sb = series_scoreboard(cfg, tmp_path)
    assert [e["status"] for e in sb["episodes"]] == ["complete", "error", "error"]
    assert "JSONDecodeError" in sb["episodes"][1]["error"] and "EpisodeFormatError" in sb["episodes"][2]["error"]
    assert sb["won"][C] == 1

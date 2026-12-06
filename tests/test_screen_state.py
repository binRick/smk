import json

from referee.buttons import Reply
from referee.player import Answer
from referee.screen_state import ScreenModel, SeatInfo, minimap_points

PNG = b"\x89PNG fake"


def ok(say, seconds, frames=None):
    frames = frames or [frozenset({"left", "accel"})] * 12
    return Answer("ok", Reply(1, tuple(frames), say), "{}", None, seconds)


def late():
    return Answer("late", None, None, "late", 20.0)


def broken():
    return Answer("broken", None, "x", "shape", 1.0)


def seat(side, player):
    ai = {"claude": "CLAUDE", "chatgpt": "CHATGPT"}.get(player, player.upper())
    return SeatInfo(ai, "some-model", "low", side, "mario" if side == "P1" else "luigi", player)


def model(p1="claude", p2="chatgpt", **kw):
    return ScreenModel("EPISODE 3 · DONUT PLAINS 1 · LEG 2", (1, 0), seat("P1", p1), seat("P2", p2), 60.0, "live", **kw)


def kart(**kw):
    k = {"driver": "mario", "x": 100, "y": 200, "heading": 0, "speed": 500, "lap": 1, "place": 1, "coins": 0,
         "item": None, "balloons": None, "state": "driving", "finished": False}
    return {**k, **kw}


def facts(t=0, p1=None, p2=None, mode="race"):
    return {"mode": mode, "course": "donut_plains_1", "laps_total": 5 if mode == "race" else None, "race_time_cs": t,
            "phase": "racing", "p1": p1 or kart(), "p2": p2 or kart(driver="luigi", place=2)}


def ask_answer(m, d, a1, a2, wall=1000):
    m.asked(d, wall)
    m.answered(d, {"P1": a1, "P2": a2})


def panels(m):
    s = m.state()
    return s["panels"]["left"], s["panels"]["right"]


def test_answered_rotates_and_stats():
    m = model()
    ask_answer(m, 1, ok("A.", 1.5), ok("B.", 4.0))
    ask_answer(m, 2, ok("C.", 1.0), late())
    L, R = panels(m)
    assert L["current"]["say"] == "C." and L["previous"][0]["say"] == "A."
    assert R["current"]["status"] == "late"
    assert R["stats"] == {"answered": 1, "total": 2, "median_s": 4.0, "late": 1, "broken": 0}


def test_previous_keeps_two_newest_first():
    m = model()
    for d in range(1, 5):
        ask_answer(m, d, ok(f"s{d}.", 1.0), ok("x.", 1.0))
    L, _ = panels(m)
    assert [p["say"] for p in L["previous"]] == ["s3.", "s2."]


def test_colours_follow_the_seat():
    L, R = panels(model())
    assert (L["side"], L["color"], L["driver_label"]) == ("P1", "#e8423a", "MARIO")
    assert (R["side"], R["color"], R["driver_label"]) == ("P2", "#3fbf4f", "LUIGI")
    s = model().state()
    assert s["karts"]["P1"]["color"] == "#e8423a" and s["karts"]["P2"]["color"] == "#3fbf4f"


def test_claude_is_always_on_the_left():
    m = model(p1="chatgpt", p2="claude")
    L, R = panels(m)
    assert (L["ai"], L["side"], L["color"], L["legs_won"]) == ("CLAUDE", "P2", "#3fbf4f", 0)
    assert (R["ai"], R["side"], R["color"], R["legs_won"]) == ("CHATGPT", "P1", "#e8423a", 1)
    assert m.state()["header"]["score"] == [0, 1]  # in panel order
    assert panels(model(p1="dummy-p1", p2="dummy-p2"))[0]["side"] == "P1"  # no Claude: P1 on the left


def test_spark_caps_at_36_oldest_first():
    m = model()
    for d in range(1, 50):
        ask_answer(m, d, ok("a.", float(d)), ok("b.", 1.0))
    L, _ = panels(m)
    assert len(L["spark"]) == 36 and L["spark"][0] == 14.0 and L["spark"][-1] == 49.0


def test_asked_sets_pending_and_answered_clears_it():
    m = model()
    m.asked(1, 5000)
    L, R = panels(m)
    assert L["pending_since_ms"] == R["pending_since_ms"] == 5000 and L["plan_status"] == "pending"
    m.answered(1, {"P1": ok("A.", 1.0), "P2": broken()})
    L, R = panels(m)
    assert L["pending_since_ms"] is None and L["plan_status"] == "ok" and R["plan_status"] == "broken"
    assert L["plan"] == [["left", "accel"]] * 12 and R["plan"] == [[]] * 12
    assert R["stats"]["broken"] == 1


def test_asked_without_answered_leaves_thinking_up():
    m = model()
    ask_answer(m, 1, ok("A.", 1.0), ok("B.", 1.0))
    m.asked(2, 9000)
    L, _ = panels(m)
    assert L["pending_since_ms"] == 9000 and L["current"]["say"] == "A."


def test_frames_holding_and_times():
    m = model()
    m.skipped(100, PNG)
    m.asked(1, 2000)
    m.asked(2, 5500)
    m.frame(220, PNG, 3, {"P1": {"accel", "left", "hop"}, "P2": set()}, facts(t=4470))
    s = m.state()
    assert s["frame"]["n"] == 220 and s["frame"]["src"].startswith("data:image/png;base64,")
    assert s["tape"] == {"decision": 2, "decisions_total": None, "frame_index": 3}
    assert s["header"]["race_time_cs"] == 4470 and s["header"]["real_time_s"] == 3.5
    assert s["panels"]["left"]["holding"] == ["left", "accel", "hop"] and s["panels"]["right"]["holding"] == []
    m.skipped(221, PNG)
    assert m.state()["tape"]["frame_index"] is None and m.state()["panels"]["left"]["holding"] == []
    assert m.state()["header"]["race_time_cs"] == 4470  # a skipped frame has no facts: the last ones stay


def test_karts_follow_the_facts():
    m = model()
    assert m.state()["karts"]["P1"]["lap"] is None  # no frame yet
    m.frame(1, PNG, 0, {}, facts(t=10, p1=kart(lap=2, place=2, item="banana", coins=7), p2=kart(driver="luigi")))
    k = m.state()["karts"]
    assert (k["P1"]["lap"], k["P1"]["place"], k["P1"]["item"], k["P1"]["coins"]) == (2, 2, "banana", 7)
    assert k["P2"]["driver"] == "luigi" and k["P2"]["color"] == "#3fbf4f"
    assert m.state()["course"]["laps_total"] == 5


def test_lap_splits():
    m = model()
    for t, l1, l2 in [(0, 1, 1), (2000, 1, 1), (2150, 2, 1), (2300, 2, 2), (4500, 3, 2)]:
        m.frame(t, PNG, 0, {}, facts(t, kart(lap=l1), kart(lap=l2)))
    m.frame(9000, PNG, 0, {}, facts(9000, kart(lap=3, finished=True), kart(lap=2)))
    k = m.state()["karts"]
    assert k["P1"]["splits"] == [2150, 2350, 4500] and k["P2"]["splits"] == [2300]


def test_splits_unknown_before_a_resume():
    m = model()
    m.frame(1, PNG, 0, {}, facts(5000, kart(lap=3), kart(lap=2)))  # a resumed leg: lap 3's start was not seen
    m.frame(2, PNG, 0, {}, facts(6000, kart(lap=4), kart(lap=2)))
    assert m.state()["karts"]["P1"]["splits"] == [None, None, None]


def test_course_and_minimap_points():
    m = model(course="donut_plains_1", course_points=[[8, 16], [24, 16]])
    c = m.state()["course"]
    assert c == {"id": "donut_plains_1", "name": "DONUT PLAINS 1", "laps_total": None, "points": [[8, 16], [24, 16]]}
    assert minimap_points([(1, 2), (3, 4), (9, 9), (17, 2)], step=8) == [[0, 0], [8, 8], [16, 0]]
    assert minimap_points([]) == []


def test_real_time_seed_and_pure_json():
    m = model(real_time_ms=4000)
    m.asked(1, 90000)  # the first question of a (resumed) stretch adds nothing
    assert m.state()["header"]["real_time_s"] == 4.0
    m.asked(2, 91500)
    assert m.state()["header"]["real_time_s"] == 5.5
    assert m.state()["header"]["score"] == [1, 0] and m.state()["panels"]["left"]["legs_won"] == 1
    m.frame(1, PNG, 0, {}, facts())
    json.dumps(m.state())


def test_real_time_leaves_out_the_pause():
    """REAL TIME sums the gaps between questions; the gap across a pause and its resume is not counted."""
    m = model()
    for d, wall in [(1, 1000), (2, 3000), (3, 6000)]:
        ask_answer(m, d, ok("A.", 1.0), ok("B.", 1.0), wall)
    assert m.state()["header"]["real_time_s"] == 5.0
    m.resumed()
    m.asked(4, 3_600_000)  # an hour later
    assert m.state()["header"]["real_time_s"] == 5.0
    m.asked(5, 3_602_000)
    assert m.state()["header"]["real_time_s"] == 7.0


def test_tape_real_time_matches_the_model():
    from referee.tape import tape_real_time_ms

    recs = [{"type": "decision", "wall_asked": 1000}, {"type": "skip"}, {"type": "decision", "wall_asked": 3000},
            {"type": "resume", "wall": 50000}, {"type": "decision", "wall_asked": 60000},
            {"type": "decision", "wall_asked": 64000}]
    m = model()
    for r in recs:
        if r["type"] == "resume":
            m.resumed()
        elif r["type"] == "decision":
            m.asked(1, r["wall_asked"])
    assert tape_real_time_ms(recs) == m.real_ms == 6000 and tape_real_time_ms([]) == 0


def test_battle_facts_show_balloons_and_no_laps():
    m = model()
    bk = lambda **kw: kart(lap=None, place=None, coins=None, **kw)
    m.frame(1, PNG, 0, {}, facts(0, bk(balloons=3), bk(driver="luigi", balloons=3), mode="battle"))
    m.frame(2, PNG, 1, {}, facts(500, bk(balloons=3, item="red_shell"), bk(driver="luigi", balloons=2), mode="battle"))
    s = m.state()
    assert (s["karts"]["P1"]["balloons"], s["karts"]["P2"]["balloons"]) == (3, 2)
    assert s["karts"]["P1"]["lap"] is None and s["karts"]["P1"]["splits"] == s["karts"]["P2"]["splits"] == []
    assert s["course"]["laps_total"] is None
    json.dumps(s)


def test_minimap_grows_with_the_karts_own_positions():
    m = model(course="donut_plains_1")  # the first leg of a course: no tapes, so no shape yet
    assert m.state()["course"]["points"] == []
    m.frame(1, PNG, 0, {}, facts(10, kart(x=100, y=200), kart(x=300, y=-5)))
    m.frame(2, PNG, 0, {}, facts(11, kart(x=103, y=205), kart(x=300, y=-5)))  # same cells: nothing new
    assert m.state()["course"]["points"] == [[96, 200], [296, -8]]
    m.frame(3, PNG, 0, {}, facts(12, kart(x=120, y=200), kart(x=300, y=-5)))
    assert m.state()["course"]["points"] == [[96, 200], [120, 200], [296, -8]]
    m.skipped(4, PNG)  # a skipped frame has no facts
    m.course_points = [[0, 0]]  # the tapes' shape arrives late: merged, not replacing
    assert m.state()["course"]["points"] == [[0, 0], [96, 200], [120, 200], [296, -8]]

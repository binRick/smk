"""Event detection from hand-built telemetry rows."""
from analysis.events import detect_events
from referee.facts import KART_FIELDS, TELEMETRY_FIELDS

BASE = {"x": 0, "y": 0, "heading": 0, "speed": 10, "lap": 1, "place": 1, "coins": 0, "item": None, "balloons": None,
        "state": "driving", "finished": False}


def row(frame, p1=None, p2=None):
    d = {"frame": frame, "race_time_cs": frame * 2}
    for side, over in (("p1", p1 or {}), ("p2", p2 or {})):
        for k in KART_FIELDS:
            d[f"{side}_{k}"] = {**BASE, "place": 1 if side == "p1" else 2, **over}[k]
    return [d[f] for f in TELEMETRY_FIELDS]


def kinds(rows):
    return [(e.side, e.kind, e.detail) for e in detect_events(TELEMETRY_FIELDS, rows)]


def test_constant_stream_has_no_events():
    assert detect_events(TELEMETRY_FIELDS, [row(f) for f in range(20)]) == []


def test_lap_event_per_increment_with_split():
    rows = [row(0), row(10), row(20, p1={"lap": 2}), row(30, p1={"lap": 2}), row(50, p1={"lap": 3})]
    assert kinds(rows) == [("P1", "lap", {"lap": 2, "split_cs": 40}), ("P1", "lap", {"lap": 3, "split_cs": 60})]


def test_overtake_only_on_place_change():
    rows = [row(0), row(1), row(2, p1={"place": 2}, p2={"place": 1}), row(3, p1={"place": 2}, p2={"place": 1})]
    assert kinds(rows) == [("P1", "overtake", {"place": 2, "was": 1}), ("P2", "overtake", {"place": 1, "was": 2})]


def test_balloon_lost_reports_left():
    rows = [row(0, p2={"balloons": 3}), row(1, p2={"balloons": 3}), row(2, p2={"balloons": 2}), row(3, p2={"balloons": 1})]
    assert kinds(rows) == [("P2", "balloon_lost", {"left": 2}), ("P2", "balloon_lost", {"left": 1})]


def test_item_hit_fall_finish():
    rows = [row(0), row(1, p1={"item": "roulette"}), row(2, p1={"item": "banana"}), row(3, p1={"item": None}),
            row(4, p1={"state": "spun_out"}), row(5, p2={"state": "fallen"}), row(6, p1={"finished": True})]
    assert kinds(rows) == [("P1", "item_got", {"item": "banana"}), ("P1", "item_used", {"item": "banana"}),
                           ("P1", "hit", {}), ("P2", "fall", {}), ("P1", "finish", {"time_cs": 12})]


def test_fields_missing_give_no_events_of_their_kind():
    fields = tuple(f for f in TELEMETRY_FIELDS if "balloons" not in f)
    rows = [[v for f, v in zip(TELEMETRY_FIELDS, row(i)) if f in fields] for i in range(3)]
    assert detect_events(fields, rows) == []

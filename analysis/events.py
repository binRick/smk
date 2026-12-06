"""Events found in a leg's telemetry (laps, overtakes, items, hits, falls, balloons, finishes) and the numbers a leg's
analysis.json holds."""
import json
import statistics
from dataclasses import asdict, dataclass, field
from pathlib import Path

from referee.facts import TELEMETRY_FIELDS
from referee.tape import TapeReader

SIDES = ("P1", "P2")


@dataclass
class Event:
    frame: int
    race_time_cs: int
    side: str
    kind: str  # lap | overtake | item_got | item_used | hit | fall | balloon_lost | finish
    detail: dict = field(default_factory=dict)


def detect_events(fields: tuple[str, ...], rows: list[list]) -> list[Event]:
    """Events from consecutive telemetry rows (columns named by fields). A kart field the tape does not have gives no
    events of its kind. A constant row stream gives none."""
    col = {name: i for i, name in enumerate(fields)}
    events: list[Event] = []
    lap_start = dict.fromkeys(SIDES, 0)  # race_time_cs when the current lap began

    def val(row, side, key):
        i = col.get(f"{side.lower()}_{key}")
        return None if i is None else row[i]

    for prev, row in zip(rows, rows[1:]):
        frame, t = row[col["frame"]], row[col["race_time_cs"]]
        for side in SIDES:
            def add(kind, **detail):
                events.append(Event(frame, t, side, kind, detail))

            a, b = (val(prev, side, "lap"), val(row, side, "lap"))
            if a is not None and b is not None and b > a:
                add("lap", lap=b, split_cs=t - lap_start[side])
                lap_start[side] = t
            a, b = (val(prev, side, "place"), val(row, side, "place"))
            if a is not None and b is not None and a != b:
                add("overtake", place=b, was=a)
            a, b = (val(prev, side, "item"), val(row, side, "item"))
            if a != b:
                if b not in (None, "roulette"):
                    add("item_got", item=b)
                elif b is None and a not in (None, "roulette"):
                    add("item_used", item=a)
            a, b = (val(prev, side, "state"), val(row, side, "state"))
            if a != b and b == "spun_out":
                add("hit")
            elif a != b and b == "fallen":
                add("fall")
            a, b = (val(prev, side, "balloons"), val(row, side, "balloons"))
            if a is not None and b is not None and b < a:
                add("balloon_lost", left=b)
            if val(prev, side, "finished") is False and val(row, side, "finished") is True:
                add("finish", time_cs=t)
    return events


def _think(records: list[dict]) -> dict:
    out = {}
    for side in SIDES:
        answers = [r["answers"][side] for r in records if r["type"] == "decision" and side in (r.get("answers") or {})]
        secs = sorted(a["seconds"] for a in answers if a.get("seconds") is not None)
        out[side] = {
            "median": statistics.median(secs) if secs else None,
            "p90": secs[min(len(secs) - 1, int(0.9 * len(secs)))] if secs else None,
            "late": sum(a.get("status") == "late" for a in answers),
            "broken": sum(a.get("status") == "broken" for a in answers),
        }
    return out


def leg_analysis(leg_dir: Path) -> dict:
    """Analyse a leg tape and write <leg_dir>/analysis/analysis.json."""
    leg_dir = Path(leg_dir)
    tape = TapeReader(leg_dir)
    fields = tuple(tape.meta.get("telemetry_fields") or TELEMETRY_FIELDS)
    rows = tape.telemetry()
    events = detect_events(fields, rows)
    col = {name: i for i, name in enumerate(fields)}
    speeds = {s: [r[col[f"{s.lower()}_speed"]] for r in rows] if f"{s.lower()}_speed" in col else [] for s in SIDES}
    count = lambda kind: {s: sum(e.kind == kind and e.side == s for e in events) for s in SIDES}  # noqa: E731
    timeline, last = [], None
    if "p1_place" in col and "p2_place" in col:
        for r in rows:
            cur = [r[col["p1_place"]], r[col["p2_place"]]]
            if cur != last:
                timeline.append([r[col["race_time_cs"]], *cur])
                last = cur
    result = {
        "leg_id": tape.meta.get("leg_id"), "mode": tape.meta.get("mode"), "course": tape.meta.get("course"),
        "events": [asdict(e) for e in events],
        "laps": {s: [e.detail["split_cs"] for e in events if e.kind == "lap" and e.side == s] for s in SIDES},
        "top_speed": {s: max(v, default=None) for s, v in speeds.items()},
        "mean_speed": {s: (sum(v) / len(v) if v else None) for s, v in speeds.items()},
        "items_used": count("item_used"), "hits": count("hit"), "falls": count("fall"),
        "think_s": _think(tape.effective_records()),
        "place_timeline": timeline,
    }
    out = leg_dir / "analysis"
    out.mkdir(exist_ok=True)
    (out / "analysis.json").write_text(json.dumps(result, indent=1))
    return result

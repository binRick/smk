"""ScreenState v1: what the broadcast screen draws, as a pure function of the referee's events.

No I/O and no clock reads: callers pass wall_ms, so a replay fed the same events gives the same states as the live run.

REAL TIME is per leg: the wall time between consecutive asked() events, summed, leaving out the gap across a pause
and its resume (the first question after a resume adds nothing). Live and replay both use exactly this
(referee.tape.tape_real_time_ms counts it from a tape).

Claude's panel is always on the left, whichever seat it has; colours follow the seat (P1 Mario red, P2 Luigi green).
"""
import base64
import statistics
from dataclasses import dataclass

from referee.buttons import GAME_BUTTONS
from referee.player import Answer

SPARK_MAX = 36
PREVIOUS_MAX = 2
SIDES = ("P1", "P2")
COLORS = {"P1": "#e8423a", "P2": "#3fbf4f"}
CLAUDE = "claude"  # the player whose panel is always on the left
MINIMAP_STEP = 8  # course units per minimap cell (a course is 1024 units across)
KART_KEYS = ("driver", "x", "y", "heading", "speed", "lap", "place", "coins", "item", "balloons", "state", "finished")


@dataclass(frozen=True)
class SeatInfo:
    ai: str
    model: str
    effort: str
    side: str  # "P1" or "P2"
    driver: str
    player: str = ""  # "claude", "chatgpt" or a dummy label


def _ordered(buttons) -> list[str]:
    return [b for b in GAME_BUTTONS if b in buttons]


class _Side:
    def __init__(self, seat: SeatInfo):
        self.seat = seat
        self.current: dict | None = None
        self.previous: list[dict] = []
        self.holding: list[str] = []
        self.plan: list[list[str]] = []
        self.plan_status = "pending"
        self.pending_since_ms: int | None = None
        self.spark: list[float] = []
        self.ok_seconds: list[float] = []
        self.total = self.late = self.broken = 0

    def asked(self, wall_ms: int) -> None:
        self.pending_since_ms = wall_ms
        self.plan_status = "pending"  # the old plan stays until the new answer replaces it

    def answered(self, decision: int, a: Answer, n_frames: int) -> None:
        status = a.status if a.status in ("ok", "late") else "broken"
        if self.current is not None:
            self.previous = ([self.current] + self.previous)[:PREVIOUS_MAX]
        say = a.reply.say if status == "ok" and a.reply else ""
        self.current = {"decision": decision, "say": say, "seconds": a.seconds, "status": status}
        self.plan = [_ordered(f) for f in a.reply.frames] if status == "ok" else [[] for _ in range(n_frames)]
        self.plan_status = status
        self.pending_since_ms = None
        self.spark = (self.spark + [a.seconds])[-SPARK_MAX:]
        self.total += 1
        if status == "ok":
            self.ok_seconds.append(a.seconds)
        elif status == "late":
            self.late += 1
        else:
            self.broken += 1

    def panel(self, legs_won: int) -> dict:
        s = self.seat
        return {
            "ai": s.ai, "model": s.model, "effort": s.effort, "side": s.side, "driver": s.driver,
            "driver_label": s.driver.upper(), "color": COLORS[s.side],
            "legs_won": legs_won, "current": dict(self.current) if self.current else None,
            "previous": [dict(p) for p in self.previous], "holding": list(self.holding),
            "plan": [list(f) for f in self.plan], "plan_status": self.plan_status,
            "pending_since_ms": self.pending_since_ms, "spark": list(self.spark),
            "stats": {"answered": len(self.ok_seconds), "total": self.total,
                      "median_s": statistics.median(self.ok_seconds) if self.ok_seconds else None,
                      "late": self.late, "broken": self.broken},
        }


def minimap_points(points, step: int = MINIMAP_STEP) -> list[list[int]]:
    """Course points for the minimap: each snapped to a step-unit cell, one per cell, sorted."""
    return [list(p) for p in sorted({(x // step * step, y // step * step) for x, y in points})]


class _Kart:
    """One kart's latest facts and its lap splits (race time per completed lap, in cs; None when the lap's start
    was not seen, as after a resume)."""

    def __init__(self):
        self.facts: dict = dict.fromkeys(KART_KEYS)
        self.splits: list[int | None] = []
        self.lap_start: int | None = None

    def update(self, k: dict, race_time_cs: int) -> None:
        lap, was = k["lap"], self.facts["lap"]
        if lap is None:  # Battle: no laps, so no splits
            pass
        elif was is None:  # the first facts seen: lap 1 started at 0; a later lap's start is unknown
            self.splits = [None] * max(0, lap - 1)
            self.lap_start = 0 if lap == 1 else None
        elif lap > was:
            self.splits += [None if self.lap_start is None else race_time_cs - self.lap_start] + [None] * (lap - was - 1)
            self.lap_start = race_time_cs
        if k["finished"] and not self.facts["finished"] and self.lap_start is not None:
            self.splits.append(race_time_cs - self.lap_start)
        self.facts = {key: k.get(key) for key in KART_KEYS}

    def state(self, side: str) -> dict:
        return {**self.facts, "side": side, "color": COLORS[side], "splits": list(self.splits)}


class ScreenModel:
    """One leg's worth of screen state. Implements the ScreenSink calls and nothing else."""

    def __init__(self, header_label: str, score: tuple[int, int], p1: SeatInfo, p2: SeatInfo, fps: float, mode: str,
                 *, course: str = "", course_points: list[list[int]] | None = None, real_time_ms: int = 0,
                 frames_per_decision: int = 12):
        """score: legs won, in seat order. course_points: the minimap's course shape (minimap_points), [] for blank.
        real_time_ms: REAL TIME already played in this leg before now (non-zero when a paused leg resumes)."""
        self.header_label, self.score, self.fps, self.mode = header_label, {"P1": score[0], "P2": score[1]}, fps, mode
        self.course = course
        self._base_points = {(p[0], p[1]) for p in course_points or []}  # already snapped to cells
        self._seen_cells: set[tuple[int, int]] = set()  # cells this leg's karts have been in
        self._points: list[list[int]] | None = None  # the merged, sorted shape; None when it must be rebuilt
        self.left, self.right = ("P2", "P1") if p2.player == CLAUDE and p1.player != CLAUDE else ("P1", "P2")
        self.karts = {s: _Kart() for s in SIDES}
        self.race_time_cs: int | None = None
        self.laps_total: int | None = None
        self.real_ms = real_time_ms
        self._last_asked_ms: int | None = None  # None: the next asked() starts a stretch of play
        self.n_frames = frames_per_decision
        self.sides = {"P1": _Side(p1), "P2": _Side(p2)}
        self.decision = 0
        self.frame_index: int | None = None
        self.frame_n: int | None = None
        self.png: bytes | None = None

    @property
    def course_points(self) -> list[list[int]]:
        """The minimap's course shape: the tapes' points plus every cell this leg's karts have driven through."""
        if self._points is None:
            self._points = [list(p) for p in sorted(self._base_points | self._seen_cells)]
        return self._points

    @course_points.setter
    def course_points(self, points) -> None:
        self._base_points = {(p[0], p[1]) for p in points or []}
        self._points = None

    def _note_position(self, k: dict) -> None:
        """Add the kart's grid cell to the course shape the first time a kart is in it (one set lookup a frame)."""
        x, y = k.get("x"), k.get("y")
        if x is None or y is None:
            return
        cell = (x // MINIMAP_STEP * MINIMAP_STEP, y // MINIMAP_STEP * MINIMAP_STEP)
        if cell not in self._seen_cells:
            self._seen_cells.add(cell)
            if cell not in self._base_points:
                self._points = None

    def asked(self, decision: int, wall_ms: int) -> None:
        if self._last_asked_ms is not None:
            self.real_ms += max(0, wall_ms - self._last_asked_ms)
        self._last_asked_ms = wall_ms
        self.decision = decision
        for s in self.sides.values():
            s.asked(wall_ms)

    def resumed(self) -> None:
        """The leg went on after a pause: the gap until the next asked() is not REAL TIME."""
        self._last_asked_ms = None

    def answered(self, decision: int, answers: dict[str, Answer]) -> None:
        self.decision = decision
        for side, a in answers.items():
            self.sides[side].answered(decision, a, self.n_frames)

    def frame(self, n: int, png: bytes, frame_index: int | None, holding: dict[str, set],
              facts: dict | None = None) -> None:
        """facts: the frame's Facts.to_json(); None (a skipped frame) keeps the last ones."""
        self.frame_n, self.png, self.frame_index = n, png, frame_index
        for side, s in self.sides.items():
            s.holding = _ordered(holding.get(side, ()))
        if facts is not None:
            self.race_time_cs, self.laps_total = facts["race_time_cs"], facts["laps_total"]
            for side in SIDES:
                self.karts[side].update(facts[side.lower()], facts["race_time_cs"])
                self._note_position(facts[side.lower()])

    def skipped(self, n: int, png: bytes) -> None:
        self.frame(n, png, None, {})

    def state(self) -> dict:
        real = self.real_ms / 1000
        src = "" if self.png is None else "data:image/png;base64," + base64.b64encode(self.png).decode()
        return {
            "v": 1, "mode": self.mode,
            "header": {"label": self.header_label, "score": [self.score[self.left], self.score[self.right]],
                       "race_time_cs": self.race_time_cs, "real_time_s": round(real, 3)},
            "frame": {"n": self.frame_n, "src": src},
            "tape": {"decision": self.decision, "decisions_total": None, "frame_index": self.frame_index},
            "panels": {"left": self.sides[self.left].panel(self.score[self.left]),
                       "right": self.sides[self.right].panel(self.score[self.right])},
            "course": {"id": self.course, "name": self.course.replace("_", " ").upper(), "laps_total": self.laps_total,
                       "points": [list(p) for p in self.course_points]},
            "karts": {s: self.karts[s].state(s) for s in SIDES},
        }

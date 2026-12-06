"""The episode runner and the series: an episode is one course played twice with the seats swapped, recorded under one
folder and resumable at any point; the scoring and the series scoreboard follow spec 7.1."""
import json
import os
from dataclasses import asdict
from pathlib import Path

from referee.config import Config
from referee.emulator import Emulator
from referee.leg import LegResult, LegSpec, ScreenSink, Seat, run_leg
from referee.menus import start_state_path
from referee.tape import TapeReader

ENTRANTS = ("claude", "chatgpt")
LEG_SEATS = {1: "claude", 2: "chatgpt"}  # the entrant in P1 for each leg; the other is P2
DRIVERS = {"P1": "mario", "P2": "luigi"}  # P1 is always Mario, P2 always Luigi
SIDES = ("P1", "P2")
BALLOONS = 3  # balloons each kart starts a Battle leg with
EPISODE_FORMAT = 1  # episode.json layout


class EpisodeFormatError(ValueError):
    """An episode.json this referee cannot continue."""


def _other(entrant: str, entrants: tuple[str, str] = ENTRANTS) -> str:
    return entrants[1 - entrants.index(entrant)]


def episode_outcome(mode: str, legs: list[dict], entrants: tuple[str, str] = ENTRANTS) -> dict:
    """Score an episode from its legs ({"P1": entrant, "P2": entrant, "result": asdict(LegResult)}); paused legs do
    not count. Most legs won takes the episode; when equal, Match Race goes to the faster winning time (only a leg's
    winner has a finish time; a win at the race cap counts the cap time) and Battle to the more balloons popped over
    both legs (3 less the opponent's balloons left at the end); still equal, the episode is a draw (winner None)."""
    legs_won = dict.fromkeys(entrants, 0)
    total_time = dict.fromkeys(entrants, 0)
    popped = dict.fromkeys(entrants, 0)
    for leg in legs:
        r = leg["result"]
        if r["status"] != "complete":
            continue
        seat = {"P1": leg["P1"], "P2": leg["P2"]}
        won = seat.get(r["winner"])
        if won is not None:
            legs_won[won] += 1
            if mode == "race":
                total_time[won] += r["time_cs"][r["winner"]]
        for side, entrant in seat.items():
            left = r["balloons"].get(_other_side(side))
            if mode == "battle" and left is not None:
                popped[entrant] += BALLOONS - left
    a, b = entrants
    winner, tiebreak = None, None
    if legs_won[a] != legs_won[b]:
        winner = a if legs_won[a] > legs_won[b] else b
    elif mode == "race":
        if total_time[a] and total_time[b] and total_time[a] != total_time[b]:
            winner, tiebreak = (a if total_time[a] < total_time[b] else b), "time"
    elif popped[a] != popped[b]:
        winner, tiebreak = (a if popped[a] > popped[b] else b), "popped"
    out = {"winner": winner, "legs_won": legs_won, "tiebreak": tiebreak}
    out.update(total_time_cs=total_time) if mode == "race" else out.update(popped=popped)
    return out


def _other_side(side: str) -> str:
    return "P2" if side == "P1" else "P1"


def _course_name(course: str) -> str:
    return course.replace("_", " ").upper()


class EpisodeState:
    """What has been played in one episode, persisted as episode.json. A paused leg is listed but does not count.

    specs maps each entrant to its player spec. In an episode the entrants are "claude" and "chatgpt" and their seats
    swap between the legs; in practice the entrants are the seats themselves ("P1", "P2"), which never change, and
    nothing is scored. Scores and winners are kept per entrant, never per seat."""

    def __init__(self, cfg: Config, no: int, mode: str, course: str, specs: dict[str, str],
                 legs: list[dict] | None = None, practice_legs: int | None = None):
        self.cfg, self.no, self.mode, self.course = cfg, no, mode, course
        self.specs = dict(specs)
        self.practice_legs = practice_legs  # None for an episode; the number of legs of a practice run
        if set(self.specs) != set(self.entrants):
            raise ValueError(f"entrants must be {', '.join(self.entrants)}, not {', '.join(self.specs)}")
        self.legs: list[dict] = legs or []

    @property
    def practice(self) -> bool:
        return self.practice_legs is not None

    @property
    def entrants(self) -> tuple[str, str]:
        return SIDES if self.practice else ENTRANTS

    # --- persistence ---------------------------------------------------------------------------------------------
    def to_json(self) -> dict:
        return {"format": EPISODE_FORMAT, "no": self.no, "mode": self.mode, "course": self.course,
                "entrants": self.specs, "practice_legs": self.practice_legs, "legs": self.legs}

    def save(self, episode_dir: Path) -> None:
        episode_dir = Path(episode_dir)
        episode_dir.mkdir(parents=True, exist_ok=True)
        tmp = episode_dir / "episode.json.tmp"
        tmp.write_text(json.dumps(self.to_json(), indent=1))
        os.replace(tmp, episode_dir / "episode.json")

    @classmethod
    def load(cls, cfg: Config, episode_dir: Path) -> "EpisodeState":
        path = Path(episode_dir) / "episode.json"
        d = json.loads(path.read_text())
        if d.get("format") != EPISODE_FORMAT:
            raise EpisodeFormatError(f"{path} has format {d.get('format')!r}; this referee reads {EPISODE_FORMAT}")
        return cls(cfg, d["no"], d["mode"], d["course"], d["entrants"], d["legs"], d.get("practice_legs"))

    # --- the schedule --------------------------------------------------------------------------------------------
    def _complete(self) -> list[dict]:
        return [g for g in self.legs if g["result"]["status"] == "complete"]

    def _leg_count(self) -> int:
        return self.practice_legs if self.practice else len(LEG_SEATS)

    def _plan_next(self) -> dict | None:
        """The next leg to play (a paused one is played again): its number and the entrant in each seat. A complete
        leg is never replayed."""
        done = {g["leg_no"] for g in self._complete()}
        for n in range(1, self._leg_count() + 1):
            if n not in done:
                p1 = "P1" if self.practice else LEG_SEATS[n]
                return {"leg_no": n, "P1": p1, "P2": _other(p1, self.entrants)}
        return None

    def leg_id(self, leg_no: int) -> str:
        return f"practice-leg{leg_no}" if self.practice else f"ep{self.no}-leg{leg_no}"

    def legs_won(self) -> dict[str, int]:
        return episode_outcome(self.mode, self.legs, self.entrants)["legs_won"]

    def header_label(self, leg_no: int) -> str:
        if self.practice:
            return f"PRACTICE · {_course_name(self.course)} · LEG {leg_no}"
        return f"EPISODE {self.no} · {_course_name(self.course)} · LEG {leg_no}"

    def _seat(self, entrant: str, side: str) -> Seat:
        spec = self.specs[entrant]
        if not self.practice:
            return Seat(entrant, spec, DRIVERS[side])
        name = Path(spec).name  # practice: a copy of a player folder keeps its name
        return Seat(name if name in self.cfg.players else f"dummy-{side.lower()}", spec, DRIVERS[side])

    def next_leg(self) -> LegSpec | None:
        plan = self._plan_next()
        if plan is None:
            return None
        won = self.legs_won()
        return LegSpec(
            leg_id=self.leg_id(plan["leg_no"]), episode_no=self.no, leg_no=plan["leg_no"], mode=self.mode,
            course=self.course, p1=self._seat(plan["P1"], "P1"), p2=self._seat(plan["P2"], "P2"),
            start_state=start_state_path(self.cfg, self.mode, self.course),
            header_label=self.header_label(plan["leg_no"]), score=(won[plan["P1"]], won[plan["P2"]]))  # seat order

    def record(self, result: LegResult) -> None:
        """Note a leg's result. A paused leg is listed as paused (and played again); a complete one is final."""
        prior = next((g for g in self.legs if g["result"]["leg_id"] == result.leg_id), None)
        if prior and prior["result"]["status"] == "complete":
            return  # a finished leg is never rewritten
        plan = self._plan_next()
        if plan is None or self.leg_id(plan["leg_no"]) != result.leg_id:
            raise ValueError(f"{result.leg_id} is not the next leg")
        entry = {"leg_id": result.leg_id, "leg_no": plan["leg_no"], "P1": plan["P1"], "P2": plan["P2"],
                 "result": asdict(result)}
        self.legs = [g for g in self.legs if g["result"]["leg_id"] != result.leg_id] + [entry]

    def paused(self) -> dict | None:
        return next((g for g in self.legs if g["result"]["status"] == "paused"), None)

    def outcome(self) -> dict:
        return episode_outcome(self.mode, self.legs, self.entrants)

    def over(self) -> bool:
        return self._plan_next() is None


async def run_episode(cfg: Config, episode_dir: Path, state: EpisodeState, screen: ScreenSink | None = None,
                      emu: Emulator | None = None) -> EpisodeState:
    """Play the legs still to play, stopping at the first paused one. Leg folders already on disk are used as they
    are: a finished one is read, an unfinished one is resumed, so this also continues an interrupted episode.
    Pass emu to reuse an emulator (a process may hold only one); otherwise one is made and closed here."""
    episode_dir = Path(episode_dir)
    state.save(episode_dir)
    os.chmod(episode_dir, 0o700)  # the episode folder holds the tapes: the operator's only
    own = emu is None
    emu = emu or Emulator(cfg)
    try:
        while (spec := state.next_leg()) is not None:
            leg_dir = episode_dir / spec.leg_id
            reader = TapeReader(leg_dir) if (leg_dir / "meta.json").exists() else None
            if reader is not None and (done := reader.result()) is not None:
                result = LegResult(**done)
            else:
                result = await run_leg(emu, spec, cfg, leg_dir, screen, resume=reader is not None)
            state.record(result)
            state.save(episode_dir)
            if result.status == "paused":
                break
    finally:
        if own:
            emu.close()
    return state


async def resume_episode(cfg: Config, episode_dir: Path, screen: ScreenSink | None = None,
                         emu: Emulator | None = None) -> EpisodeState:
    """Continue an episode folder from wherever it stopped (paused, killed or not yet started on the next leg)."""
    state = EpisodeState.load(cfg, Path(episode_dir))
    return await run_episode(cfg, Path(episode_dir), state, screen, emu)


def episode_state(cfg: Config, no: int, claude_spec: str, chatgpt_spec: str) -> EpisodeState:
    """The configured episode number no between the two entrants; the seats are derived per leg."""
    d = next((e for e in cfg.episodes if e.no == no), None)
    if d is None:
        raise ValueError(f"no episode {no} in smk.toml [[series.episodes]]")
    return EpisodeState(cfg, d.no, d.mode, d.course, {"claude": claude_spec, "chatgpt": chatgpt_spec})


def practice_state(cfg: Config, p1_spec: str, p2_spec: str, mode: str, course: str, legs: int) -> EpisodeState:
    """Any players, any number of legs on one course, seats never swapped, nothing scored."""
    return EpisodeState(cfg, 0, mode, course, {"P1": p1_spec, "P2": p2_spec}, practice_legs=legs)


def series_scoreboard(cfg: Config, tapes_root: Path) -> dict:
    """The series so far, read from tapes_root/ep<N>/episode.json for each configured episode. An episode counts once
    both its legs are complete. Leader: most episodes won, then most legs won; None when level."""
    episodes = []
    won, won_race, won_battle, legs_won = (dict.fromkeys(ENTRANTS, 0) for _ in range(4))
    for e in cfg.episodes:
        row = {"no": e.no, "mode": e.mode, "course": e.course, "status": "pending", "winner": None, "tiebreak": None}
        path = Path(tapes_root) / f"ep{e.no}" / "episode.json"
        if path.exists():
            try:
                s = EpisodeState.load(cfg, path.parent)
                o = s.outcome()
            except (json.JSONDecodeError, EpisodeFormatError, OSError, KeyError) as err:  # one bad episode.json is one bad row
                row.update(status="error", error=f"{type(err).__name__}: {err}")
                episodes.append(row)
                continue
            row.update(status="complete" if s.over() else "paused" if s.paused() else "started",
                       legs_won=o["legs_won"], tiebreak=o["tiebreak"])
            for k in ("total_time_cs", "popped"):
                if k in o:
                    row[k] = o[k]
            for ent in ENTRANTS:
                legs_won[ent] += o["legs_won"][ent]
            if s.over():
                row["winner"] = o["winner"]
                if o["winner"]:
                    won[o["winner"]] += 1
                    (won_race if e.mode == "race" else won_battle)[o["winner"]] += 1
        episodes.append(row)
    a, b = ENTRANTS
    leader = None
    for table in (won, legs_won):
        if table[a] != table[b]:
            leader = a if table[a] > table[b] else b
            break
    return {"episodes": episodes, "won": won, "won_race": won_race, "won_battle": won_battle, "legs_won": legs_won,
            "leader": leader}

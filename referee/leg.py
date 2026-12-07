"""The leg runner: the decision loop that asks both players, applies their buttons, records per-frame telemetry and
writes the tape, and the rules that end a leg (spec §7.3)."""
import asyncio
import hashlib
import logging
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, Protocol

from referee import protocol
from referee.buttons import GAME_BUTTONS
from referee.config import Config
from referee.emulator import Emulator
from referee.facts import FACTS_VERSION, TELEMETRY_FIELDS, Facts, Kart, accepts_input, read_facts, telemetry_row
from referee.player import (Answer, PlayerDown, PlayerProcess, clear_stale, player_command, player_run_as,
                            run_as_cleanup)
from referee.tape import TapeReader, TapeWriter, shots_dir, tape_real_time_ms

SIDES = ("P1", "P2")
MAX_SKIP_FRAMES = 600  # most frames in one skip record
MAX_LEG_FRAMES = 36000  # an attempt (a leg, or its part after a resume) this long without ending pauses as "stuck"
SCORING_SETTLE_S = 0.2  # before a leg is scored, time for a player's exit to be noticed
FRAMES_PER_SECOND = 60  # the caps are set in frames; the race clock they are measured on counts hundredths
# folders player_hash leaves out, at any depth; HASH_PROGRAM below holds a copy of this set (keep the two the same)
HASH_IGNORED = frozenset({"logs", "__pycache__", ".git"})

log = logging.getLogger(__name__)

End = Literal["finished", "race_cap", "battle_over", "battle_cap"]


@dataclass(frozen=True)
class Seat:
    player: str  # "claude", "chatgpt" or a dummy label
    spec: str  # player folder or dummy spec, as for player_command
    driver: str


@dataclass(frozen=True)
class LegSpec:
    leg_id: str
    episode_no: int
    leg_no: int
    mode: str  # "race" or "battle"
    course: str
    p1: Seat
    p2: Seat
    start_state: Path
    header_label: str
    score: tuple[int, int]


@dataclass(frozen=True)
class LegResult:
    leg_id: str
    status: Literal["complete", "paused"]
    winner: Literal["P1", "P2"] | None
    end: End | None  # how a complete leg ended; None while paused
    time_cs: dict[str, int]  # race time on the leg's last frame (the winner's finish time when it ended at a finish)
    finished: dict[str, bool]
    balloons: dict[str, int | None]  # battle: balloons left at the end; race: None
    decisions: int  # completed decisions on the tape (after any rollback)
    paused_reason: str | None
    paused_player: str | None  # "P1", "P2", "P1,P2", or None when no player is to blame
    winner_player: str | None = None  # the winning seat's player ("claude", "chatgpt", a dummy label), or None


class ScreenSink(Protocol):
    """Where the live screen gets its news. Every method returns at once; it must never block the referee."""

    def asked(self, decision: int, wall_ms: int) -> None: ...

    def answered(self, decision: int, answers: dict[str, Answer]) -> None: ...

    def frame(self, n: int, png: bytes, frame_index: int, holding: dict[str, set], facts: dict | None = None) -> None:
        ...

    def skipped(self, n: int, png: bytes) -> None: ...


def _cap_cs(frames: int) -> int:
    return frames * 100 // FRAMES_PER_SECOND


def _ahead(p1: Kart, p2: Kart) -> str | None:
    """The kart ahead in a race: more laps, then the better place; None when neither is."""
    k1, k2 = (p1.lap, -p1.place), (p2.lap, -p2.place)
    return "P1" if k1 > k2 else "P2" if k2 > k1 else None


def leg_end(f: Facts, cfg: Config) -> tuple[End, str | None] | None:
    """(how the leg ended, the winning side or None for a draw) when the facts of a frame end the leg, else None.

    Race: the game ends a Match Race at the first finish (it shows WON / LOST), so the first frame a kart has finished
    ends the leg and that kart wins. With no finisher, race time reaching race_cap_frames ends it and the kart ahead
    (lap, then place) wins. Battle: a kart with no balloons left loses; race time (which starts at GO) reaching
    battle_cap_frames ends it, more balloons winning and equal balloons a draw."""
    if f.mode == "race":
        # read_facts derives a race's OVER from the karts (the phase byte stays "racing" on WON / LOST): OVER is
        # exactly "a kart has finished", so checking finished covers OVER too (test_race_over_is_a_finished_kart).
        done = [s for s, k in zip(SIDES, (f.p1, f.p2)) if k.finished]
        if done:
            return "finished", done[0] if len(done) == 1 else _ahead(f.p1, f.p2)
        if f.race_time_cs >= _cap_cs(cfg.race_cap_frames):
            return "race_cap", _ahead(f.p1, f.p2)
        return None
    out = [s for s, k in zip(SIDES, (f.p1, f.p2)) if k.balloons == 0]
    if out:
        return "battle_over", ("P2" if out == ["P1"] else "P1") if len(out) == 1 else None
    if f.race_time_cs >= _cap_cs(cfg.battle_cap_frames):
        b1, b2 = f.p1.balloons, f.p2.balloons
        return "battle_cap", "P1" if b1 > b2 else "P2" if b2 > b1 else None
    return None


def player_hash(folder: Path) -> str:
    """SHA-1 over the player folder's files, sorted by relative path: each file's path and bytes. logs/, __pycache__
    and .git are left out, at any depth."""
    folder = Path(folder)
    h = hashlib.sha1()
    files = sorted(p for p in folder.rglob("*")
                   if p.is_file() and not HASH_IGNORED & set(p.relative_to(folder).parts[:-1]))
    for p in files:
        data = p.read_bytes()
        h.update(f"{p.relative_to(folder).as_posix()}\0{len(data)}\0".encode())
        h.update(data)
    return h.hexdigest()


# player_hash as a stand-alone program, for a folder only its run_as user can read: the system Python, isolated (-I:
# no environment, no user site, not the script's folder), runs this fixed text as that user. Nothing in the player's
# folder is imported or run. test_run_as_hash_matches_player_hash keeps the two the same.
HASH_PROGRAM = r"""
import hashlib, sys
from pathlib import Path
folder = Path(sys.argv[1])
ignored = {"logs", "__pycache__", ".git"}
h = hashlib.sha1()
for p in sorted(p for p in folder.rglob("*") if p.is_file() and not ignored & set(p.relative_to(folder).parts[:-1])):
    data = p.read_bytes()
    h.update(f"{p.relative_to(folder).as_posix()}\0{len(data)}\0".encode())
    h.update(data)
print(h.hexdigest())
"""
SYSTEM_PYTHON = "/usr/bin/python3"
HASH_TIMEOUT_S = 120.0


def run_as_hash_command(user: str, folder: Path) -> list[str]:
    """player_hash of folder, computed as user (allowed by the sudoers rule ops/setup-player-users.sh installs)."""
    return ["sudo", "-n", "-u", user, SYSTEM_PYTHON, "-I", "-c", HASH_PROGRAM, str(folder)]


def _seat_hash(spec: str, cfg: Config, run=subprocess.run) -> str | None:
    """player_hash of a seat's folder; None for a dummy or when it cannot be worked out. A configured player with
    run_as is hashed as its own user (its folder is closed to the operator), with run_as_hash_command; run is the
    subprocess runner (tests pass a fake)."""
    if spec.startswith("dummy:"):
        return None
    folder = (cfg.root / Path(spec).expanduser()).resolve()
    user = player_run_as(spec, cfg)
    if user:
        try:
            p = run(run_as_hash_command(user, folder), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                    timeout=HASH_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("player_hash of %s as %s: %s", spec, user, e)
            return None
        out = p.stdout.strip()
        if p.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", out):
            log.warning("player_hash of %s as %s failed (exit %s): %s", spec, user, p.returncode, p.stderr.strip())
            return None
        return out
    try:
        return player_hash(folder)
    except OSError as e:
        log.warning("player_hash of %s: %s", spec, e)
        return None


def _make_readable_dirs(folder: Path, root: Path | None) -> None:
    """Create folder (and its parents up to root) as 755 folders. Folders of other users are left alone."""
    folder.mkdir(parents=True, exist_ok=True)
    top = root if root is not None else folder
    for d in [folder, *folder.parents]:
        if d.stat().st_uid == os.getuid():
            os.chmod(d, 0o755)
        if d == top or d == d.parent:
            break


def _wall_ms() -> int:
    return int(time.time() * 1000)


def _answer_record(a: Answer) -> dict:
    """seconds is from dispatch to the complete reply line, both on the monotonic clock (t_dispatch, t_receipt)."""
    return {"status": a.status, "seconds": round(a.seconds, 3), "raw": a.raw,
            "say": a.reply.say if a.reply else None, "reason": a.error, "discarded": a.discarded,
            "t_dispatch": None if a.dispatched is None else round(a.dispatched, 4),
            "t_receipt": None if a.received is None else round(a.received, 4)}


def _applied(a: Answer, n_frames: int) -> list[list[str]]:
    """The buttons held on each frame: the reply's if it is valid, otherwise nothing (a bad answer stands still)."""
    if a.status != "ok":
        return [[] for _ in range(n_frames)]
    return [[b for b in GAME_BUTTONS if b in held] for held in a.reply.frames]


def _meta(spec: LegSpec, cfg: Config, emu: Emulator) -> dict:
    def seat(s: Seat) -> dict:
        info = cfg.players.get(s.player)
        return {"player": s.player, "spec": s.spec, "driver": s.driver,
                "model": info.model if info else None, "effort": info.effort if info else None,
                "player_hash": _seat_hash(s.spec, cfg)}

    return {
        "rom_sha1": cfg.rom_sha1, "core_sha1": cfg.core_sha1, "leg_id": spec.leg_id, "episode_no": spec.episode_no,
        "leg_no": spec.leg_no, "mode": spec.mode, "course": spec.course, "header_label": spec.header_label,
        "score": list(spec.score), "seats": {"P1": seat(spec.p1), "P2": seat(spec.p2)}, "fps": emu.fps,
        "sample_rate": emu.sample_rate, "frames_per_decision": cfg.frames_per_decision,
        "answer_timeout_s": cfg.answer_timeout_s, "telemetry_fields": list(TELEMETRY_FIELDS),
        "facts_version": FACTS_VERSION,
        "started_wall": _wall_ms(),
    }


async def run_leg(emu: Emulator, spec: LegSpec, cfg: Config, leg_dir: Path, screen: ScreenSink | None = None,
                  resume: bool = False) -> LegResult:
    """Play one leg (or the rest of a paused one) to its end, or until a player is down. Players are always
    stopped before this returns."""
    return await _Leg(emu, spec, cfg, Path(leg_dir), screen).run(resume)


class _Leg:
    def __init__(self, emu: Emulator, spec: LegSpec, cfg: Config, leg_dir: Path, screen: ScreenSink | None):
        self.emu, self.spec, self.cfg, self.dir, self.screen = emu, spec, cfg, leg_dir, screen
        self.seats = {"P1": spec.p1, "P2": spec.p2}
        self.commands = {side: player_command(seat.spec, cfg) for side, seat in self.seats.items()}
        self.failures = dict.fromkeys(SIDES, 0)  # failed answers in a row, per side
        self.d = 0  # last completed decision
        self.attempt = 1  # 1, then one more for each resume (after a pause, a down or a crash of the referee)
        self.retained = 0  # the last decision kept from earlier attempts: later decision numbers were voided
        self.cap_from = 0  # frame_count where this attempt began: the stuck cap counts from here
        self.tape: TapeWriter | None = None
        self.real_time_ms = 0  # REAL TIME this leg had before a resume
        self.players: dict[str, PlayerProcess] = {}
        self.facts_version = FACTS_VERSION

    def _facts(self) -> Facts:
        return read_facts(self.emu.ram(), self.spec.mode, self.spec.course, version=self.facts_version)

    async def run(self, resume: bool) -> LegResult:
        # Nothing from an earlier attempt may still run for either seat (a crashed referee never cleaned up): checked
        # for both before the tape is touched or either player starts; StalePlayerError refuses to go on.
        for side, seat in self.seats.items():
            user = player_run_as(seat.spec, self.cfg)
            await clear_stale(f"{side} ({seat.player})", run_as=user, pid_file=None if user else self._pid_file(side))
        self._open_tape(resume)
        if hasattr(self.screen, "leg_started"):  # optional: lets a live screen follow an episode from leg to leg
            self._show("leg_started", self.spec, self.real_time_ms)
        if resume and hasattr(self.screen, "resumed"):  # the wait since the pause is not REAL TIME
            self._show("resumed")
        n = self.cfg.frames_per_decision
        self.players = {
            side: PlayerProcess(seat.player, side, *self.commands[side], self.dir / "logs" / f"{side}.log",
                                frames_per_decision=n, say_max_chars=self.cfg.say_max_chars,
                                cleanup=self._cleanup(seat),
                                pid_file=None if player_run_as(seat.spec, self.cfg) else self._pid_file(side))
            for side, seat in self.seats.items()
        }
        try:
            started = await asyncio.gather(
                *(p.start(protocol.hello(self.seats[s].player, s, self.seats[s].driver, self.spec.mode,
                                         self.spec.course, self.cfg))
                  for s, p in self.players.items()), return_exceptions=True)
            for e in started:
                if e is not None and not isinstance(e, PlayerDown):
                    raise e
            down = {s: f"{s} down: {e.reason}" for s, e in zip(SIDES, started) if isinstance(e, PlayerDown)}
            if down:  # paused like a down during play: from the last completed decision
                return self._down(self.d, down)
            return await self._loop()
        finally:
            await asyncio.gather(*(p.stop() for p in self.players.values()))

    def _open_tape(self, resume: bool) -> None:
        """Set up the tape and load the state the leg goes on from."""
        if resume:
            reader = TapeReader(self.dir)
            self.facts_version = reader.meta.get("facts_version", 1)
            if self.facts_version not in (1, FACTS_VERSION):
                raise ValueError(f"unsupported facts version: {self.facts_version}")
            self.d = reader.last_completed_decision()
            state = reader.state_at(self.d)
            if state is None:
                raise FileNotFoundError(f"{self.dir}: no saved state for decision {self.d}")
            records = reader.effective_records()
            self.real_time_ms = tape_real_time_ms(records)
            # A side that was down starts a new run of failures after its pause (a pause record names it and the
            # decision it came after); any other side's run goes on from the decisions kept.
            resets: dict[int, set[str]] = {}
            for r in reader.raw_records():
                if r["type"] == "pause" and r.get("player") and "at_decision" in r:
                    resets.setdefault(r["at_decision"], set()).update(r["player"].split(","))
            self._reset_streaks(resets.get(0, ()))
            for r in records:
                if r["type"] == "decision":
                    for s, a in r["answers"].items():  # the failure streaks still count after a resume
                        self.failures[s] = 0 if a["status"] == "ok" else self.failures[s] + 1
                    self._reset_streaks(resets.get(r["decision"], ()))
            lost_pause = [s for s in SIDES if self.failures[s] >= self.cfg.down_after_failures]
            self.emu.load_state(state)
            self.cap_from = self.emu.frame_count  # a resume gets a fresh MAX_LEG_FRAMES budget
            self.tape = TapeWriter(self.dir, reader.meta)
            if lost_pause:  # the referee stopped between a 10th failure and its pause: the pause is owed, write it
                reason = "; ".join(f"{s} down: {self.failures[s]} failed answers in a row" for s in lost_pause)
                self.tape.append({"type": "pause", "reason": reason, "player": ",".join(lost_pause),
                                  "decision": self.d, "at_decision": self.d, "recovered": True})
                self._reset_streaks(lost_pause)
            # Anything after the last completed decision (a skip, a pause, telemetry of frames no record kept) is
            # void: the leg goes on from its state.
            self.tape.rollback_telemetry(self.emu.frame_count)
            self.tape.append({"type": "rollback", "to_decision": self.d, "reason": "resume"})
            self.attempt = 1 + sum(r["type"] == "resume" for r in reader.raw_records()) + 1
            self.retained = self.d
            self.tape.append({"type": "resume", "wall": _wall_ms(), "attempt": self.attempt,
                              "last_retained_decision": self.d, "failures": dict(self.failures)})
            self._void_shots(self.d)
            return
        if (self.dir / "meta.json").exists():
            raise FileExistsError(f"{self.dir} already holds a tape (resume it instead)")
        start = Path(self.spec.start_state).read_bytes()
        self.tape = TapeWriter(self.dir, _meta(self.spec, self.cfg, self.emu), start_state=start)
        self._void_shots(0)  # a shots folder left by an older episode of the same name
        self.emu.load_state(start)
        self.cap_from = self.emu.frame_count

    async def _loop(self) -> LegResult:
        while True:
            await asyncio.sleep(0)  # lets the players' exit watchers run between decisions and skips
            lost = await self._lost()
            if lost:
                return self._down(self.d, lost)
            f = self._facts()
            end = leg_end(f, self.cfg)
            if end:  # read on the frame that ended the leg: the race clock runs on after it
                return await self._finish(f, *end)
            if self._at_cap():
                return self._pause("stuck", None)
            if not accepts_input(f.phase):
                self._skip()
                continue
            paused = await self._decide(f)
            if paused:
                return paused

    def _step(self, p1: list[str], p2: list[str], rows: list[list]) -> tuple[str, Facts]:
        """Run one frame and note its telemetry row: (frame hash, facts after the frame)."""
        h = self.emu.step(p1, p2)
        f = self._facts()
        rows.append(telemetry_row(self.emu.frame_count, f))
        return h, f

    def _stops(self, f: Facts) -> bool:
        """No more frames run in this block or skip: the leg ended on this frame, or this attempt hit the stuck cap."""
        return leg_end(f, self.cfg) is not None or self._at_cap()

    def _skip(self) -> None:
        """Run with no buttons while the game ignores input, then log that it did."""
        frame_start, hashes, rows = self.emu.frame_count, [], []
        while len(hashes) < MAX_SKIP_FRAMES:
            h, f = self._step([], [], rows)
            hashes.append(h)
            if self.screen:
                self._show("skipped", self.emu.frame_count, self.emu.frame_png())
            if accepts_input(f.phase) or self._stops(f):
                break
        self.tape.append_telemetry(rows)
        self.tape.append({"type": "skip", "frame_start": frame_start, "frames": len(hashes), "frame_hashes": hashes})

    async def _decide(self, f: Facts) -> LegResult | None:
        """One decision: freeze, ask both, run 12 frames. Returns a result if a player is down."""
        d, n = self.d + 1, self.cfg.frames_per_decision
        png = self.emu.frame_png()
        shot = self.tape.write_screenshot(d, png)
        player_shot = self._player_screenshot(d, png)
        wall_asked = _wall_ms()
        self._show("asked", d, wall_asked)
        messages = {s: protocol.decide(d, self.spec.leg_id, self.spec.episode_no, self.spec.leg_no, s,
                                       self.seats[s].driver, player_shot, f,
                                       attempt=self.attempt, last_retained_decision=self.retained)
                    for s in SIDES}
        answers, down = await self._ask_both(messages)
        if down:  # a player went down while this decision was open: it is void (its frames never run)
            return self._down(d, down, answers)
        for s, a in answers.items():
            self.failures[s] = 0 if a.status == "ok" else self.failures[s] + 1
        self._show("answered", d, answers)

        applied = {s: _applied(a, n) for s, a in answers.items()}
        frame_start, hashes, rows = self.emu.frame_count, [], []
        for i in range(n):
            h, after = self._step(applied["P1"][i], applied["P2"][i], rows)
            hashes.append(h)
            if self.screen:
                holding = {s: set(applied[s][i]) for s in SIDES}
                self._show("frame", self.emu.frame_count, self.emu.frame_png(), i, holding, after.to_json())
            if self._stops(after):
                break  # the leg ended on this frame, or the frame cap is reached: the rest never runs
        applied = {s: b[: len(hashes)] for s, b in applied.items()}
        self.tape.append_telemetry(rows)  # before the record: rows no record covers are ignored and rolled back
        self.tape.write_state(d, self.emu.save_state())  # before the record, so a record never lacks its state
        self.tape.append({
            "type": "decision", "decision": d, "attempt": self.attempt, "frame_start": frame_start, "facts": f.to_json(),
            "screenshot": shot, "screenshot_sha1": hashlib.sha1(png).hexdigest(), "wall_asked": wall_asked,
            "answers": {s: _answer_record(a) for s, a in answers.items()}, "applied": applied,
            "frame_hashes": hashes, "wall_done": _wall_ms(),
        })
        self.d = d
        out = {s: f"{s} down: {self.failures[s]} failed answers in a row" for s in SIDES
               if self.failures[s] >= self.cfg.down_after_failures}
        if out:  # the failing decision stands; the leg pauses after it (on resume, from the streaks if need be)
            return self._down(d, out)
        return None

    async def _ask_both(self, messages: dict[str, dict]) -> tuple[dict[str, Answer], dict[str, str]]:
        """Ask both players at once. Returns (answers, down): down names the players that went down while the decision
        was open, and is empty when it closed first.

        Each side's closing moment is when its reply line was received, or its deadline if no answer came in time.
        The decision closes at the later of the two. A side goes down at the moment its exit is seen, its stdout
        closes, a write to it fails or its error signal is received, all on the one monotonic clock. A down at or
        before the close voids the decision, and is acted on at once: the other side is not waited for. A down after
        the close leaves the decision standing; the leg loop pauses after its frames."""
        tasks = {s: asyncio.create_task(self.players[s].ask(messages[s], self.cfg.answer_timeout_s)) for s in SIDES}
        watch = [asyncio.create_task(p.down_event.wait()) for p in self.players.values()]
        try:
            await asyncio.sleep(0)  # both asks dispatch before anything is judged
            while True:
                for p in self.players.values():
                    p.sync()
                answers = {s: t.result() for s, t in tasks.items() if t.done()}
                downs = self._down_times(answers)
                if downs:
                    cutoff = min(downs.values())
                    for s in SIDES:
                        if s not in answers and (a := await self._settle(s, tasks[s], cutoff)) is not None:
                            answers[s] = a
                    downs = self._down_times(answers)
                    if len(answers) == len(SIDES):
                        closed = max(self._closes_at(s, a, downs) for s, a in answers.items())
                        void = any(t <= closed for t in downs.values())
                    else:
                        void = True  # a side was still being waited for when the first down came
                    if not void:
                        return answers, {}  # every down came after the close: the decision stands
                    reasons = {}
                    for s in SIDES:
                        if s in downs:
                            a = answers.get(s)
                            why = a.error if a is not None and a.status == "down" and a.received is not None \
                                else await self.players[s].down_reason()
                            reasons[s] = f"{s} down: {why}"
                    return answers, reasons
                if len(answers) == len(SIDES):
                    return answers, {}
                await asyncio.wait([t for t in (*tasks.values(), *watch) if not t.done()],
                                   return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in (*tasks.values(), *watch):
                t.cancel()
            await asyncio.gather(*tasks.values(), *watch, return_exceptions=True)

    def _down_times(self, answers: dict[str, Answer]) -> dict[str, float]:
        """{side: the monotonic moment it went down} for the sides that are down: an error signal (at its receipt),
        or its process down (exit seen, stdout closed, write failed)."""
        out = {}
        for s in SIDES:
            a, p = answers.get(s), self.players[s]
            if a is not None and a.status == "down" and a.received is not None:
                out[s] = a.received
            elif p.down_at is not None:
                out[s] = p.down_at
            elif a is not None and a.status == "down":
                out[s] = time.monotonic()
        return out

    def _closes_at(self, side: str, a: Answer, downs: dict[str, float]) -> float:
        """A side's closing moment: its reply line's receipt, or its deadline when it gave none in time."""
        if a.status == "down":
            down = downs.get(side, time.monotonic())
            if a.dispatched is not None:  # no reply by its deadline: it closed then, even if it went down later
                down = min(down, a.dispatched + self.cfg.answer_timeout_s)
            return down
        if a.received is not None:
            return a.received
        return a.dispatched + self.cfg.answer_timeout_s

    async def _settle(self, side: str, task: asyncio.Task, cutoff: float) -> Answer | None:
        """The other side's answer, if it already had one at cutoff (the first down): a reply line received by then,
        or a deadline passed by then. Otherwise None: it was still being waited for."""
        p = self.players[side]
        if not task.done():
            if p.deadline is not None and p.deadline <= cutoff:  # its time was up before the down: it is due now
                await asyncio.wait({task}, timeout=self.cfg.answer_timeout_s)
            else:
                await p.caught_up(cutoff)
                p.sync()
                for _ in range(5):  # a reply already handed over resolves within a few loop turns
                    if task.done():
                        break
                    await asyncio.sleep(0)
        if task.done() and not task.cancelled():
            return task.result()
        return None

    def _at_cap(self) -> bool:
        """This attempt has run MAX_LEG_FRAMES frames: no more run, and unless the leg is over it is stuck."""
        return self.emu.frame_count - self.cap_from >= MAX_LEG_FRAMES

    def _reset_streaks(self, sides) -> None:
        for s in sides:
            if s in self.failures:
                self.failures[s] = 0

    def _player_screenshot(self, d: int, png: bytes) -> Path:
        """The copy of the screenshot the players are given: in a folder that holds only this leg's screenshots,
        outside the tape (under the shots root when one is configured), so the path a player gets never leads into
        the tape (records.jsonl, logs/). Folders are 755 and files 644, owned by the referee's user: players can read
        them but not change them. The tape keeps its own copy in frames/; nothing reads this folder back."""
        folder = shots_dir(self.dir, self.cfg.shots_root)
        _make_readable_dirs(folder, self.cfg.shots_root)
        path = folder / f"{d:06d}.png"
        tmp = folder / f".{d:06d}.png.tmp"
        tmp.write_bytes(png)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)  # a player never sees a half-written file
        return path

    def _void_shots(self, after: int) -> None:
        """Delete every screenshot of voided decisions (numbers above after): the players' copies and the tape's."""
        for folder in (shots_dir(self.dir, self.cfg.shots_root), self.dir / "frames"):
            for p in folder.glob("*.png") if folder.is_dir() else ():
                if p.stem.isdigit() and int(p.stem) > after:
                    p.unlink()

    def _pid_file(self, side: str) -> Path:
        """Where a local player's process group is noted while it runs (operator-only, beside its log)."""
        return self.dir / "logs" / f"{side}.pid"

    def _cleanup(self, seat: Seat) -> list[str] | None:
        user = player_run_as(seat.spec, self.cfg)
        return run_as_cleanup(user) if user else None

    async def _lost(self) -> dict[str, str]:
        """The players whose process has gone (exit or closed stdout), as {side: reason}."""
        gone = [s for s, p in self.players.items() if not p.alive]
        return {s: f"{s} down: {await self.players[s].down_reason()}" for s in gone}

    def _down(self, d: int, down: dict[str, str], answers: dict[str, Answer] | None = None) -> LegResult:
        """Pause; the leg will go on from the last completed decision (self.d). Every completed decision stands,
        failed answers included. d is the decision that found a player down before its frames ran (it is void, and so
        is its screenshot), or self.d when the down came after a completed decision. The pause record names the
        decision the leg goes on from (at_decision): a resume starts the down side's failure count afresh there."""
        reason = "; ".join(down.values())
        self._void_shots(self.d)
        detail = {"decision": d, "at_decision": self.d}
        if answers is not None:
            detail["answers"] = {s: _answer_record(a) for s, a in answers.items()}
        return self._pause(reason, ",".join(s for s in SIDES if s in down), **detail)

    def _pause(self, reason: str, player: str | None, **detail) -> LegResult:
        self.tape.append({"type": "pause", "reason": reason, "player": player, **detail})
        return LegResult(self.spec.leg_id, "paused", None, None, {}, {}, {}, self.d, reason, player)

    async def _finish(self, f: Facts, end: End, winner: str | None) -> LegResult:
        """Score the leg from the facts of its last frame, unless a player was lost after its last answer: then it is
        down like any other. Saving result.json is the scoring point: the leg counts from then on (a resume finds it
        finished), and only then is leg_over sent to the players."""
        await asyncio.sleep(SCORING_SETTLE_S)
        lost = await self._lost()
        if lost:
            return self._down(self.d, lost)
        karts = {"P1": f.p1, "P2": f.p2}
        result = LegResult(
            self.spec.leg_id, "complete", winner, end, time_cs=dict.fromkeys(SIDES, f.race_time_cs),
            finished={s: k.finished for s, k in karts.items()}, balloons={s: k.balloons for s, k in karts.items()},
            decisions=self.d, paused_reason=None, paused_player=None,
            winner_player=self.seats[winner].player if winner else None)
        self.tape.write_result(asdict(result))  # the scoring point
        await asyncio.gather(*(p.notify(protocol.leg_over(self.spec.leg_id, winner)) for p in self.players.values()))
        self.tape.prune_states()
        return result

    def _show(self, method: str, *args) -> None:
        """Tell the screen, if there is one. A failing screen is logged and never changes the leg."""
        if self.screen is None:
            return
        try:
            getattr(self.screen, method)(*args)
        except Exception:
            log.exception("screen.%s failed", method)

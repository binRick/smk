"""The leg runner on a FakeEmulator (a scripted RAM timeline, tests/scenarios.py) with real dummy player processes,
plus one leg on the real game."""
import asyncio
import dataclasses
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from referee import leg as leg_mod
from referee.facts import TELEMETRY_FIELDS, read_facts, telemetry_row
from referee.leg import LegSpec, Seat, player_hash, run_leg
from referee.tape import TapeReader
from tests.scenarios import GO, FakeEmulator, Timeline, fake_start_state

FINISH = 150  # the frame P1 crosses the line in the usual race: decision 13 (frames 145-156) is cut after 6 frames
P1_FINISHES = {FINISH: {"p1_lap": 133, "p1_place": 0, "p2_place": 2}}


@pytest.fixture(scope="session")
def start(tmp_path_factory) -> Path:
    return fake_start_state(tmp_path_factory.mktemp("fake-start"))


def race(events: dict | None = None) -> FakeEmulator:
    return FakeEmulator(Timeline("race", events=events))


def battle(events: dict | None = None) -> FakeEmulator:
    return FakeEmulator(Timeline("battle", events=events))


def spec(p1: str, p2: str, start: Path, mode: str = "race", course: str = "mario_circuit_1") -> LegSpec:
    return LegSpec(leg_id="test-leg", episode_no=1, leg_no=1, mode=mode, course=course,
                   p1=Seat("dummy-p1", p1, "mario"), p2=Seat("dummy-p2", p2, "luigi"), start_state=start,
                   header_label="TEST", score=(0, 0))


def records(leg_dir) -> list[dict]:
    return [json.loads(l) for l in (leg_dir / "records.jsonl").read_text().splitlines() if l.strip()]


def of_type(leg_dir, kind: str) -> list[dict]:
    return [r for r in records(leg_dir) if r["type"] == kind]


def effective_decisions(leg_dir) -> list[dict]:
    return [r for r in TapeReader(leg_dir).effective_records() if r["type"] == "decision"]


def frames_run(leg_dir) -> int:
    return sum(len(r["frame_hashes"]) for r in TapeReader(leg_dir).effective_records() if "frame_hashes" in r)


@pytest.fixture(scope="module")
def completed_leg(cfg, tmp_path_factory):
    """One race, random vs idle, that P1 wins on frame FINISH; shared by the tests that only read its tape."""
    leg_dir = tmp_path_factory.mktemp("random-vs-idle") / "leg"
    start = fake_start_state(leg_dir.parent)
    emu = race(P1_FINISHES)
    r = asyncio.run(run_leg(emu, spec("dummy:random:1", "dummy:idle", start), cfg, leg_dir))
    return r, leg_dir, emu


# --- leg end ---------------------------------------------------------------------------------------------------

def test_random_vs_idle_completes(completed_leg):
    r, leg_dir, _ = completed_leg
    assert r.status == "complete" and r.winner == "P1" and r.end == "finished" and r.winner_player == "dummy-p1"
    assert r.paused_reason is None and r.paused_player is None
    assert TapeReader(leg_dir).result() == dataclasses.asdict(r)
    assert r.decisions == len(effective_decisions(leg_dir)) == 13


@pytest.mark.parametrize("phase_byte", [4, 6])
@pytest.mark.parametrize("p1_lap, p2_lap", [(127, 127), (128, 132), (132, 133), (133, 128), (133, 133)])
def test_race_over_is_a_finished_kart(cfg, phase_byte, p1_lap, p2_lap):
    """A race reads OVER exactly when a kart has finished, so leg_end needs no separate OVER check: it ends the leg
    on every OVER frame, and on no other."""
    from referee.facts import Phase
    from tests.scenarios import ram_with

    f = read_facts(ram_with(phase=phase_byte, p1_lap=p1_lap, p2_lap=p2_lap, p2_driver=2), "race", "mario_circuit_1")
    assert (f.phase == Phase.OVER) == (f.p1.finished or f.p2.finished)
    assert (leg_mod.leg_end(f, cfg) is not None) == (f.phase == Phase.OVER)


async def test_race_p2_wins(cfg, start, tmp_path):
    emu = race({100: {"p2_lap": 133}})
    r = await run_leg(emu, spec("dummy:idle", "dummy:idle", start), cfg, tmp_path / "leg")
    assert r.status == "complete" and r.winner == "P2" and r.end == "finished" and r.winner_player == "dummy-p2"
    assert r.finished == {"P1": False, "P2": True} and r.balloons == {"P1": None, "P2": None}
    assert emu.frame_count == 100


def test_race_ends_at_first_finish(completed_leg):
    """P1 finishes on frame FINISH: the leg ends on that frame, and the time is the race time on it, although the RAM
    clock keeps running afterwards."""
    r, leg_dir, emu = completed_leg
    at_finish = emu.timeline.race_time_cs(FINISH)
    assert emu.frame_count == FINISH and frames_run(leg_dir) == FINISH
    assert r.time_cs == {"P1": at_finish, "P2": at_finish} and r.finished == {"P1": True, "P2": False}
    assert emu.timeline.race_time_cs(FINISH + 12) > at_finish  # what a read later on would have recorded
    assert TapeReader(leg_dir).telemetry()[-1][:2] == [FINISH, at_finish]


@pytest.mark.parametrize("laps_places, winner", [
    ((130, 129, 2, 0), "P1"),  # a lap ahead beats a better place
    ((129, 129, 2, 0), "P2"),  # same lap: the better place
])
async def test_race_cap_by_lap_then_place(cfg, start, tmp_path, laps_places, winner):
    p1_lap, p2_lap, p1_place, p2_place = laps_places
    capped = dataclasses.replace(cfg, race_cap_frames=120)  # 2 s of race time: frame GO + 120
    emu = race({60: {"p1_lap": p1_lap, "p2_lap": p2_lap, "p1_place": p1_place, "p2_place": p2_place}})
    r = await run_leg(emu, spec("dummy:idle", "dummy:idle", start), capped, tmp_path / "leg")
    assert r.status == "complete" and r.end == "race_cap" and r.winner == winner
    assert emu.frame_count == GO + 120 and r.time_cs == {"P1": 200, "P2": 200}
    assert r.finished == {"P1": False, "P2": False}


async def test_battle_zero_balloons(cfg, start, tmp_path):
    emu = battle({70: {"p2_balloons": 2, "p2_popped": 4}, 100: {"p1_balloons": 0, "p1_popped": 4}})
    r = await run_leg(emu, spec("dummy:idle", "dummy:idle", start, "battle", "battle_course_1"), cfg, tmp_path / "l")
    assert r.status == "complete" and r.end == "battle_over" and r.winner == "P2" and r.winner_player == "dummy-p2"
    assert r.balloons == {"P1": 0, "P2": 2} and emu.frame_count == 100


@pytest.mark.parametrize("p1, p2, winner", [(2, 2, None), (2, 1, "P1"), (3, 1, "P1"), (1, 2, "P2")])
async def test_battle_cap_draw(cfg, start, tmp_path, p1, p2, winner):
    """At the battle cap the kart with more balloons wins; equal balloons is a drawn leg, complete with no winner."""
    capped = dataclasses.replace(cfg, battle_cap_frames=120)
    popped = {f"{s}_popped": 4 for s, n in (("p1", p1), ("p2", p2)) if n < 3}
    emu = battle({60: {"p1_balloons": p1, "p2_balloons": p2, **popped}})
    r = await run_leg(emu, spec("dummy:idle", "dummy:idle", start, "battle", "battle_course_2"), capped,
                      tmp_path / "leg")
    assert r.status == "complete" and r.end == "battle_cap" and r.winner == winner
    assert r.balloons == {"P1": p1, "P2": p2} and emu.frame_count == GO + 120
    assert TapeReader(tmp_path / "leg").result()["winner"] == winner
    assert r.winner_player == (None if winner is None else f"dummy-{winner.lower()}")


def test_leg_ends_mid_decision(completed_leg, cfg):
    _, leg_dir, _ = completed_leg
    decisions = effective_decisions(leg_dir)
    last = decisions[-1]
    assert len(last["frame_hashes"]) == FINISH - 12 * (len(decisions) - 1) == 6 < cfg.frames_per_decision
    assert all(len(last["applied"][s]) == 6 for s in ("P1", "P2"))
    assert last["frame_start"] + len(last["frame_hashes"]) == FINISH == frames_run(leg_dir)


def test_first_decision_in_countdown(completed_leg):
    """The start state is the first frame of the countdown, and input there counts (rocket start): decision 1 is
    asked on that frame, before any frame runs, with no skip before it."""
    _, leg_dir, _ = completed_leg
    first = TapeReader(leg_dir).effective_records()[0]
    assert first["type"] == "decision" and first["decision"] == 1 and first["frame_start"] == 0
    assert first["facts"]["phase"] == "countdown" and first["facts"]["race_time_cs"] == 0
    assert not of_type(leg_dir, "skip")
    countdown = [d for d in effective_decisions(leg_dir) if d["facts"]["phase"] == "countdown"]
    assert len(countdown) == -(-GO // 12)  # asked every 12 frames through the countdown


async def test_a_crash_before_the_result_is_scored_on_resume_with_the_finish_time(cfg, start, tmp_path):
    """The referee stops after the last decision's record but before result.json: the resumed leg is scored at once
    from the saved state of that frame, with the same time."""
    first = await run_leg(race(P1_FINISHES), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path / "leg")
    (tmp_path / "leg" / "result.json").unlink()
    emu = race(P1_FINISHES)
    again = await run_leg(emu, spec("dummy:idle", "dummy:idle", start), cfg, tmp_path / "leg", resume=True)
    assert again.status == "complete" and emu.frame_count == FINISH
    assert (again.winner, again.end, again.time_cs, again.decisions) == (first.winner, first.end, first.time_cs,
                                                                          first.decisions)


# --- telemetry and meta ----------------------------------------------------------------------------------------

def test_telemetry_one_row_per_frame(completed_leg):
    _, leg_dir, emu = completed_leg
    rows = TapeReader(leg_dir).telemetry()
    assert [r[0] for r in rows] == list(range(1, FINISH + 1)) and len(rows) == frames_run(leg_dir)
    for row in rows:  # each row is that frame's facts
        f = read_facts(emu.timeline(row[0]), "race", "mario_circuit_1")
        assert row == telemetry_row(row[0], f) and len(row) == len(TELEMETRY_FIELDS)


async def test_resume_drops_voided_telemetry(cfg, start, tmp_path):
    """P2 crashes at decision 5 (paused after decision 4). A referee crash had also left telemetry rows past decision
    4 with no record for them, and a torn row. On resume those rows are dropped: one row per frame, in order."""
    leg_dir = tmp_path / "leg"
    r = await run_leg(race(P1_FINISHES), spec("dummy:random:1", "dummy:crash:5", start), cfg, leg_dir)
    assert r.status == "paused" and r.decisions == 4
    with (leg_dir / "telemetry.jsonl").open("a") as f:
        f.write("".join(json.dumps([n] + [0] * (len(TELEMETRY_FIELDS) - 1)) + "\n" for n in range(49, 61)))
        f.write("[61, 0, ")
    assert [row[0] for row in TapeReader(leg_dir).telemetry()] == list(range(1, 49))
    r = await run_leg(race(P1_FINISHES), spec("dummy:random:1", "dummy:idle", start), cfg, leg_dir, resume=True)
    assert r.status == "complete" and r.winner == "P1"
    on_file = [json.loads(l)[0] for l in (leg_dir / "telemetry.jsonl").read_text().splitlines()]
    assert on_file == [row[0] for row in TapeReader(leg_dir).telemetry()] == list(range(1, FINISH + 1))


def test_meta(completed_leg, cfg):
    meta = TapeReader(completed_leg[1]).meta
    assert meta["rom_sha1"] == cfg.rom_sha1 and meta["core_sha1"] == cfg.core_sha1
    assert (meta["leg_id"], meta["episode_no"], meta["leg_no"], meta["header_label"]) == ("test-leg", 1, 1, "TEST")
    assert (meta["mode"], meta["course"]) == ("race", "mario_circuit_1")
    assert meta["telemetry_fields"] == list(TELEMETRY_FIELDS)
    assert meta["facts_version"] == 2
    assert meta["score"] == [0, 0] and meta["frames_per_decision"] == cfg.frames_per_decision
    assert meta["answer_timeout_s"] == cfg.answer_timeout_s and meta["fps"] > 60 and meta["sample_rate"] > 32000
    assert meta["seats"]["P1"] == {"player": "dummy-p1", "spec": "dummy:random:1", "driver": "mario",
                                   "model": None, "effort": None, "player_hash": None}
    assert meta["seats"]["P2"]["spec"] == "dummy:idle" and isinstance(meta["started_wall"], int)


IDLE_PLAYER = """import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if m["type"] == "decide":
        print(json.dumps({"decision": m["decision"], "frames": [[]] * 12, "say": "Waiting."}), flush=True)
    elif m["type"] == "bye":
        break
"""


def player_folder(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "player.py").write_text(IDLE_PLAYER)
    (folder / "run").write_text(f"#!/bin/sh\nexec {sys.executable} player.py\n")
    os.chmod(folder / "run", 0o755)
    return folder


async def test_meta_has_player_hash(cfg, start, tmp_path):
    folder = player_folder(tmp_path / "player")
    want = player_hash(folder)
    r = await run_leg(race({40: {"p2_lap": 133}}), spec(str(folder), "dummy:idle", start), cfg, tmp_path / "leg")
    assert r.status == "complete"
    seats = TapeReader(tmp_path / "leg").meta["seats"]
    assert seats["P1"]["player_hash"] == want and len(want) == 40 and seats["P2"]["player_hash"] is None


def test_player_hash_covers_paths_and_bytes_and_ignores_logs_caches_and_git(tmp_path):
    folder = player_folder(tmp_path / "p")
    h = player_hash(folder)
    for junk in ("logs/P1.log", "__pycache__/x.pyc", ".git/HEAD", "sub/__pycache__/y.pyc"):
        (folder / junk).parent.mkdir(parents=True, exist_ok=True)
        (folder / junk).write_text("noise")
    assert player_hash(folder) == h
    (folder / "notes.md").write_text("fixed course notes")
    assert player_hash(folder) != h
    (folder / "notes.md").rename(folder / "other.md")
    renamed = player_hash(folder)
    assert renamed != h and (folder / "other.md").read_text() == "fixed course notes"
    (folder / "other.md").write_text("fixed course notes!")
    assert player_hash(folder) != renamed


def _tricky_player(folder: Path) -> Path:
    player_folder(folder)
    for name, data in {"logs/P1.log": "x", "__pycache__/a.pyc": "x", ".git/HEAD": "x", "sub/deep/notes.md": "notes",
                       "sub/logs/kept.txt": "a file in logs/ below the top is still left out", "ü n i.txt": "é",
                       "empty": ""}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(data)
    return folder


def test_run_as_hash_program_matches_player_hash(tmp_path):
    folder = _tricky_player(tmp_path / "p")
    out = subprocess.run([sys.executable, "-I", "-c", leg_mod.HASH_PROGRAM, str(folder)], capture_output=True,
                         text=True, check=True).stdout.strip()
    assert out == player_hash(folder)


def _run_as_cfg(cfg, folder: Path):
    from referee.config import PlayerInfo

    players = {"claude": PlayerInfo("CLAUDE", "m", "low", folder.resolve(), "smkclaude")}
    return dataclasses.replace(cfg, players=players)


def test_seat_hash_of_a_run_as_player_is_computed_as_its_user(cfg, tmp_path):
    folder = _tricky_player(tmp_path / "players" / "claude")
    calls = []

    def fake_sudo(cmd, **kw):  # runs what sudo would run, as us, with this test's Python as the system Python
        calls.append(cmd)
        assert cmd[:5] == ["sudo", "-n", "-u", "smkclaude", leg_mod.SYSTEM_PYTHON] and cmd[5:7] == ["-I", "-c"]
        return subprocess.run([sys.executable, *cmd[5:]], **kw)

    got = leg_mod._seat_hash(str(folder), _run_as_cfg(cfg, folder), run=fake_sudo)
    assert got == player_hash(folder) and len(calls) == 1
    assert calls[0] == leg_mod.run_as_hash_command("smkclaude", folder.resolve())
    assert calls[0][-1] == str(folder.resolve()) and calls[0][-2] == leg_mod.HASH_PROGRAM


@pytest.mark.parametrize("outcome", ["exit", "garbage", "oserror", "timeout"])
def test_seat_hash_of_a_run_as_player_is_none_when_it_cannot_be_worked_out(cfg, tmp_path, outcome):
    folder = player_folder(tmp_path / "players" / "claude")

    def fake_sudo(cmd, **kw):
        if outcome == "oserror":
            raise OSError("no sudo")
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        if outcome == "exit":
            return subprocess.CompletedProcess(cmd, 1, "", "sudo: a password is required")
        return subprocess.CompletedProcess(cmd, 0, "not a hash\n", "")

    assert leg_mod._seat_hash(str(folder), _run_as_cfg(cfg, folder), run=fake_sudo) is None


def test_seat_hash_of_a_local_player_does_not_use_sudo(cfg, tmp_path):
    folder = player_folder(tmp_path / "p")

    def no_sudo(cmd, **kw):
        raise AssertionError("a folder the operator can read is hashed in place")

    assert leg_mod._seat_hash(str(folder), cfg, run=no_sudo) == player_hash(folder)
    assert leg_mod._seat_hash("dummy:idle", cfg, run=no_sudo) is None


# --- the tape ----------------------------------------------------------------------------------------------------

def test_tape_is_replayable_shape(completed_leg, cfg):
    _, leg_dir, _ = completed_leg
    decisions = effective_decisions(leg_dir)
    assert [d["decision"] for d in decisions] == list(range(1, len(decisions) + 1))
    for d in decisions:
        n = cfg.frames_per_decision if d is not decisions[-1] else len(d["frame_hashes"])
        assert 1 <= n <= cfg.frames_per_decision and len(d["frame_hashes"]) == n
        assert all(len(d["applied"][s]) == n for s in ("P1", "P2"))
        assert all(a["status"] == "ok" for a in d["answers"].values())
        png = (leg_dir / d["screenshot"]).read_bytes()
        assert hashlib.sha1(png).hexdigest() == d["screenshot_sha1"]
        assert d["wall_asked"] <= d["wall_done"] and "round" not in d
    assert any(any(f) for d in decisions for f in d["applied"]["P1"])
    assert not any(any(f) for d in decisions for f in d["applied"]["P2"])


def test_tape_replays_exactly(completed_leg):
    """start.state plus the applied buttons re-runs the leg frame for frame."""
    _, leg_dir, emu = completed_leg
    replay = FakeEmulator(emu.timeline)
    tape = TapeReader(leg_dir)
    replay.load_state(tape.start_state())
    for r in tape.effective_records():
        got = [replay.step(a, b) for a, b in zip(r["applied"]["P1"], r["applied"]["P2"])]
        assert got == r["frame_hashes"]


def test_states_are_pruned(completed_leg):
    _, leg_dir, _ = completed_leg
    kept = sorted(int(p.name.split(".")[0]) for p in (leg_dir / "states").glob("*.state.z"))
    last = TapeReader(leg_dir).last_completed_decision()
    assert kept[-1] == last and all(d % 50 == 0 or d > last - 16 for d in kept)
    assert not list(leg_dir.rglob("*.tmp"))


async def test_the_result_is_saved_before_leg_over_is_sent(cfg, start, tmp_path, monkeypatch):
    """result.json is the scoring point: both players get leg_over only once it is on disk."""
    from referee.player import PlayerProcess

    seen = []
    real = PlayerProcess.notify

    async def notify(self, message):
        seen.append((self.side, message["type"], (tmp_path / "leg" / "result.json").exists()))
        await real(self, message)

    monkeypatch.setattr(PlayerProcess, "notify", notify)
    r = await run_leg(race(P1_FINISHES), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path / "leg")
    assert r.status == "complete"
    assert sorted(x for x in seen if x[1] == "leg_over") == [("P1", "leg_over", True), ("P2", "leg_over", True)]


async def test_players_get_screenshots_outside_the_tape(cfg, start, tmp_path, monkeypatch):
    from referee import protocol

    sent = []
    real = protocol.decide
    monkeypatch.setattr(protocol, "decide", lambda *a, **kw: sent.append(real(*a, **kw)) or sent[-1])
    leg_dir = tmp_path / "g"
    await run_leg(race(), spec("dummy:random:1", "dummy:crash:4", start), cfg, leg_dir)
    paths = {Path(m["screenshot"]) for m in sent}
    assert paths and all(p.parent == tmp_path / "g.shots" for p in paths)
    assert all(not p.is_relative_to(leg_dir) for p in paths)
    kept = {p for p in paths if p.exists()}  # decision 4 found P2 down: it was voided and its screenshots deleted
    assert {p.name for p in paths - kept} == {"000004.png"} and len(kept) == 3
    assert sorted(p.name for p in (leg_dir / "frames").iterdir()) == ["000001.png", "000002.png", "000003.png"]
    assert all(f.suffix == ".png" and f.is_file() for f in (tmp_path / "g.shots").iterdir())
    assert {(m["mode"], m["course"], m["driver"]) for m in sent} == {("race", "mario_circuit_1", "mario"),
                                                                     ("race", "mario_circuit_1", "luigi")}
    for d in effective_decisions(leg_dir):  # the tape's own copy is the same picture
        assert (leg_dir / d["screenshot"]).read_bytes() == (tmp_path / "g.shots" / f"{d['decision']:06d}.png").read_bytes()


# --- players that fail -----------------------------------------------------------------------------------------

async def test_broken_player_stands_still(cfg, start, tmp_path):
    r = await run_leg(race(P1_FINISHES), spec("dummy:random:1", "dummy:broken:3", start), cfg, tmp_path / "leg")
    assert r.status == "complete"
    decisions = effective_decisions(tmp_path / "leg")
    for d in decisions[:3]:
        assert d["answers"]["P2"]["status"] == "broken" and d["answers"]["P2"]["reason"] == "json"
        assert d["applied"]["P2"] == [[]] * cfg.frames_per_decision
    assert all(d["answers"]["P2"]["status"] == "ok" for d in decisions[3:])


async def test_down_player_pauses_with_every_completed_decision_standing(cfg, start, tmp_path):
    r = await run_leg(race(), spec("dummy:random:1", "dummy:crash:40", start), cfg, tmp_path)
    assert r.status == "paused" and r.paused_player == "P2" and r.winner is None and r.decisions == 39
    assert r.end is None and "P2" in r.paused_reason and "exit" in r.paused_reason
    assert not of_type(tmp_path, "rollback")
    pause = records(tmp_path)[-1]
    assert pause["type"] == "pause" and pause["player"] == "P2" and (pause["decision"], pause["at_decision"]) == (40, 39)
    assert TapeReader(tmp_path).last_completed_decision() == 39


async def test_error_reply_is_down(cfg, start, tmp_path):
    r = await run_leg(race(), spec("dummy:down", "dummy:idle", start), cfg, tmp_path)
    assert r.status == "paused" and r.paused_player == "P1" and "usage_limit" in r.paused_reason
    assert not of_type(tmp_path, "rollback") and r.decisions == 0


async def test_ten_failures_in_a_row_is_down_after_the_tenth(cfg, start, tmp_path):
    """No rollback over the failures: all ten decisions stand and the leg pauses after the tenth. On resume the
    down side's count starts again, so it is down again ten decisions later, not at once."""
    r = await run_leg(race(), spec("dummy:random:1", "dummy:broken", start), cfg, tmp_path)
    n = cfg.down_after_failures
    assert r.status == "paused" and r.paused_player == "P2" and r.decisions == n
    assert str(n) in r.paused_reason and not of_type(tmp_path, "rollback")
    assert [d["decision"] for d in effective_decisions(tmp_path)] == list(range(1, n + 1))
    assert all(d["answers"]["P2"]["status"] == "broken" for d in effective_decisions(tmp_path))
    assert records(tmp_path)[-1]["at_decision"] == n
    again = await run_leg(race(), spec("dummy:random:1", "dummy:broken", start), cfg, tmp_path, resume=True)
    assert again.paused_player == "P2" and again.decisions == 2 * n
    assert of_type(tmp_path, "resume")[-1]["failures"] == {"P1": 0, "P2": 0}


async def test_late_answers_stand_still_and_count_toward_down(cfg, start, tmp_path):
    fast = dataclasses.replace(cfg, answer_timeout_s=0.2, down_after_failures=3)
    r = await run_leg(race(), spec("dummy:idle", "dummy:slow:1", start), fast, tmp_path)
    assert r.status == "paused" and r.paused_player == "P2" and "3" in r.paused_reason and r.decisions == 3
    kept = effective_decisions(tmp_path)
    assert [d["decision"] for d in kept] == [1, 2, 3]
    for d in kept:
        assert d["answers"]["P2"]["status"] == "late" and d["applied"]["P2"] == [[]] * cfg.frames_per_decision
    assert not of_type(tmp_path, "rollback")


async def test_missing_player_command_pauses_before_first_decision(cfg, start, tmp_path):
    r = await run_leg(race(), spec("players/does-not-exist", "dummy:idle", start), cfg, tmp_path)
    assert r.status == "paused" and r.decisions == 0 and "P1" in r.paused_reason and r.paused_player == "P1"
    assert [x["type"] for x in records(tmp_path)] == ["pause"]


async def test_exit_after_the_last_answer_is_down_before_scoring(cfg, start, tmp_path):
    """The leg ends after a known number of decisions. P2 answers the last one and exits: the leg is not scored; P2
    is down and the leg pauses after that last decision, as for any down. Resumed, it is scored."""
    first = await run_leg(race(P1_FINISHES), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path / "a")
    last = first.decisions
    r = await run_leg(race(P1_FINISHES), spec("dummy:idle", f"dummy:quit:{last}", start), cfg, tmp_path / "b")
    assert r.status == "paused" and r.paused_player == "P2" and "exit:0" in r.paused_reason
    # P2 exits right after its last answer: if that is before the decision closes, the decision is void
    assert records(tmp_path / "b")[-1]["at_decision"] == r.decisions and r.decisions in (last - 1, last)
    assert TapeReader(tmp_path / "b").result() is None
    again = await run_leg(race(P1_FINISHES), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path / "b",
                          resume=True)
    assert again.status == "complete" and again.winner == "P1" and again.decisions == last


async def test_exit_after_answering_while_the_other_side_thinks_voids_the_decision(cfg, start, tmp_path):
    """P1 answers decision 3 and exits; P2 answers a second later. The decision closes only when both have answered,
    so P1 was down while it was being asked: decision 3 is void for both, and its frames never run."""
    r = await run_leg(race(), spec("dummy:quit:3", "dummy:slow:1", start), cfg, tmp_path)
    assert r.status == "paused" and r.paused_player == "P1" and "exit:0" in r.paused_reason and r.decisions == 2
    pause = records(tmp_path)[-1]
    assert (pause["decision"], pause["at_decision"]) == (3, 2) and pause["answers"]["P1"]["status"] == "ok"
    assert [d["decision"] for d in effective_decisions(tmp_path)] == [1, 2]
    assert not (tmp_path / "frames" / "000003.png").exists()
    assert [row[0] for row in TapeReader(tmp_path).telemetry()] == list(range(1, 25))


async def test_lone_surrogates_in_replies_are_recorded_not_fatal(cfg, start, tmp_path):
    """Decision 1: a lone surrogate as a button name; decision 2: as an error value (the pause path: P2 is down at
    decision 2, so P1's answer goes into the pause record). The tape stays valid UTF-8 JSON."""
    r = await run_leg(race(), spec("dummy:surrogate", "dummy:crash:2", start), cfg, tmp_path)
    assert r.status == "paused" and r.paused_player == "P2"
    data = (tmp_path / "records.jsonl").read_bytes()
    data.decode("utf-8")
    d1 = effective_decisions(tmp_path)[0]["answers"]["P1"]
    assert d1["status"] == "broken" and d1["reason"].startswith("frames:unknown:")
    pause = records(tmp_path)[-1]
    assert pause["type"] == "pause" and pause["answers"]["P1"]["reason"].startswith("error:")
    assert all(r["answers"]["P1"]["reason"].encode() for r in (effective_decisions(tmp_path)[0], pause))


# --- resume ------------------------------------------------------------------------------------------------------

async def test_resume_continues_numbering(cfg, start, tmp_path):
    late_finish = {600: {"p1_lap": 133}}
    first = await run_leg(race(late_finish), spec("dummy:random:1", "dummy:crash:40", start), cfg, tmp_path)
    assert first.status == "paused"
    meta = (tmp_path / "meta.json").read_bytes()
    r = await run_leg(race(late_finish), spec("dummy:random:1", "dummy:idle", start), cfg, tmp_path, resume=True)
    assert r.status == "complete" and r.winner == "P1"
    nums = [d["decision"] for d in effective_decisions(tmp_path)]
    assert nums == list(range(1, len(nums) + 1)) and len(nums) == 50 and r.decisions == len(nums)
    assert of_type(tmp_path, "resume") and (tmp_path / "meta.json").read_bytes() == meta


async def test_resume_first_kills_a_player_left_by_the_crashed_attempt(cfg, start, tmp_path):
    """A referee that crashed never stopped its players. On resume, the old process group noted for the seat is
    killed before anything is started; one that can't be killed refuses the resume and leaves the tape alone."""
    import subprocess

    from referee.player import StalePlayerError, _start_time, write_pid_file

    await run_leg(race(), spec("dummy:idle", "dummy:crash:3", start), cfg, tmp_path)
    old = subprocess.Popen(["/bin/sleep", "60"], start_new_session=True)
    write_pid_file(tmp_path / "logs" / "P1.pid", old.pid)
    r = await run_leg(race(), spec("dummy:idle", "dummy:crash:5", start), cfg, tmp_path, resume=True)
    assert old.wait(timeout=5) == -9 and r.decisions == 4
    assert not (tmp_path / "logs" / "P1.pid").exists() and not (tmp_path / "logs" / "P2.pid").exists()
    if os.getuid() != 0:
        (tmp_path / "logs" / "P2.pid").write_text(json.dumps({"pgid": 1, "started": _start_time(1)}))
        before = (tmp_path / "records.jsonl").read_bytes()
        with pytest.raises(StalePlayerError, match="P2"):
            await run_leg(race(), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path, resume=True)
        assert (tmp_path / "records.jsonl").read_bytes() == before


async def test_a_run_as_seat_is_cleared_before_any_player_starts(cfg, start, tmp_path, monkeypatch):
    seen = []

    async def fake_clear(label, *, run_as=None, pid_file=None):
        seen.append((label, run_as, pid_file))

    cleanup_users = []

    def fake_cleanup(user):
        # This test only models run_as. Never kill real processes of an installed player account.
        cleanup_users.append(user)
        return ["true"]

    monkeypatch.setattr(leg_mod, "clear_stale", fake_clear)
    monkeypatch.setattr(leg_mod, "run_as_cleanup", fake_cleanup)
    monkeypatch.setattr(leg_mod, "player_run_as", lambda s, c: "smkclaude" if s == "dummy:idle" else None)
    await run_leg(race(), spec("dummy:idle", "dummy:crash:1", start), cfg, tmp_path)
    assert cleanup_users == ["smkclaude"]
    assert seen == [("P1 (dummy-p1)", "smkclaude", None), ("P2 (dummy-p2)", None, tmp_path / "logs" / "P2.pid")]


async def test_fresh_run_refuses_an_existing_tape(cfg, start, tmp_path):
    await run_leg(race(), spec("players/does-not-exist", "dummy:idle", start), cfg, tmp_path)
    with pytest.raises(FileExistsError):
        await run_leg(race(), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path)


async def test_a_lost_tenth_failure_pause_is_written_on_resume(cfg, start, tmp_path):
    """The referee stops between recording the 4th failed decision (down after 4) and its pause. On resume the pause
    is reconstructed from the streaks: P2's count starts again, P1's goes on from the decisions kept."""
    four = dataclasses.replace(cfg, down_after_failures=4)
    r = await run_leg(race(), spec("dummy:idle", "dummy:broken", start), four, tmp_path)
    assert r.decisions == 4 and r.paused_player == "P2"
    kept = []
    for x in records(tmp_path)[:-1]:  # drop the pause, as if the referee had crashed before writing it
        if x["type"] == "decision" and x["decision"] in (3, 4):
            x["answers"]["P1"]["status"] = "late"  # P1 two failures into its own run
        kept.append(json.dumps(x) + "\n")
    (tmp_path / "records.jsonl").write_text("".join(kept))
    r = await run_leg(race(), spec("dummy:idle", "dummy:broken", start), four, tmp_path, resume=True)
    recovered = [x for x in of_type(tmp_path, "pause") if x.get("recovered")]
    assert len(recovered) == 1 and recovered[0]["player"] == "P2" and recovered[0]["at_decision"] == 4
    assert of_type(tmp_path, "resume")[-1]["failures"] == {"P1": 2, "P2": 0}
    assert r.paused_player == "P2" and r.decisions == 8  # P2 was not down again at once


async def test_resume_keeps_the_failure_streak(cfg, start, tmp_path):
    """P2 is broken every time; P1 crashes at decision 3 with P2 two failures into its streak (down after 4). After
    the resume, P2's streak goes on from the retained decisions: it is down after decision 4, not 6. Its own down
    starts its count again: resumed once more, it is down after decision 8."""
    four = dataclasses.replace(cfg, down_after_failures=4)
    r = await run_leg(race(), spec("dummy:crash:3", "dummy:broken", start), four, tmp_path)
    assert r.paused_player == "P1" and r.decisions == 2
    r = await run_leg(race(), spec("dummy:idle", "dummy:broken", start), four, tmp_path, resume=True)
    assert r.status == "paused" and r.paused_player == "P2" and "4 failed answers" in r.paused_reason
    assert records(tmp_path)[-1]["at_decision"] == 4 and r.decisions == 4
    r = await run_leg(race(), spec("dummy:idle", "dummy:broken", start), four, tmp_path, resume=True)
    assert r.paused_player == "P2" and r.decisions == 8


async def test_rollback_voids_screenshots_and_counts_attempts(cfg, start, tmp_path, monkeypatch):
    from referee import protocol

    sent = []
    real = protocol.decide
    monkeypatch.setattr(protocol, "decide", lambda *a, **kw: sent.append(real(*a, **kw)) or sent[-1])
    leg_dir = tmp_path / "g"
    await run_leg(race(), spec("dummy:idle", "dummy:crash:4", start), cfg, leg_dir)
    assert {(m["decision"], m["attempt"], m["last_retained_decision"]) for m in sent} == {(d, 1, 0) for d in (1, 2, 3, 4)}
    shots = tmp_path / "g.shots"
    assert sorted(p.name for p in shots.iterdir()) == ["000001.png", "000002.png", "000003.png"]
    assert sorted(p.name for p in (leg_dir / "frames").iterdir()) == ["000001.png", "000002.png", "000003.png"]
    sent.clear()
    await run_leg(race(), spec("dummy:idle", "dummy:crash:6", start), cfg, leg_dir, resume=True)
    assert sorted({(m["decision"], m["attempt"], m["last_retained_decision"]) for m in sent}) == [(4, 2, 3), (5, 2, 3), (6, 2, 3)]
    assert sorted(p.name for p in shots.iterdir())[-1] == "000005.png"
    sent.clear()
    await run_leg(race(), spec("dummy:idle", "dummy:crash:6", start), cfg, leg_dir, resume=True)
    assert sent[0]["attempt"] == 3 and sent[0]["last_retained_decision"] == 5
    resumes = of_type(leg_dir, "resume")
    assert [(x["attempt"], x["last_retained_decision"]) for x in resumes] == [(2, 3), (3, 5)]
    assert {d["attempt"] for d in effective_decisions(leg_dir)} == {1, 2}


async def test_shots_root_is_readable_and_the_tape_is_private(cfg, start, tmp_path):
    root = tmp_path / "shots"
    c = dataclasses.replace(cfg, shots_root=root)
    leg_dir = tmp_path / "ep1" / "ep1-leg1"
    await run_leg(race(), spec("dummy:idle", "dummy:crash:3", start), c, leg_dir)
    folder = root / "ep1" / "ep1-leg1"
    assert sorted(p.name for p in folder.iterdir()) == ["000001.png", "000002.png"]
    for d in (root, root / "ep1", folder):
        assert d.stat().st_mode & 0o777 == 0o755, d
    assert all(p.stat().st_mode & 0o777 == 0o644 for p in folder.iterdir())
    assert leg_dir.stat().st_mode & 0o777 == 0o700
    assert not (tmp_path / "ep1" / "ep1-leg1.shots").exists()


async def test_a_start_failure_on_resume_pauses_like_a_down_in_play(cfg, start, tmp_path):
    r = await run_leg(race(), spec("dummy:idle", "dummy:crash:5", start), cfg, tmp_path)
    assert r.decisions == 4
    r = await run_leg(race(), spec("players/does-not-exist", "dummy:idle", start), cfg, tmp_path, resume=True)
    assert r.status == "paused" and r.paused_player == "P1" and r.decisions == 4
    pause = records(tmp_path)[-1]
    assert pause["type"] == "pause" and pause["at_decision"] == 4 and pause["player"] == "P1"
    assert [d["decision"] for d in effective_decisions(tmp_path)] == [1, 2, 3, 4]
    r = await run_leg(race(), spec("dummy:idle", "dummy:crash:6", start), cfg, tmp_path, resume=True)
    assert r.decisions == 5 and of_type(tmp_path, "resume")[-1]["attempt"] == 3


# --- the stuck cap -----------------------------------------------------------------------------------------------

async def test_stuck_leg_pauses(cfg, start, tmp_path, monkeypatch):
    monkeypatch.setattr(leg_mod, "MAX_LEG_FRAMES", 100)
    r = await run_leg(race(), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path)
    assert r.status == "paused" and r.paused_reason == "stuck" and r.paused_player is None
    assert records(tmp_path)[-1] == {"type": "pause", "reason": "stuck", "player": None}
    assert frames_run(tmp_path) == 100  # exactly the cap: a block that reaches it stops on that frame


async def test_resumed_stuck_leg_gets_a_fresh_frame_budget(cfg, start, tmp_path, monkeypatch):
    monkeypatch.setattr(leg_mod, "MAX_LEG_FRAMES", 100)
    late_finish = {250: {"p1_lap": 133}}
    first = await run_leg(race(late_finish), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path)
    assert first.paused_reason == "stuck" and first.decisions > 0
    again = await run_leg(race(late_finish), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path, resume=True)
    assert again.paused_reason == "stuck" and frames_run(tmp_path) == 200  # not paused again at once
    monkeypatch.setattr(leg_mod, "MAX_LEG_FRAMES", 36000)
    done = await run_leg(race(late_finish), spec("dummy:idle", "dummy:idle", start), cfg, tmp_path, resume=True)
    assert done.status == "complete" and done.winner == "P1" and frames_run(tmp_path) == 250
    assert [row[0] for row in TapeReader(tmp_path).telemetry()] == list(range(1, 251))


# --- the screen --------------------------------------------------------------------------------------------------

class RecordingScreen:
    def __init__(self):
        self.calls = []

    def asked(self, decision, wall_ms):
        self.calls.append(("asked", decision))

    def answered(self, decision, answers):
        self.calls.append(("answered", decision, sorted(answers)))

    def frame(self, n, png, frame_index, holding, facts=None):
        assert png.startswith(b"\x89PNG") and set(holding) == {"P1", "P2"}
        assert facts["phase"] in ("countdown", "racing", "over") and set(facts) >= {"p1", "p2", "race_time_cs"}
        self.calls.append(("frame", frame_index))

    def skipped(self, n, png):
        assert png.startswith(b"\x89PNG")
        self.calls.append(("skipped",))


async def test_screen_sees_each_decision_in_order(cfg, start, tmp_path):
    screen = RecordingScreen()
    r = await run_leg(race(), spec("dummy:random:1", "dummy:crash:4", start), cfg, tmp_path, screen=screen)
    assert r.status == "paused" and r.decisions == 3
    calls = screen.calls
    assert calls[0] == ("asked", 1)  # the countdown takes input: nothing is skipped before the first question
    n = cfg.frames_per_decision
    for d in (1, 2, 3):
        at = calls.index(("asked", d))
        assert calls[at + 1] == ("answered", d, ["P1", "P2"])
        assert calls[at + 2: at + 2 + n] == [("frame", i) for i in range(n)]
    assert calls[-1] == ("asked", 4)


async def test_screen_gets_the_facts_of_each_frame(cfg, start, tmp_path):
    seen = []

    class Facts(RecordingScreen):
        def frame(self, n, png, frame_index, holding, facts=None):
            seen.append((n, facts))

    emu = race(P1_FINISHES)
    await run_leg(emu, spec("dummy:idle", "dummy:idle", start), cfg, tmp_path, screen=Facts())
    assert [n for n, _ in seen] == list(range(1, FINISH + 1))
    assert all(f == read_facts(emu.timeline(n), "race", "mario_circuit_1").to_json() for n, f in seen)
    assert seen[-1][1]["phase"] == "over"


async def test_screen_with_leg_started_hook_gets_the_spec_first(cfg, start, tmp_path):
    class Hooked(RecordingScreen):
        def leg_started(self, sp, real_time_ms=0):
            self.calls.append(("leg_started", sp.leg_id))

    screen = Hooked()
    sp = spec("dummy:random:1", "dummy:crash:3", start)
    await run_leg(race(), sp, cfg, tmp_path, screen=screen)
    assert screen.calls[0] == ("leg_started", sp.leg_id)


async def test_a_failing_screen_does_not_change_the_leg(cfg, start, tmp_path):
    class Broken(RecordingScreen):
        def frame(self, *a, **kw):
            raise RuntimeError("screen bug")

    r = await run_leg(race(), spec("dummy:random:1", "dummy:crash:3", start), cfg, tmp_path, screen=Broken())
    assert r.status == "paused" and r.decisions == 2


# --- the real game -----------------------------------------------------------------------------------------------

@pytest.mark.rom
async def test_rom_race_leg_to_the_cap_replays_with_its_telemetry(emu, cfg, tmp_path):
    """Mario Circuit 1, cruise vs idle, capped 300 frames after GO: P1 is ahead and wins at the race cap; the first
    decision is asked on the first countdown frame; the tape re-runs frame for frame with the same telemetry."""
    from referee.menus import start_state_path

    path = start_state_path(cfg, "race", "mario_circuit_1")
    if not path.exists():
        pytest.skip(f"{path.name} missing (make it with: uv run python -m referee boot)")
    capped = dataclasses.replace(cfg, race_cap_frames=300)
    sp = spec("dummy:cruise", "dummy:idle", path)
    t0 = time.monotonic()
    r = await run_leg(emu, sp, capped, tmp_path / "leg")
    print(f"cruise vs idle to the cap: {time.monotonic() - t0:.1f} s, {r.decisions} decisions")
    assert r.status == "complete" and r.end == "race_cap" and r.winner == "P1"
    assert r.time_cs["P1"] == r.time_cs["P2"] >= 500
    tape = TapeReader(tmp_path / "leg")
    first = tape.effective_records()[0]
    assert first["type"] == "decision" and first["facts"]["phase"] == "countdown"
    emu.load_state(tape.start_state())
    assert first["frame_start"] == emu.frame_count
    rows = iter(tape.telemetry())
    for rec in tape.effective_records():
        for a, b, h in zip(rec["applied"]["P1"], rec["applied"]["P2"], rec["frame_hashes"]):
            assert emu.step(a, b) == h
            assert next(rows) == telemetry_row(emu.frame_count, read_facts(emu.ram(), "race", "mario_circuit_1"))
    assert next(rows, None) is None

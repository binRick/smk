"""Dummy players for tests and smoke legs: python -m referee.dummies --kind KIND [...]."""
import argparse
import json
import random
import sys
import time
from pathlib import Path

from referee.player import DUMMY_KINDS
from referee.tape import TapeReader

STEERING = ((), ("left",), ("right",))


def idle(n: int, frames: int) -> dict:
    return {"decision": n, "frames": [[] for _ in range(frames)], "say": "Standing still."}


def cruise(n: int, frames: int) -> dict:
    return {"decision": n, "frames": [["accel"] for _ in range(frames)], "say": "Flat out."}


def random_reply(n: int, frames: int, rng: random.Random) -> dict:
    out = []
    for _ in range(frames):
        buttons = list(rng.choice(STEERING))
        if rng.random() < 0.9:
            buttons.append("accel")
        if rng.random() < 0.05:
            buttons.append("item")
        if rng.random() < 0.05:
            buttons.append("hop")
        out.append(buttons)
    return {"decision": n, "frames": out, "say": "Random buttons."}


def tape_buttons(leg_dir: Path, side: str) -> dict[int, list[list[str]]]:
    """The button blocks a side applied, by decision number."""
    return {r["decision"]: r["applied"][side] for r in TapeReader(leg_dir).effective_records()
            if r["type"] == "decision" and "frame_hashes" in r}


def script_buttons(path: Path, side: str, frames: int) -> dict[int, list[list[str]]]:
    """A side's buttons from an input script (referee.devtools format), cut into decision blocks from frame 0 of the
    start state: block n holds frames (n-1)*frames .. n*frames-1. A leg that never skips plays it frame for frame."""
    from referee.devtools import parse_script

    flat = [list(p1 if side == "P1" else p2) for count, p1, p2 in parse_script(path.read_text()) for _ in range(count)]
    return {i // frames + 1: flat[i : i + frames] for i in range(0, len(flat), frames)}


def send(obj) -> None:
    sys.stdout.write((obj if isinstance(obj, str) else json.dumps(obj)) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="referee.dummies")
    ap.add_argument("--kind", required=True, choices=DUMMY_KINDS)
    ap.add_argument("--seed", type=int, default=0, help="random: RNG seed")
    ap.add_argument("--seconds", type=float, default=25.0, help="slow: seconds to sleep before each reply")
    ap.add_argument("--at", type=int, default=1, help="crash: decision number to exit on; quit: to exit after")
    ap.add_argument("--n", type=int, default=None, help="broken: decisions to break (default: all)")
    ap.add_argument("--tape", help="tape: leg folder to replay")
    ap.add_argument("--script", help="script: input script file to play")
    ap.add_argument("--side", choices=("P1", "P2"), help="tape, script: which side to play")
    args = ap.parse_args(argv)
    if args.kind == "tape" and not (args.tape and args.side):
        ap.error("--kind tape needs --tape and --side")
    if args.kind == "script" and not (args.script and args.side):
        ap.error("--kind script needs --script and --side")

    rng = random.Random(args.seed)
    frames = 12
    broken_left = args.n
    replay = tape_buttons(Path(args.tape), args.side) if args.kind == "tape" else {}
    for line in sys.stdin:
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            frames = msg.get("frames_per_decision", frames)
            if args.kind == "script":
                replay = script_buttons(Path(args.script), args.side, frames)
        elif kind == "bye":
            return
        if kind != "decide":
            continue
        n = msg["decision"]
        if args.kind == "random":
            send(random_reply(n, frames, rng))
        elif args.kind == "cruise":
            send(cruise(n, frames))
        elif args.kind in ("tape", "script"):
            block = replay.get(n, [])  # by the decision asked for, so a resumed leg picks up where it left off
            block = [list(f) for f in block] + [[] for _ in range(frames - len(block))]  # a cut last block, padded
            send({"decision": n, "frames": block, "say": "Replaying tape." if args.kind == "tape" else "Playing script."})
        elif args.kind == "slow":
            time.sleep(args.seconds)
            send(idle(n, frames))
        elif args.kind == "broken" and (broken_left is None or broken_left > 0):
            broken_left = None if broken_left is None else broken_left - 1
            send("{this is not json")
        elif args.kind == "crash" and n == args.at:
            sys.exit(3)
        elif args.kind == "quit" and n == args.at:  # answers, then exits
            send(idle(n, frames))
            sys.exit(0)
        elif args.kind == "flood":  # thousands of replies to an expired decision and 1 MB of stderr, then a reply
            sys.stdout.write((json.dumps({"decision": n - 1, "say": "x" * 200}) + "\n") * 5000)
            sys.stderr.write(("y" * 1023 + "\n") * 1024)
            sys.stderr.flush()
            send(idle(n, frames))
        elif args.kind == "surrogate":  # lone-surrogate JSON escapes in a button name, then in an error value
            bad = chr(0xD800)  # json.dumps writes it as an escape
            send({"decision": n, "frames": [[bad]] * frames, "say": "x."} if n % 2 else {"decision": n, "error": bad})
        elif args.kind == "noisy":
            send("NOISY DUMMY v1 -- not a reply")
            sys.stderr.write(("x" * 1023 + "\n") * 1024)
            sys.stderr.flush()
            send(idle(n, frames))
        elif args.kind == "down":
            send({"decision": n, "error": "usage_limit", "detail": "test"})
        else:
            send(idle(n, frames))


if __name__ == "__main__":
    main()

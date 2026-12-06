"""Leg tapes: an append-only record of a leg that supports resume, rollback, replay and training copies."""
import json
import os
import re
import shutil
import zlib
from pathlib import Path

SIDES = ("P1", "P2")


def _dumps(obj) -> str:
    """JSON that always encodes as UTF-8: a lone surrogate in any string becomes a JSON escape (\\udXXX)."""
    return json.dumps(obj, ensure_ascii=False).encode("utf-8", "backslashreplace").decode("utf-8")


def _write_atomic(path: Path, data: bytes) -> None:
    """Write via a temp file and rename, so a crash never leaves a half-written file under the real name."""
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _complete(data: bytes) -> bytes:
    """records.jsonl up to and including its last LF: the records that were written whole."""
    return data[: data.rfind(b"\n") + 1]


def shots_dir(leg_dir: Path, root: Path | None = None) -> Path:
    """Where the screenshots sent to the players go: <root>/<episode folder>/<leg folder>/ under a shots root, or
    without one a sibling of the leg folder. It holds only PNGs, is not part of the tape (the tape has its own
    copy in frames/), and replay never reads it."""
    leg_dir = Path(leg_dir)
    if root is not None:
        return Path(root) / leg_dir.parent.name / leg_dir.name
    return leg_dir.parent / f"{leg_dir.name}.shots"


def _covered_until(records: list[dict]) -> int | None:
    """The frame number of the last frame the given effective records ran, or None when they ran none."""
    ends = [r["frame_start"] + len(r["frame_hashes"]) for r in records if "frame_hashes" in r and "frame_start" in r]
    return max(ends, default=None)


def tape_real_time_ms(records: list[dict]) -> int:
    """REAL TIME, in ms, after the given effective tape records: the wall time between consecutive questions, summed,
    leaving out the gap across a pause and its resume. The live screen counts it the same way."""
    total, last = 0, None
    for r in records:
        if r["type"] == "resume":
            last = None
        elif r["type"] == "decision":
            if last is not None:
                total += max(0, r["wall_asked"] - last)
            last = r["wall_asked"]
    return total


class TapeWriter:
    def __init__(self, leg_dir: Path, meta: dict, start_state: bytes | None = None):
        """Open (or reopen) a tape. A new tape gets start_state, when given, before meta.json, so a folder with
        meta.json always has its start.state."""
        self.dir = Path(leg_dir)
        (self.dir / "frames").mkdir(parents=True, exist_ok=True)
        (self.dir / "states").mkdir(exist_ok=True)
        if not (self.dir / "meta.json").exists():  # reopening a tape (resume) keeps the original meta
            os.chmod(self.dir, 0o700)  # tapes are the operator's only: they hold both players' sentences
            if start_state is not None:
                self.write_start_state(start_state)
            _write_atomic(self.dir / "meta.json", _dumps(meta).encode())
        self._records = self.dir / "records.jsonl"
        self._telemetry = self.dir / "telemetry.jsonl"
        for path in (self._records, self._telemetry):
            path.touch()
            data = path.read_bytes()
            if data and not data.endswith(b"\n"):  # a crash left a torn last line: cut it off before appending
                path.write_bytes(_complete(data))

    def write_start_state(self, b: bytes) -> None:
        _write_atomic(self.dir / "start.state", b)

    def write_screenshot(self, decision: int, png: bytes) -> str:
        rel = f"frames/{decision:06d}.png"
        (self.dir / rel).write_bytes(png)
        return rel

    def append(self, record: dict) -> None:
        with self._records.open("ab") as f:
            f.write((_dumps(record) + "\n").encode())
            f.flush()
            os.fsync(f.fileno())

    def append_telemetry(self, rows: list[list]) -> None:
        """One line per frame run: telemetry_row (frame number first). Written before the record of the frames, so a
        crash can leave rows no record covers; TapeReader.telemetry ignores them and rollback_telemetry removes them."""
        if not rows:
            return
        with self._telemetry.open("ab") as f:
            f.write("".join(_dumps(r) + "\n" for r in rows).encode())
            f.flush()
            os.fsync(f.fileno())

    def rollback_telemetry(self, last_frame: int) -> None:
        """Drop every row after frame last_frame (the frame a resume goes on from): their frames are void and will be
        run again."""
        rows = _telemetry_rows(self._telemetry)
        if any(r[0] > last_frame for r in rows):
            _write_atomic(self._telemetry, "".join(_dumps(r) + "\n" for r in rows if r[0] <= last_frame).encode())

    def write_state(self, decision: int, b: bytes) -> None:
        _write_atomic(self.dir / "states" / f"{decision:06d}.state.z", zlib.compress(b))

    def write_result(self, result: dict) -> None:
        _write_atomic(self.dir / "result.json", _dumps(result).encode())

    def prune_states(self, keep_every: int = 50, keep_last: int = 16) -> None:
        files = {int(p.name.split(".")[0]): p for p in (self.dir / "states").glob("*.state.z")}
        keep = {d for d in files if d % keep_every == 0} | set(sorted(files)[-keep_last:] if keep_last > 0 else [])
        for d, p in files.items():
            if d not in keep:
                p.unlink()


def _telemetry_rows(path: Path) -> list[list]:
    data = _complete(path.read_bytes()) if path.exists() else b""
    return [json.loads(line.decode("utf-8")) for line in data.split(b"\n") if line.strip()]


class TapeReader:
    def __init__(self, leg_dir: Path):
        self.dir = Path(leg_dir)
        self.meta = json.loads((self.dir / "meta.json").read_text())

    def start_state(self) -> bytes:
        return (self.dir / "start.state").read_bytes()

    def _raw_records(self) -> list[dict]:
        """Every complete record: the file up to its last LF, as TapeWriter keeps it on reopening. Anything after
        the last LF is a record torn by a crash (cut anywhere, even inside a UTF-8 character) and is not read."""
        path = self.dir / "records.jsonl"
        data = _complete(path.read_bytes()) if path.exists() else b""
        return [json.loads(line.decode("utf-8")) for line in data.split(b"\n") if line.strip()]

    def effective_records(self) -> list[dict]:
        out: list[dict] = []
        for r in self._raw_records():
            if r["type"] == "rollback":
                k = r["to_decision"]
                cut = next((i + 1 for i, x in enumerate(out) if x["type"] == "decision" and x["decision"] == k), 0)
                del out[cut:]
            else:
                out.append(r)
        if out and out[-1]["type"] == "decision" and "frame_hashes" not in out[-1]:
            out.pop()
        return out

    def last_completed_decision(self) -> int:
        done = [r["decision"] for r in self.effective_records() if r["type"] == "decision"]
        return max(done, default=0)

    def telemetry(self) -> list[list]:
        """One row per frame the effective records ran, in order. Rows of frames no effective record covers (written
        just before a crash, or voided by a resume that has not yet rewritten the file) are left out."""
        last = _covered_until(self.effective_records())
        if last is None:
            return []
        return [r for r in _telemetry_rows(self.dir / "telemetry.jsonl") if r[0] <= last]

    def state_at(self, decision: int) -> bytes | None:
        if decision == 0:
            return self.start_state()
        p = self.dir / "states" / f"{decision:06d}.state.z"
        return zlib.decompress(p.read_bytes()) if p.exists() else None

    def result(self) -> dict | None:
        p = self.dir / "result.json"
        return json.loads(p.read_text()) if p.exists() else None


# The referee's own reasons for a failed answer. Any other reason quotes the player (an "error:<value>" reply, an
# unknown button name) and is blanked in training copies.
_FIXED_REASONS = frozenset({
    "json", "utf8", "line_too_long", "shape", "decision:mismatch", "frames:count", "frames:opposite", "say:empty",
    "say:too_long", "say:utf8", "say:line_break", "say:multi_sentence", "late", "usage_limit", "auth", "unavailable", "not_running", "exit", "stdout_closed", "stdin_closed",
})
_FIXED_REASON = re.compile(r"(exit:-?\d+|start:[A-Za-z]+)")
# What a training copy keeps of a leg folder. Everything else (logs/ with both players' stderr, stray files) stays out.
_TRAINING_FILES = ("start.state", "result.json")  # meta.json is copied through _training_meta
_TRAINING_DIRS = ("states",)  # frames/ is copied per retained decision; telemetry.jsonl as TapeReader reads it


def _fixed_reason(reason):
    if reason is None or reason in _FIXED_REASONS or (isinstance(reason, str) and _FIXED_REASON.fullmatch(reason)):
        return reason
    return ""


def _no_paths(obj):
    """obj with every string that names a file path (absolute, or from a home folder) blanked."""
    if isinstance(obj, dict):
        return {k: _no_paths(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_no_paths(v) for v in obj]
    if isinstance(obj, str) and (obj.startswith(("/", "~")) or "/Users/" in obj or "/home/" in obj):
        return ""
    return obj


def _training_meta(meta: dict) -> dict:
    """A tape's meta.json for a training copy: no executable or folder of either player (each seat's spec), and no
    other string naming a path on the operator's machine."""
    meta = json.loads(_dumps(meta))
    for seat in (meta.get("seats") or {}).values():
        if isinstance(seat, dict):
            seat.pop("spec", None)
    return _no_paths(meta)


def strip_sentences(src: Path, dst: Path) -> None:
    """Copy a leg folder as a training tape: no player-written text survives. Every answer's say, raw and discarded
    lines are emptied, a reason that quotes the player is blanked, and logs/ is never copied. frames/ gets only the
    screenshots of retained decisions."""
    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=False)
    for name in _TRAINING_FILES:
        if (src / name).is_file():
            shutil.copy2(src / name, dst / name)
    if (src / "meta.json").is_file():
        (dst / "meta.json").write_text(_dumps(_training_meta(json.loads((src / "meta.json").read_text()))))
    for name in _TRAINING_DIRS:
        if (src / name).is_dir():
            shutil.copytree(src / name, dst / name, ignore=shutil.ignore_patterns("*.tmp"))
    (dst / "frames").mkdir()
    (dst / "telemetry.jsonl").write_text("".join(_dumps(r) + "\n" for r in TapeReader(src).telemetry()))
    for r in TapeReader(src).effective_records():  # only the screenshots of decisions that stand
        shot = r.get("screenshot") if r["type"] == "decision" else None
        if shot and (src / shot).is_file() and Path(shot).parent == Path("frames"):
            shutil.copy2(src / shot, dst / shot)
    out = []
    for r in TapeReader(src)._raw_records():
        for ans in (r.get("answers") or {}).values():
            for key in ("say", "raw"):
                if key in ans:
                    ans[key] = ""
            if "discarded" in ans:
                ans["discarded"] = []
            if "reason" in ans:
                ans["reason"] = _fixed_reason(ans["reason"])
        out.append(_dumps(r) + "\n")
    (dst / "records.jsonl").write_text("".join(out))

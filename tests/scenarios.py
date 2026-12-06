"""Scripted scenarios: input scripts for ROM tests, and a fake emulator whose work RAM follows a scripted timeline."""
import hashlib
import io
from collections.abc import Iterable
from pathlib import Path

from PIL import Image

from referee.devtools import parse_script, run_script
from referee.facts import DEFAULT_RAM_MAP, Phase, read_facts

GO = 30  # frames from a fake start state (the first frame of the countdown) to GO
FAKE_MAGIC = b"FAKE"


def at(emu, state: bytes, script: str) -> bytes:
    """Load the state, run the script and return work RAM."""
    emu.load_state(state)
    run_script(emu, parse_script(script))
    return emu.ram()


def phase_trace(emu, state: bytes, mode: str, course: str, script: str) -> list[Phase]:
    """Load the state, run the script and return the phase after each frame."""
    emu.load_state(state)
    phases: list[Phase] = []
    run_script(emu, parse_script(script), lambda _n: phases.append(read_facts(emu.ram(), mode, course).phase))
    return phases


def ram_with(**values) -> bytes:
    """128 KB of work RAM with the named map entries set: little-endian, two's complement, BCD where the map says."""
    ram = bytearray(0x20000)
    for name, v in values.items():
        e = DEFAULT_RAM_MAP[name]
        if e.encoding == "bcd":
            v = int(str(v), 16)  # 59 -> 0x59
        elif e.encoding != "bin":
            raise ValueError(f"{name}: no encoder for {e.encoding}")
        ram[e.offset : e.offset + e.width] = (v % (1 << (8 * e.width))).to_bytes(e.width, "little")
    return bytes(ram)


class Timeline:
    """Work RAM as a function of the frame number, for a leg played on a FakeEmulator.

    Frames before go are the countdown, then the karts race (race: both on lap 1, P1 2nd and P2 1st; battle: 3
    balloons each). The race clock starts at GO and, as in the game, never stops. events: {frame: {entry: value}},
    each applied from its frame on."""

    def __init__(self, mode: str = "race", go: int = GO, events: dict[int, dict] | None = None):
        self.mode, self.go = mode, go
        self.events = sorted((events or {}).items())
        self.base = {"p2_driver": 2}
        if mode == "race":
            self.base.update(p1_lap=127, p2_lap=127, p1_place=2, p2_place=0)
        else:
            self.base.update(p1_balloons=1, p2_balloons=1)  # the game's placeholder before a kart's first pop

    def race_time_cs(self, frame: int) -> int:
        return max(0, frame - self.go) * 100 // 60

    def values(self, frame: int) -> dict:
        v = dict(self.base, phase=4 if frame < self.go else 6)
        if self.mode == "race" and frame >= self.go:
            v.update(p1_lap=128, p2_lap=128)
        for at, ev in self.events:
            if at <= frame:
                v.update(ev)
        cs = self.race_time_cs(frame)
        v.update(time_min=cs // 6000, time_s=cs // 100 % 60, time_cs=cs % 100)
        return v

    def __call__(self, frame: int) -> bytes:
        return ram_with(**self.values(frame))


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (40, 120, 200)).save(out, format="PNG")
    return out.getvalue()


class FakeEmulator:
    """What the leg runner uses of an Emulator, with no ROM: RAM from a Timeline of the frame number, a frame hash of
    the frame number and the buttons held, and states that hold only the frame number."""

    fps = 60.0988
    sample_rate = 32040
    PNG = _png()

    def __init__(self, timeline: Timeline):
        self.timeline = timeline
        self.frame_count = 0

    def step(self, p1: Iterable[str], p2: Iterable[str]) -> str:
        self.frame_count += 1
        return hashlib.sha1(f"{self.frame_count}|{','.join(p1)}|{','.join(p2)}".encode()).hexdigest()[:16]

    def ram(self) -> bytes:
        return self.timeline(self.frame_count)

    def frame_png(self) -> bytes:
        return self.PNG

    def save_state(self) -> bytes:
        return FAKE_MAGIC + self.frame_count.to_bytes(8, "little")

    def load_state(self, b: bytes) -> None:
        if b[:4] != FAKE_MAGIC:
            raise ValueError(f"not a fake state: {b[:4]!r}")
        self.frame_count = int.from_bytes(b[4:12], "little")


def fake_start_state(folder: Path) -> Path:
    """A start state for a FakeEmulator: frame 0, the first frame of the countdown."""
    path = Path(folder) / "fake-start.state"
    path.write_bytes(FAKE_MAGIC + (0).to_bytes(8, "little"))
    return path

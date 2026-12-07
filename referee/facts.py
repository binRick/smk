"""What the referee knows about the race or battle, as plain types, and read_facts, which reads them from work RAM."""
import logging
import tomllib
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path


log = logging.getLogger(__name__)
FACTS_VERSION = 2
_warned_phases: set[str] = set()  # unknown phase names already warned about


class Phase(str, Enum):
    COUNTDOWN = "countdown"
    RACING = "racing"
    OVER = "over"


@dataclass(frozen=True)
class Kart:
    driver: str
    x: int
    y: int
    heading: int
    speed: int
    lap: int | None  # race only, else None
    place: int | None
    coins: int | None
    item: str | None  # None: the item box is empty; "roulette" while it spins
    balloons: int | None  # battle only
    state: str  # driving | spun_out | airborne | fallen | rescued | finished
    finished: bool


@dataclass(frozen=True)
class Facts:
    mode: str
    course: str
    laps_total: int | None
    race_time_cs: int
    phase: Phase
    p1: Kart
    p2: Kart

    def to_json(self) -> dict:
        return {
            "mode": self.mode, "course": self.course, "laps_total": self.laps_total,
            "race_time_cs": self.race_time_cs, "phase": self.phase.value, "p1": asdict(self.p1), "p2": asdict(self.p2),
        }  # fmt: skip


def accepts_input(phase: Phase) -> bool:
    """Input counts during the countdown too: accel held from the right moment gives a rocket start, held too early
    stalls the kart (Task 4 report)."""
    return phase in (Phase.COUNTDOWN, Phase.RACING)


# Per-kart telemetry columns, in order (the driver never changes, so it is left out).
KART_FIELDS = ("x", "y", "heading", "speed", "lap", "place", "coins", "item", "balloons", "state", "finished")
TELEMETRY_FIELDS = ("frame", "race_time_cs", *(f"p1_{k}" for k in KART_FIELDS), *(f"p2_{k}" for k in KART_FIELDS))


def telemetry_row(frame: int, f: Facts) -> list:
    """[frame, race_time_cs, *p1 fields, *p2 fields], in TELEMETRY_FIELDS order."""
    return [frame, f.race_time_cs, *(getattr(f.p1, k) for k in KART_FIELDS), *(getattr(f.p2, k) for k in KART_FIELDS)]


RAM_MAP_PATH = Path(__file__).parent / "smk_ram.toml"
KART_ENTRIES = (
    "driver", "x", "y", "heading", "speed", "lap", "place", "coins", "item", "item_box", "balloons", "popped",
    "motion", "hit", "skid",
)  # fmt: skip
REQUIRED_ENTRIES = (
    "phase", "time_min", "time_s", "time_cs", *(f"{p}_{e}" for p in ("p1", "p2") for e in KART_ENTRIES),
)  # fmt: skip
ENCODINGS = ("bin", "bcd", "digits")
SPIN_SKIDS = frozenset({12, 14, 16})  # skid values of a spin: banana, spun out to the right, to the left


@dataclass(frozen=True)
class RamEntry:
    offset: int
    width: int
    encoding: str = "bin"
    signed: bool = False
    digits: int = 1
    map: dict[int, str] = field(default_factory=dict)

    def value(self, ram: bytes) -> int:
        if self.encoding == "digits":
            n = 0
            for i in range(self.digits):
                n = n * 10 + self._cell(ram, self.offset + i * self.width)
            return n
        raw = self._cell(ram, self.offset)
        if self.encoding == "bcd":
            n, scale = 0, 1
            while raw:
                n += (raw & 0xF) * scale
                raw >>= 4
                scale *= 10
            return n
        if self.signed and raw >= 1 << (8 * self.width - 1):
            raw -= 1 << (8 * self.width)
        return raw

    def name(self, ram: bytes) -> str:
        """The mapped name of the value, or "unknown:<value>"."""
        v = self.value(ram)
        return self.map.get(v, f"unknown:{v}")

    def _cell(self, ram: bytes, offset: int) -> int:
        return int.from_bytes(ram[offset : offset + self.width], "little")


@dataclass(frozen=True)
class RamMap:
    entries: dict[str, RamEntry]
    laps_total: int
    lap_base: int
    battle_balloons: int

    def __getitem__(self, name: str) -> RamEntry:
        return self.entries[name]

    def get(self, name: str) -> RamEntry | None:
        return self.entries.get(name)


def load_ram_map(path: Path = RAM_MAP_PATH) -> RamMap:
    d = tomllib.loads(Path(path).read_text())
    constants = {k: d.pop(k) for k in ("laps_total", "lap_base", "battle_balloons")}
    entries = {}
    for name, e in d.items():
        if e.get("width") not in (1, 2):
            raise ValueError(f"{name}: width must be 1 or 2")
        if e.get("encoding", "bin") not in ENCODINGS:
            raise ValueError(f"{name}: encoding must be one of {', '.join(ENCODINGS)}")
        entries[name] = RamEntry(
            offset=e["offset"],
            width=e["width"],
            encoding=e.get("encoding", "bin"),
            signed=e.get("signed", False),
            digits=e.get("digits", 1),
            map={int(k): v for k, v in e.get("map", {}).items()},
        )
    missing = [n for n in REQUIRED_ENTRIES if n not in entries]
    if missing:
        raise ValueError(f"RAM map {path} lacks {', '.join(missing)}")
    return RamMap(entries, **constants)


DEFAULT_RAM_MAP = load_ram_map()


def _balloons(ram: bytes, m: RamMap, p: str) -> int:
    """The game sets the balloon count at each pop and holds a placeholder 1 before the first: a kart that has not
    lost a balloon yet (popped flag 0) has them all. 0 is always 0: it is what ends the battle."""
    raw = m[f"{p}_balloons"].value(ram)
    if raw == 0:
        return 0
    return raw if m[f"{p}_popped"].value(ram) else m.battle_balloons


def _kart(ram: bytes, m: RamMap, p: str, race: bool, hit_mask: int) -> Kart:
    lap_raw = m[f"{p}_lap"].value(ram) - m.lap_base  # 0 on the grid, 1-5 racing, 6 finished
    finished = race and lap_raw > m.laps_total
    item = None
    if m[f"{p}_item_box"].name(ram) == "held":
        item = m[f"{p}_item"].name(ram)
    elif m[f"{p}_item_box"].name(ram) == "roulette":
        item = "roulette"
    motion = m[f"{p}_motion"].name(ram)
    if finished:
        state = "finished"
    elif motion in ("fallen", "rescued"):
        state = motion
    elif m[f"{p}_hit"].value(ram) & hit_mask or m[f"{p}_skid"].value(ram) in SPIN_SKIDS:
        state = "spun_out"
    elif motion == "airborne":
        state = "airborne"
    else:
        state = "driving"
    return Kart(
        driver=m[f"{p}_driver"].name(ram),
        x=m[f"{p}_x"].value(ram),
        y=m[f"{p}_y"].value(ram),
        heading=m[f"{p}_heading"].value(ram),
        speed=m[f"{p}_speed"].value(ram),
        lap=min(max(lap_raw, 1), m.laps_total) if race else None,
        place=m[f"{p}_place"].value(ram) // 2 + 1 if race else None,
        coins=m[f"{p}_coins"].value(ram) if race else None,
        item=item,
        balloons=None if race else _balloons(ram, m, p),
        state=state,
        finished=finished,
    )


def read_facts(ram: bytes, mode: str, course: str, ram_map: RamMap | None = None,
               *, version: int = FACTS_VERSION) -> Facts:
    """The phase: OVER once a kart has finished (Match Race ends there: the game shows WON / LOST and the other kart
    stops) or a kart has no balloons left; else COUNTDOWN until GO, then RACING."""
    if version not in (1, FACTS_VERSION):
        raise ValueError(f"unsupported facts version: {version}")
    m = ram_map or DEFAULT_RAM_MAP
    race = mode == "race"
    # Bit 7 marks airborne; bit 5 selects the feather's rotation direction and may persist after landing.
    # Neither is a damage flag. Version 1 reproduces the interpretation recorded in historical tapes.
    hit_mask = 0x7F if version == 1 else 0x5F
    p1, p2 = _kart(ram, m, "p1", race, hit_mask), _kart(ram, m, "p2", race, hit_mask)
    if p1.finished or p2.finished or 0 in (p1.balloons, p2.balloons):
        phase = Phase.OVER
    elif (phase_name := m["phase"].name(ram)) == "countdown":
        phase = Phase.COUNTDOWN
    else:
        if phase_name.startswith("unknown:") and phase_name not in _warned_phases:  # safe default, but say so once
            _warned_phases.add(phase_name)
            log.warning("unknown phase byte (%s): treated as RACING", phase_name)
        phase = Phase.RACING
    time_cs = m["time_min"].value(ram) * 6000 + m["time_s"].value(ram) * 100 + m["time_cs"].value(ram)
    return Facts(mode, course, m.laps_total if race else None, time_cs, phase, p1, p2)

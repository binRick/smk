"""Charts of a leg: racing lines over the course shape, speed, place, balloons and thinking time. Dark theme, seat colours."""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from referee.facts import TELEMETRY_FIELDS  # noqa: E402
from referee.tape import TapeReader  # noqa: E402

SEAT_COLOURS = {"P1": "#e8423a", "P2": "#3fbf4f"}
BG, FG, GREY = "#14151a", "#d8dae0", "#4a4d57"


def _fields(tape: TapeReader) -> dict[str, int]:
    return {n: i for i, n in enumerate(tape.meta.get("telemetry_fields") or TELEMETRY_FIELDS)}


def course_points(tapes_root: Path, course: str) -> list[tuple[int, int]]:
    """Every telemetry x,y of both karts in every leg on this course found under tapes_root, recursively."""
    pts: list[tuple[int, int]] = []
    for meta in sorted(Path(tapes_root).rglob("meta.json")):
        try:
            tape = TapeReader(meta.parent)
            if tape.meta.get("course") != course:
                continue
            col = _fields(tape)
            for r in tape.telemetry():
                for s in ("p1", "p2"):
                    pts.append((r[col[f"{s}_x"]], r[col[f"{s}_y"]]))
        except (OSError, ValueError, KeyError, TypeError):
            continue  # not a leg tape, or an unreadable one: it adds no points
    return pts


def _figure(title: str, size=(8, 6)):
    fig, ax = plt.subplots(figsize=size, facecolor=BG)
    ax.set_facecolor(BG)
    ax.set_title(title, color=FG)
    ax.tick_params(colors=FG)
    for sp in ax.spines.values():
        sp.set_color(GREY)
    return fig, ax


def _save(fig, ax, path: Path, legend=True) -> None:
    if legend and ax.get_legend_handles_labels()[0]:
        ax.legend(facecolor=BG, edgecolor=GREY, labelcolor=FG)
    fig.tight_layout()
    fig.savefig(path, facecolor=BG, dpi=100)
    plt.close(fig)


def render_leg_charts(leg_dir: Path, analysis: dict, tapes_root: Path | None = None) -> list[Path]:
    """Write the charts into <leg_dir>/analysis/ and return their paths. tapes_root (default: two folders above the
    leg, the folder holding the episode folders) is searched for the course shape."""
    leg_dir = Path(leg_dir)
    tape = TapeReader(leg_dir)
    col, rows = _fields(tape), tape.telemetry()
    mode, course = tape.meta.get("mode"), tape.meta.get("course")
    root = Path(tapes_root) if tapes_root is not None else leg_dir.parent.parent
    out = leg_dir / "analysis"
    out.mkdir(exist_ok=True)
    t = [r[col["race_time_cs"]] / 100 for r in rows]
    paths = []

    fig, ax = _figure(f"racing lines: {course}")
    shape = course_points(root, course) if course else []
    if shape:
        ax.scatter(*zip(*shape), s=1, c=GREY, linewidths=0)
    for s, c in SEAT_COLOURS.items():
        ax.plot([r[col[f"{s.lower()}_x"]] for r in rows], [r[col[f"{s.lower()}_y"]] for r in rows], c=c, lw=1.2, label=s)
    ax.set_aspect("equal")
    _save(fig, ax, paths.append(out / "lines.png") or paths[-1])

    fig, ax = _figure("speed")
    for s, c in SEAT_COLOURS.items():
        ax.plot(t, [r[col[f"{s.lower()}_speed"]] for r in rows], c=c, lw=1, label=s)
    ax.set_xlabel("race time (s)", color=FG)
    _save(fig, ax, paths.append(out / "speed.png") or paths[-1])

    key, name = ("place", "place.png") if mode == "race" else ("balloons", "balloons.png")
    fig, ax = _figure("place (1 = leading)" if mode == "race" else "balloons left")
    for s, c in SEAT_COLOURS.items():
        ys = [r[col[f"{s.lower()}_{key}"]] for r in rows]
        ax.step(t, [0 if y is None else y for y in ys], where="post", c=c, lw=1.5, label=s)
    if mode == "race":
        ax.invert_yaxis()
    ax.set_xlabel("race time (s)", color=FG)
    _save(fig, ax, paths.append(out / name) or paths[-1])

    fig, ax = _figure("thinking time per answer (s)", (6, 5))
    secs = {s: [a["seconds"] for r in tape.effective_records() if r["type"] == "decision"
                for k, a in (r.get("answers") or {}).items() if k == s and a.get("seconds") is not None] for s in SEAT_COLOURS}
    shown = [s for s in SEAT_COLOURS if secs[s]]
    if shown:
        bp = ax.boxplot([secs[s] for s in shown], tick_labels=shown, patch_artist=True, medianprops={"color": FG})
        for patch, s in zip(bp["boxes"], shown):
            patch.set_facecolor(SEAT_COLOURS[s])
        for el in ("whiskers", "caps", "fliers"):
            for line in bp[el]:
                line.set(color=FG, markeredgecolor=FG)
    _save(fig, ax, paths.append(out / "think.png") or paths[-1], legend=False)
    return paths

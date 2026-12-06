"""python -m analysis LEG_DIR | --episode DIR | --series TAPES_DIR: write analysis.json and charts for a leg; roll an
episode or the whole series up per entrant."""
import argparse
import json
import sys
from pathlib import Path

from analysis.charts import render_leg_charts
from analysis.events import SIDES, leg_analysis

ROLLUP_KEYS = ("items_used", "hits", "falls")


def analyse_leg(leg_dir: Path, tapes_root: Path | None = None) -> dict:
    result = leg_analysis(leg_dir)
    render_leg_charts(leg_dir, result, tapes_root)
    return result


def _add(total: dict, leg: dict, side: str) -> None:
    total["legs"] += 1
    for k in ROLLUP_KEYS:
        total[k] += leg[k][side]
    total["laps"] += len(leg["laps"][side])
    top = leg["top_speed"][side]
    if top is not None:
        total["top_speed"] = max(total["top_speed"] or 0, top)
    total["late"] += leg["think_s"][side]["late"]
    total["broken"] += leg["think_s"][side]["broken"]


def _empty() -> dict:
    return {"legs": 0, **dict.fromkeys(ROLLUP_KEYS, 0), "laps": 0, "top_speed": None, "late": 0, "broken": 0}


def episode_rollup(episode_dir: Path, tapes_root: Path | None = None, into: dict | None = None) -> dict:
    """Analyse every leg of an episode and sum the numbers per entrant (the seats swap between legs)."""
    episode_dir = Path(episode_dir)
    ep = json.loads((episode_dir / "episode.json").read_text())
    totals = into if into is not None else {}
    for entry in ep["legs"]:
        leg_dir = episode_dir / entry["leg_id"]
        if not (leg_dir / "meta.json").exists():
            continue
        leg = analyse_leg(leg_dir, tapes_root)
        for side in SIDES:
            _add(totals.setdefault(entry[side], _empty()), leg, side)
    return totals


def series_rollup(tapes_root: Path) -> dict:
    totals: dict = {}
    for ep in sorted(Path(tapes_root).glob("*/episode.json")):
        episode_rollup(ep.parent, tapes_root, totals)
    return totals


def _write(totals: dict, folder: Path, name: str) -> None:
    (folder / "analysis").mkdir(exist_ok=True)
    (folder / "analysis" / name).write_text(json.dumps(totals, indent=1))
    print(json.dumps(totals, indent=1))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m analysis")
    ap.add_argument("leg_dir", type=Path, nargs="?")
    ap.add_argument("--episode", type=Path)
    ap.add_argument("--series", type=Path)
    a = ap.parse_args(argv)
    if sum(x is not None for x in (a.leg_dir, a.episode, a.series)) != 1:
        ap.error("give exactly one of LEG_DIR, --episode DIR, --series TAPES_DIR")
    if a.leg_dir:
        analyse_leg(a.leg_dir)
        print(f"wrote {a.leg_dir / 'analysis'}")
    elif a.episode:
        _write(episode_rollup(a.episode, a.episode.parent), a.episode, "episode.json")
    else:
        _write(series_rollup(a.series), a.series, "series.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

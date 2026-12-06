"""Referee command line: doctor, boot, practice, episode, resume, series, strip-sentences, workspace, shot, ramsearch."""
import hashlib
import os
import shutil
import sys
from pathlib import Path

from referee.config import Config
from referee.config import load_config as _load_config
from referee.rom import RomError, load_rom

CHROME = Path("/Applications/Google Chrome.app")


def load_config() -> Config:
    """smk.toml at the repo root, or the file SMK_CONFIG names (a way to run with other settings, such as a short cap)."""
    path = os.environ.get("SMK_CONFIG")
    return _load_config(Path(path).expanduser() if path else None)


def doctor() -> int:
    cfg = load_config()
    checks: list[tuple[str, bool, str]] = []
    v = sys.version_info
    checks.append(("python", v >= (3, 12), f"{v.major}.{v.minor}.{v.micro}"))
    try:
        rom = load_rom(cfg.rom_path, cfg.rom_sha1)
        checks.append(("rom", True, f"{rom.sha1} {rom.name}"))
    except (RomError, OSError) as e:
        checks.append(("rom", False, str(e)))
    if not cfg.core_path.exists():
        checks.append(("core", False, f"missing {cfg.core_path}"))
    else:
        got = hashlib.sha1(cfg.core_path.read_bytes()).hexdigest()
        checks.append(("core", got == cfg.core_sha1, f"expected {cfg.core_sha1 or '(unset)'}, got {got}"))
    ff = shutil.which("ffmpeg")
    checks.append(("ffmpeg", bool(ff), ff or "not on PATH"))
    checks.append(("chrome", CHROME.exists(), str(CHROME)))
    for name, ok, msg in checks:
        print(f"{'OK  ' if ok else 'FAIL'} {name}: {msg}")
    return 0 if all(ok for _, ok, _ in checks) else 1


def boot() -> int:
    """Write the start state of each course and print its SHA-1."""
    from referee.emulator import Emulator
    from referee.menus import COURSES, boot_state_path, boot_to_start

    cfg = load_config()
    emu = Emulator(cfg)
    try:
        for course, mode in COURSES.items():
            state = boot_to_start(emu, mode, course)
            path = boot_state_path(cfg, mode, course)  # this setup's own states folder, never the official start states
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(state)
            print(f"{hashlib.sha1(state).hexdigest()}  {path}")
    finally:
        emu.close()
    return 0


def _stamp() -> str:
    import time

    return time.strftime("%Y%m%d-%H%M%S")


def _screen(enabled: bool, port: int | None = None, fallback: bool = False):
    """The live screen sink, when asked for. It binds 127.0.0.1 only; stop it when the command ends. port overrides
    smk.toml (0: any free port). With fallback, a busy port gives way to a free one. The printed URL carries the
    run's access token: the page and its events answer 403 without it."""
    if not enabled:
        return None
    from referee.screen_server import start_screen

    cfg = load_config()
    try:
        try:
            screen = start_screen(cfg, port)
        except OSError:
            if not fallback or port == 0:
                raise
            screen = start_screen(cfg, 0)
    except OSError as e:
        raise SystemExit(f"--screen: cannot start the screen server: {e}")
    print(f"screen: {screen.server.page_url()}", flush=True)
    return screen


def _add_screen_flags(ap, port_help: str) -> None:
    ap.add_argument("--screen", action="store_true", help="show the live broadcast screen (prints its URL)")
    ap.add_argument("--port", type=int, help=port_help)


def _report(state, episode_dir: Path, screen_flag: bool = False) -> int:
    """Print how a run ended; exit 2 with the way to resume when a leg is paused."""
    paused = state.paused()
    if paused:
        r = paused["result"]
        print(f"PAUSED {r['leg_id']}: {r.get('paused_reason')} (player: {r.get('paused_player') or 'no player'})")
        print(f"resume with: uv run python -m referee resume {episode_dir}" + (" --screen" if screen_flag else ""))
        return 2
    if state.practice:
        for g in state.legs:
            r = g["result"]
            print(f"{r['leg_id']}: {r['end']}, winner {r['winner'] or 'none'}")
        return 0
    o = state.outcome()
    a, b = state.entrants
    verdict = f"{o['winner']} wins" + (f" on {o['tiebreak']}" if o["tiebreak"] else "") if o["winner"] else "a draw"
    print(f"episode {state.no} over. legs {a} {o['legs_won'][a]}-{o['legs_won'][b]} {b}; {verdict}")
    return 0


def _run(coro_fn, cfg, episode_dir: Path, *args, screen=None) -> int:
    """Run an episode coroutine with the live screen sink, if any (None: no screen); the screen stops at the end."""
    import asyncio

    from referee.player import StalePlayerError

    try:
        state = asyncio.run(coro_fn(cfg, episode_dir, *args, screen=screen))
    except StalePlayerError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    finally:
        if screen is not None:
            screen.close()
    return _report(state, episode_dir, screen is not None)


def practice_cli(argv: list[str]) -> int:
    import argparse

    from referee.episode import practice_state, run_episode
    from referee.menus import COURSES

    ap = argparse.ArgumentParser(prog="python -m referee practice")
    ap.add_argument("--p1", required=True)
    ap.add_argument("--p2", required=True)
    ap.add_argument("--mode", required=True, choices=["race", "battle"])
    ap.add_argument("--course", required=True, choices=list(COURSES))
    ap.add_argument("--legs", type=int, default=1)
    ap.add_argument("--out", type=Path)
    _add_screen_flags(ap, "screen port (default: smk.toml's, or a free one if that is busy; 0: free)")
    a = ap.parse_args(argv)
    if COURSES[a.course] != a.mode:
        print(f"refused: {a.course} is a {COURSES[a.course]} course, not {a.mode}", file=sys.stderr)
        return 1
    if a.legs < 1:
        print("refused: --legs must be at least 1", file=sys.stderr)
        return 1
    cfg = load_config()
    out = (a.out.expanduser() if a.out else cfg.tapes_dir / f"practice-{_stamp()}").resolve()
    if (out / "episode.json").exists():
        print(f"{out} already holds an episode; resume it instead", file=sys.stderr)
        return 1
    state = practice_state(cfg, a.p1, a.p2, a.mode, a.course, a.legs)
    return _run(run_episode, cfg, out, state, screen=_screen(a.screen, a.port, fallback=True))


def episode_cli(argv: list[str]) -> int:
    import argparse

    from referee.episode import episode_state, run_episode
    from referee.finals import EntrantError, ShotsRootError, verify_finals_entrants, verify_finals_shots_root

    ap = argparse.ArgumentParser(prog="python -m referee episode")
    ap.add_argument("no", type=int, help="the episode number ([[series.episodes]] in smk.toml)")
    ap.add_argument("--claude", required=True, help="Claude's player folder ([players.claude] in smk.toml)")
    ap.add_argument("--chatgpt", required=True, help="ChatGPT's player folder ([players.chatgpt] in smk.toml)")
    ap.add_argument("--out", type=Path)
    _add_screen_flags(ap, "screen port (default: smk.toml's; 0: a free one)")
    a = ap.parse_args(argv)
    cfg = load_config()
    out = (a.out.expanduser() if a.out else cfg.tapes_dir / f"ep{a.no}").resolve()
    if (out / "episode.json").exists():
        print(f"{out} already holds an episode; resume it instead", file=sys.stderr)
        return 1
    try:
        state = episode_state(cfg, a.no, a.claude, a.chatgpt)
        verify_finals_entrants(cfg, a.claude, a.chatgpt)
        verify_finals_shots_root(cfg, out)
    except (ValueError, EntrantError, ShotsRootError) as e:  # unknown episode, wrong entrants or screenshot root
        print(f"refused: {e}", file=sys.stderr)
        return 1
    return _run(run_episode, cfg, out, state, screen=_screen(a.screen, a.port))


def resume_cli(argv: list[str]) -> int:
    import argparse

    from referee.episode import EpisodeFormatError, EpisodeState, resume_episode
    from referee.finals import EntrantError, ShotsRootError, verify_finals_entrants, verify_finals_shots_root

    ap = argparse.ArgumentParser(prog="python -m referee resume")
    ap.add_argument("episode_dir", type=Path)
    _add_screen_flags(ap, "screen port (default: smk.toml's; 0: a free one)")
    a = ap.parse_args(argv)
    cfg, episode_dir = load_config(), a.episode_dir.expanduser().resolve()
    try:
        state = EpisodeState.load(cfg, episode_dir)
        if not state.practice:
            verify_finals_entrants(cfg, state.specs["claude"], state.specs["chatgpt"])
            verify_finals_shots_root(cfg, episode_dir)
    except (OSError, EpisodeFormatError, EntrantError, ShotsRootError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    return _run(resume_episode, cfg, episode_dir, screen=_screen(a.screen, a.port, fallback=state.practice))


def series_cli(argv: list[str]) -> int:
    import argparse

    from referee.episode import series_scoreboard

    ap = argparse.ArgumentParser(prog="python -m referee series")
    ap.add_argument("--tapes", type=Path, help="folder holding ep<N>/ (default: [dirs] tapes in smk.toml)")
    a = ap.parse_args(argv)
    cfg = load_config()
    board = series_scoreboard(cfg, (a.tapes or cfg.tapes_dir).expanduser().resolve())
    for e in board["episodes"]:
        line = f"ep{e['no']} {e['mode']:6} {e['course']:16} {e['status']}"
        if "legs_won" in e:
            line += f"  legs claude {e['legs_won']['claude']}-{e['legs_won']['chatgpt']} chatgpt"
        if e["status"] == "complete":
            line += f"  winner: {e['winner'] or 'draw'}" + (f" ({e['tiebreak']})" if e["tiebreak"] else "")
        print(line)
    w, lw = board["won"], board["legs_won"]
    print(f"episodes won: claude {w['claude']}, chatgpt {w['chatgpt']} "
          f"(race {board['won_race']['claude']}-{board['won_race']['chatgpt']}, "
          f"battle {board['won_battle']['claude']}-{board['won_battle']['chatgpt']})")
    print(f"legs won: claude {lw['claude']}, chatgpt {lw['chatgpt']}")
    print(f"leader: {board['leader'] or 'level'}")
    return 0


def workspace_cli(argv: list[str]) -> int:
    import argparse

    from referee.workspaces import SIDES, add_training_tapes, make_workspace

    ap = argparse.ArgumentParser(prog="python -m referee workspace")
    ap.add_argument("--side", required=True, choices=SIDES)
    ap.add_argument("--dest", required=True, type=Path)
    ap.add_argument("--tapes", nargs="*", type=Path, default=[], help="leg tapes to copy in with the sentences removed")
    a = ap.parse_args(argv)
    dest = a.dest.expanduser().resolve()
    if (dest / "BRIEF.md").exists():  # an existing workspace: only add tapes, never touch the player's work
        if not (dest / "players" / a.side).is_dir():
            print(f"{dest} is not the {a.side} workspace", file=sys.stderr)
            return 1
        if not a.tapes:
            print(f"{dest} already exists; pass --tapes to add training tapes to it", file=sys.stderr)
            return 1
        try:
            add_training_tapes(dest, a.tapes)
        except FileExistsError as e:
            print(f"cannot add tapes: {e}", file=sys.stderr)
            return 1
    else:
        try:
            make_workspace(Path(__file__).resolve().parent.parent, a.side, dest, a.tapes)
        except FileExistsError as e:
            print(f"refused: {e}", file=sys.stderr)
            return 1
    print(dest)
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["workspace"]:
        return workspace_cli(argv[1:])
    if argv[:1] == ["doctor"]:
        return doctor()
    if argv[:1] == ["boot"]:
        return boot()
    if argv[:1] == ["shot"]:
        from referee.devtools import shot

        return shot(argv[1:])
    if argv[:1] == ["ramsearch"]:
        from referee.devtools import ramsearch

        return ramsearch(argv[1:])
    if argv[:1] == ["practice"]:
        return practice_cli(argv[1:])
    if argv[:1] == ["episode"]:
        return episode_cli(argv[1:])
    if argv[:1] == ["resume"]:
        return resume_cli(argv[1:])
    if argv[:1] == ["series"]:
        return series_cli(argv[1:])
    if argv[:1] == ["strip-sentences"] and len(argv) == 3:
        from referee.tape import strip_sentences

        strip_sentences(Path(argv[1]), Path(argv[2]))
        return 0
    print("usage: python -m referee doctor | boot | practice ... | episode N ... | resume DIR | series ... "
          "| strip-sentences SRC DST | workspace --side S --dest DIR [--tapes ...] | shot ... | ramsearch ...", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

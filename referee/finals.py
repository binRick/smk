"""What an official episode (the finals) requires before it starts or resumes: the two configured entrants, each on
its own local user, and a shared screenshot root both players can read. Practice is not checked."""
import os
import pwd
import subprocess
from pathlib import Path

from referee.config import Config
from referee.episode import ENTRANTS
from referee.player import configured_player


class EntrantError(ValueError):
    """The episode was given the wrong players."""


class ShotsRootError(ValueError):
    """The episode's screenshot root is not a shared folder both players can read."""


def _operator() -> str:
    """The user running the referee."""
    return pwd.getpwuid(os.getuid()).pw_name


def _user_can_read(user: str, root: Path) -> bool:
    """Whether a run_as player's user can list and read the shots root (sudo -n -u <user> /bin/test -r -x)."""
    try:
        p = subprocess.run(["sudo", "-n", "-u", user, "/bin/test", "-r", str(root), "-a", "-x", str(root)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.returncode == 0


def verify_finals_shots_root(cfg: Config, episode_dir: Path) -> None:
    """An episode (start and every resume) puts the players' screenshots under a shared root ([dirs] shots, or
    SMK_SHOTS_ROOT): set, an existing folder, outside the operator's home and the episode folder (both private), and
    readable by each run_as player's user."""
    root = cfg.shots_root
    if root is None:
        raise ShotsRootError("an episode needs a shared screenshot root ([dirs] shots in smk.toml, or SMK_SHOTS_ROOT); "
                             "it is empty, which would put the players' screenshots beside the tapes, in the "
                             "operator-only episode folder")
    root = Path(root).resolve()
    if not root.is_dir():
        raise ShotsRootError(f"the screenshot root {root} is not a folder")
    home = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
    for private, what in ((home, "the operator's home folder"), (Path(episode_dir).resolve(), "the episode folder")):
        if root == private or root.is_relative_to(private):
            raise ShotsRootError(f"the screenshot root {root} is inside {what} ({private}), which the players "
                                 f"cannot read; use a shared folder such as /Users/Shared/smk-shots")
    for key in ENTRANTS:
        info = cfg.players.get(key)
        if info is not None and info.run_as and not _user_can_read(info.run_as, root):
            raise ShotsRootError(f"{info.run_as} ([players.{key}]) cannot read the screenshot root {root}")


def verify_finals_entrants(cfg: Config, claude_spec: str, chatgpt_spec: str) -> None:
    """The entrants are Claude's player and ChatGPT's, from the folders configured in smk.toml [players.*]. Dummies,
    other folders, the same player twice and swapped entrants are refused. Each player must run as its own local
    user (run_as): set for both, two different users, neither of them the operator who runs the referee, so neither
    player can read the other's folder or the referee's tapes."""
    problems = []
    operator = _operator()
    users = {}
    for key in ENTRANTS:
        info = cfg.players.get(key)
        if info is None:
            continue
        if not info.run_as:
            problems.append(f"[players.{key}] has no run_as; the finals need each player on its own user")
        elif info.run_as == operator:
            problems.append(f"[players.{key}] run_as is {info.run_as!r}, the operator's own user; "
                            f"the finals need a separate user")
        else:
            users[key] = info.run_as
    if len(users) == 2 and len(set(users.values())) == 1:
        problems.append(f"both finals players run as {next(iter(users.values()))!r}; they need two different users")
    specs = {"claude": claude_spec, "chatgpt": chatgpt_spec}
    for key in ENTRANTS:
        spec = specs[key]
        if key not in cfg.players:
            problems.append(f"smk.toml has no [players.{key}]")
            continue
        if spec.startswith("dummy:"):
            problems.append(f"{key} is a dummy ({spec}); the finals need {key}'s player")
            continue
        found = configured_player(spec, cfg)
        if found is None:
            problems.append(f"{key} {spec} is not a configured player folder; {key}'s is {cfg.players[key].dir}")
        elif found[0] != key:
            problems.append(f"{key} must be {key}'s player ({cfg.players[key].dir}), not {found[0]}'s ({spec})")
    if claude_spec == chatgpt_spec or (not claude_spec.startswith("dummy:") and configured_player(claude_spec, cfg)
                                       and configured_player(claude_spec, cfg) == configured_player(chatgpt_spec, cfg)):
        problems.append("the same player is given for both entrants")
    if problems:
        raise EntrantError("; ".join(dict.fromkeys(problems)))

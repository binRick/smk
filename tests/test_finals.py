"""The finals' entrant and screenshot-root checks."""
import dataclasses
import os
import tempfile
from pathlib import Path

import pytest

from referee import finals as finals_mod
from referee.config import load_config
from referee.finals import EntrantError, ShotsRootError, verify_finals_entrants, verify_finals_shots_root

SHOTS = Path(tempfile.mkdtemp(prefix="smk-shots-"))  # a shared screenshot root, outside the home folder


@pytest.fixture(autouse=True)
def players_can_read_shots(monkeypatch):
    """No smkclaude/smkchatgpt users here: the player users' read check passes, unless a test says otherwise."""
    monkeypatch.setattr(finals_mod, "_user_can_read", lambda user, root: True)


def finals_cfg():
    """smk.toml with the entrants in this repo's players/ folders and made-up player users."""
    cfg = load_config()
    players = {k: dataclasses.replace(p, dir=cfg.root / "players" / k, run_as=f"smk{k}") for k, p in cfg.players.items()}
    return dataclasses.replace(cfg, players=players, shots_root=SHOTS)


@pytest.mark.parametrize("claude, chatgpt, message", [
    ("players/chatgpt", "players/claude", "claude must be claude's player"),
    ("players/claude", "players/claude", "same player"),
    ("dummy:idle", "players/chatgpt", "dummy"),
    ("players/claude", "dummy:random:1", "dummy"),
    ("/tmp/elsewhere/claude", "players/chatgpt", "not a configured player folder"),
])
def test_finals_refuse_wrong_entrants(claude, chatgpt, message):
    with pytest.raises(EntrantError, match=message):
        verify_finals_entrants(finals_cfg(), claude, chatgpt)


def _run_as(cfg, claude, chatgpt):
    players = {**cfg.players, "claude": dataclasses.replace(cfg.players["claude"], run_as=claude),
               "chatgpt": dataclasses.replace(cfg.players["chatgpt"], run_as=chatgpt)}
    return dataclasses.replace(cfg, players=players)


@pytest.mark.parametrize("claude, chatgpt, message", [
    (None, "smkchatgpt", r"\[players.claude\] has no run_as"),
    ("smkclaude", None, r"\[players.chatgpt\] has no run_as"),
    ("smkplayer", "smkplayer", "two different users"),
    ("OPERATOR", "smkchatgpt", "operator's own user"),
    ("smkclaude", "OPERATOR", "operator's own user"),
])
def test_finals_need_each_player_on_its_own_user(claude, chatgpt, message):
    me = finals_mod._operator()
    cfg = _run_as(finals_cfg(), *(me if u == "OPERATOR" else u for u in (claude, chatgpt)))
    with pytest.raises(EntrantError, match=message):
        verify_finals_entrants(cfg, "players/claude", "players/chatgpt")


def test_finals_entrants_are_the_configured_players():
    cfg = finals_cfg()
    verify_finals_entrants(cfg, str(cfg.players["claude"].dir), str(cfg.players["chatgpt"].dir))
    verify_finals_entrants(cfg, "players/claude", "players/chatgpt")


def _shots(root):
    return dataclasses.replace(finals_cfg(), shots_root=root)


def test_finals_need_a_shared_screenshot_root(tmp_path, monkeypatch):
    episode_dir = tmp_path / "ep1"
    verify_finals_shots_root(_shots(SHOTS), episode_dir)
    with pytest.raises(ShotsRootError, match="empty"):
        verify_finals_shots_root(_shots(None), episode_dir)
    with pytest.raises(ShotsRootError, match="not a folder"):
        verify_finals_shots_root(_shots(tmp_path / "missing"), episode_dir)
    (episode_dir / "shots").mkdir(parents=True)
    with pytest.raises(ShotsRootError, match="inside the episode folder"):
        verify_finals_shots_root(_shots(episode_dir / "shots"), episode_dir)
    home = Path(finals_mod.pwd.getpwuid(os.getuid()).pw_dir)
    with pytest.raises(ShotsRootError, match="inside the operator's home folder"):
        verify_finals_shots_root(_shots(home), episode_dir)
    asked = []
    monkeypatch.setattr(finals_mod, "_user_can_read",
                        lambda user, root: asked.append((user, root)) or user != "smkchatgpt")
    with pytest.raises(ShotsRootError, match=r"smkchatgpt \(\[players.chatgpt\]\) cannot read"):
        verify_finals_shots_root(_shots(SHOTS), episode_dir)
    assert asked == [("smkclaude", SHOTS.resolve()), ("smkchatgpt", SHOTS.resolve())]

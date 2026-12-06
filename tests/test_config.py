from pathlib import Path

from referee.config import load_config


def test_config_resolves_relative_paths():
    cfg = load_config()
    assert cfg.core_path.is_absolute()
    assert cfg.frames_per_decision == 12
    assert cfg.answer_timeout_s == 20
    assert cfg.rom_path.is_absolute() and "~" not in str(cfg.rom_path)
    assert cfg.players["claude"].dir == Path("/Users/smkclaude/workspace/players/claude")
    assert cfg.players["claude"].run_as == "smkclaude" and cfg.players["chatgpt"].run_as == "smkchatgpt"
    assert cfg.players["chatgpt"].ai == "CHATGPT"
    assert cfg.start_states == cfg.states_dir == cfg.root / "states"
    assert (cfg.video_width, cfg.video_height) == (1920, 1080)
    assert cfg.screen_port == 8778
    assert cfg.shots_root is None  # tests set SMK_SHOTS_ROOT=""; smk.toml's value is checked below


def test_caps():
    cfg = load_config()
    assert (cfg.race_cap_frames, cfg.battle_cap_frames) == (28800, 10800)
    assert not hasattr(cfg, "finish_cap_frames")  # the game ends a Match Race at the first finish


def test_eight_episodes_in_order():
    eps = load_config().episodes
    assert [e.no for e in eps] == list(range(1, 9))
    assert [(e.mode, e.course) for e in eps[:4]] == [
        ("race", "mario_circuit_1"), ("race", "donut_plains_1"), ("race", "ghost_valley_1"), ("race", "bowser_castle_1")]
    assert [(e.mode, e.course) for e in eps[4:]] == [("battle", f"battle_course_{i}") for i in range(1, 5)]


def test_shots_root_from_smk_toml(monkeypatch):
    monkeypatch.delenv("SMK_SHOTS_ROOT")
    assert load_config().shots_root == Path("/Users/Shared/smk-shots")

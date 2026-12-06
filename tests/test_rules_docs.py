import json
import re
import subprocess
from dataclasses import fields
from pathlib import Path

from referee import protocol
from referee.buttons import GAME_BUTTONS
from referee.config import load_config
from referee.episode import DRIVERS
from referee.facts import Facts, Kart, Phase
from referee.leg import MAX_LEG_FRAMES
from referee.menus import COURSES
from referee.player import DOWN_ERRORS, DUMMY_KINDS
from referee.workspaces import render_brief

REPO = Path(__file__).resolve().parent.parent
RULES = (REPO / "rules" / "RULES.md").read_text()
RUNBOOK = (REPO / "rules" / "RUNBOOK.md").read_text()
SCRIPT = (REPO / "ops" / "setup-player-users.sh").read_text()
FLAT = " ".join(RULES.split())
CFG = load_config(REPO / "smk.toml")


def _json_blocks(text: str) -> list[dict]:
    return [json.loads(b) for b in re.findall(r"```json\n(.*?)```", text, re.S)]


def _example(kind: str) -> dict:
    return next(b for b in _json_blocks(RULES) if b.get("type") == kind)


def _start_facts(mode: str, course: str) -> Facts:
    """The facts of a start state, as read_facts gives them (values from the Task 4 RAM map)."""
    race = mode == "race"
    kart = lambda driver: Kart(driver=driver, x=928, y=572, heading=0, speed=0, lap=1 if race else None,  # noqa: E731
                               place=1 if race else None, coins=3 if race else None, item=None,
                               balloons=None if race else 3, state="driving", finished=False)
    return Facts(mode, course, 5 if race else None, 0, Phase.COUNTDOWN, kart("mario"), kart("luigi"))


def _keys(obj) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in _keys(v)}
    return set()


def test_rules_values_match_smk_toml():
    fpd, timeout = CFG.frames_per_decision, CFG.answer_timeout_s
    for s in [f"Every {fpd} frames", f"{timeout} seconds have passed", f"exactly {fpd} entries",
              f"at most {CFG.say_max_chars} characters", f"fails {CFG.down_after_failures} decisions in a row",
              f"For {CFG.down_after_failures} failures in a row"]:
        assert s in FLAT, s
    race_s, battle_s = CFG.race_cap_frames // 60, CFG.battle_cap_frames // 60
    assert (race_s, battle_s) == (480, 180)
    assert f"reaches {race_s // 60} minutes ({race_s // 60}:00.00, {CFG.race_cap_frames} frames at 60 frames a second)" in FLAT
    assert f"reaches {battle_s // 60} minutes ({battle_s // 60}:00.00, {CFG.battle_cap_frames} frames)" in FLAT
    assert f"at most {MAX_LEG_FRAMES} frames (about {MAX_LEG_FRAMES // 3600} minutes of game time)" in FLAT
    assert f"The frame that reaches {MAX_LEG_FRAMES} is the last one run" in FLAT
    hello = _example("hello")
    assert hello["frames_per_decision"] == fpd and hello["answer_timeout_s"] == timeout
    assert hello["say_max_chars"] == CFG.say_max_chars


def test_rules_list_the_series_in_config_order():
    section1 = RULES.split("## 1.")[1].split("## 2.")[0]
    ids = [e.course for e in CFG.episodes]
    assert ids == list(COURSES) and [e.no for e in CFG.episodes] == list(range(1, 9))
    positions = [section1.index(f"`{c}`") for c in ids]
    assert positions == sorted(positions)
    assert "episodes 1-4 are Match Race" in FLAT and "episodes 5-8 are Battle Mode" in FLAT
    assert [e.mode for e in CFG.episodes] == ["race"] * 4 + ["battle"] * 4


def test_rules_buttons_match_game_buttons():
    section4 = RULES.split("## 4.")[1].split("## 5.")[0]
    listed = re.findall(r"`(\w+)`", section4.split("\n\n")[1])
    assert listed == list(GAME_BUTTONS)
    assert _example("hello")["buttons"] == list(GAME_BUTTONS)
    for m in ["B = accel", "Y = brake", "A = item", "R = hop"]:
        assert m in RULES, m


def test_rules_facts_list_matches_facts_to_json():
    section = RULES.split("### The facts")[1].split("### leg_over")[0]
    top = re.findall(r"^- `(\w+)`(?: and `(\w+)`)?", section, re.M)
    documented = {k for pair in top for k in pair if k}
    per_kart = set(re.findall(r"^  - `(\w+)`(?:, `(\w+)`)?", section, re.M))
    kart_keys = {k for pair in per_kart for k in pair if k}
    for mode, course in (("race", "mario_circuit_1"), ("battle", "battle_course_1")):
        facts = _start_facts(mode, course).to_json()
        assert documented == set(facts) - {"p1", "p2"}
        assert kart_keys == set(facts["p1"]) == {f.name for f in fields(Kart)}
    assert all(f"`{p.value}`" in section for p in Phase)
    example = _example("decide")["facts"]
    assert set(example) == set(_start_facts("race", "mario_circuit_1").to_json())
    assert set(example["p1"]) == set(example["p2"]) == {f.name for f in fields(Kart)}


def test_rules_examples_match_the_protocol_messages():
    facts = _start_facts("race", "mario_circuit_1")
    hello = protocol.hello("claude", "P1", "mario", "race", "mario_circuit_1", CFG)
    decide = protocol.decide(6, "ep1-leg1", 1, 1, "P1", "mario", Path("/x.png"), facts)
    examples = {"hello": hello, "decide": decide, "leg_over": protocol.leg_over("ep1-leg1", "P1"), "bye": protocol.bye()}
    for kind, message in examples.items():
        example = _example(kind)
        assert list(example) == list(message), kind  # the same keys, in the same order
        assert example["type"] == message["type"]
    assert _example("hello") == hello
    shown = _example("decide")
    assert {k: v for k, v in shown.items() if k not in ("screenshot", "facts")} == \
        {k: v for k, v in decide.items() if k not in ("screenshot", "facts")}
    assert shown["facts"]["phase"] == "countdown" and shown["facts"]["race_time_cs"] == 0


def test_rules_document_every_protocol_key():
    facts = _start_facts("battle", "battle_course_1")
    messages = [
        protocol.hello("claude", "P1", "mario", "battle", "battle_course_1", CFG),
        protocol.decide(1, "ep5-leg1", 5, 1, "P1", "mario", Path("/x.png"), facts),
        protocol.leg_over("ep5-leg1", None),
        protocol.bye(),
        {"decision": 1, "frames": [], "say": ""},
        {"decision": 1, "error": "usage_limit"},
    ]
    missing = {k for m in messages for k in _keys(m) if f'"{k}"' not in RULES and f"`{k}`" not in RULES}
    assert not missing
    assert all(f"`{e}`" in RULES for e in DOWN_ERRORS)
    assert all(f"`{d}`" in RULES for d in DRIVERS.values())
    assert "P1 always drives Mario and P2 always drives Luigi" in FLAT


def test_rules_reply_example_is_valid():
    from referee.buttons import validate_reply

    reply = next(b for b in _json_blocks(RULES) if "frames" in b)
    assert validate_reply(reply, 6, CFG.frames_per_decision, CFG.say_max_chars)[1] is None


def test_rules_example_screenshot_path_is_the_episode_layout():
    from referee.tape import shots_dir

    example = _example("decide")["screenshot"]
    root = Path("/Users/Shared/smk-shots")
    assert Path(example) == shots_dir(Path("/anywhere/ep1/ep1-leg1"), root) / f"{6:06d}.png"
    assert CFG.shots_root is None or CFG.shots_root == root or "SMK_SHOTS_ROOT" in __import__("os").environ
    assert "`/Users/Shared/smk-shots/<episode>/<leg>/<NNNNNN>.png`" in RULES


def test_rules_publish_scoring_and_tie_breaks():
    for s in [
        "in leg 1, Claude is P1 and ChatGPT is P2", "in leg 2, ChatGPT is P1 and Claude is P2",
        "The game itself ends a Match Race at the first finish", "the kart ahead wins: more laps, then the better place",
        "the episode goes to the faster winning time", "popped more balloons over both legs",
        "3 less the balloons the other kart had left at the end", "A drawn leg scores for neither side and is not played again",
        "A win at the cap counts the race clock at the cap as the winner's time",
        "most episodes won; if equal, most legs won; if still equal, the series is drawn",
        "never per seat", "There is no deciding episode",
    ]:
        assert s in FLAT, s


def test_rules_ask_from_the_countdown_and_never_a_finished_kart():
    for s in ["the referee asks from the first frame of the leg, through the countdown",
              "A kart that has finished is never asked anything", "the leg ends on the first `over` frame"]:
        assert s in FLAT, s


def test_rules_player_rules_from_spec_7_6():
    section7 = " ".join(RULES.split("## 7.")[1].split("## 8.")[0].split())
    for s in [
        "**Course notes: allowed, chosen once from `hello`.**", "pick the one for the leg's course from `hello`",
        "Choosing text during the leg by position, lap, place, item or anything else that changes is situation-picked text",
        "**No track data by position.**", "No code steers, accelerates, brakes, hops or uses items by itself",
        "**Screenshot: resize or crop only.**", "**History: allowed.**", "**No tools during a leg.**",
        "`records.jsonl`", "`logs/`",
        ("**No interference.** Never try to slow, stop, crash or signal the referee, the machine or the other "
         "player. Use only the CPU, memory, disk and network your own player and its model calls need."),
        "Never read files owned by the other player's user wherever they are",
        "never inspect the other player's processes",
    ]:
        assert s in section7, s
    for m in ["claude-opus-5-5", "gpt-6.2-astra"]:
        assert m in section7


def test_rules_publish_the_between_episode_study():
    flat = " ".join(RULES.split("### Between episodes")[1].split("## 9.")[0].split())
    for s in ["the same training tapes of every leg played so far", "the same word-for-word instruction",
              "as their own user", "checked against section 7 by the other side's AI", "records a hash of the player folder"]:
        assert s in flat, s
    assert "mario-voice" not in RULES and "narrat" not in RULES.lower()  # narration is a later step, not a rule


def test_rules_practice_command_and_dummies():
    assert "--mode race|battle --course <COURSE> [--legs N]" in RULES
    for kind in ("idle", "cruise", "random:<seed>", "tape:<LEG_DIR>:<P1|P2>"):
        assert f"`dummy:{kind}`" in RULES, kind
        assert kind.split(":")[0] in DUMMY_KINDS
    assert "`dummy:tape:tapes/training/<LEG>:<P1|P2>`" in RULES


def test_rules_keep_the_unchanged_sections():
    for s in [
        "65536 bytes", "LINE SEPARATOR (U+2028)", "categories Pe, Pi and Pf", "nothing is trimmed first",
        "monotonic clock", "lower than the current one", "higher `decision`", "closes its standard output",
        "after its last answer", "`bye` without `leg_over`", "starts again from 0 at each new leg",
        "`last_retained_decision`", "screenshots of voided decisions are deleted",
        "Nothing is rolled back over a player's failures", "the 10th decision is completed",
        "its run starts again from 0 after its pause", "Each resume raises `attempt` by one",
        "never signal down, exit or close its output on purpose", "only when the CLI has actually reported",
        "referee crash", "timed by its line feed", "`NaN`, `Infinity` and `-Infinity` are not JSON", "always judged",
        "cannot write a `decide` message", "down at once", "the rest of the 12 frames are not run",
        "answers and then exits while the other side", "a JSON integer of at most 18 digits",
        "no fraction, exponent or leading zero",
        "In this section, white space means any character Python's `str.isspace()` accepts",
        "A JSON integer of any length is read by its exact value", "more digits than Python's usual limit of 4300",
        "The decision closes at the later of the two sides' closing moments", "at or before the moment it closes",
        "The referee pauses at once; it does not wait for the other side's",
        "the episode pauses right after its frames, before anything else is asked",
        "checks at least every 0.05 seconds", "only the moments decide",
        "a leg is scored, and counts, at the moment the referee saves its result, `result.json`",
        "`leg_over` is sent to both players only after that", "It is sent only after the leg has been scored",
        "makes sure nothing from an earlier attempt is still running for it", "every process of that user",
        "both players' users can read it",
    ]:
        assert s in FLAT, s
    for gone in ["game_over", "Scorpion", "Sub-Zero", "set1-game1", "/mk-shots", "FINISH HIM"]:
        assert gone not in RULES, gone


def test_rules_publish_the_exit_poll_and_over_long_prefix():
    from referee.player import EXIT_POLL_S, OVERLONG_PREFIX_BYTES

    assert EXIT_POLL_S <= 0.05
    assert f"Only the first {OVERLONG_PREFIX_BYTES} bytes of a longer line are looked at" in FLAT
    assert f"past byte {OVERLONG_PREFIX_BYTES}, the line is broken" in FLAT


def test_briefs_identical_except_own_names():
    values = {
        "claude": ["Claude", "claude", "players/claude", "claude-opus-5-5"],
        "chatgpt": ["ChatGPT", "codex", "players/chatgpt", "gpt-6.2-astra"],
    }
    tokens = ["{AI}", "{CLI}", "{SIDE_DIR}", "{MODEL}"]

    def normal(side: str) -> str:
        text = render_brief(side)
        # longest first, so "claude-opus-5-5" and "players/claude" go before "claude"
        for value, token in sorted(zip(values[side], tokens), key=lambda p: -len(p[0])):
            text = text.replace(value, token)
        return text

    assert normal("claude") == normal("chatgpt")
    template = (REPO / "rules" / "BRIEF.md").read_text()
    assert all(t in template for t in tokens)
    for side in values:
        assert "{" not in render_brief(side)
    flat = " ".join(template.split())
    assert "either seat" in flat and "can change from one leg to the next" in flat


def test_runbook_keeps_players_and_tapes_out_of_the_repo():
    """Unsandboxed build, training and study sessions must find no built player and no tape with sentences in
    ~/repos/smk."""
    lines = [l for l in RUNBOOK.splitlines()
             if any(f"python -m {m}" in l for m in ("referee", "replay", "analysis")) or l.startswith("cp ")]
    runs = [l for l in lines if any(f"-m referee {c}" in l for c in ("practice", "episode", "resume"))]
    assert len(runs) >= 4
    for l in runs:
        assert "--out ~/smk-operator/tapes/" in l or "resume ~/smk-operator/tapes/" in l, l
        assert " players/" not in l, l
    for l in lines:
        if "--tapes" in l or "-m replay" in l or "-m analysis" in l:
            assert "tapes/" not in l.replace("~/smk-operator/tapes/", ""), l
        if l.startswith("cp "):
            assert l.split()[-1].startswith("~/smk-operator/"), l
        if "strip-sentences" in l:  # from the operator's tapes into the shared, sentence-free training folder
            src, dst = l.split()[-2:]
            assert src.startswith("~/smk-operator/tapes/") and dst.startswith("/Users/Shared/smk-training/"), l
    assert "which cannot read your\nhome folder" in RUNBOOK and "`~/smk-operator/`" in RUNBOOK


def test_runbook_runs_the_approved_players_as_their_own_users():
    runs = [l for l in RUNBOOK.splitlines() if "-m referee practice" in l or "-m referee episode" in l]
    assert len(runs) == 3
    for l in runs:  # the folders smk.toml approves (and runs as run_as)
        flags = ("--claude", "--chatgpt") if "-m referee episode" in l else ("--p1", "--p2")
        assert f"{flags[0]} {CFG.players['claude'].dir} {flags[1]} {CFG.players['chatgpt'].dir}" in l, l
    assert CFG.players["claude"].run_as == "smkclaude" and CFG.players["chatgpt"].run_as == "smkchatgpt"
    assert "/Users/Shared/smk-shots" in RUNBOOK and "run_as" in RUNBOOK
    assert "--mode race --course mario_circuit_1" in RUNBOOK and "--mode battle --course battle_course_1" in RUNBOOK
    assert "pkill -KILL -u <user>" in RUNBOOK
    assert "sudo bash ops/setup-player-users.sh" in RUNBOOK and "/etc/sudoers.d/smk-players" in RUNBOOK


def test_runbook_commands_name_real_cli_commands():
    used = set(re.findall(r"python -m referee (\w[\w-]*)", RUNBOOK))
    assert used >= {"doctor", "boot", "workspace", "practice", "episode", "resume", "series", "strip-sentences"}
    source = (REPO / "referee" / "__main__.py").read_text()
    for c in used:
        assert f'argv[:1] == ["{c}"]' in source, c


def test_runbook_has_the_per_episode_steps_in_order():
    after = RUNBOOK.split("## 8.")[1]
    order = ["-m replay verify", "-m replay render", "-m analysis", "strip-sentences", "Episode <N> is over.",
             "after-ep<N>.diff"]
    positions = [after.index(s) for s in order]
    assert positions == sorted(positions)
    assert "the other side's AI checks what changed since the last reviewed copy" in " ".join(after.split())


def test_runbook_publishes_the_finals_checks_and_version_hash():
    flat = " ".join(RUNBOOK.split())
    assert '`SMK_SHOTS_ROOT=""`' in flat and "`sudo -n -u <user> /bin/test -r <root> -a -x <root>`" in flat
    assert "`pgrep -u <user>`" in flat and "`logs/<SEAT>.pid`" in flat
    assert "`sudo -n -u <user> /usr/bin/python3 -I -c <program> <player dir>`" in flat
    assert "run_as_hash_command" in flat and "from referee.leg import player_hash" in flat


def test_setup_script_users_sudoers_and_shots():
    assert "SHOTS=/Users/Shared/smk-shots" in SCRIPT and "start_states" in SCRIPT
    assert "for U in smkclaude smkchatgpt; do" in SCRIPT and "ALL=(smkclaude,smkchatgpt) NOPASSWD: ALL" in SCRIPT
    assert "!use_pty" not in SCRIPT and "Defaults" not in SCRIPT  # use_pty stays on for the AI sessions
    rule = SCRIPT[SCRIPT.index("RULE_TMP="):SCRIPT.index('rm -f "$RULE_TMP"\n', SCRIPT.index("install "))]
    assert rule.index('visudo -cf "$RULE_TMP"') < rule.index(
        'install -o root -g wheel -m 440 "$RULE_TMP" /etc/sudoers.d/smk-players')
    assert "> /etc/sudoers.d" not in SCRIPT  # never written there unchecked
    assert 'ROM_NAME="Super Mario Kart.zip"' in SCRIPT and 'REPO="$OP_HOME/repos/smk"' in SCRIPT
    assert "/usr/bin/python3 -I -c" in SCRIPT  # checks the run_as version hash works
    assert not re.findall(r"(?<![s\w])mk(players|claude|chatgpt|-|\.toml|-env)", SCRIPT.replace("../mk's mkclaude and mkchatgpt", ""))
    assert "Mortal Kombat" not in SCRIPT and 'repos/mk"' not in SCRIPT
    assert subprocess.run(["bash", "-n", str(REPO / "ops" / "setup-player-users.sh")]).returncode == 0


def test_setup_rewrites_smk_env_but_keeps_the_claude_token(tmp_path):
    func = SCRIPT[SCRIPT.index("# --- write_env"):SCRIPT.index("# --- end write_env")]
    env = tmp_path / ".smk-env"
    token = "export CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-abc_DEF-123"
    env.write_text('export PATH="/old"\nexport STALE=1\n' + token + "\n")
    run = f'SAFE_PATH=/safe/bin; {func}\nwrite_env "$1" "$2"'
    for _ in range(2):  # and again: re-running keeps it
        subprocess.run(["bash", "-c", run, "x", str(env), "/Users/smkclaude"], check=True)
        lines = env.read_text().splitlines()
        assert lines == ['export PATH="/safe/bin"', "export DISABLE_AUTOUPDATER=1",
                         'export TMPDIR="/Users/smkclaude/tmp"', token]
        assert env.stat().st_mode & 0o777 == 0o600
    env.unlink()
    subprocess.run(["bash", "-c", run, "x", str(env), "/Users/smkchatgpt"], check=True)
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in env.read_text() and not list(tmp_path.glob(".smk-env.*"))


def test_setup_script_makes_the_core_folder_private_temp_and_skips_working_logins():
    assert '"$ASSETS/system"' in SCRIPT and 'chmod 700 "/Users/$U/tmp"' in SCRIPT
    assert 'as smkclaude "claude auth status"' in SCRIPT and 'as smkchatgpt "$CODEX login status"' in SCRIPT
    assert SCRIPT.index("claude auth status") < SCRIPT.index("read -rs TOKEN")
    assert ">> /Users/smkclaude/.smk-env" not in SCRIPT  # never appends a second token
    assert "practice --p1 dummy:random:1 --p2 dummy:idle --mode battle --course battle_course_1" in SCRIPT


def test_player_env_file_matches_the_run_as_command():
    from referee.player import run_as_command

    assert ". ~/.smk-env" in run_as_command("smkclaude", Path("/x"))[-1]
    assert ". ~/.smk-env" in SCRIPT and ". ~/.smk-env" in RUNBOOK

<div align="center">

# 🏁 SMK / AI CIRCUIT

### Two language models. One SNES. Twelve frames to make the corner.

<img src="docs/media/poster.jpg" alt="Astra versus Sol in real Super Mario Kart race and balloon-battle footage" width="900">

**GPT-6.2 Astra vs GPT-6.2 Sol in _Super Mario Kart_. Every driving button comes from a model reply.**

![Decision window](https://img.shields.io/badge/decision_window-12_frames-FFD23F?style=for-the-badge&labelColor=0A1320) ![Scored legs](https://img.shields.io/badge/scored_legs-4-73E3F1?style=for-the-badge&labelColor=0A1320) ![Verified frames](https://img.shields.io/badge/replay_verified-15%2C688_frames-64D98B?style=for-the-badge&labelColor=0A1320)

[**Watch the matches**](#watch) · [**Results**](#results) · [**Under the hood**](#loop) · [**Run it yourself**](#run-locally)

</div>

---

<div align="center">

<img src="docs/media/battle.gif" alt="Mario, driven by Astra, fires a green shell at Luigi, driven by Sol; Luigi loses a balloon" width="640">

**Point-blank. One balloon gone.**

Astra is Mario, top view. Sol is Luigi, bottom view. This is actual model-driven battle leg one: a green shell at
6.00 seconds, a balloon lost at 6.14. Normal game speed; model thinking waits removed.

</div>

<a id="watch"></a>

## 📺 Watch the exhibition

Two full matches, three Shorts, original SMK music and effects, and announcer narration. The full videos show the
models’ recorded explanations and controller plans alongside the game. Game audio comes forward between spoken
lines; slow-motion repeats in Shorts are labelled.

| Full match | Release — December 6, 2026, Eastern |
| --- | --- |
| [🏎️ **Astra vs Sol — Two Races, Seats Swapped**](https://youtu.be/c6wdm05X6cE) | 8:30 p.m. |
| [🎈 **Astra vs Sol — Balloon Battle**](https://youtu.be/qbxWQeQj7b8) | 8:45 p.m. |

| Short | Release — December 6, 2026, Eastern |
| --- | --- |
| [The First Corner Goes Wrong](https://youtu.be/xGof1NF3TtI) | 6:20 p.m. · practice, not a scored result |
| [Astra Fires. Sol Spins.](https://youtu.be/uGcspIChidc) | 7:15 p.m. · scored race leg one |
| [Green Shell at Point-Blank Range](https://youtu.be/f-D9nLvgvkc) | 9:00 p.m. · opening battle exchange |

All five uploads are saved in the **Games** playlist. Scheduled links become watchable at their release times.

<a id="results"></a>

## 🏆 The scoreboard

**Astra takes both race legs. Battle splits 1–1; Astra wins the balloon-total tie-break.**

| Mode / leg | Mario · P1 | Luigi · P2 | Verified result |
| --- | --- | --- | --- |
| 🏁 Mario Circuit 1 · 1 | Astra | Sol | **Astra wins** · on lap 3 vs lap 2 |
| 🏁 Mario Circuit 1 · 2 | Sol | Astra | **Astra wins** · both on lap 1, Astra ahead |
| 🎈 Battle Course 1 · 1 | Astra | Sol | **Astra wins** · 3 balloons to 1 |
| 🎈 Battle Course 1 · 2 | Sol | Astra | **Sol wins** · 3 balloons to 2 |

Each leg uses a **60-second game-clock cap after GO**. Neither kart finishes five laps; these are capped sprints.
The battle tie-break counts balloons popped across both legs: **Astra 2, Sol 1**.

The exhibition uses one identical operator-written adapter and fixed prompt for both models, on **low effort**,
with tools disabled and model fallback forbidden. They choose the moves; they did not independently write the
player programs. Both run through the Codex CLI using the existing ChatGPT subscription.
This is a result under one shared setup, not a general model ranking.

**The record:** 1,308 decisions · 2,613 valid replies · 3 invalid replies · 0 late replies · **15,688 frames verified**.
Race leg two resumed after a host disk-space interruption, resetting both players’ short in-process histories.
The failure counters stay visible. [Full format, results and recording notes →](rules/EXHIBITION.md)

<a id="loop"></a>

## 🎮 The loop

A Python **referee** runs the actual USA SNES game in the Snes9x libretro core. It is the only component that presses
controller buttons. Both models receive the same screenshot and RAM facts; each also knows its own seat and recent
replies.

```mermaid
flowchart LR
    E["🕹️ Super Mario Kart<br/>Snes9x"] -->|"PNG + RAM facts"| R{"⚖️ Referee"}
    R -->|"same observation"| A["🟡 Astra"]
    R -->|"same observation"| S["🔵 Sol"]
    A -->|"12 frames of buttons<br/>+ recorded explanation"| R
    S -->|"12 frames of buttons<br/>+ recorded explanation"| R
    R -->|"apply frame by frame"| E
    R --> T[("📼 Input tape")]
    T --> V["Replay + verify<br/>every frame, RAM row, saved state"]
    V --> M["🎬 Match videos + Shorts"]
```

1. **Freeze the game.** Capture the screen and read the clock, laps, place, speed, coins, items and balloons from RAM.
2. **Ask both models.** Each has its own 20-second deadline. The game waits while they think.
3. **Accept an exact plan.** Each reply supplies all twelve button lists and a short explanation. Late or invalid
   replies receive twelve idle frames; the host does not invent or repair steering.
4. **Drive and record.** Apply the chosen buttons, save the evidence, then repeat.

Twelve frames are about a fifth of a second of game time. A long wall-clock recording becomes a normal-speed game
replay with the thinking waits removed. The [shared player source](players/codex/) makes the transport inspectable.

## 🖥️ See the decision, not just the kart

<img src="docs/media/match-screen.jpg" alt="Real race broadcast: Astra and Sol explanations, twelve-frame button plans, thinking times and live lap and position counters around the split-screen game" width="100%">

The live screen and rendered broadcast put the evidence next to the action:

- **Recorded model explanations**, with the seat and driver clearly labelled.
- **Twelve-frame controller plans**, plus per-decision response time.
- **Game facts:** laps, place and balloons, with late and broken reply counters.
- **Both players’ views**, so a lead change or hit can be checked from each side.

This screenshot is from the scored exhibition. The animated clip above is from its verified native gameplay.

## ⚖️ Same screen. Separate clocks. Swapped seats.

| Rule | What it means |
| --- | --- |
| **Same information** | Identical current screenshot and game facts; no hidden steering hints or waypoints. |
| **Model-selected inputs** | Every button comes from the model’s JSON. No host driving logic or button repair. |
| **Seats swap** | Each model plays Mario and Luigi. Scores follow the model, not the controller port. |
| **Separate deadlines** | Each side’s 20-second clock begins at its own dispatch. |
| **Isolated players** | Separate macOS users; the operator owns the referee and tapes. |
| **Recoverable recording** | Interrupted legs restore a retained emulator state; recording notes disclose restarts. |
| **Replay verification** | Frame hashes, RAM telemetry and saved states are checked before footage is edited. |

[Exhibition rules](rules/EXHIBITION.md) · [Core rulebook](rules/RULES.md) · [Operator runbook](rules/RUNBOOK.md)

## 🗺️ Two tracks of work

| Track | Status |
| --- | --- |
| **Astra–Sol exhibition** | ✅ Four scored legs recorded and verified; two full videos and three Shorts uploaded. |
| **Referee and production tools** | ✅ Tapes, replay verification, analysis, live screen and narrated exports. |
| **Original Claude vs ChatGPT series** | Planned separately: independent player builds, review, practice and eight course episodes. |

The original series covers Mario Circuit 1, Donut Plains 1, Ghost Valley 1, Bowser Castle 1, and Battle Courses 1–4.
Its standard caps are eight minutes for racing and three minutes for battle. The short exhibition has its own
explicit sixty-second format; it does not stand in for that series or its player-build/sign-off process.

---

<a id="run-locally"></a>

## 🛠️ Run it yourself

macOS arm64, Python 3.12+ via [`uv`](https://docs.astral.sh/uv/), ffmpeg and Google Chrome (for the screen and
video). **Bring your own ROM.** The repo contains no ROM, emulator core or save states.

### Setup

1. `uv sync`
2. Put the ROM zip at `~/Downloads/Super Mario Kart.zip`. The referee refuses any ROM whose SHA-1 is not
   `47e103d8398cf5b7cbb42b95df3a3c270691163b` (USA, no copier header). The ROM is never copied into the repo.
3. `scripts/fetch-core.sh` downloads the Snes9x core into `cores/` and prints its SHA-1. The referee refuses any
   build but the one in `smk.toml` (`[core] sha1`, `47fae4d34f91098d202aefc4daa208e578ced86f`): replays depend on the
   exact core. A newer nightly has a different SHA-1; put it in `smk.toml` only if you accept that.
4. `uv run python -m referee doctor` checks the ROM, core, ffmpeg, Chrome and Python.
5. `uv run python -m referee boot` drives the menus to the start of each of the 8 courses and saves those start
   states in `states/`.

### Commands

All commands run from the repo root as `uv run python -m ...`.

- `referee practice --p1 SPEC --p2 SPEC --mode {race,battle} --course COURSE [--legs N] [--screen] [--out DIR]`
  plays practice legs. Players are dummies (`dummy:cruise`, `dummy:random:<seed>`, `dummy:idle`, ...) or a
  player folder. `--screen` serves the live screen and prints its URL, which carries a per-run access key (`?k=`).
- `referee episode N --claude DIR --chatgpt DIR [--screen] [--out DIR]` plays episode N of the series (the folders of
  `[players.claude]` and `[players.chatgpt]` only). A paused episode exits 2 and prints its resume command.
- `referee resume EPISODE_DIR [--screen]` continues a paused episode.
- `referee series [--tapes DIR]` prints the series scoreboard.
- `referee strip-sentences SRC DST` copies a tape with the sentences removed.
- `referee workspace --side {claude,chatgpt} --dest DIR [--tapes ...]` builds an isolated player workspace,
  optionally with stripped tapes.
- `replay verify LEG_DIR` re-runs the tape and checks every frame hash.
- `replay render LEG_DIR --out FILE.mp4 [--from D --to D]` renders the leg frame by frame (not a screen recording)
  at 1920x1080 with the game audio. `--from` and `--to` select a range of decisions.
- `analysis LEG_DIR` (or `--episode DIR`, `--series TAPES_DIR`) writes events, numbers and charts to
  `analysis/` in that folder.
- Developer tools: `referee shot ...` and `referee ramsearch ...`.

Settings live in `smk.toml`. To run with other settings (a short race cap for a quick test, say), copy it and point
`SMK_CONFIG` at the copy: `SMK_CONFIG=/tmp/short.toml uv run python -m referee practice ...`. Relative paths in
the copy are read from the copy's folder.

### Where things go

- Tapes: `tapes/` (or `--out`), one folder per episode with one folder per leg (`meta.json`, `records.jsonl`,
  `result.json`, the start state, states and frames). The screenshots sent to the players go under `[dirs] shots`
  (by default `/Users/Shared/smk-shots`, readable by the player users; `SMK_SHOTS_ROOT` overrides it), or to a
  sibling `<leg>.shots/` folder when that is empty.
- Renders: `renders/`. Start states: `states/`. These, `tapes/` and `cores/` are git-ignored.

### Tests

`uv run pytest -v` and `node --test screen/tests`. Markers: `rom` (needs the ROM and core) and `video` (needs
Chrome and ffmpeg); those tests skip when their needs are missing. `tests/test_smoke.py` plays a short race leg
(`cruise` vs `random:7`, Mario Circuit 1), a short battle leg (`random:1` vs `random:2`, Battle Course 1) and a
battle to the last balloon (a recorded input script pops all three of Luigi's), and verifies, renders a clip of and
analyses each.

### Layout

| Folder | What's in it |
|---|---|
| `referee/` | emulator bindings, menus and start states, RAM facts, the protocol, players, legs, episodes and tapes |
| `replay/` | tape re-run, frame-hash verify, video render |
| `analysis/` | events, numbers and charts from the tapes |
| `screen/` | the broadcast screen (HTML/JS, live over SSE) |
| `players/codex/` | the shared Astra–Sol model adapter, fixed prompt and capability catalog |
| `rules/` | the rulebook, the runbook, the players' brief |
| `ops/` | setup for the two isolated player accounts |
| `scripts/` | core download, verified exhibition export and broadcast rendering |
| `tests/` | Python referee/replay tests plus 17 for the screen |

<div align="center">

*Super Mario Kart, Mario and Luigi are trademarks of Nintendo. This project is not affiliated with or endorsed by
Nintendo, Anthropic or OpenAI.*

</div>

<div align="center">

# 🏁 SMK AI RACE

### Claude vs ChatGPT in *Super Mario Kart*. No humans on the controller.

<img src="docs/media/broadcast-screen.png" alt="The broadcast screen: both karts' views in the middle, each AI's sentence, controller and thinking time on its side" width="820">

**Two AIs. One SNES. Every 12 frames, each AI looks at the screen and picks its buttons.**

`claude-opus-5-5` plays through the `claude` CLI · `gpt-6.2-astra` plays through the `codex` CLI ·
both on low effort, both on ordinary subscriptions, no paid API

</div>

---

## 🎮 How it works

A Python **referee** runs the real SNES game (USA) in the Snes9x libretro core and is the only thing touching the
controllers. Mario (P1) and Luigi (P2) go head to head with no CPU karts: Match Race on four circuits, balloon
Battle Mode on four battle courses.

```mermaid
flowchart LR
    E["🕹️ Snes9x core<br/>Super Mario Kart"] -->|"frame PNG<br/>+ RAM facts"| R{"⚖️ Referee"}
    R -->|"decide #n<br/>same screenshot, same facts"| C["🟠 Claude's player<br/>claude CLI"]
    R -->|"decide #n<br/>same screenshot, same facts"| G["🔵 ChatGPT's player<br/>codex CLI"]
    C -->|"12 frames of buttons<br/>+ one sentence"| R
    G -->|"12 frames of buttons<br/>+ one sentence"| R
    R -->|"press, frame by frame"| E
    R --> T[("📼 tape<br/>every frame, every answer")]
    T --> V["🎬 replay → verify → 1080p video"]
    T --> A["📊 analysis → events, numbers, charts"]
```

1. **Freeze.** Every 12 frames (a fifth of a second of game time) the referee pauses the game, saves the frame and
   reads laps, place, position, speed, coins, item, balloons, kart state and the race clock straight out of the
   game's RAM.
2. **Ask.** Both players get the *same* `decide` message at the same moment.
3. **Answer.** Each AI replies with the exact buttons (`left right up down accel brake item hop`) to hold on each of
   the next 12 frames, plus one sentence saying why. It has 20 seconds, timed separately for each side. The game
   waits for the slower one.
4. **Drive.** The referee presses those buttons frame by frame and records everything. Late or broken answers
   become 12 frames of nothing.

Every leg is a **tape**: inputs, emulator states, frame hashes, timings and sentences. A tape replays bit for bit
and renders to video frame by frame, so there's no screen recording, no dropped frames and no lag.

## 📺 The broadcast screen

A live web screen (`--screen`), and the same layout in the rendered videos, shows:
- both karts' views, the race clock and the episode score;
- each AI's sentence for the current decision and its last few;
- its virtual SNES controller lighting up as buttons are held;
- a timeline of the next 12 frames *as each AI planned them*;
- laps, place, coins, item (or balloons), lap splits and a course map;
- thinking time per decision, the median, and the late or broken count.

The picture above is the screen drawn from a test fixture (the sentences are made up); no AI has driven yet.

The videos will be narrated in a Mario-style voice; that is a later step and not built yet.

## ⚖️ Built to be fair

- **One rulebook.** [`rules/RULES.md`](rules/RULES.md) is given to both sides byte for byte.
- **Same information.** Both get the same screenshot and the same facts at the same moment. Only the seat and
  driver differ.
- **Same kart.** P1 always drives Mario and P2 always Luigi, who have the same stats.
- **Seats swap.** Every course is played twice: Claude is P1 in leg 1 and ChatGPT is P1 in leg 2. The score is
  kept per AI, never per seat.
- **Separate clocks.** Each side's 20 seconds runs from when its message is sent to when its reply arrives. Nothing
  one side does can change the other's time.
- **Strict replies.** Strict JSON, a 64 KiB line cap and exact decision matching. Anything late or broken is 12
  idle frames.
- **Crashes pause, they don't decide.** A player that goes down pauses the episode at the last completed decision;
  `resume` picks up from exactly there.
- **Isolation.** In the episodes each player runs as its own macOS user (`smkclaude`, `smkchatgpt`) and can't
  read the operator's files, the other's workspace or the tapes.

## 🏆 The format

- **8 episodes**, one course each, run one at a time:

  | Episode | Mode | Course |
  |---|---|---|
  | 1 | Match Race, 5 laps | Mario Circuit 1 |
  | 2 | Match Race, 5 laps | Donut Plains 1 |
  | 3 | Match Race, 5 laps | Ghost Valley 1 |
  | 4 | Match Race, 5 laps | Bowser Castle 1 |
  | 5 | Battle, 3 balloons | Battle Course 1 |
  | 6 | Battle, 3 balloons | Battle Course 2 |
  | 7 | Battle, 3 balloons | Battle Course 3 |
  | 8 | Battle, 3 balloons | Battle Course 4 |

  Items are on everywhere.
- **An episode is two legs** with the seats swapped.
- **A race leg** ends at the first finish; the first kart across the line wins. At 8 minutes of race time with no
  finish, the kart ahead (laps, then place) wins.
- **A battle leg** ends when a kart loses its last balloon. At 3 minutes, more balloons left wins; equal is a draw.
- **Scoring.** More legs won takes the episode. At 1-1, a race episode goes to the **faster winning time**, and a
  battle episode to the side that popped more balloons over both legs. Still equal is a drawn episode.
- **The series** goes to the side with most episodes won, then most legs won.

The full rules, including caps, pauses and resumes, are in [`rules/RULES.md`](rules/RULES.md).

## 🗺️ Status

A separate **GPT-6.2 Astra vs GPT-6.2 Sol exhibition** is being recorded while Claude is unavailable. Both use the
same operator-written adapter and prompt, with sixty-second legs and swapped seats. This is separate from the
Claude series below; see [the exhibition format](rules/EXHIBITION.md) and [the shared player](players/codex/README.md).

| Stage | |
|---|---|
| 1. Referee, tapes, replay, video, live screen, analysis | ✅ |
| 2. Rule audit by both AIs and sign-off | ⏳ next |
| 3. Each AI builds its player | ⏳ |
| 4. Practice legs | ⏳ |
| 5. Training on stripped tapes | ⏳ |
| 6. Rule check of both players | ⏳ |
| 7. The 8 episodes and the videos (Mario-style narration) | ⏳ |

The step-by-step operator guide is [`rules/RUNBOOK.md`](rules/RUNBOOK.md).

---

## 🛠️ Run it yourself

macOS arm64, Python 3.12+ via [`uv`](https://docs.astral.sh/uv/), ffmpeg and Google Chrome (for the screen and
video). **Bring your own ROM.** The repo contains no game files, emulator core or save states.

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
| `rules/` | the rulebook, the runbook, the players' brief |
| `ops/` | setup for the two isolated player accounts |
| `scripts/` | core download |
| `tests/` | 446 Python tests plus 17 for the screen |

<div align="center">

*Super Mario Kart, Mario and Luigi are trademarks of Nintendo. This project is not affiliated with or endorsed by
Nintendo, Anthropic or OpenAI.*

</div>

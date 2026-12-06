# SMK AI Race: Claude vs ChatGPT in Super Mario Kart

Design document · 2026-12-05 · status: for the user's approval

## 1. Intent

The same idea as `../mk` (Claude vs ChatGPT in Mortal Kombat II), applied to Super Mario Kart. Neither AI holds a
controller. A referee program runs the real SNES game, freezes it every 12 frames, shows both AIs the same screenshot
and the same facts, and runs the buttons each one chooses.

**Why (the user's words):** to make YouTube videos about the action, the analysis and the outcomes, like `../mk`.
So the product is footage plus the data to analyse it: every race and battle has to be replayable bit for bit,
renderable to 1080p video, and recorded richly enough to chart afterwards (racing lines, speed, lap splits, items,
hits, overtakes).

**Modes (decided by the user):** 2-player **Match Race** and **Battle Mode**. No CPU karts.

## 2. Goals

1. A referee that runs Super Mario Kart deterministically in 2-player Match Race and Battle Mode, enforces one
   rulebook, and records every event as a tape that replays exactly.
2. Two player programs, each written by its own AI (Claude through the `claude` CLI, ChatGPT through `codex`), in
   separate workspaces, without either seeing the other's.
3. The fairness process from `../mk`: both AIs audit the rules and referee and sign off, practice, training on
   stripped tapes, a rule check of each player, then the series.
4. A broadcast screen, live while the series runs, and the same screen rendered frame by frame to 1080p video with
   game audio.
5. Analysis output per event, for the videos: racing lines on a track map, speed traces, lap splits, place over
   time, items used, hits taken, falls, and each AI's thinking time.

## 3. Non-goals

- Grand Prix, Time Trial, 1-player modes and CPU karts. Courses beyond the Mushroom Cup (they can be later episodes
  with no code change beyond a menu script and a course id).
- Narration, editing and uploading the videos. That is a later step that uses this project's output. When it
  comes, narration uses the user's **mario-voice** skill (decided by the user 2026-12-05).
- Distributing the ROM. It never goes in the repo.
- Changing `../mk`. Nothing there is touched (its referee is signed off at a fixed commit).

## 4. Anti-goals (failure even if it technically works)

- A player program that drives for the model: scripted steering, a line-follower, code that picks when to use an
  item. The model must choose every button. The "no tips" line is the same as `../mk` RULES §7 (see §7.6).
- One side getting different information, a different screenshot, a different moment or a different time limit.
- A replay that doesn't match what happened live.
- The screen or the analysis recording affecting the race (timing, holding up a decision).
- Either player reading the other's workspace, prompts, or tapes with sentences in them.

## 5. Constraints and environment

- Mac: Apple Silicon, macOS 26. `uv`, Node, ffmpeg and Google Chrome installed (as for `../mk`).
- ROM: `~/Downloads/Super Mario Kart.zip` holds `Super Mario Kart (USA).sfc`, 524,288 bytes, no copier header,
  SHA-1 `47e103d8398cf5b7cbb42b95df3a3c270691163b`. The game uses the DSP-1 chip, which Snes9x emulates. The
  referee reads the zip from a configured path, checks the hash, and never copies the ROM into the repo.
- Emulator core: the same Snes9x libretro core build as `../mk` (SHA-1 `47fae4d34f91098d202aefc4daa208e578ced86f`),
  copied into this repo's git-ignored `cores/`. Determinism with the DSP-1 must be checked before anything is built
  on it (same state + same inputs → same frame hashes).
- Models through the CLIs on the user's subscriptions only, no API keys (as `../mk`): Claude uses
  claude-opus-5-5 on low effort, ChatGPT uses gpt-6.2-astra on low effort through Codex.
- **Code reuse (decided by the user): no fork.** Copy into this repo only the parts of `../mk` that are needed, and
  adapt them. No shared library, no git link to `../mk`.

## 6. Approaches considered

- **A. Copy the needed parts of `../mk` into this repo and adapt them. Picked by the user.** Keeps `../mk`
  untouched and lets this project change anything it needs.
- B. Extract a library shared by both repos. Not picked: it would change `../mk`'s signed-off referee before its
  finals.
- C. Write it fresh. Not picked: it throws away the tested emulator, tape, protocol and video code.

What gets copied (then adapted): the libretro binding and emulator host, the tape writer/reader, the player
process and protocol handling (strict JSON, timing, late/broken/down, pause and resume), reply validation, the
screen server and page, replay/verify/render, the dev tools (`shot`, `ramsearch`), workspace building, the
player-user setup script, and their tests. What is new: menu scripts, the RAM facts, buttons, scoring, the event
recorder for analysis, the screen layout and the analysis tools.

## 7. How it works

### 7.1 The series (episodes)

- One **episode** = one course played twice, the seats swapped between the two legs: leg 1 Claude is P1, leg 2
  ChatGPT is P1. (My call, mirroring `../mk`'s set swap.)
- **Drivers: P1 is always Mario and P2 always Luigi.** They have the same stats, and the swap removes anything left.
  (My call.)
- **Match Race episodes:** the four Mushroom Cup courses: Mario Circuit 1, Donut Plains 1, Ghost Valley 1, Bowser
  Castle 1. Items on (the game's default). Engine class: the fastest the game offers in Match Race without a save
  unlock; the builder checks which (my call).
- **Battle Mode episodes:** Battle Courses 1–4. The game's balloon battle (each kart starts with 3 balloons), items on.
- **Scoring:** each leg is won by the first kart across the line (Match Race) or the last kart with balloons (Battle).
  An episode is won 2–0 or 1–1. At 1–1: Match Race goes to the lower total race time over both legs; Battle goes to
  the more balloons popped over both legs; still equal, the episode is a draw. (My call: every episode can produce
  a headline.) The series scoreboard counts episodes won per side, with Match Race and Battle shown separately and
  in total.
- **No clean result (my calls):** a kart that hasn't finished by the Match Race cap (§7.3) loses that leg, and its
  time for the tie-break is the race time when the leg ended. A drawn Battle leg scores for neither side and is not
  replayed (a draw is a result worth showing). The episode goes to the side with more legs won; when equal (1–1 or
  0–0, draws included), the tie-breaks above decide; still equal, the episode is a draw.
- **Series winner (my call):** most episodes won; then most legs won; then a drawn series. No decider episode.
- Each episode is run on its own, on the operator's command, and the series can be filmed one episode at a time.
  Episodes are numbered and their order is fixed in the config. Real time: a 5-lap race is roughly 450–700
  decisions; at a few seconds for the slower answer that is about 40–90 minutes a leg, so 1.5–3 hours an episode.

### 7.2 Getting into a race

Scripted menu inputs: title → 2-player → Match Race or Battle Mode → class (Match Race) → P1 Mario, P2 Luigi →
course → start. The referee saves a start state per (mode, course) at the moment the countdown begins, and every leg
starts from it. The countdown runs ahead without asking; asking starts once the karts can move. Whether input during
the countdown matters (the start boost) is checked by the builder; if it does, decisions start at the beginning of
the countdown instead, so the AIs can try for it. (My call.)

### 7.3 The decision loop

Unchanged from `../mk` RULES §2: every 12 frames, freeze, same screenshot and same facts to both, 20 s to answer each
on separate monotonic clocks, the game waits for the slower one, late or broken = 12 frames of no buttons, the
referee runs ahead while the game ignores input. A kart that has finished keeps being asked nothing; the referee
plays on with no buttons for it until the leg ends.

Leg end: Match Race ends when both karts have finished, or when the second kart has not finished within a cap after
the first (builder measures what the game itself does; my default cap: 60 s of game time, after which the leg ends
and the unfinished kart is recorded as not finishing). Battle ends when the game declares a winner, or at a
referee cap of 3 minutes of game time; then the kart with more balloons wins, equal balloons is a drawn leg.
(My calls.) A stuck cap as in `../mk` pauses a leg that never ends. Match Race also has a hard cap that doesn't depend on the
first kart finishing: 8 minutes of race time, after which the kart ahead (by lap, then place) wins the leg. (My call.)

### 7.4 What the players see

- **Screenshot:** the whole frame, 256×224, both halves of the split screen, as the game draws it. Same file for
  both sides. (In 2-player SMK, P1's view is the top half and P2's the bottom.) Players may resize or crop it.
- **Facts** (from work RAM, found with the `ramsearch` tool and checked against screenshots), the same for both:
  - `mode`, `course`, `laps_total` (Match Race), `race_time` (as the game shows it), `phase`
    (`countdown`, `racing`, `finished`).
  - Per kart (`p1`, `p2`): `x`, `y` (position on the course map), `heading`, `speed`, `lap`, `place`
    (Match Race), `coins` (Match Race), `item` (held item or null), `balloons` (Battle), `state` (driving,
    spun out, airborne, fallen off, being rescued, finished), `driver`.
  - Plain facts only, as in `../mk`: no distances to corners, no "racing line", no advice.
  - The builder finds what is reliably readable. A fact that can't be found reliably is dropped from the list and the
    rulebook says so.

### 7.5 Buttons and reply

Button names (my call; the builder confirms the SNES mapping in the emulator against the game's defaults):
`left`, `right`, `up`, `down` (pad, `up`/`down` aim thrown items), `accel` (B), `brake` (Y), `item` (A),
`hop` (R; hold while steering to power-slide). No other buttons (no Start, no Select). A reply is the `../mk` reply:
`{"decision": n, "frames": [12 lists of buttons], "say": "one sentence"}`, with the same strict validation; the
opposite-direction rule stays. Everything else in the protocol (hello, decide, game_over, bye, down signals,
pause/resume, the 64 KiB line rule) carries over, renamed from games to legs.

**Course text (my call):** the course and mode are fixed for a whole leg and are sent in `hello`, like the side and
character in `../mk`. So a player may pick its fixed course notes once per leg from `hello` (one fixed text per
course). Choosing text during the leg by position, lap or anything else that changes is still banned.

### 7.6 Player rules

`../mk` RULES §7 carried over word for word where it applies: fixed prompts allowed (including racing advice
written before the series), no situation-picked text, facts by plain arithmetic only, screenshot resize/crop only,
history allowed, buttons come from the model unchanged, no tools during match calls, isolation, model and effort
fixed. Added: no code that steers, accelerates or uses items; no lookup of a racing line or track data by position
(a fixed course description in the prompt is fine; code choosing which part of it to send based on where the kart is
counts as situation-picked text).

### 7.7 Tapes and analysis

A tape per leg as in `../mk` (meta, start state, decision records, screenshots, result), plus:

- **Per-frame telemetry:** the facts for both karts on every frame (not just every 12th), recorded by the referee
  after each frame. Cheap, and enough for smooth racing lines and speed traces.
- **Events:** derived after the leg from the telemetry and frame inputs: lap completed (with split), place change,
  item picked up / used, hit taken, spin-out, fall off and rescue, balloon lost, finish.
- `analyze LEG_DIR` writes `analysis.json` and charts (PNG/SVG): both racing lines over a course map, speed over
  time, place over time, lap splits, items and hits, thinking time. `analyze --episode` and `--series` roll them up.
- **Course map image** for the lines and the screen's minimap: built from the ROM's track graphics if easy,
  otherwise from the telemetry of a slow scripted lap. (Builder's call.)

### 7.8 Broadcast screen

`../mk`'s direction A adapted:

```
┌──────────────────────── scorebug: EPISODE 3 · DONUT PLAINS 1 · LEG 2 · series score ────────────────┐
│ CLAUDE panel     │   P1 view (top half, upscaled)          │ minimap: both karts │   CHATGPT panel   │
│ current sentence │   P2 view (bottom half, upscaled)       │ lap · place · item  │ current sentence  │
│ last 2 sentences │                                         │ race time, splits   │ last 2 sentences  │
│ SNES controller  │   NEXT 12 FRAMES · as each AI planned   │                     │ SNES controller   │
│ thinking bars    │                                         │                     │ thinking bars     │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

Claude's panel is always on the left. Colours: Mario red for P1, Luigi green for P2, following the seat. Controller
labels follow §7.5. Live over SSE with the "waiting for…" count-up, as in `../mk`. The exact layout is the
builder's call within this.

### 7.9 Process (as `../mk`)

1. Build the referee, rulebook, screen, replay, analysis; end with a dummy-vs-dummy leg of each mode, live, replayed
   and rendered to video with matching frame hashes.
2. Both AIs audit the rulebook and referee (read only) and sign off on the same commit.
3. Each AI builds its player in its own workspace (same brief), as its own macOS user: new users `smkclaude` and
   `smkchatgpt` and a separate shots folder `/Users/Shared/smk-shots`, so nothing here can kill or read a `../mk`
   player (its cleanup kills every process of a player user). (My call.)
4. Practice legs (one Match Race and one Battle), then training on the same stripped tapes, then a rule check of
   each player by the other side's AI, then the series.

5. **Between episodes (decided by the user: the AIs may study and change their players).** After each episode both
   sides get the same tapes of every leg played so far, with all sentences removed, and the same word-for-word
   instruction to study them and improve their player as long as they want, in their own workspace as their own user.
   Study time and practice runs are recorded per side, as in training. Before the next episode, each changed player
   gets a rule check of its diff by the other side's AI (my call: the diff, not a full re-check). Each leg's tape
   records a hash of the player folder it ran with, so every video can say which version raced.

Every step that uses the AIs waits for the user's go-ahead, because it spends subscription time.

## 8. Decided

By the user: Super Mario Kart (USA) with Claude vs ChatGPT; Match Race and Battle Mode; purpose is YouTube videos on
the action, analysis and outcomes; copy what's needed from `../mk` into this repo, no fork; the AIs may study the
tapes and change their players between episodes.

My calls (the user can override any): episodes of one course × two legs with seats swapped; Mario (P1) vs Luigi
(P2); Mushroom Cup and Battle Courses 1–4; scoring and tie-breaks in §7.1; 12 frames per decision and 20 s to
answer; whole-frame screenshot to both; the button names; caps in §7.3; per-frame telemetry and the analysis tool;
the screen layout and seat colours; new player users; start-boost handling; no-clean-result scoring and the series
winner; course notes picked from `hello`; the Match Race hard cap; the determinism fallback; between episodes,
stripped tapes for both and a rule check of each player's diff.

If Snes9x is not deterministic with the DSP-1 (my call): try the current Snes9x nightly, then another SNES core
with DSP-1 support (bsnes); if none is deterministic, stop and report to the user before building further.

## 9. Left to the builder

RAM addresses, menu scripts, the engine class (if 2-player Match Race has no class screen, use the fixed class), the exact button mapping, the course map images, the screen's
details, chart styling, how the event detector works, and test layout.

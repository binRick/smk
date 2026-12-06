# SMK AI Race — project state

Updated 2026-12-06.

## Where things stand

**Stage 1 (referee) is complete. An Astra vs Sol exhibition is now authorized and being recorded.**

- Claude is unavailable until Tuesday; the original Claude vs ChatGPT series remains separate.
- `rules/EXHIBITION.md` fixes the replacement format: GPT-6.2 Astra vs GPT-6.2 Sol, low effort, common neutral
  adapter/prompt, 12-frame decisions, 20-second replies, 60-second race/battle caps, swapped seats.
- Player accounts and shared assets are provisioned. Both player accounts can use the existing Codex subscription.
- `players/codex/` is the common adapter; it preserves model-selected buttons, refuses model fallback and rejects
  tool requests. A pilot produced 100 valid replies before an unrelated unit-test cleanup killed one player.
  That test isolation bug is fixed in commit 3211bc2. The pilot is practice, not scored.
- Checks: 450 Python tests passed with video tests deselected, plus 17 screen tests; the isolation regression and
  new player tests also passed after the fix. The first 600 pilot frames were replay-verified and exported.
- Operator-only run state and media: `~/smk-operator/astra-sol/`. Config `exhibition.toml` leaves `smk.toml` unchanged.
- User goal: create and publish narrated YouTube videos and Shorts from actual exhibition footage. The earlier
  situation Shorts were scripted tests and are scheduled separately. User delegated thumbnail choices.
- Encoding runs on mini; emulator/replay runs here. `scripts/export-exhibition.py` verifies while exporting native
  footage plus the actual broadcast timeline, so edits can retain model explanations without slow per-frame browsers.

- Python suite: 450 passing. Screen tests (`node --test screen/tests`): 17 passing.
- Spec: `docs/superpowers/specs/2026-12-05-smk-ai-race-design.md`
- Plan: `docs/superpowers/plans/2026-12-05-smk-stage1.md`
- Rules, runbook and player brief: `rules/RULES.md`, `rules/RUNBOOK.md`, `rules/BRIEF.md`

## What works (checked with dummy players)

- Match Race on the 4 Mushroom Cup courses and Battle Mode on Battle Courses 1–4, from boot states made by scripted menu inputs.
- The decision loop: every 12 frames, the same screenshot and facts go to both players, each with 20 s to answer.
  Late, broken and down replies are handled, and a match can pause and resume.
- Per-frame telemetry. Replay verify, with frame hashes, telemetry and saved states checked.
- 1080p video render with game audio, through the broadcast screen.
- Analysis: events plus charts for racing lines, speed, place, balloons and thinking time.
- Episodes: two legs with the seats swapped, scoring, and the series scoreboard.
- A full-length 8-minute dummy race was run with the live screen; all 29,223 frames verified and the leg was rendered to video.
- A recorded battle popped all 3 of one kart's balloons; the game's count read 3→2→1→0.

## Decisions made during the build (recorded in the spec)

- **The game ends a Match Race at the first finish.** The loser gets no time, so the 1–1 tie-break is the faster winning time.
- **Rocket start exists**, so decisions begin during the countdown.
- **Caps run on the game's race clock** from GO: 8 min for a race, 3 min for a battle.
- **Match Race has no engine-class screen**; the game uses its fixed class. Two players can't pick the same driver, so P1 is Mario and P2 is Luigi.
- **Balloon count is derived** from a "popped" flag plus the game's counter.
- **Video narration will use the mario-voice skill** (the user's decision).

## Known gaps and limits

- Battle Courses 2–4 have not been played to a finish. Mario losing balloons hasn't been seen.
- Some kart states come from Data Crystal and were never seen in play: lava and water falls, spinning out to the right.
- Rendering a full 8-minute race takes about 59 minutes.
- `ops/setup-player-users.sh` has now provisioned users `smkclaude` and `smkchatgpt`.
  It grants NOPASSWD: ALL as those users, which is broader than needed.
- Minor tidy-ups were deferred: weak assertions in the smoke tests, a few untested CLI success paths, and no ruff in the dev dependencies.

## Next steps (each needs the user's go-ahead; they spend subscription time)

1. Run `ops/setup-player-users.sh` (needs sudo).
2. Both AIs audit `rules/RULES.md` and the referee (read only) and sign off on one commit (RUNBOOK).
3. Each AI builds its player in its own workspace (`referee workspace ...`).
4. Practice legs, one race and one battle. Then training on stripped tapes, then a rule check of each player by the other side's AI.
5. The series: episodes 1–8. After each one, both AIs study stripped tapes, and each changed player gets a diff rule check.
6. Videos: render, run the analysis, narrate with the mario-voice skill.

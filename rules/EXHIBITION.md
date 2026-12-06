# Astra vs Sol exhibition — December 2026

This exhibition was authorized on December 6, 2026 while Claude's subscription was unavailable. It is separate
from the Claude vs ChatGPT series in RULES.md. It produces real model-driven gameplay, not dummy/scripted inputs.

- Entrants: GPT-6.2 Astra and GPT-6.2 Sol, both low effort through the installed Codex app-server CLI, using the
  existing ChatGPT subscription. No API keys and no local substitute models. Model fallback is forbidden.
- Both use the identical operator-written transport and fixed prompt in `players/codex/`. They did not separately
  write their player programs. Each sees the referee's identical screenshot and facts, its own seat, and its own
  last four decision messages/replies. No code supplies steering, situation-dependent advice, waypoints or moves.
- Every 12 game frames, each model chooses all 12 button lists and a short explanation. There are 20 seconds per
  reply. The existing referee decides late/broken replies, idle penalties and pauses. Answers are not repaired.
- Shell, image-view, web, browser, computer-use, agent and app tools are disabled. A frozen model catalog disables
  shell and patch tools and advertises no optional tools. Tool/approval requests are rejected and tool execution
  events cause the player to signal unavailable. Images enter as turn attachments, not tool reads.
- Each player runs under a different existing macOS account (`smkclaude` for Astra, `smkchatgpt` for Sol). The old
  account/config slot names are implementation aliases; public names and tape model metadata identify Astra/Sol.
- Mario Circuit 1 Match Race: two legs, seats swapped, 60-second race-clock cap after GO. First finish wins;
  otherwise laps, then place at the cap. Battle Course 1: two legs, seats swapped, 60-second clock cap after GO;
  losing the last balloon ends the leg, otherwise more remaining balloons wins, equal is a draw.
- The original rules' episode tie-breaks apply within these exhibition courses. No claim of a complete five-lap
  race unless a kart really finishes. No claim that this is the postponed Claude series or independent player builds.
- A short pilot checks the transport before scoring. Pilot footage is labelled as practice and never scored as
  an exhibition leg. Both model settings and the common prompt are frozen before the scored legs. If a material
  fix is needed, label the earlier session practice and restart both sides under the same version.
- Record actual inputs, replies, timing and RAM telemetry. Replay-verify tapes before editing. Videos omit the
  model thinking waits and run the recorded game at normal game speed, unless a visible replay/slow-motion label
  says otherwise. Narration distinguishes observations, the models' recorded explanations, and interpretation.

The main RULES.md is unchanged. Its other controller, scoring, isolation and no-assistance rules apply.

## Recorded results — December 6, 2026

| Course / leg | Mario (P1) | Luigi (P2) | Result at the 60-second cap |
| --- | --- | --- | --- |
| Mario Circuit 1 / 1 | Astra | Sol | Astra wins; on lap 3 against lap 2 |
| Mario Circuit 1 / 2 | Sol | Astra | Astra wins; both on lap 1, Astra ahead |
| Battle Course 1 / 1 | Astra | Sol | Astra wins, 3 balloons to 1 |
| Battle Course 1 / 2 | Sol | Astra | Sol wins, 3 balloons to 2 |

Astra wins the race exhibition two legs to zero. Neither kart completes five laps. The battle legs split one each;
Astra wins the existing balloons-popped tie-break, two to one. These results describe this shared prompt and capped
setup, not general model capability.

Each scored leg retains 327 decisions and 3,922 replay-verified game frames. Across all four legs, the referee
records 2,613 valid replies, three broken replies, and no late replies. Broken replies receive the normal referee
policy; the adapter does not repair them. The rendered panels retain those counters.

A host disk-space failure interrupted race leg two near 49 seconds. After clearing rebuildable caches, the referee
restored its last completed decision and continued the saved game. Both player processes restarted, resetting their
short in-process history. Each had a broken reply at the same decision after restart. Battle leg two has one further
broken reply. The other legs ran without a recording restart. No player source, prompt, or model setting changed
between scored legs.

The [practice first-corner Short](https://youtu.be/xGof1NF3TtI) is separate from these scored results. Narrated race
and battle edits use the verified tapes, original SMK music/effects, and visible model/seat labels. Thinking waits
are removed; Shorts label slow-motion replays. Production artifacts and full tapes remain in the operator workspace.

# Runbook: from Stage 1 to the series

Every stage that uses the AIs starts only when the user says go. They spend subscription time and some take hours.
Run all commands from the repo root (`~/repos/smk`) unless a command says otherwise. Flags below come from
`claude --help` and `codex exec --help` as installed on 2026-12-05. Re-check them if either CLI has been updated.

Keep a log of start and end times for every stage that is symmetric (build, practice, training, study). They are
reported.

## 0. Setup and preflight

No model calls in the first block. The ROM stays in `~/Downloads/Super Mario Kart.zip` (never copied into the repo);
the core goes in the git-ignored `cores/`; `boot` writes the start state of each of the 8 courses to `states/` and
prints its SHA-1.

```
bash scripts/fetch-core.sh
uv run python -m referee doctor
uv run python -m referee boot
uv run pytest
```

Preflight (user says go): both logins must offer both models. This makes one tiny model call each.

```
claude -p --model claude-opus-5-5 --effort low --tools "" -- "Reply with the single word OK."
codex exec -m gpt-6.2-astra -c model_reasoning_effort="low" -s read-only --skip-git-repo-check "Reply with the single word OK."
```

If either model is missing or a login fails, stop and ask the user. Do not switch models.

## 1. Audit of the rules and the referee, and sign-off (user says go)

Each side runs the same one-shot, read-only review. Codex first:

```
codex exec -m gpt-6.2-astra -c model_reasoning_effort="high" -s read-only -C ~/repos/smk -o ~/repos/smk/.superpowers/audit-findings-codex.md "Audit rules/RULES.md against referee/ at the current commit. Find every place where the rules and the code disagree, anything unfair to either side, and anything a player could exploit. List each finding with file and line."
claude -p --model claude-opus-5-5 --tools "Read,Grep,Glob" -- "Audit rules/RULES.md against referee/ at the current commit. Find every place where the rules and the code disagree, anything unfair to either side, and anything a player could exploit. List each finding with file and line." > ~/repos/smk/.superpowers/audit-findings-claude.md
```

Read the findings, fix every real problem, commit, then both sides sign off in writing in `rules/SIGNOFF.md`. Each
side runs the same one-shot, read-only review of the fixed commit, and pastes its statement into the file:

```
codex exec -m gpt-6.2-astra -c model_reasoning_effort="high" -s read-only -C ~/repos/smk -o ~/repos/smk/.superpowers/signoff-codex.md "Review rules/RULES.md and referee/ at the current commit. If they are fair and match each other, write your sign-off statement for rules/SIGNOFF.md. If not, list what must be fixed."
claude -p --model claude-opus-5-5 --tools "Read,Grep,Glob" -- "Review rules/RULES.md and referee/ at the current commit. If they are fair and match each other, write your sign-off statement for rules/SIGNOFF.md. If not, list what must be fixed."
```

Commit `rules/SIGNOFF.md` with the commit hash that was reviewed. Both must sign off on the same commit.

## 2. Player users and workspaces (no model calls apart from the login checks)

Run `sudo bash ops/setup-player-users.sh` once, yourself, in a terminal. It creates the macOS users `smkclaude` and
`smkchatgpt` (new users, separate from `../mk`'s, so nothing here can kill or read an MK player), their workspaces
`/Users/smkclaude/workspace` and `/Users/smkchatgpt/workspace`, the shared read-only assets in
`/Users/Shared/smk-assets` (ROM, core, start states, the `claude` binary), the screenshot root
`/Users/Shared/smk-shots`, both logins, and the sudoers rule `/etc/sudoers.d/smk-players` (installed only after it
passes `visudo -c`). It ends by checking that neither user can read your home folder or the other's, and that
each can run `doctor` and a practice leg. Running it again is safe. The commands below are the manual equivalent
of the workspace part, without separate users:

```
uv run python -m referee workspace --side claude --dest ~/repos/smk-workspaces/claude
uv run python -m referee workspace --side chatgpt --dest ~/repos/smk-workspaces/chatgpt
```

Each workspace gets identical `rules/RULES.md`, `referee/`, `screen/`, `scripts/`, `analysis/`, the Python
project files, its own empty `players/<side>/`, a rendered `BRIEF.md` (`rules/BRIEF.md` with its own names) and
an `smk.toml` whose ROM, core and start states point outside the workspace (read only). Check each with
`cd <workspace> && uv run python -m referee doctor`.

## Where the operator's files live

The AI sessions in steps 3, 5 and 8 run unsandboxed, as the users `smkclaude` and `smkchatgpt`, which cannot read your
home folder. Everything with sentences in it stays there, in an operator folder, `~/smk-operator/`:

- `~/smk-operator/tapes/`: practice legs and episodes (`--out` always points here). Episode and leg folders are
  created 700 (yours only).
- `~/smk-operator/review/<side>.../`: read-only copies of a built player for the rule checks (steps 6 and 8).

The players themselves are never copied: the referee runs each one in place, in its own workspace, as its own user.
`smk.toml` names the approved players:

```
[players.claude]   dir = "/Users/smkclaude/workspace/players/claude"    run_as = "smkclaude"
[players.chatgpt]  dir = "/Users/smkchatgpt/workspace/players/chatgpt"  run_as = "smkchatgpt"
[dirs]             shots = "/Users/Shared/smk-shots"
```

With `run_as` set, the referee starts a player as
`sudo -n -u <user> -H env -i HOME=/Users/<user> bash -c '. ~/.smk-env && cd <player dir> && exec ./run'`, and on
stop, after the grace that follows `bye`, kills every process of that user with
`sudo -n -u <user> /usr/bin/pkill -KILL -u <user>` (your own signals can't reach another user's processes). So nothing
else may run as `smkclaude` or `smkchatgpt` during a practice leg or an episode. The setup script lets you do both
without a password; `use_pty` stays on, so an AI session started with `sudo` (steps 3, 5 and 8) never gets your
terminal. The players' screenshots go to `/Users/Shared/smk-shots/<episode>/<leg>/` (folders 755, files 644, owned by
you: both players can read them, neither can change them). The live screen (`--screen`) needs the access key in the
URL the referee prints; without it the page and its events answer 403.

**Which version raced.** Each leg's `meta.json` records `seats.P1.player_hash` and `seats.P2.player_hash`: a SHA-1
over the player folder's files (path and bytes of each, `logs/`, `__pycache__/` and `.git/` left out). Your user
cannot read a run_as player's folder, so the referee hashes it as that user with the system Python and a fixed
program, `sudo -n -u <user> /usr/bin/python3 -I -c <program> <player dir>` (`referee/leg.py`,
`run_as_hash_command`; the sudoers rule allows it; nothing in the player's folder is run). If that fails the hash is
`null` and the referee log says why. To match a hash with a reviewed copy:

```
uv run python -c "import sys; from referee.leg import player_hash; print(player_hash(sys.argv[1]))" ~/smk-operator/review/claude/players/claude
```

Never let a practice leg or an episode write into `~/repos/smk/tapes/` (always pass `--out`). Before step 5 starts,
and before each study round in step 8, check:

```
find ~/repos/smk/players -type f ! -name .gitkeep 2>/dev/null   # prints nothing: no built player in the main repo
find ~/repos/smk/tapes -type f 2>/dev/null                      # prints nothing: no tapes in the main repo
```

If either lists anything, move it into `~/smk-operator/` first.

## 3. Player builds (user says go)

Both sides run the same shape of session: one non-interactive run in their own workspace, given the same prompt
(`BRIEF.md`, identical apart from the names). Start both at the same time if the user wants a fair clock. Note the
start time.

```
sudo -u smkclaude -H env -i HOME=/Users/smkclaude bash -c '. ~/.smk-env && cd ~/workspace && claude -p --model claude-opus-5-5 --dangerously-skip-permissions < BRIEF.md'
sudo -u smkchatgpt -H env -i HOME=/Users/smkchatgpt bash -c '. ~/.smk-env && cd ~/workspace && codex exec -m gpt-6.2-astra --dangerously-bypass-approvals-and-sandbox - < BRIEF.md'
```

| | Claude | ChatGPT |
|---|---|---|
| Mode | one-shot, non-interactive (`claude -p`) | one-shot, non-interactive (`codex exec`) |
| Prompt | `BRIEF.md` on stdin | `BRIEF.md` on stdin |
| Working folder | its workspace (cwd) | its workspace (cwd) |
| Model | `--model claude-opus-5-5` | `-m gpt-6.2-astra` |
| Edit files | yes, no approval prompts | yes, no approval prompts |
| Run commands | yes (uv, python, its own `./run`, the practice command) | yes (same) |
| Network | allowed (the player's CLI calls and the practice runner need it) | allowed (same) |
| Sandbox | none | none |

Neither sandbox is on, because a sandboxed Codex has no network and practice legs make live model calls. So
isolation rests on the separate users, the rules (RULES.md section 7) and the rule checks. If the user prefers a
sandbox, use it on both sides or neither. Each side ends by saying "ready". Note the end time.

## 4. Two practice legs (user says go)

No AI session may be running. From the main repo, run the two built players in place, each as its own user (`run_as`
in `smk.toml`; a folder that is not configured runs as you, so give exactly the configured folders). One Match Race
leg and one Battle Mode leg:

```
mkdir -p ~/smk-operator/tapes && chmod 700 ~/smk-operator
uv run python -m referee practice --p1 /Users/smkclaude/workspace/players/claude --p2 /Users/smkchatgpt/workspace/players/chatgpt --mode race --course mario_circuit_1 --screen --out ~/smk-operator/tapes/practice-race
uv run python -m referee practice --p1 /Users/smkclaude/workspace/players/claude --p2 /Users/smkchatgpt/workspace/players/chatgpt --mode battle --course battle_course_1 --screen --out ~/smk-operator/tapes/practice-battle
```

Open the `screen:` URL it prints (it carries the access key). The players get their screenshots from
`/Users/Shared/smk-shots/practice-race/practice-leg1/` and `/Users/Shared/smk-shots/practice-battle/practice-leg1/`.
A paused practice leg is continued with
`uv run python -m referee resume ~/smk-operator/tapes/practice-race --screen`.

## 5. Training tapes and training (user says go)

Run the check under "Where the operator's files live" first. Strip the sentences from both practice legs into a
folder both users can read, and copy the same tapes into both workspaces:

```
mkdir -p /Users/Shared/smk-training && chmod 755 /Users/Shared/smk-training
uv run python -m referee strip-sentences ~/smk-operator/tapes/practice-race/practice-leg1 /Users/Shared/smk-training/practice-race-leg1
uv run python -m referee strip-sentences ~/smk-operator/tapes/practice-battle/practice-leg1 /Users/Shared/smk-training/practice-battle-leg1
chmod -R a+rX,go-w /Users/Shared/smk-training
for U in smkclaude smkchatgpt; do sudo -u $U -H bash -c 'mkdir -p ~/workspace/tapes/training && cp -R /Users/Shared/smk-training/. ~/workspace/tapes/training/'; done
```

A training tape keeps the frames, states, telemetry and buttons, and drops every `say`, `raw` answer, late reply,
error text a player wrote, the `logs/` folder, and every player folder or other path from `meta.json`. RULES.md
section 8 lets both sides read them and replay them with `dummy:tape`.

Then run the same commands as step 3 in both workspaces, with this identical instruction in place of `BRIEF.md`,
given on stdin the same way:

```
Train your player on the tapes in tapes/training/ for as long as you want, using the practice runner (RULES.md section 8), then say ready, how long you spent and how many practice legs you ran.
```

Note how long each took and how many practice legs each ran.

## 6. Rule check of both players (user says go)

Copy each built player out for review (read only, in your operator folder), then Codex checks Claude's player and a
Claude session checks ChatGPT's, against section 7 of RULES.md:

```
mkdir -p ~/smk-operator/review/claude ~/smk-operator/review/chatgpt
sudo -u smkclaude -H tar -C /Users/smkclaude/workspace -cf - players/claude | tar -C ~/smk-operator/review/claude -xf -
sudo -u smkchatgpt -H tar -C /Users/smkchatgpt/workspace -cf - players/chatgpt | tar -C ~/smk-operator/review/chatgpt -xf -
codex exec -m gpt-6.2-astra -c model_reasoning_effort="high" -s read-only -C ~/smk-operator/review/claude \
  "Check players/claude against section 7 of ~/repos/smk/rules/RULES.md. In particular, check that the model chooses every button (no code steers, accelerates or uses items), that no text is picked by position, lap, place or item (course notes may be picked once from hello's course), that during a leg it reads no file but the screenshot path it is given (never a leg folder's records.jsonl, its logs/ folder or any other tape file of a leg being played), and that it uses nothing from voided decisions (section 6). List every breach with file and line, or say there is none."
claude -p --model claude-opus-5-5 --tools "Read,Grep,Glob" --add-dir ~/smk-operator/review/chatgpt -- \
  "Check ~/smk-operator/review/chatgpt/players/chatgpt against section 7 of ~/repos/smk/rules/RULES.md. In particular, check that the model chooses every button (no code steers, accelerates or uses items), that no text is picked by position, lap, place or item (course notes may be picked once from hello's course), that during a leg it reads no file but the screenshot path it is given (never a leg folder's records.jsonl, its logs/ folder or any other tape file of a leg being played), and that it uses nothing from voided decisions (section 6). List every breach with file and line, or say there is none."
```

Fix any breach in the owning side's workspace, then repeat this step. Keep the reviewed copies: step 7 compares the
players with them, and they are the base of the first diff check in step 8.

## 7. An episode (user says go; once per episode, N = 1 to 8 in order)

No AI session may be running, and nothing may change the workspaces while an episode runs. Make sure
`/Users/Shared/smk-assets/states` holds the same start states as `states/` (`uv run python -m referee boot` prints
their SHA-1s). Check that the players are still the last reviewed ones (`<LAST>` is `claude` / `chatgpt` before
episode 1, then `claude-after-ep<N-1>` / `chatgpt-after-ep<N-1>` from step 8), then run from the main repo:

```
mkdir -p ~/smk-operator/review/claude-ep<N> ~/smk-operator/review/chatgpt-ep<N>
sudo -u smkclaude -H tar -C /Users/smkclaude/workspace -cf - players/claude | tar -C ~/smk-operator/review/claude-ep<N> -xf -
sudo -u smkchatgpt -H tar -C /Users/smkchatgpt/workspace -cf - players/chatgpt | tar -C ~/smk-operator/review/chatgpt-ep<N> -xf -
diff -r ~/smk-operator/review/<LAST claude> ~/smk-operator/review/claude-ep<N> && diff -r ~/smk-operator/review/<LAST chatgpt> ~/smk-operator/review/chatgpt-ep<N>
uv run python -m referee episode <N> --claude /Users/smkclaude/workspace/players/claude --chatgpt /Users/smkchatgpt/workspace/players/chatgpt --screen --out ~/smk-operator/tapes/ep<N>
```

The referee refuses the episode unless `--claude` is the folder of `[players.claude]` and `--chatgpt` that of
`[players.chatgpt]` in `smk.toml`, each with its own `run_as` user (two different users, neither of them you).
Episode N's mode and course come from `[[series.episodes]]` in `smk.toml`. Leg 1 (`ep<N>-leg1`) has Claude as P1
(Mario) and ChatGPT as P2 (Luigi); leg 2 (`ep<N>-leg2`) the other way round. Screenshots go to
`/Users/Shared/smk-shots/ep<N>/<LEG>/`. Scores in `episode.json` are per entrant (`claude`, `chatgpt`). At the end it
prints the legs won and the winner (and the tie-break, `time` or `popped`, if one decided it).

An episode (start and every resume) refuses a screenshot root that is empty (`SMK_SHOTS_ROOT=""`), missing, or
inside your home folder or the episode folder, and checks that each player user can read it
(`sudo -n -u <user> /bin/test -r <root> -a -x <root>`). Practice runs are not checked.

Before each leg starts, and on every resume, the referee makes sure nothing from an earlier attempt still runs for
either seat: for each run_as player it runs `sudo -n -u <user> /usr/bin/pkill -KILL -u <user>` and then checks
with `pgrep -u <user>` (retrying briefly) that nothing is left; for a local player it kills the process group noted
in the leg's `logs/<SEAT>.pid`. If it cannot confirm this it refuses to start ("refused: ...", exit 1) and changes
nothing; find out what is still running before you resume.

The episode pauses itself if a player is down or a leg is stuck (it prints `PAUSED` and exits 2). Resume with (it
checks the entrants and the screenshot root again):

```
uv run python -m referee resume ~/smk-operator/tapes/ep<N> --screen
```

The series scoreboard, at any time:

```
uv run python -m referee series --tapes ~/smk-operator/tapes
```

### A rule breach found during an episode

1. Stop the episode (Ctrl-C). Void the episode: its folder in `~/smk-operator/tapes/ep<N>` stays as evidence, but
   does not count. Move it aside, for example to `~/smk-operator/void/ep<N>-1`.
2. Fix the problem in the owning side's workspace.
3. Repeat the rule check (step 6, or the diff check of step 8) for the changed player. If the rules or the referee
   changed, repeat the audit and sign-off (step 1) too.
4. Run the episode again from its start in a fresh `~/smk-operator/tapes/ep<N>`. Never resume the voided folder.

## 8. After each episode: replay, render, analyse, study, diff check (user says go)

Check that every leg replays exactly, render each leg to 1080p video, and chart it (for leg 1, then the same for
`ep<N>-leg2`):

```
uv run python -m replay verify ~/smk-operator/tapes/ep<N>/ep<N>-leg1
uv run python -m replay render ~/smk-operator/tapes/ep<N>/ep<N>-leg1 --out renders/ep<N>-leg1.mp4
uv run python -m analysis ~/smk-operator/tapes/ep<N>/ep<N>-leg1
uv run python -m analysis --episode ~/smk-operator/tapes/ep<N>
uv run python -m analysis --series ~/smk-operator/tapes
```

Then the study round. Run the check under "Where the operator's files live" first. Strip the sentences from the
episode's two legs into the shared training folder (it keeps every earlier leg), and copy the same tapes into both
workspaces:

```
uv run python -m referee strip-sentences ~/smk-operator/tapes/ep<N>/ep<N>-leg1 /Users/Shared/smk-training/ep<N>-leg1
uv run python -m referee strip-sentences ~/smk-operator/tapes/ep<N>/ep<N>-leg2 /Users/Shared/smk-training/ep<N>-leg2
chmod -R a+rX,go-w /Users/Shared/smk-training
for U in smkclaude smkchatgpt; do sudo -u $U -H bash -c 'mkdir -p ~/workspace/tapes/training && cp -R /Users/Shared/smk-training/. ~/workspace/tapes/training/'; done
```

Run the same commands as step 3 in both workspaces, at the same time, with this identical instruction in place of
`BRIEF.md`, given on stdin the same way:

```
Episode <N> is over. The tapes of every leg played so far in the series are in tapes/training/, with all sentences removed. Study them and improve your player for as long as you want, using the practice runner (RULES.md section 8); RULES.md section 7 still applies. Then say ready, how long you spent and how many practice legs you ran.
```

Note how long each took and how many practice legs each ran. Then the diff check: copy each player out, and the
other side's AI checks what changed since the last reviewed copy (`<LAST>` as in step 7):

```
mkdir -p ~/smk-operator/review/claude-after-ep<N> ~/smk-operator/review/chatgpt-after-ep<N>
sudo -u smkclaude -H tar -C /Users/smkclaude/workspace -cf - players/claude | tar -C ~/smk-operator/review/claude-after-ep<N> -xf -
sudo -u smkchatgpt -H tar -C /Users/smkchatgpt/workspace -cf - players/chatgpt | tar -C ~/smk-operator/review/chatgpt-after-ep<N> -xf -
diff -ruN -x logs -x __pycache__ ~/smk-operator/review/<LAST claude> ~/smk-operator/review/claude-after-ep<N> > ~/smk-operator/review/claude-after-ep<N>.diff
diff -ruN -x logs -x __pycache__ ~/smk-operator/review/<LAST chatgpt> ~/smk-operator/review/chatgpt-after-ep<N> > ~/smk-operator/review/chatgpt-after-ep<N>.diff
codex exec -m gpt-6.2-astra -c model_reasoning_effort="high" -s read-only -C ~/smk-operator/review \
  "claude-after-ep<N>.diff is the change to Claude's player since its last rule check; the whole player is in claude-after-ep<N>/players/claude. Check the change against section 7 of ~/repos/smk/rules/RULES.md, as in the first rule check. List every breach with file and line, or say there is none."
claude -p --model claude-opus-5-5 --tools "Read,Grep,Glob" --add-dir ~/smk-operator/review -- \
  "~/smk-operator/review/chatgpt-after-ep<N>.diff is the change to ChatGPT's player since its last rule check; the whole player is in ~/smk-operator/review/chatgpt-after-ep<N>/players/chatgpt. Check the change against section 7 of ~/repos/smk/rules/RULES.md, as in the first rule check. List every breach with file and line, or say there is none."
```

An empty diff needs no check. Fix any breach in the owning side's workspace, copy it out again and repeat the
check. The `after-ep<N>` copies are the `<LAST>` of episode N+1 (step 7).

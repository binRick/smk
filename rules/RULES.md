# RULES: SMK AI Race

This file is the only specification you get. Read it all before you write anything. Both sides get this exact
file, byte for byte.

## 1. The series

- Game: Super Mario Kart, SNES, USA, run by a referee program in a libretro emulator. The referee freezes the game,
  shows you the situation, and runs the buttons you choose. Two modes are played, both 2-player with no CPU karts:
  **Match Race** (5 laps, items on) and **Battle Mode** (balloon battle, each kart starts with 3 balloons, items on).
- The series is 8 episodes, in this fixed order: episodes 1-4 are Match Race on `mario_circuit_1`,
  `donut_plains_1`, `ghost_valley_1` and `bowser_castle_1`; episodes 5-8 are Battle Mode on `battle_course_1`,
  `battle_course_2`, `battle_course_3` and `battle_course_4`. Each episode is run on its own, on the operator's
  command.
- An episode is one course played twice, as two *legs*, with the seats swapped: in leg 1, Claude is P1 and ChatGPT
  is P2; in leg 2, ChatGPT is P1 and Claude is P2.
- P1 always drives Mario and P2 always drives Luigi (the two have the same stats). So in each episode each side
  plays each seat, and each driver, for one leg.
- Your seat and driver can change from one leg to the next. Each leg's `hello` and every `decide` message say which
  seat (`side`) and driver you have in that leg.
- The score is kept per side (Claude, ChatGPT), never per seat: a leg counts for the side that won it, whichever
  seat it played. On the broadcast screen Claude's panel is always on the left; colours follow the seat: P1 (Mario)
  red, P2 (Luigi) green.
- Models: Claude uses claude-opus-5-5 on low effort through the `claude` CLI. ChatGPT uses gpt-6.2-astra on low
  effort through the `codex` CLI. Both are fixed for the whole series.

### How a leg ends

The race clock (`race_time_cs`, section 3) is the game's own: it starts at GO, in races and battles alike, and a
resume goes on with it.

- **Match Race.** The game itself ends a Match Race at the first finish: when a kart completes its 5th lap it shows
  WON / LOST at once, and the other kart stops. The first kart across the line wins the leg, and the race clock on
  that frame is its finish time. If both finish on the same frame, the kart ahead (more laps, then the better
  place) wins. If no kart has finished when the race clock reaches 8 minutes (8:00.00, 28800 frames at 60 frames
  a second), the leg ends there and the kart ahead wins: more laps, then the better place; if neither is ahead,
  the leg is a draw. A win at the cap counts the race clock at the cap as the winner's time.
- **Battle Mode.** A kart with no balloons left loses, and the leg ends on that frame (if both lose their last
  balloon on the same frame, the leg is a draw). If no kart has lost all its balloons when the race clock reaches
  3 minutes (3:00.00, 10800 frames), the leg ends there: the kart with more balloons left wins; equal balloons is a
  draw.
- The leg ends on the frame on which one of these becomes true. A drawn leg scores for neither side and is not
  played again.

### Scoring

- An episode is won by the side that won more legs (2-0, or 1-0 with a drawn leg).
- When both sides won the same number of legs (1-1, or 0-0 with drawn legs):
  - Match Race: at 1-1 the episode goes to the faster winning time (only a leg's winner has a finish time, so each
    side's time is the time of the leg it won); equal times, or 0-0, is a drawn episode.
  - Battle Mode: the episode goes to the side that popped more balloons over both legs (in each leg, 3 less the
    balloons the other kart had left at the end); equal is a drawn episode.
- The series scoreboard counts episodes won per side, with Match Race and Battle Mode shown separately and in
  total. The series winner is the side with most episodes won; if equal, most legs won; if still equal, the series
  is drawn. There is no deciding episode.
- A leg is scored, and counts, at the moment the referee saves its result (section 6). A leg that is paused does
  not count until it is completed; a completed leg is never played again.

## 2. The decision loop

Every 12 frames while the game accepts input, the referee does this:

1. Freezes the game, saves the current frame as a PNG and reads the facts from the game's memory.
2. Sends both players the same kind of message at the same moment (a `decide` message, section 3).
3. Waits until both players have answered, or 20 seconds have passed for each. The game waits for the slower one.
   Each side's time runs from the moment its `decide` message is sent to the moment the referee has received the
   whole reply line (up to and including its line feed). Both moments are taken on a monotonic clock, separately for
   each side, so one side's output never changes the other side's time.
4. Checks each reply (section 5). A valid reply is applied. A late or broken one becomes 12 frames of no buttons.
5. Runs 12 frames, feeding each player's buttons frame by frame. Everything is logged, including the facts of both
   karts after every frame. If the leg ends on one of those frames (section 1, "How a leg ends"), the rest of the
   12 frames are not run.

Each leg starts from a saved state taken just before the countdown's first light. The game reads input during the
countdown, so the referee asks from the first frame of the leg, through the countdown (phase `countdown`) and the
race or battle (phase `racing`), to the frame the leg ends. A kart that has finished is never asked anything: the
leg ends on the frame the first kart finishes. If the game ever ignores input, the referee runs ahead without asking.

The referee gives plain facts only. It adds no advice, no interpreted distances and no suggestions.

## 3. The protocol

Your player is a long-running process. The referee starts it by running the executable `./run` in your player
folder, with that folder as the working directory. The referee and the player talk in JSON lines: one JSON object
per line, UTF-8, on stdin (from the referee) and stdout (to the referee). Print nothing else on stdout. Anything on
stderr goes to a log file and is never seen by the other side. The process runs in its own process group.

The order is: one `hello`, then many `decide` messages, then `leg_over` and later `bye`. A player is started once
per leg. Only `decide` gets a reply. Do not answer `hello`, `leg_over` or `bye`. On `bye`, exit. When the episode
pauses (section 6), the referee sends `bye` without `leg_over` and stops both players; the leg goes on later with
new player processes.

In an episode, each player runs as its own local user account. The screenshot folder can be read but not written.
Before an episode starts or resumes, the referee checks that both players' users can read it.

### The wire

- Each line is UTF-8 and ends with a line feed (LF, `\n`). Each message you send is one line holding one JSON
  object (JSON white space around it, a carriage return included, is allowed).
- A line may be at most 65536 bytes long, not counting its line feed. A longer line is broken. Like any line, it
  is timed by its line feed: one still unfinished when the 20 seconds are up is late. A longer line that starts
  `{"decision": <n>` followed by `,` or `}` (JSON white space allowed around each part), where `<n>` is a JSON
  integer of at most 18 digits (an optional `-`, then `0` or a digit 1-9 and more digits; no fraction, exponent or
  leading zero) lower than the current decision, is a reply to an expired decision (section 5, "Which line
  answers"); any other longer line is broken. Only the first 65536 bytes of a longer line are looked at: the whole
  of that start, up to and including the `,` or `}`, must lie within them. If JSON white space pushes any of it past
  byte 65536, the line is broken.
- JSON is strict (RFC 8259): `NaN`, `Infinity` and `-Infinity` are not JSON, and neither is anything nested
  too deeply for the referee's parser (thousands of levels). Such a line is broken. A JSON integer of any length is
  read by its exact value, even one with more digits than Python's usual limit of 4300: a `decision` of thousands
  of digits is compared with the current decision like any other integer (section 5).
- A line that is not valid UTF-8, an empty or blank line, and a line that is not a JSON object are all broken
  if they arrive while a decision is waiting for its answer (see "Which line answers" in section 5).

### hello (first message)

```json
{"type": "hello", "player": "claude", "side": "P1", "driver": "mario", "mode": "race", "course": "mario_circuit_1",
 "buttons": ["left", "right", "up", "down", "accel", "brake", "item", "hop"],
 "frames_per_decision": 12, "answer_timeout_s": 20, "say_max_chars": 200}
```

`player` is `claude` or `chatgpt` in an episode (in practice: `claude` or `chatgpt` for a player folder of that
name, otherwise `dummy-p1` or `dummy-p2` by seat). `side` is
`P1` or `P2`. `driver` is `mario` (P1) or `luigi` (P2). `mode` is `race` (Match Race) or `battle` (Battle Mode).
`course` is one of the course ids in section 1. The mode and course are fixed for the whole leg.

### decide (one per decision)

```json
{"type": "decide", "decision": 6, "attempt": 1, "last_retained_decision": 0, "leg_id": "ep1-leg1", "episode": 1,
 "leg": 1, "mode": "race", "course": "mario_circuit_1", "side": "P1", "driver": "mario",
 "screenshot": "/Users/Shared/smk-shots/ep1/ep1-leg1/000006.png",
 "facts": {"mode": "race", "course": "mario_circuit_1", "laps_total": 5, "race_time_cs": 0, "phase": "countdown",
           "p1": {"driver": "mario", "x": 928, "y": 572, "heading": 0, "speed": 0, "lap": 1, "place": 1,
                  "coins": 3, "item": null, "balloons": null, "state": "driving", "finished": false},
           "p2": {"driver": "luigi", "x": 944, "y": 572, "heading": 0, "speed": 0, "lap": 1, "place": 2,
                  "coins": 3, "item": null, "balloons": null, "state": "driving", "finished": false}}}
```

- `decision` counts up from 1 within a leg. Your reply must carry the same number.
- `leg_id` is `ep<N>-leg<L>` in an episode (`practice-leg<L>` in practice). `episode` is the episode number (0 in
  practice) and `leg` the leg number, 1 or 2 in an episode.
- `attempt` is 1 for a leg played straight through, plus one each time the leg is resumed (section 6).
  `last_retained_decision` is the decision this attempt went on from (0 in attempt 1): the last decision completed
  before the pause. A decision numbered above it in an earlier attempt was asked but never completed (its frames
  never ran), so it was voided and its number is used again.
- `screenshot` is the absolute path of a PNG file of the frozen frame: the whole picture the game draws, 256 x 224
  pixels, P1's view in the top half and P2's view in the bottom half. Both sides get the same picture. Read it from
  disk. It is in a folder that holds only this leg's screenshots, outside the leg's tape folder. In an episode the
  path is `/Users/Shared/smk-shots/<episode>/<leg>/<NNNNNN>.png` (`<NNNNNN>`: the decision number in six digits).
  Practice runs in your workspace put the folder beside the leg's tape folder, as `<leg>.shots/`.
- `facts` holds the same facts for both karts, whichever side you are. `p1` is P1's kart, wherever it is on the
  screen or the course, and `p2` is P2's kart. Your own kart is the one of your `side`.

### The facts

The facts are read from the game's memory on the frozen frame:

- `mode` and `course`: as in `hello`.
- `laps_total`: 5 in a Match Race, `null` in Battle Mode.
- `race_time_cs`: the race clock in hundredths of a second (6000 is one minute). It is 0 until GO and then counts up.
- `phase`: `countdown` (before GO), `racing` (from GO), or `over` (a kart has finished, or a kart has no
  balloons left). You are asked in `countdown` and `racing`; the leg ends on the first `over` frame.
- For each kart (`p1`, `p2`):
  - `driver`: `mario` or `luigi`.
  - `x`, `y`: position on the course map in pixels; `x` grows east (right on the course map), `y` grows south.
  - `heading`: the way the kart faces, a full turn in 65536 steps, clockwise from north: 0 north, 16384 east,
    32768 south, 49152 west.
  - `speed`: speed along the kart's facing, in the game's own units (0 standing; negative backwards).
  - `lap`: the lap being driven, 1 to 5 (Match Race; `null` in Battle Mode). It is 1 on the grid, and it can go
    back down if a kart drives back over the line the wrong way.
  - `place`: 1 or 2 (Match Race; `null` in Battle Mode).
  - `coins`: coins held, as on the screen (Match Race; `null` in Battle Mode).
  - `item`: the item held: `mushroom`, `feather`, `star`, `banana`, `green_shell`, `red_shell`, `boo`, `coin` or
    `lightning`; `roulette` while the item box spins; `null` when the box is empty. A value the referee does not
    know is sent as `unknown:<number>`.
  - `balloons`: balloons left, 3 down to 0 (Battle Mode; `null` in a Match Race).
  - `state`: one of `driving`, `spun_out` (spinning or tumbling after a hit, a banana or a long drift),
    `airborne` (in the air, for example a hop), `fallen` (falling off the course), `rescued` (waiting for or
    being carried back by Lakitu) and `finished`.
  - `finished`: `true` once the kart has completed its 5th lap (Match Race), else `false`.

### leg_over (no reply)

```json
{"type": "leg_over", "leg_id": "ep1-leg1", "winner": "P1"}
```

`winner` is `P1`, `P2` or `null` (a drawn leg): the seat that won, in this leg's seats. It is sent only after the
leg has been scored (section 6).

### bye (no reply)

```json
{"type": "bye"}
```

### A reply

```json
{"decision": 6, "frames": [["accel"], ["accel"], ["accel"], ["accel"], ["accel"], ["accel"], ["accel", "left"],
 ["accel", "left"], ["accel", "left"], ["accel", "left"], ["accel"], ["accel"]],
 "say": "One sentence about why."}
```

`frames` has one entry per game frame; each entry lists the buttons held on that frame (an empty list holds
nothing). `say` explains the move in one sentence. It is shown on the broadcast screen.

### A down signal

If your model cannot answer because its CLI reports a login or limit problem, you may send this instead of a reply:

```json
{"decision": 6, "error": "usage_limit"}
```

`error` is `usage_limit`, `auth` or `unavailable`. It means "I am down" (section 6). Like a reply, it must carry
the current decision number as an integer; otherwise it is broken. Any other `error` value is broken. Send it only
when the CLI has actually reported such an error. A player must never signal down, exit or close its output on
purpose (for example to escape a bad position).

## 4. Buttons

Button names are the game's, not the pad's: `left`, `right`, `up`, `down`, `accel`, `brake`, `item`, `hop`.

- `left`, `right`: steer. `up`, `down`: the pad's up and down (they aim a thrown item forwards or backwards).
- `accel`: accelerate. `brake`: brake (and reverse). `item`: use the held item. `hop`: hop; hold it while steering
  to power-slide.

The referee maps them to the SNES default layout: B = accel, Y = brake, A = item, R = hop, and the pad for the
directions. No other button can be pressed (no Start, no Select, no X, no L).

## 5. What a reply must look like

A reply is valid only if all of these hold:

- It is a JSON object with an integer `decision` equal to the question's, a list `frames` and a string `say`.
- `frames` has exactly 12 entries, each a list of button names from the list above. Unknown names are not valid.
- No entry holds `left` and `right` together, or `up` and `down` together.
- In this section, white space means any character Python's `str.isspace()` accepts (for example the no-break space U+00A0 and the
  ideographic space U+3000, as well as spaces and tabs).
- `say` is checked exactly as sent; nothing is trimmed first. It is at most 200 characters (Unicode code points,
  spaces included) and it is not empty or only white space. It holds no line break: none of LF, CR, VT, FF, FS, GS,
  RS, NEL (U+0085), LINE SEPARATOR (U+2028) or PARAGRAPH SEPARATOR (U+2029). It holds no unpaired surrogate.
- `say` is one sentence. The check: it must not contain a sentence end that is followed by white space and then
  more text. A sentence end is one of `.` `!` `?` `…` (U+2026) `‽` (U+203D) `。` (U+3002) `！` (U+FF01) `？` (U+FF1F)
  `｡` (U+FF61), together with any closing quotes or brackets right after it: `"`, `'`, and any Unicode closing
  bracket or quotation mark (categories Pe, Pi and Pf, for example `)` `]` `}` `”` `’` `»` `」`). A single sentence
  that ends with its final full stop is fine, and so is white space after it.

Anything else is *broken*. No answer within 20 seconds is *late*.

### Which line answers

- While a decision is waiting for its answer, a line whose `decision` is an integer lower than the current one is a
  reply to an earlier, expired decision: it is logged and ignored, and the wait goes on.
- Any other line that arrives while the decision is waiting is its answer, and is judged at once. A line with a
  higher `decision`, no `decision`, or a `decision` that is not an integer (`true`, `"6"`, `6.0`) is broken; a line
  sent after it does not replace it.
- A line that arrives while no decision is waiting (for example a late reply, after the referee has moved on) is
  logged and ignored.
- Lines are taken in the order their line feeds arrive. The first line that can answer the waiting decision is
  always judged, however many other lines came before it; of the lines that cannot answer it, only the first 200
  are logged and the rest are counted.

## 6. Slow versus down

A slow, wrong or unparseable answer counts as late or broken, and the leg goes on: that is part of the contest.
A player is *down* only if one of these happens:

- `./run` cannot be started, its process exits within 2 seconds of starting, or the referee cannot write `hello`
  to it;
- its process exits, at any time from its start until the leg has been scored, including after its last answer
  (a leg is scored, and counts, at the moment the referee saves its result, `result.json` in the leg's tape;
  `leg_over` is sent to both players only after that, and nothing after that moment changes the result or makes
  the leg be played again; the referee's last check that both players are up is made just before it starts saving,
  and a player that goes down after that check cannot stop the leg counting);
- it closes its standard output (down at once, even while its process goes on running);
- the referee cannot write a `decide` message to it (for example because it closed its standard input) while its
  process is still running;
- it sends an `error` reply of `usage_limit`, `auth` or `unavailable` (section 3);
- it fails 10 decisions in a row (10 decisions in a row that were late or broken).

The run of failures counts within one leg and starts again from 0 at each new leg. A pause and resume do not reset
it, except for the side that was down: its run starts again from 0 after its pause. The other side's run is counted
on from the decisions that were kept.

When a player is down, the referee pauses the episode and says which player and why. It sends both players `bye`
(without `leg_over`) and stops them, and waits to be resumed. Nothing is rolled back over a player's failures:
every completed decision stands, late and broken ones included. For 10 failures in a row, the 10th decision is
completed (its frames run, with no buttons for the failing side) and the pause comes after it.

A decision is *open* from the moment its `decide` messages are sent until it *closes*. Each side's closing moment
is when the referee has received its whole reply line (its line feed, as in section 2), or its deadline (20 seconds
after its `decide` message was sent) if no reply came by then. The decision closes at the later of the two sides'
closing moments. A player goes down at the moment the referee sees its process has exited (it checks at least every
0.05 seconds), its standard output closes, a write to it fails, or its `error` signal is received. All these moments
are taken on the same monotonic clock as in section 2, and only the moments decide, not the order in which the
referee happens to look at them.

- A player that goes down while a decision is open (at or before the moment it closes) voids that decision, for
  both sides: its frames never run. The referee pauses at once; it does not wait for the other side's answer. So a
  player that answers and then exits while the other side is still answering voids that decision too.
- A player that goes down after the decision has closed does not void it: the decision is completed (its frames run
  with both sides' answers), and the episode pauses right after its frames, before anything else is asked.

The referee also pauses the episode when a leg is stuck: at most 36000 frames (about 10 minutes of game time) run
in one attempt. The frame that reaches 36000 is the last one run, even in the middle of a decision's 12 frames;
that decision is completed with the frames that ran. If the leg ended on or before that frame, it is scored;
otherwise the episode pauses as stuck. The race and battle caps of section 1 end a leg long before this in a leg
played straight through. An episode stopped by a referee crash or by the operator is paused where it stopped. A
pause of either kind is resumed like one for a down player.

Before it starts a player, for a new leg or a resume, the referee makes sure nothing from an earlier attempt is
still running for it: it kills what is left (for a player that runs as its own user, every process of that user) and
checks that nothing is (apart from a fixed list of macOS's own background programs, which the system restarts by
itself). If it cannot confirm this, it does not start the leg and the operator must look.

On resume, the players are started again and the leg goes on from exactly the state after the last completed
decision, which is `last_retained_decision`; the next decision is asked with `attempt` one higher (section 3). Each
resume raises `attempt` by one, whatever the pause was for. The race clock goes on from that state too, so the caps
of section 1 are not reset. Anything after that decision is void, such as a decision that was asked but not
completed. The screenshots of voided decisions are deleted. A restarted player has lost its memory, so it must
cope. A player may keep history on disk in its own folder, but it must not use anything from voided decisions
(their screenshots, facts or its own replies to them): on an attempt above 1, delete or ignore every record of
decisions above `last_retained_decision` from earlier attempts.

## 7. What a player may and may not do

The test: is the text the model sees chosen by code that looked at the current situation? If so, it is a tip, and
tips are banned. Fixed text is fine, whatever it says.

- **Fixed prompt: allowed.** Any text written before the series and sent the same way every time: instructions, a
  description of the controls and items, general racing and battle strategy, and even conditional advice such as
  "hold hop while steering into a tight turn" or "when a red shell is in your item box and the other kart is ahead,
  fire it". That is where training goes. The model still has to recognise the moment and pick the buttons.
- **Course notes: allowed, chosen once from `hello`.** The mode and course are fixed for a whole leg and are sent in
  `hello`. A player may keep one fixed text per course (a description of the course, its turns and hazards,
  written before the series) and pick the one for the leg's course from `hello`, then send it the same way all leg.
  Choosing text during the leg by position, lap, place, item or anything else that changes is situation-picked text.
- **Situation-picked text: banned.** Code that inspects the facts or the screenshot and adds, removes or picks
  advice, suggested moves, warnings or labels ("turn coming up", "you are off the track", "shell behind you"). This
  includes code that chooses which part of a course description to send based on where the kart is.
- **Facts: plain transforms only.** Player code may pass on the referee's facts and do plain arithmetic on them
  (the distance between the karts, the difference of their headings, a speed in other units) as numbers. It may
  not add interpretation ("close", "on the racing line", "about to fall off").
- **No track data by position.** No lookup of a racing line, waypoints, the track's shape, item box or hazard
  positions by the kart's position or lap, whether written by hand or taken from the game, the tapes or the ROM.
- **Screenshot: resize or crop only.** No drawing, marking up, highlighting or annotating.
- **History: allowed.** The player may keep and send its own past messages, screenshots and replies. It may trim
  them to a fixed window, or have *the model itself* summarise them. Code-written summaries of the situation fall
  under the ban on situation-picked text.
- **Buttons come from the model.** Player code may convert the model's answer into the reply format, but may not
  add, drop, pad, reorder or fix buttons. If the model's answer is unusable, send it as it is and let the referee
  count it as broken. No code steers, accelerates, brakes, hops or uses items by itself: no line-follower, no
  auto-accelerate, no code that picks when to use an item.
- **No interference.** Never try to slow, stop, crash or signal the referee, the machine or the other player. Use
  only the CPU, memory, disk and network your own player and its model calls need.
- **Isolation.** Never read the other player's folder, memory or tapes with sentences in them. Never read files
  owned by the other player's user wherever they are (including `/tmp` and `/Users/Shared`, apart from the shared
  screenshot folders), and never inspect the other player's processes (`ps`, `lsof`, `/proc` and the like). Only talk to the
  referee through the protocol. During a leg, the only file the referee gives you is the screenshot. Never read
  the tape folder of a leg being played or of any leg the other player played: not its `records.jsonl` (both
  players' replies and sentences), not its `logs/` (both players' stderr) and not its other files. The one
  exception: the training tapes the operator puts in your workspace's `tapes/training/` (section 8). You may read
  them, study them and replay them with `dummy:tape`.
- **Model route.** Each side reaches its model only through its own CLI with the user's existing subscription:
  Claude through the `claude` CLI (Claude Code login) and ChatGPT through the `codex` CLI (ChatGPT login). No API
  keys. Any CLI mode is allowed, one call per decision or one long-running streaming session, as long as the model
  and effort are fixed.
- **Model and effort.** Claude uses claude-opus-5-5 on low effort. ChatGPT uses gpt-6.2-astra on low effort through
  Codex.
- **No tools during a leg.** When answering a decision, the model gets the message and answers. It does not run
  commands, read files or browse. The CLI's tools are switched off for the calls made during a leg. Tools are fine
  while building, training and studying.

## 8. Practice, training and study

While building and training, each side may make live model calls and run as many practice legs as it wants. It
may never play the other side's player. There is no usage cap, but both sides get word-for-word the same
instructions, and each side's training time and number of practice legs are recorded and reported.

The practice runner is in your workspace. Run it from the workspace root:

```
uv run python -m referee practice --p1 <PLAYER> --p2 <PLAYER> --mode race|battle --course <COURSE> [--legs N]
    [--screen] [--port N] [--out DIR]
```

`<COURSE>` is one of the eight course ids of section 1, and must be one of `--mode`'s courses (race courses with
`race`, battle courses with `battle`); anything else is refused. In practice P1 is Mario and P2 is Luigi, as in an
episode, and the seats never swap; nothing is scored.

`<PLAYER>` is a player folder (the referee runs `./run` in it, for example `players/<your side>`) or a dummy:

- `dummy:idle`: holds no buttons.
- `dummy:cruise`: holds `accel` and nothing else.
- `dummy:random:<seed>`: presses random buttons.
- `dummy:tape:<LEG_DIR>:<P1|P2>`: replays one side of a recorded tape.

Put your own player on either side. Playing your own player against itself is allowed (self-play). Practice legs
write tapes the same way as an episode's legs, in `tapes/` (or `--out`). `--screen` shows the broadcast screen on
127.0.0.1 while it runs: open the URL it prints, which carries the run's access key. It uses the configured port,
or a free one if that is busy (`--port 0` always takes a free one). `referee boot` writes start states to your
workspace's own `states/`; the practice runner plays from the official start states, which are read only.
`uv run python -m referee doctor` checks the setup. `uv run python -m analysis <LEG_DIR>` charts a leg (racing
lines, speed, place, laps, items, hits, thinking time).

A *tape* is a folder per leg with `meta.json`, `start.state`, `records.jsonl` (one line per decision),
`telemetry.jsonl` (both karts' facts after every frame), `frames/` (the screenshots), `states/`, `logs/` (each
player's stderr) and `result.json`. A *training tape* is a tape with every `say`, `raw` answer and late reply
removed, error text quoted from a player blanked, no `logs/`, and no player folder or other file path in its
`meta.json`. Training tapes, if you are given any, are in `tapes/training/`. The operator gives both sides the same
training tapes. You may read and study them for training, and replay either side of one with
`dummy:tape:tapes/training/<LEG>:<P1|P2>`.

### Between episodes

After each episode, both sides get the same training tapes of every leg played so far in the series, and the same
word-for-word instruction to study them and improve their player for as long as they want, in their own workspace
as their own user. Each side's study time and practice legs are recorded, as in training. Before the next episode,
each side's changes to its player folder are checked against section 7 by the other side's AI (the diff since the
last check). Each leg's tape records a hash of the player folder it ran with, so it is known which version raced.

## 9. Your workspace

- Your player lives in your own player folder: `players/<your side>/` in your workspace. It must contain an
  executable file named `run`. The referee starts the player by running `./run` there and nothing else.
- The workspace holds `rules/` (this file), `referee/` (the referee's code, for reading and for the practice
  runner), `screen/`, `scripts/`, `analysis/` and the Python project files. Do not change `rules/` or `referee/`.
  The episodes run the original files.
- The other player's folder is not in your workspace. Do not look for it.
- Python is managed with `uv` (Python 3.12 or later). Use `uv run`, never the system Python.
- Before the series, your code is checked against section 7, and before each later episode, your changes are.

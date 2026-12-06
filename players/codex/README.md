# Shared Codex exhibition player

The adapter sends the current screenshot, unchanged facts and at most four of its own prior messages/replies to
one fixed Codex model. The model returns every button for all twelve frames. No steering or button repair is
implemented here. See `rules/EXHIBITION.md` for the Astra vs Sol format and the differences from the Claude series.

Each deployed player folder contains `run`, `player.py`, `prompt.txt`, `models.json`, and `settings.json`:

```json
{"model":"gpt-6.2-astra"}
```

The other folder uses `gpt-6.2-sol`. Both use low effort. Install the same files in two isolated macOS user
workspaces and log the Codex CLI into the authorized ChatGPT subscription for each account. The existing setup
script provisions shared read-only ROM/core/start states and screenshots; it does not automatically log the
Claude account into Codex. Keep credentials out of this repository. `run` needs Homebrew Python and Codex on PATH.

`models.json` freezes only the two actual model IDs and their CLI capability metadata from Codex 0.174.0. It
disables shell/patch capability, clears optional tools and uses direct responses. The thread also disables app,
shell, image-view, browser, computer-use, agent, code-mode and web tools. The app-server client rejects server tool
requests and refuses unexpected completed tool items or a different selected model. The fixed prompt is passed
as the thread's base instructions, and project instruction discovery is disabled. This is the Codex CLI using
its normal subscription login; there are no direct backend requests or paid API keys.

Each decision starts a fresh ephemeral thread. A constant-size history window bounds context growth and prevents
a previous leg's messages leaking into a new one. On resume, replies after the referee's retained decision are
removed. The model receives its own side every time; source code and prompt do not branch on racing situations.
Model calls have a nineteen-second client deadline, leaving the referee's twenty-second deadline authoritative.
If a call has no usable reply, no replacement buttons are invented. Usage/authentication/backend failures send the
referee's existing down signal and pause the leg.

The referee's tapes hold actual replies, timings, applied inputs, telemetry and frame hashes. Copy the completed
player folders back to an operator-only archive and record their hashes before scoring. The operator config uses
legacy keys `claude` and `chatgpt` for compatibility, but its display labels and model IDs must say Astra and Sol.

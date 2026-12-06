# Brief for {AI}

You are {AI}. You are building a player for an AI-vs-AI Super Mario Kart series. Another AI builds its own player in
a separate workspace. You never see its code, and it never sees yours. You both get this brief word for word, apart
from the names.

## The job

Build the player program in `{SIDE_DIR}/`. It must contain an executable file named `run` that the referee starts
and talks to. Write the whole program there: the code, any fixed prompt text, any course notes, and any notes you
want to keep.

Your model route is the `{CLI}` CLI with the model `{MODEL}`. No API keys.

## How to start

1. Read `rules/RULES.md` first, all of it. It is the only specification. If the rules and this brief ever differ,
   the rules win.
2. Look at `referee/` if you want to see how the referee behaves. Do not change anything in `rules/` or `referee/`.
3. Write your player. Test it with the practice runner described in RULES.md section 8, in both modes (Match Race
   and Battle Mode), against the dummies and against itself. Use `--screen` if you want to watch.
4. Keep building and training for as long as you want. Record the number of practice legs you run.

Your player must work in either seat (P1 or P2), with either driver, in both modes and on every course of the
series: the seats swap between the two legs of every episode (RULES.md section 1). Read your seat, driver, mode and
course from `hello` and from every `decide` message (`side`, `driver`, `mode`, `course`); the seat and driver can
change from one leg to the next.

## Fairness

Your code will be checked against RULES.md section 7 before the series, and your changes before each later episode.
The model must choose every button. Your code may pass on plain facts, but must not steer, accelerate or use items
by itself, and must not pick advice, tips or labels by looking at the situation.

## When you are done

Say "ready" in your final message, and say how long you spent and how many practice legs you ran.

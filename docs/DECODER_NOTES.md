# Feather status correction — facts version 2

## What was observed

In the December 6 Astra–Sol battle exhibition, Luigi's reported state changed to
`spun_out` on the same frame as a feather use in both legs. The status persisted
well beyond the jump. Recorded replies included waiting for the spin to settle.
This is evidence of the information supplied to the players, not proof of what
caused either model to win or lose.

A controlled, opponent-idle reproduction isolates the error: collect a feather,
stop, hold left for three frames, then press left + item. During the jump the
status byte at `0x10E3` is `0xA0`; after landing it is `0x20`, with motion zero
and all three balloons intact. The corresponding right-turn trial uses `0x80`
and returns to zero. The old decoder treated every nonzero low-seven-bit value
as a hit, so the persistent `0x20` flag became a false spinout.

Both recorded Luigi cases were also reconstructed from the retained inputs,
checking frame hashes up to the feather and through the following 241 frames.
Removing only the item press in a separate fixed-input lab branch removes that
persistent flag. These branches are demonstrations, not newly played AI matches:
all subsequent inputs are reused, and the models do not react to the new state.

## The correction

The public [Super Mario Kart disassembly](https://github.com/Yoshifanatic1/Super-Mario-Kart-Disassembly/blob/f5c5c21f263172f20936893fa339ae0819094954/SMK/Routine_Macros_SMK.asm#L7325)
selects `0x8000` or `0xA000` in the kart status word for feather rotation. Its
rotation routine tests that direction bit separately. In the high byte, bit 7
is airborne and bit 5 is the rotation direction; neither alone is damage.

Facts version 2 excludes both bits from the hit test (`0x5F`). Other damage bits,
skid spinouts, falls, rescues, and balloon counting keep their existing behavior.
The regression checks both steering directions against the real ROM and also
checks that damage combined with those flags still reports a spinout.

## Historical tapes stay historical

New tape metadata records `facts_version: 2`. Tapes without that field are version
1. Replay and resume use the tape's version, preserving the observations the
models actually received. Unknown versions are refused. Old records, inputs,
results, and published footage are not silently rewritten.

All four original scored tapes still pass frame, RAM-telemetry and saved-state
verification after this change. Their recorded scores remain the original
exhibition results; a new run with corrected facts is a separate experiment.

## Reproduce the regression

Bring the configured ROM and pinned core, then run:

```sh
uv run pytest -q tests/test_buttons_rom.py -k feather_turn
uv run pytest -q tests/test_facts.py
```

Operator research captures and fixed-input branches remain outside the repository.
No ROM or save-state data is distributed here.

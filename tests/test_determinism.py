"""The determinism gate: the same inputs must give the same frames and RAM, from power-on and across a state restore."""
import pytest

pytestmark = pytest.mark.rom

FRAMES = 3000


def script(n: int) -> list[tuple[str, ...]]:
    """START presses on the menus, then accel with left/right alternating every 30 frames."""
    out: list[tuple[str, ...]] = []
    for f in range(n):
        if f < 1200:
            out.append(("start",) if f % 60 < 5 else ())
        else:
            out.append(("accel", "left" if (f // 30) % 2 == 0 else "right"))
    return out


def run(emu, frames: list[tuple[str, ...]]) -> list[str]:
    from referee.buttons import JOYPAD_START, to_mask

    hashes = []
    for held in frames:
        mask = (1 << JOYPAD_START) if "start" in held else to_mask(held)
        hashes.append(emu.step_raw(mask, 0))
    return hashes


def test_power_on_runs_identically(emu):
    emu.power_on()
    a = run(emu, script(FRAMES))
    emu.power_on()
    b = run(emu, script(FRAMES))
    assert a == b and len(set(a)) > 50


def test_state_roundtrip_mid_run(emu):
    emu.power_on()
    sc = script(FRAMES)
    run(emu, sc[:1500])
    s = emu.save_state()
    a = run(emu, sc[1500:])
    ram_a = emu.ram()
    emu.load_state(s)
    b = run(emu, sc[1500:])
    assert a == b and emu.ram() == ram_a

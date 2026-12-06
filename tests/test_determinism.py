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


def test_cold_boots_in_two_processes_agree(cfg):
    """Cores are process-global, so two fresh emulators means two fresh processes."""
    import json
    import subprocess
    import sys

    code = (
        "import json; from tests.test_determinism import script, run, FRAMES\n"
        "from referee.config import load_config; from referee.emulator import Emulator\n"
        "e = Emulator(load_config()); print(json.dumps(run(e, script(FRAMES))))\n")
    outs = []
    for _ in range(2):
        r = subprocess.run([sys.executable, "-c", code], cwd=cfg.root, capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr
        outs.append(json.loads(r.stdout.strip().splitlines()[-1]))
    assert outs[0] == outs[1] and len(set(outs[0])) > 50


def test_race_start_state_runs_identically(emu, start_state):
    """600 frames of accel and steering from the Mario Circuit 1 start state, twice: the same frames, and the kart
    really drives."""
    from referee.facts import read_facts

    s = start_state("mario_circuit_1")
    frames = [("accel", "left" if (f // 40) % 2 == 0 else "right") for f in range(600)]
    runs = []
    for _ in range(2):
        emu.load_state(s)
        runs.append(run(emu, frames))
    f = read_facts(emu.ram(), "race", "mario_circuit_1")
    emu.load_state(s)
    start = read_facts(emu.ram(), "race", "mario_circuit_1")
    assert runs[0] == runs[1] and len(set(runs[0])) > 50
    assert (f.p1.x, f.p1.y) != (start.p1.x, start.p1.y) and f.p1.speed > 0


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

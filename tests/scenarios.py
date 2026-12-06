"""Scripted scenarios for ROM tests: input scripts and helpers that run them from a start state."""
from referee.devtools import parse_script, run_script
from referee.facts import Phase, read_facts


def at(emu, state: bytes, script: str) -> bytes:
    """Load the state, run the script and return work RAM."""
    emu.load_state(state)
    run_script(emu, parse_script(script))
    return emu.ram()


def phase_trace(emu, state: bytes, mode: str, course: str, script: str) -> list[Phase]:
    """Load the state, run the script and return the phase after each frame."""
    emu.load_state(state)
    phases: list[Phase] = []
    run_script(emu, parse_script(script), lambda _n: phases.append(read_facts(emu.ram(), mode, course).phase))
    return phases

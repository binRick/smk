"""Game button names and their joypad masks (Task 2 adds strict JSON and reply validation)."""
from collections.abc import Iterable

# libretro joypad ids. SNES mapping: accel = B, brake = Y, item = A, hop = R.
JOYPAD_B, JOYPAD_Y, JOYPAD_SELECT, JOYPAD_START = 0, 1, 2, 3
JOYPAD_UP, JOYPAD_DOWN, JOYPAD_LEFT, JOYPAD_RIGHT = 4, 5, 6, 7
JOYPAD_A, JOYPAD_X, JOYPAD_L, JOYPAD_R = 8, 9, 10, 11

GAME_BUTTONS = ("left", "right", "up", "down", "accel", "brake", "item", "hop")

BUTTON_BITS = {
    "left": 1 << JOYPAD_LEFT, "right": 1 << JOYPAD_RIGHT, "up": 1 << JOYPAD_UP, "down": 1 << JOYPAD_DOWN,
    "accel": 1 << JOYPAD_B, "brake": 1 << JOYPAD_Y, "item": 1 << JOYPAD_A, "hop": 1 << JOYPAD_R,
}


def to_mask(buttons: Iterable[str]) -> int:
    mask = 0
    for b in buttons:
        if b not in BUTTON_BITS:
            raise ValueError(f"unknown button {b!r}")
        mask |= BUTTON_BITS[b]
    return mask

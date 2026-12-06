"""Messages the referee sends to a player process (one JSON object per line)."""
from pathlib import Path

from referee.buttons import GAME_BUTTONS
from referee.config import Config
from referee.facts import Facts


def hello(player: str, side: str, driver: str, mode: str, course: str, cfg: Config) -> dict:
    return {
        "type": "hello",
        "player": player,
        "side": side,
        "driver": driver,
        "mode": mode,
        "course": course,
        "buttons": list(GAME_BUTTONS),
        "frames_per_decision": cfg.frames_per_decision,
        "answer_timeout_s": cfg.answer_timeout_s,
        "say_max_chars": cfg.say_max_chars,
    }


def decide(decision: int, leg_id: str, episode_no: int, leg_no: int, side: str, driver: str, screenshot: Path,
           facts: Facts, *, attempt: int = 1, last_retained_decision: int = 0) -> dict:
    """attempt: 1, plus one for each resume of this leg. last_retained_decision: the decision the attempt went on
    from; decisions numbered above it in earlier attempts were asked but never completed, and are void.
    mode and course come from the facts."""
    return {
        "type": "decide",
        "decision": decision,
        "attempt": attempt,
        "last_retained_decision": last_retained_decision,
        "leg_id": leg_id,
        "episode": episode_no,
        "leg": leg_no,
        "mode": facts.mode,
        "course": facts.course,
        "side": side,
        "driver": driver,
        "screenshot": str(Path(screenshot).absolute()),
        "facts": facts.to_json(),
    }


def leg_over(leg_id: str, winner: str | None) -> dict:
    return {"type": "leg_over", "leg_id": leg_id, "winner": winner}


def bye() -> dict:
    return {"type": "bye"}

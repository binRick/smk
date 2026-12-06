"""The exhibition bridge must never repair buttons, execute tools, or change models."""

import importlib.util
import json
import queue
from collections import deque
from pathlib import Path
from unittest.mock import Mock

import pytest

PATH = Path(__file__).resolve().parents[1] / "players/codex/player.py"
spec = importlib.util.spec_from_file_location("codex_player", PATH)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def client(events):
    c = p.Codex.__new__(p.Codex)
    c.model = "gpt-6.2-sol"
    c.prompt = "fixed"
    c.cwd = Path("/tmp/player")
    c.serial = 0
    c.early = []
    c.events = queue.Queue()
    for e in events:
        c.events.put(e)
    c.send = Mock()
    return c


def message():
    return {
        "decision": 7,
        "screenshot": "/tmp/shot.png",
        "side": "P2",
        "facts": {"speed": 123},
    }


def test_forbidden_server_request_is_rejected_not_executed():
    c = client([{"id": 90, "method": "item/tool/call", "params": {"name": "anything"}}])
    with pytest.raises(p.RpcError, match="Forbidden"):
        c.event(1)
    assert c.send.call_args.args[0]["error"]["code"] == -32601


def test_reply_and_own_history_are_passed_without_fixing_or_cross_player_data():
    raw = '{"decision":7,"frames":[["accel","left"]],"say":"model output"}'  # invalid length stays invalid
    c = client(
        [
            {
                "method": "item/completed",
                "params": {
                    "threadId": "t",
                    "item": {"type": "agentMessage", "text": raw},
                },
            },
            {
                "method": "turn/completed",
                "params": {"threadId": "t", "turn": {"status": "completed"}},
            },
        ]
    )
    c.request = Mock(
        side_effect=[{"thread": {"id": "t"}, "model": c.model}, {"turn": {"id": "u"}}]
    )
    history = deque([{"reply": {"frames": [[]]}}])
    assert c.decide(message(), history) == raw
    calls = c.request.call_args_list
    assert calls[0].args[1]["allowProviderModelFallback"] is False
    inp = calls[1].args[1]["input"]
    text = json.loads(inp[0]["text"])
    assert text["recent_own_decisions"] == list(history)
    assert text["current"] == {k: v for k, v in message().items() if k != "screenshot"}
    assert inp[1] == {"type": "localImage", "path": "/tmp/shot.png"}


def test_model_fallback_is_a_failure():
    c = client([])
    c.request = Mock(return_value={"thread": {"id": "t"}, "model": "other"})
    with pytest.raises(p.RpcError, match="fallback"):
        c.decide(message(), [])


def test_tool_execution_item_invalidates_decision():
    c = client(
        [
            {
                "method": "item/completed",
                "params": {"threadId": "t", "item": {"type": "commandExecution"}},
            }
        ]
    )
    c.request = Mock(
        side_effect=[{"thread": {"id": "t"}, "model": c.model}, {"turn": {"id": "u"}}]
    )
    with pytest.raises(p.RpcError, match="Forbidden tool"):
        c.decide(message(), [])


def test_frozen_model_catalog_disables_execution_capabilities():
    catalog = json.loads((PATH.parent / "models.json").read_text())
    assert {m["slug"] for m in catalog["models"]} == {"gpt-6.2-astra", "gpt-6.2-sol"}
    for m in catalog["models"]:
        assert m["shell_type"] == "disabled" and m["apply_patch_tool_type"] is None
        assert (
            m["experimental_supported_tools"] == []
            and m["supports_search_tool"] is False
        )

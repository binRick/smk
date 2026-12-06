#!/usr/bin/env python3
"""Neutral, tool-free Codex transport. All driving decisions are the model's."""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

BUTTONS = ["left", "right", "up", "down", "accel", "brake", "item", "hop"]
FEATURES = {
    k: False
    for k in (
        "apps",
        "shell_tool",
        "view_image",
        "image_generation",
        "web_search_request",
        "web_search_cached",
        "browser_use",
        "computer_use",
        "multi_agent",
        "multi_agent_v2",
        "code_mode",
        "code_mode_host",
        "memories",
        "shell_snapshot",
    )
}
CONFIG = {
    "features": FEATURES,
    "web_search": "disabled",
    "model_reasoning_effort": "low",
    "project_doc_max_bytes": 0,
}


def response_schema(decision: int) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["decision", "frames", "say"],
        "properties": {
            "decision": {"type": "integer", "enum": [decision]},
            "frames": {
                "type": "array",
                "minItems": 12,
                "maxItems": 12,
                "items": {
                    "type": "array",
                    "items": {"type": "string", "enum": BUTTONS},
                },
            },
            "say": {"type": "string", "maxLength": 200},
        },
    }


class RpcError(RuntimeError):
    pass


class Codex:
    def __init__(self, model: str, prompt: str, cwd: Path):
        self.model, self.prompt, self.cwd = model, prompt, cwd
        args = ["codex", "app-server"]
        for key, value in CONFIG.items():
            args += (
                ["-c", key + "=" + json.dumps(value, separators=(",", ":"))]
                if key not in ("features", "tools")
                else []
            )
        # TOML inline tables differ from JSON objects; pass their leaf settings explicitly.
        args += ["-c", "model_catalog_json=" + json.dumps(str(cwd / "models.json"))]
        for k in FEATURES:
            args += ["-c", f"features.{k}=false"]
        self.proc = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=sys.stderr,
            text=True,
            bufsize=1,
        )
        self.events = queue.Queue()
        self.serial = 0
        self.early = []
        threading.Thread(target=self._read, daemon=True).start()
        self.request(
            "initialize",
            {
                "clientInfo": {"name": "smk_exhibition", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            },
            15,
        )
        self.send({"method": "initialized", "params": {}})

    def _read(self):
        try:
            for line in self.proc.stdout:
                try:
                    self.events.put(json.loads(line))
                except ValueError:
                    print("non-JSON Codex output", file=sys.stderr, flush=True)
        finally:
            self.events.put(None)

    def send(self, obj):
        self.proc.stdin.write(json.dumps(obj, separators=(",", ":")) + "\n")
        self.proc.stdin.flush()

    def event(self, timeout):
        try:
            e = self.events.get(timeout=max(0.001, timeout))
        except queue.Empty:
            raise TimeoutError("Codex response deadline")
        if e is None:
            raise RpcError("Codex app-server exited")
        # No tool or approval request may execute through this client.
        if "method" in e and "id" in e:
            self.send(
                {
                    "id": e["id"],
                    "error": {
                        "code": -32601,
                        "message": "Tools and approvals are disabled for SMK players",
                    },
                }
            )
            raise RpcError("Forbidden server request: " + e["method"])
        return e

    def request(self, method, params, timeout=15):
        self.serial += 1
        i = self.serial
        self.send({"id": i, "method": method, "params": params})
        end = time.monotonic() + timeout
        while True:
            e = self.event(end - time.monotonic())
            if e.get("id") == i:
                if "error" in e:
                    raise RpcError(json.dumps(e["error"]))
                return e.get("result")
            self.early.append(e)

    def decide(self, message, history, timeout=19):
        began = time.monotonic()
        self.early = []
        started = self.request(
            "thread/start",
            {
                "model": self.model,
                "allowProviderModelFallback": False,
                "cwd": str(self.cwd),
                "ephemeral": True,
                "baseInstructions": self.prompt,
                "developerInstructions": "Output only the requested controller JSON. No tools.",
                "approvalPolicy": "never",
                "sandbox": "read-only",
                "dynamicTools": [],
                "config": CONFIG,
            },
            timeout,
        )
        if started.get("model") != self.model:
            raise RpcError("Model fallback refused: " + str(started.get("model")))
        thread = started["thread"]["id"]
        public = {k: v for k, v in message.items() if k != "screenshot"}
        text = json.dumps(
            {"recent_own_decisions": list(history), "current": public},
            separators=(",", ":"),
        )
        turn = self.request(
            "turn/start",
            {
                "threadId": thread,
                "model": self.model,
                "effort": "low",
                "input": [
                    {"type": "text", "text": text},
                    {"type": "localImage", "path": message["screenshot"]},
                ],
                "outputSchema": response_schema(message["decision"]),
            },
            max(0.1, timeout - (time.monotonic() - began)),
        )["turn"]["id"]
        pieces = []
        full = None
        pending = self.early
        self.early = []
        try:
            while True:
                e = (
                    pending.pop(0)
                    if pending
                    else self.event(timeout - (time.monotonic() - began))
                )
                method = e.get("method")
                p = e.get("params", {})
                if p.get("threadId") not in (None, thread):
                    continue
                if method == "item/agentMessage/delta":
                    pieces.append(p["delta"])
                if method == "item/completed":
                    item = p.get("item", {})
                    if item.get("type") == "agentMessage":
                        full = item.get("text", "")
                    elif item.get("type") not in (
                        "reasoning",
                        "userMessage",
                        "contextCompaction",
                    ):
                        raise RpcError("Forbidden tool item: " + item["type"])
                if method == "turn/completed":
                    t = p["turn"]
                    if t.get("status") != "completed":
                        raise RpcError(json.dumps(t.get("error") or t))
                    break
            return (full if full is not None else "".join(pieces)).strip()
        except TimeoutError:
            self.send(
                {
                    "id": 100000 + self.serial,
                    "method": "turn/interrupt",
                    "params": {"threadId": thread, "turnId": turn},
                }
            )
            raise
        finally:
            # Ephemeral thread context is never reused; only the fixed history window is sent next time.
            self.send(
                {
                    "id": 200000 + self.serial,
                    "method": "thread/archive",
                    "params": {"threadId": thread},
                }
            )

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


def down_error(error: str) -> str:
    s = error.lower()
    if any(
        x in s
        for x in (
            "usage_limit",
            "usage limit",
            "ratelimit",
            "rate limit",
            "quota",
            "usage limit reached",
        )
    ):
        return "usage_limit"
    if any(x in s for x in ("unauthorized", "authentication", "not logged in", "401")):
        return "auth"
    return "unavailable"


def main():
    root = Path(__file__).resolve().parent
    settings = json.loads((root / "settings.json").read_text())
    client = None
    history = deque(maxlen=4)
    identity = None
    try:
        for line in sys.stdin:
            msg = json.loads(line)
            if msg["type"] == "hello":
                client = Codex(
                    settings["model"], (root / "prompt.txt").read_text(), root
                )
            elif msg["type"] == "decide":
                key = (msg["leg_id"], msg["attempt"])
                if identity != key:
                    history = deque(
                        (
                            h
                            for h in history
                            if h["message"]["leg_id"] == msg["leg_id"]
                            and h["message"]["decision"]
                            <= msg["last_retained_decision"]
                        ),
                        maxlen=4,
                    )
                    identity = key
                raw = ""
                try:
                    raw = client.decide(msg, history)
                    # Serialization preserves every model-selected button; it never pads or fixes a reply.
                    answer = json.loads(raw)
                    print(json.dumps(answer, separators=(",", ":")), flush=True)
                    history.append(
                        {
                            "message": {
                                k: v for k, v in msg.items() if k != "screenshot"
                            },
                            "reply": answer,
                        }
                    )
                except TimeoutError as e:
                    print(str(e), file=sys.stderr, flush=True)
                    print(
                        "{}", flush=True
                    )  # no answer; referee applies its ordinary deadline/broken policy
                except (ValueError, TypeError) as e:
                    print(raw.replace("\n", " "), flush=True)
                    print("unusable model JSON: " + str(e), file=sys.stderr, flush=True)
                except RpcError as e:
                    print(str(e), file=sys.stderr, flush=True)
                    print(
                        json.dumps(
                            {"decision": msg["decision"], "error": down_error(str(e))}
                        ),
                        flush=True,
                    )
            elif msg["type"] == "bye":
                break
    finally:
        if client:
            client.close()


if __name__ == "__main__":
    main()

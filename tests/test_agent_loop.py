"""Mocked HTTP — no llama-server required."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from worker.agent_loop import run_task
from worker.schemas import TaskSpec


def _task(ws: Path) -> TaskSpec:
    (ws / "src").mkdir()
    (ws / "src" / "foo.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    return TaskSpec(
        id="t-003",
        goal="Add pytest coverage for src/foo.py",
        claimed_files=["tests/test_foo.py"],
        cwd=str(ws),
        read_allowlist=["src/foo.py"],
        constraints=["Do not modify production code"],
        done_when=["tests/test_foo.py exists"],
        timeout_s=30,
        max_steps=10,
    )


def _assistant_tool(name: str, args: dict[str, Any], call_id: str = "c1") -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                }
            }
        ]
    }


def test_read_patch_finish(tmp_path: Path) -> None:
    task = _task(tmp_path)
    script = iter(
        [
            _assistant_tool("read_file", {"path": "src/foo.py"}),
            _assistant_tool(
                "apply_patch",
                {
                    "path": "tests/test_foo.py",
                    "old": "",
                    "new": "from src.foo import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
                },
            ),
            _assistant_tool("finish", {"summary": "wrote tests/test_foo.py"}),
        ]
    )

    def chat(messages, tools):
        return next(script)

    status, patch = run_task(task, chat)
    assert status.state == "succeeded"
    assert "tests/test_foo.py" in status.files_written
    assert (tmp_path / "tests" / "test_foo.py").is_file()
    assert "test_add" in patch
    assert "src/foo.py" not in status.files_written


def test_unclaimed_write_is_violated_claim(tmp_path: Path) -> None:
    task = _task(tmp_path)

    def chat(messages, tools):
        return _assistant_tool(
            "apply_patch",
            {"path": "src/foo.py", "old": "return a + b", "new": "return a * b"},
        )

    status, _patch = run_task(task, chat)
    assert status.state == "violated_claim"
    assert "write denied" in (status.error or "")
    assert (tmp_path / "src" / "foo.py").read_text(encoding="utf-8").startswith("def add")


def test_malformed_json_retries_then_fails(tmp_path: Path) -> None:
    task = _task(tmp_path)
    calls = {"n": 0}

    def chat(messages, tools):
        calls["n"] += 1
        return {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "c1",
                                "type": "function",
                                "function": {"name": "read_file", "arguments": "{not json"},
                            }
                        ],
                    }
                }
            ]
        }

    status, _patch = run_task(task, chat)
    assert status.state == "failed"
    assert "malformed" in (status.error or "")
    assert calls["n"] == 2


def test_timeout(tmp_path: Path) -> None:
    task = _task(tmp_path)
    task.timeout_s = 0
    ticks = {"t": 0.0}

    def now() -> float:
        ticks["t"] += 1.0
        return ticks["t"]

    def chat(messages, tools):
        return _assistant_tool("read_file", {"path": "src/foo.py"})

    status, _patch = run_task(task, chat, now=now)
    assert status.state == "timeout"

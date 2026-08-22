"""Tiny tool-calling loop. One retry on malformed tool JSON, then fail."""

from __future__ import annotations

import json
import time
from typing import Any, Callable

from worker.claims import ClaimError
from worker.bash_policy import BashDenied
from worker.schemas import TaskSpec, TaskStatus
from worker.tools import TOOL_SCHEMAS, ToolRuntime, snapshot_claimed, unified_diff

SYSTEM_PROMPT = """You are a local coding worker. Grok is the master; you only do this one bounded task.

Rules:
- Touch ONLY claimed files via apply_patch. Creating a new claimed file: apply_patch with old="".
- Read allowlisted files for context. Do not try to read secrets or unclaimed paths.
- Follow constraints exactly. Do not refactor, rename, or "improve" unrelated code.
- Prefer the smallest change that satisfies done_when.
- When done_when is met, or you are stuck, call finish(summary).
- Use bash only for allowlisted tests/lints.
"""

ChatFn = Callable[[list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]]


def _system_message(task: TaskSpec) -> str:
    lines = [
        SYSTEM_PROMPT,
        f"Task id: {task.id}",
        f"Goal: {task.goal}",
        "Claimed files (the only paths you may write):",
        *[f"- {p}" for p in task.claimed_files],
        "Read allowlist:",
    ]
    if task.read_allowlist:
        lines.extend(f"- {p}" for p in task.read_allowlist)
    else:
        lines.append("- (claimed files only)")
    if task.constraints:
        lines.append("Constraints:")
        lines.extend(f"- {c}" for c in task.constraints)
    if task.done_when:
        lines.append("Done when:")
        lines.extend(f"- {d}" for d in task.done_when)
    return "\n".join(lines)


def _parse_arguments(raw: Any) -> dict[str, Any]:
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        raise ValueError("tool arguments must be a JSON object or string")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("tool arguments JSON must be an object")
    return parsed


def _message_from_choice(choice: dict[str, Any]) -> dict[str, Any]:
    message = choice.get("message")
    if not isinstance(message, dict):
        raise ValueError("completion choice missing message")
    return message


def run_task(
    task: TaskSpec,
    chat: ChatFn,
    *,
    on_status: Callable[[TaskStatus], None] | None = None,
    now: Callable[[], float] | None = None,
) -> tuple[TaskStatus, str]:
    """Run the tool loop. Returns (status, patch text)."""
    clock = now or time.monotonic
    deadline = clock() + task.timeout_s
    runtime = ToolRuntime(task)
    before = snapshot_claimed(runtime.cwd, task.claimed_files)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _system_message(task)},
        {"role": "user", "content": "Complete the task. Use tools. Call finish when done."},
    ]

    def emit(status: TaskStatus) -> None:
        if on_status:
            on_status(status)

    emit(TaskStatus(id=task.id, state="running", step=0))
    finish_summary = ""
    malformed_retried = False

    for step in range(1, task.max_steps + 1):
        if clock() > deadline:
            patch, written, diffstat = unified_diff(before, snapshot_claimed(runtime.cwd, task.claimed_files))
            status = TaskStatus(
                id=task.id,
                state="timeout",
                files_written=written or runtime.files_written,
                summary=finish_summary,
                error=f"timed out after {task.timeout_s}s",
                diffstat=diffstat,
                step=step - 1,
            )
            emit(status)
            return status, patch

        try:
            response = chat(messages, TOOL_SCHEMAS)
        except Exception as exc:  # noqa: BLE001 — surface LLM errors as task failure
            patch, written, diffstat = unified_diff(before, snapshot_claimed(runtime.cwd, task.claimed_files))
            status = TaskStatus(
                id=task.id,
                state="failed",
                files_written=written or runtime.files_written,
                error=str(exc),
                diffstat=diffstat,
                step=step,
            )
            emit(status)
            return status, patch

        choices = response.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            patch, written, diffstat = unified_diff(before, snapshot_claimed(runtime.cwd, task.claimed_files))
            status = TaskStatus(
                id=task.id,
                state="failed",
                files_written=written or runtime.files_written,
                error="model returned no choices",
                diffstat=diffstat,
                step=step,
            )
            emit(status)
            return status, patch

        try:
            message = _message_from_choice(choices[0])
        except ValueError as exc:
            patch, written, diffstat = unified_diff(before, snapshot_claimed(runtime.cwd, task.claimed_files))
            status = TaskStatus(
                id=task.id,
                state="failed",
                error=str(exc),
                diffstat=diffstat,
                step=step,
            )
            emit(status)
            return status, patch

        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            content = (message.get("content") or "").strip()
            # Model tried to stop in text. Treat as finish if it looks done, else nudge once.
            messages.append({"role": "assistant", "content": message.get("content") or ""})
            if content:
                finish_summary = content
                break
            messages.append(
                {
                    "role": "user",
                    "content": "You returned no tool calls. Use tools or call finish(summary).",
                }
            )
            continue

        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": message.get("content") or "",
            "tool_calls": tool_calls,
        }
        messages.append(assistant_msg)

        parse_failed = False
        finished = False
        for call in tool_calls:
            fn = (call.get("function") or {}) if isinstance(call, dict) else {}
            name = str(fn.get("name") or "")
            call_id = str(call.get("id") or name)
            try:
                args = _parse_arguments(fn.get("arguments"))
            except (json.JSONDecodeError, ValueError) as exc:
                parse_failed = True
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": f"ERROR: malformed tool arguments: {exc}. Retry with valid JSON.",
                    }
                )
                continue

            if name == "finish":
                finish_summary = str(args.get("summary") or "done")
                messages.append(
                    {"role": "tool", "tool_call_id": call_id, "content": "ok"}
                )
                finished = True
                continue

            try:
                result = runtime.dispatch(name, args)
            except ClaimError as exc:
                patch, written, diffstat = unified_diff(before, snapshot_claimed(runtime.cwd, task.claimed_files))
                status = TaskStatus(
                    id=task.id,
                    state="violated_claim",
                    files_written=written or runtime.files_written,
                    error=str(exc),
                    diffstat=diffstat,
                    step=step,
                )
                emit(status)
                return status, patch
            except BashDenied as exc:
                result = f"ERROR: {exc}"
            messages.append(
                {"role": "tool", "tool_call_id": call_id, "content": result}
            )

        emit(
            TaskStatus(
                id=task.id,
                state="running",
                files_written=list(runtime.files_written),
                step=step,
            )
        )

        if parse_failed:
            if malformed_retried:
                patch, written, diffstat = unified_diff(before, snapshot_claimed(runtime.cwd, task.claimed_files))
                status = TaskStatus(
                    id=task.id,
                    state="failed",
                    files_written=written or runtime.files_written,
                    error="malformed tool JSON after retry",
                    diffstat=diffstat,
                    step=step,
                )
                emit(status)
                return status, patch
            malformed_retried = True
            continue

        if finished:
            break
    else:
        patch, written, diffstat = unified_diff(before, snapshot_claimed(runtime.cwd, task.claimed_files))
        status = TaskStatus(
            id=task.id,
            state="failed",
            files_written=written or runtime.files_written,
            summary=finish_summary,
            error=f"hit max_steps ({task.max_steps}) without finish",
            diffstat=diffstat,
            step=task.max_steps,
        )
        emit(status)
        return status, patch

    patch, written, diffstat = unified_diff(before, snapshot_claimed(runtime.cwd, task.claimed_files))
    status = TaskStatus(
        id=task.id,
        state="succeeded",
        files_written=written or runtime.files_written,
        summary=finish_summary or "done",
        diffstat=diffstat,
        step=min(step, task.max_steps),
    )
    emit(status)
    return status, patch

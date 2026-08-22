"""CLI: health-check llama-server, or run one claimed coding task."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from worker.agent_loop import run_task
from worker.client import LLMError, chat_completions, health as ping_health
from worker.schemas import TaskSpec, TaskStatus


def cmd_health() -> int:
    try:
        payload = ping_health()
    except LLMError as exc:
        print(f"unhealthy: {exc}", file=sys.stderr)
        return 1
    models = payload.get("data") or payload.get("models") or []
    ids = [m.get("id") for m in models if isinstance(m, dict)]
    print("ok")
    if ids:
        print("models: " + ", ".join(str(i) for i in ids if i))
    return 0


def cmd_run(task_path: Path, status_path: Path, diff_path: Path | None) -> int:
    task = TaskSpec.load(task_path)
    cwd = Path(task.cwd)
    if not cwd.is_dir():
        print(f"task cwd is not a directory: {cwd}", file=sys.stderr)
        return 2

    def write_status(status: TaskStatus) -> None:
        status.dump(status_path)

    def chat(messages, tools):
        return chat_completions(messages, tools)

    status, patch = run_task(task, chat, on_status=write_status)
    write_status(status)
    if diff_path is None:
        diff_path = status_path.with_name(status_path.stem.replace(".status", "") + ".diff.patch")
        if diff_path == status_path:
            diff_path = status_path.with_suffix(".diff.patch")
    # Prefer tasks/<id>.diff.patch next to the status file.
    if status_path.name.endswith(".status.json"):
        diff_path = status_path.with_name(status_path.name.replace(".status.json", ".diff.patch"))
    diff_path.parent.mkdir(parents=True, exist_ok=True)
    diff_path.write_text(patch, encoding="utf-8")
    print(json.dumps(status.to_dict(), indent=2))
    return 0 if status.state == "succeeded" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="local-worker", description="Grok local offload worker")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health", help="Ping llama-server /v1/models")

    run_p = sub.add_parser("run", help="Run one task JSON file")
    run_p.add_argument("--task", required=True, type=Path)
    run_p.add_argument("--status", required=True, type=Path)
    run_p.add_argument("--diff", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.cmd == "health":
        return cmd_health()
    if args.cmd == "run":
        return cmd_run(args.task, args.status, args.diff)
    parser.error(f"unknown command {args.cmd}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

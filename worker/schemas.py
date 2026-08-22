"""Task and status JSON schemas for the local worker."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

StatusState = Literal["running", "succeeded", "failed", "violated_claim", "timeout"]

DEFAULT_TIMEOUT_S = 600
DEFAULT_MAX_STEPS = 40
READ_TRUNCATE_CHARS = 100_000


@dataclass
class TaskSpec:
    id: str
    goal: str
    claimed_files: list[str]
    cwd: str
    read_allowlist: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    done_when: list[str] = field(default_factory=list)
    timeout_s: int = DEFAULT_TIMEOUT_S
    max_steps: int = DEFAULT_MAX_STEPS

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskSpec:
        missing = [k for k in ("id", "goal", "claimed_files", "cwd") if k not in data]
        if missing:
            raise ValueError(f"task JSON missing fields: {', '.join(missing)}")
        claimed = data["claimed_files"]
        if not isinstance(claimed, list) or not claimed or not all(isinstance(x, str) and x.strip() for x in claimed):
            raise ValueError("claimed_files must be a non-empty list of paths")
        return cls(
            id=str(data["id"]),
            goal=str(data["goal"]),
            claimed_files=list(claimed),
            cwd=str(data["cwd"]),
            read_allowlist=list(data.get("read_allowlist") or []),
            constraints=list(data.get("constraints") or []),
            done_when=list(data.get("done_when") or []),
            timeout_s=int(data.get("timeout_s") or DEFAULT_TIMEOUT_S),
            max_steps=int(data.get("max_steps") or DEFAULT_MAX_STEPS),
        )

    @classmethod
    def load(cls, path: Path) -> TaskSpec:
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


@dataclass
class TaskStatus:
    id: str
    state: StatusState
    files_written: list[str] = field(default_factory=list)
    summary: str = ""
    error: str | None = None
    diffstat: str = ""
    step: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def dump(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)

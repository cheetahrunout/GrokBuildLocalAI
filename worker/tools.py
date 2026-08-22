"""The five worker tools, with claim enforcement in process (not just in the prompt)."""

from __future__ import annotations

import difflib
import subprocess
from pathlib import Path

from worker.bash_policy import BashDenied, check_bash, split_command
from worker.claims import ClaimError, assert_read, assert_write, rel_posix, resolve_in_cwd
from worker.schemas import READ_TRUNCATE_CHARS, TaskSpec

MAX_GREP_HITS = 50
MAX_BASH_OUTPUT = 20_000
BASH_TIMEOUT_S = 120


def snapshot_claimed(cwd: Path, claimed_files: list[str]) -> dict[str, str | None]:
    """Map claimed relative paths (and existing files under prefixes) to content or None if missing."""
    cwd = cwd.resolve()
    out: dict[str, str | None] = {}
    for claim in claimed_files:
        try:
            path = resolve_in_cwd(cwd, claim)
        except ClaimError:
            continue
        if path.is_file():
            out[rel_posix(cwd, path)] = path.read_text(encoding="utf-8", errors="replace")
        elif path.is_dir():
            for child in path.rglob("*"):
                if child.is_file():
                    out[rel_posix(cwd, child)] = child.read_text(encoding="utf-8", errors="replace")
        else:
            out[rel_posix(cwd, path)] = None
    return out


def unified_diff(before: dict[str, str | None], after: dict[str, str | None]) -> tuple[str, list[str], str]:
    """Return (patch text, written relative paths, diffstat)."""
    written: list[str] = []
    chunks: list[str] = []
    added = 0
    removed = 0
    keys = sorted(set(before) | set(after))
    for key in keys:
        old = before.get(key)
        new = after.get(key)
        if old == new:
            continue
        written.append(key)
        old_lines = (old or "").splitlines(keepends=True)
        new_lines = (new or "").splitlines(keepends=True)
        diff = list(
            difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=f"a/{key}",
                tofile=f"b/{key}",
                lineterm="",
            )
        )
        if diff:
            text = "\n".join(diff) + "\n"
            chunks.append(text)
            for line in diff:
                if line.startswith("+") and not line.startswith("+++"):
                    added += 1
                elif line.startswith("-") and not line.startswith("---"):
                    removed += 1
    patch = "".join(chunks)
    return patch, written, f"+{added} -{removed}"


class ToolRuntime:
    def __init__(self, task: TaskSpec) -> None:
        self.task = task
        self.cwd = Path(task.cwd).resolve()
        self.claimed = task.claimed_files
        self.read_allowlist = task.read_allowlist
        self.files_written: list[str] = []

    def read_file(self, path: str) -> str:
        resolved = assert_read(self.cwd, Path(path), self.claimed, self.read_allowlist)
        if not resolved.is_file():
            return f"ERROR: not a file: {rel_posix(self.cwd, resolved)}"
        text = resolved.read_text(encoding="utf-8", errors="replace")
        if len(text) > READ_TRUNCATE_CHARS:
            return text[:READ_TRUNCATE_CHARS] + f"\n...[truncated at {READ_TRUNCATE_CHARS} chars]"
        return text

    def list_dir(self, path: str) -> str:
        resolved = assert_read(self.cwd, Path(path), self.claimed, self.read_allowlist)
        if not resolved.is_dir():
            return f"ERROR: not a directory: {rel_posix(self.cwd, resolved)}"
        names = sorted(p.name + ("/" if p.is_dir() else "") for p in resolved.iterdir())
        return "\n".join(names) if names else "(empty)"

    def grep(self, pattern: str, path: str) -> str:
        resolved = assert_read(self.cwd, Path(path), self.claimed, self.read_allowlist)
        hits: list[str] = []
        files: list[Path]
        if resolved.is_file():
            files = [resolved]
        elif resolved.is_dir():
            files = [p for p in resolved.rglob("*") if p.is_file()]
        else:
            return f"ERROR: path not found: {rel_posix(self.cwd, resolved)}"
        import re

        try:
            rx = re.compile(pattern)
        except re.error as exc:
            return f"ERROR: invalid regex: {exc}"
        for file in files:
            try:
                if not (
                    file.resolve() == resolved
                    or file.is_relative_to(resolved)
                ):
                    continue
                # Skip files we cannot read
                from worker.claims import can_read

                if not can_read(self.cwd, file, self.claimed, self.read_allowlist):
                    continue
                text = file.read_text(encoding="utf-8", errors="replace")
            except (OSError, ClaimError):
                continue
            rel = rel_posix(self.cwd, file)
            for i, line in enumerate(text.splitlines(), start=1):
                if rx.search(line):
                    hits.append(f"{rel}:{i}:{line}")
                    if len(hits) >= MAX_GREP_HITS:
                        hits.append("...[truncated]")
                        return "\n".join(hits)
        return "\n".join(hits) if hits else "(no matches)"

    def apply_patch(self, path: str, old: str, new: str) -> str:
        resolved = assert_write(self.cwd, Path(path), self.claimed)
        rel = rel_posix(self.cwd, resolved)
        if not resolved.exists():
            if old:
                return f"ERROR: file does not exist (cannot patch): {rel}"
            resolved.parent.mkdir(parents=True, exist_ok=True)
            resolved.write_text(new, encoding="utf-8")
            if rel not in self.files_written:
                self.files_written.append(rel)
            return f"created {rel} ({len(new.splitlines())} lines)"
        if not resolved.is_file():
            return f"ERROR: not a file: {rel}"
        current = resolved.read_text(encoding="utf-8")
        if old == "":
            return f"ERROR: file exists; provide old string to replace in {rel}"
        count = current.count(old)
        if count == 0:
            return f"ERROR: old string not found in {rel}"
        if count > 1:
            return f"ERROR: old string found {count} times in {rel}; make it unique"
        updated = current.replace(old, new, 1)
        resolved.write_text(updated, encoding="utf-8")
        if rel not in self.files_written:
            self.files_written.append(rel)
        return f"patched {rel}"

    def bash(self, command: str) -> str:
        check_bash(command)
        argv = split_command(command)
        try:
            proc = subprocess.run(
                argv,
                cwd=self.cwd,
                capture_output=True,
                text=True,
                timeout=BASH_TIMEOUT_S,
                check=False,
            )
        except FileNotFoundError:
            return f"ERROR: executable not found: {argv[0]}"
        except subprocess.TimeoutExpired:
            return f"ERROR: command timed out after {BASH_TIMEOUT_S}s"
        out = (proc.stdout or "") + (proc.stderr or "")
        if len(out) > MAX_BASH_OUTPUT:
            out = out[:MAX_BASH_OUTPUT] + "\n...[truncated]"
        return f"exit {proc.returncode}\n{out}".rstrip()

    def dispatch(self, name: str, arguments: dict) -> str:
        if name == "read_file":
            return self.read_file(str(arguments["path"]))
        if name == "list_dir":
            return self.list_dir(str(arguments["path"]))
        if name == "grep":
            return self.grep(str(arguments["pattern"]), str(arguments["path"]))
        if name == "apply_patch":
            return self.apply_patch(
                str(arguments["path"]),
                str(arguments.get("old", "")),
                str(arguments.get("new", "")),
            )
        if name == "bash":
            return self.bash(str(arguments["command"]))
        if name == "finish":
            return str(arguments.get("summary") or "done")
        return f"ERROR: unknown tool {name}"


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a claimed or allowlisted file.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List a claimed or allowlisted directory.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grep",
            "description": "Regex search in a claimed or allowlisted file or directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                    "path": {"type": "string"},
                },
                "required": ["pattern", "path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apply_patch",
            "description": (
                "Replace exactly one occurrence of old with new in a claimed file. "
                "To create a new file, set old to an empty string."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old": {"type": "string"},
                    "new": {"type": "string"},
                },
                "required": ["path", "old", "new"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "Run an allowlisted test/lint/git-read command in the workspace.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "End the task. Call when done_when is met or you cannot proceed.",
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
            },
        },
    },
]

"""Allowlist for the worker's bash tool. Deny first, then match a small set of test/read-only commands."""

from __future__ import annotations

import re
import shlex

DENY_PATTERNS = (
    re.compile(r"\bgit\s+push\b", re.I),
    re.compile(r"\bgit\s+commit\b", re.I),
    re.compile(r"\bgit\s+reset\b", re.I),
    re.compile(r"\bgit\s+rebase\b", re.I),
    re.compile(r"\bgit\s+clean\b", re.I),
    re.compile(r"\bgit\s+checkout\b", re.I),
    re.compile(r"\bgit\s+switch\b", re.I),
    re.compile(r"\bgit\s+stash\b", re.I),
    re.compile(r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\b", re.I),
    re.compile(r"\bdel\s+/[sf]\b", re.I),
    re.compile(r"\brmdir\b", re.I),
    re.compile(r"\bRemove-Item\b", re.I),
    re.compile(r"\bpip(?:3)?\s+install\b", re.I),
    re.compile(r"\buv\s+pip\s+install\b", re.I),
    re.compile(r"\bnpm\s+install\b", re.I),
    re.compile(r"\bpnpm\s+install\b", re.I),
    re.compile(r"\byarn\s+add\b", re.I),
    re.compile(r"\bcurl\b", re.I),
    re.compile(r"\bwget\b", re.I),
    re.compile(r"\bInvoke-WebRequest\b", re.I),
    re.compile(r"\bInvoke-RestMethod\b", re.I),
    re.compile(r"\bssh\b", re.I),
    re.compile(r"\bscp\b", re.I),
    re.compile(r"\bstart-process\b", re.I),
    re.compile(r"[;&|<>]"),
    re.compile(r"\bformat\s+[a-z]:", re.I),
)

ALLOW_PATTERNS = (
    re.compile(r"^pytest(\s|$)"),
    re.compile(r"^python(?:3)?\s+-m\s+(pytest|py_compile|unittest)\b"),
    re.compile(r"^py\s+-3\s+-m\s+(pytest|py_compile|unittest)\b"),
    re.compile(r"^tsc(\s|$)"),
    re.compile(r"^npx\s+tsc(\s|$)"),
    re.compile(r"^npm\s+(test|run\s+test)\b"),
    re.compile(r"^cargo\s+(test|check)\b"),
    re.compile(r"^git\s+(status|diff|log|show)\b"),
    re.compile(r"^ruff(\s|$)"),
    re.compile(r"^black\s+--check\b"),
    re.compile(r"^eslint(\s|$)"),
    re.compile(r"^npx\s+eslint(\s|$)"),
    re.compile(r"^go\s+test\b"),
    re.compile(r"^dotnet\s+test\b"),
    re.compile(r"^node\s+--test\b"),
)


class BashDenied(PermissionError):
    """Raised when a bash command is outside the allowlist."""


def _normalize(command: str) -> str:
    return " ".join(command.strip().split())


def split_command(command: str) -> list[str]:
    return shlex.split(command, posix=False)


def check_bash(command: str) -> str:
    raw = command.strip()
    if not raw:
        raise BashDenied("empty command")
    normalized = _normalize(raw)
    for pat in DENY_PATTERNS:
        if pat.search(normalized):
            raise BashDenied(f"command denied: {raw}")
    try:
        argv = split_command(raw)
    except ValueError as exc:
        raise BashDenied(f"could not parse command: {raw}") from exc
    if not argv:
        raise BashDenied("empty command")
    rebuilt = " ".join(argv)
    for pat in ALLOW_PATTERNS:
        if pat.search(rebuilt) or pat.search(normalized):
            return raw
    raise BashDenied(f"command not on allowlist: {raw}")

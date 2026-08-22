"""Exclusive file-claim enforcement for the local worker."""

from __future__ import annotations

from pathlib import Path

FORBIDDEN_ALWAYS = (
    ".env",
    ".env.local",
    ".env.production",
    "secrets",
)

FORBIDDEN_SUFFIXES = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
)

FORBIDDEN_NAME_PARTS = (
    "credential",
    "secrets",
)

LOCKFILE_NAMES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
    "cargo.lock",
    "composer.lock",
    "gemfile.lock",
}


class ClaimError(PermissionError):
    """Raised when a path is outside the worker's claim."""


def resolve_in_cwd(cwd: Path, raw: str) -> Path:
    cwd = cwd.resolve()
    path = Path(raw)
    if not path.is_absolute():
        path = cwd / path
    resolved = path.resolve()
    try:
        resolved.relative_to(cwd)
    except ValueError as exc:
        raise ClaimError(f"path escapes workspace: {raw}") from exc
    return resolved


def rel_posix(cwd: Path, path: Path) -> str:
    return path.resolve().relative_to(cwd.resolve()).as_posix()


def _claim_key(claim: str) -> str:
    return claim.replace("\\", "/").strip().lstrip("./").rstrip("/")


def _matches_claim(rel: str, claim: str) -> bool:
    key = _claim_key(claim)
    if not key:
        return False
    if rel == key:
        return True
    return rel.startswith(key + "/")


def is_claimed(cwd: Path, path: Path, claimed_files: list[str]) -> bool:
    rel = rel_posix(cwd, path)
    return any(_matches_claim(rel, c) for c in claimed_files)


def is_forbidden(cwd: Path, path: Path, *, claimed: bool) -> bool:
    rel = rel_posix(cwd, path)
    parts = rel.split("/")
    name = parts[-1].lower()
    if any(part in FORBIDDEN_ALWAYS or part.lower() in FORBIDDEN_ALWAYS for part in parts):
        return True
    if name.startswith(".env"):
        return True
    if any(name.endswith(suf) for suf in FORBIDDEN_SUFFIXES):
        return True
    if any(part in name for part in FORBIDDEN_NAME_PARTS):
        return True
    if name.lower() in LOCKFILE_NAMES and not claimed:
        return True
    return False


def can_read(cwd: Path, path: Path, claimed_files: list[str], read_allowlist: list[str]) -> bool:
    if is_forbidden(cwd, path, claimed=is_claimed(cwd, path, claimed_files)):
        return False
    if is_claimed(cwd, path, claimed_files):
        return True
    rel = rel_posix(cwd, path)
    return any(_matches_claim(rel, c) for c in read_allowlist)


def can_write(cwd: Path, path: Path, claimed_files: list[str]) -> bool:
    claimed = is_claimed(cwd, path, claimed_files)
    if is_forbidden(cwd, path, claimed=claimed):
        return False
    return claimed


def assert_read(cwd: Path, path: Path, claimed_files: list[str], read_allowlist: list[str]) -> Path:
    resolved = resolve_in_cwd(cwd, str(path) if not isinstance(path, Path) else str(path))
    if not can_read(cwd, resolved, claimed_files, read_allowlist):
        raise ClaimError(f"read denied (not claimed or allowlisted): {rel_posix(cwd, resolved)}")
    return resolved


def assert_write(cwd: Path, path: Path, claimed_files: list[str]) -> Path:
    resolved = resolve_in_cwd(cwd, str(path) if not isinstance(path, Path) else str(path))
    if not can_write(cwd, resolved, claimed_files):
        raise ClaimError(f"write denied (not claimed): {rel_posix(cwd, resolved)}")
    return resolved

from pathlib import Path

import pytest

from worker.claims import (
    ClaimError,
    assert_read,
    assert_write,
    can_read,
    can_write,
    is_claimed,
    resolve_in_cwd,
)


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "foo.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (tmp_path / "package-lock.json").write_text("{}\n", encoding="utf-8")
    return tmp_path


def test_claimed_file_and_prefix(ws: Path) -> None:
    foo = ws / "src" / "foo.py"
    test_file = ws / "tests" / "test_foo.py"
    assert is_claimed(ws, foo, ["src/foo.py"])
    assert is_claimed(ws, test_file, ["tests"])
    assert not is_claimed(ws, foo, ["tests"])


def test_read_allowlist_not_write(ws: Path) -> None:
    foo = ws / "src" / "foo.py"
    claimed = ["tests/test_foo.py"]
    allow = ["src/foo.py"]
    assert can_read(ws, foo, claimed, allow)
    assert not can_write(ws, foo, claimed)
    with pytest.raises(ClaimError, match="write denied"):
        assert_write(ws, foo, claimed)


def test_env_always_denied(ws: Path) -> None:
    env = ws / ".env"
    claimed = [".env"]
    assert not can_read(ws, env, claimed, [".env"])
    assert not can_write(ws, env, claimed)


def test_lockfile_denied_unless_claimed(ws: Path) -> None:
    lock = ws / "package-lock.json"
    assert not can_write(ws, lock, ["tests"])
    assert can_write(ws, lock, ["package-lock.json"])


def test_escape_cwd(ws: Path) -> None:
    with pytest.raises(ClaimError, match="escapes"):
        resolve_in_cwd(ws, "../outside.txt")


def test_assert_read_allowlisted(ws: Path) -> None:
    path = assert_read(ws, Path("src/foo.py"), ["tests"], ["src/foo.py"])
    assert path == (ws / "src" / "foo.py").resolve()

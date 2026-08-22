from pathlib import Path

import pytest

from worker.bash_policy import BashDenied
from worker.claims import ClaimError
from worker.schemas import TaskSpec
from worker.tools import ToolRuntime, snapshot_claimed, unified_diff


def _runtime(ws: Path, claimed: list[str] | None = None) -> ToolRuntime:
    claimed = claimed or ["tests/test_foo.py"]
    task = TaskSpec(
        id="t-1",
        goal="write tests",
        claimed_files=claimed,
        cwd=str(ws),
        read_allowlist=["src/foo.py"],
    )
    return ToolRuntime(task)


def test_create_claimed_file(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "foo.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    rt = _runtime(tmp_path)
    out = rt.apply_patch("tests/test_foo.py", "", "from src.foo import add\n\ndef test_add():\n    assert add(1, 2) == 3\n")
    assert "created" in out
    assert (tmp_path / "tests" / "test_foo.py").is_file()
    assert "tests/test_foo.py" in rt.files_written


def test_patch_unclaimed_raises(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "foo.py").write_text("x = 1\n", encoding="utf-8")
    rt = _runtime(tmp_path)
    with pytest.raises(ClaimError, match="write denied"):
        rt.apply_patch("src/foo.py", "x = 1", "x = 2")
    assert (tmp_path / "src" / "foo.py").read_text(encoding="utf-8") == "x = 1\n"


def test_read_unallowlisted_raises(tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("nope\n", encoding="utf-8")
    rt = _runtime(tmp_path)
    with pytest.raises(ClaimError, match="read denied"):
        rt.read_file("secret.txt")


def test_bash_denied_unallowlisted(tmp_path: Path) -> None:
    rt = _runtime(tmp_path)
    with pytest.raises(BashDenied):
        rt.bash("git push")


def test_snapshot_diff(tmp_path: Path) -> None:
    claimed = ["tests/hello.txt"]
    before = snapshot_claimed(tmp_path, claimed)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "hello.txt").write_text("hi\n", encoding="utf-8")
    after = snapshot_claimed(tmp_path, claimed)
    patch, written, diffstat = unified_diff(before, after)
    assert written == ["tests/hello.txt"]
    assert "hi" in patch
    assert diffstat.startswith("+")

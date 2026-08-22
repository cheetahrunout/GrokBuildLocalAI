from pathlib import Path
from unittest.mock import patch

from worker.client import LLMError
from worker.local_worker import cmd_health, cmd_run
from worker.schemas import TaskSpec, TaskStatus


def test_health_ok() -> None:
    with patch("worker.local_worker.ping_health", return_value={"data": [{"id": "Qwen3.8:27b"}]}):
        assert cmd_health() == 0


def test_health_down() -> None:
    with patch("worker.local_worker.ping_health", side_effect=LLMError("connection refused")):
        assert cmd_health() == 1


def test_run_writes_status_and_diff(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "foo.py").write_text("ok\n", encoding="utf-8")
    task = TaskSpec(
        id="t-9",
        goal="create claimed file",
        claimed_files=["tests/out.txt"],
        cwd=str(tmp_path),
        read_allowlist=["src/foo.py"],
    )
    task_path = tmp_path / "task.json"
    task_path.write_text(
        __import__("json").dumps(
            {
                "id": task.id,
                "goal": task.goal,
                "claimed_files": task.claimed_files,
                "cwd": task.cwd,
                "read_allowlist": task.read_allowlist,
            }
        ),
        encoding="utf-8",
    )
    status_path = tmp_path / "t-9.status.json"

    fake = TaskStatus(id="t-9", state="succeeded", files_written=["tests/out.txt"], summary="ok", diffstat="+1 -0")

    def fake_run(task_spec, chat, on_status=None):
        if on_status:
            on_status(TaskStatus(id=task_spec.id, state="running", step=1))
        return fake, "diff --git a/tests/out.txt b/tests/out.txt\n"

    with patch("worker.local_worker.run_task", side_effect=fake_run):
        code = cmd_run(task_path, status_path, None)
    assert code == 0
    assert status_path.is_file()
    payload = __import__("json").loads(status_path.read_text(encoding="utf-8"))
    assert payload["state"] == "succeeded"
    diff_path = tmp_path / "t-9.diff.patch"
    assert diff_path.is_file()
    assert "tests/out.txt" in diff_path.read_text(encoding="utf-8")

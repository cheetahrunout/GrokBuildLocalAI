import pytest

from worker.bash_policy import BashDenied, check_bash


@pytest.mark.parametrize(
    "command",
    [
        "pytest tests/test_foo.py -q",
        "python -m pytest tests -q",
        "py -3 -m py_compile src/foo.py",
        "git diff -- tests/test_foo.py",
        "git status",
        "npm test",
        "cargo test",
        "tsc --noEmit",
    ],
)
def test_allowed(command: str) -> None:
    assert check_bash(command) == command


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "git commit -m 'x'",
        "rm -rf /",
        "pip install requests",
        "npm install lodash",
        "curl http://example.com",
        "python evil.py",
        "pytest tests; rm -rf src",
        "git diff && git push",
        "",
    ],
)
def test_denied(command: str) -> None:
    with pytest.raises(BashDenied):
        check_bash(command)

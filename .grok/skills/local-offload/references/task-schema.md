# Local task JSON

Write one file per local task under `.grok/local-offload/<run-id>/tasks/<id>.json`.

```json
{
  "id": "t-003",
  "goal": "Add pytest coverage for src/foo.py matching tests/test_bar.py style",
  "claimed_files": ["tests/test_foo.py"],
  "read_allowlist": ["src/foo.py", "tests/test_bar.py", "tests/conftest.py"],
  "cwd": "<absolute project root>",
  "constraints": ["Do not modify production code"],
  "done_when": ["tests/test_foo.py exists", "pytest tests/test_foo.py -q passes"],
  "timeout_s": 600,
  "max_steps": 40
}
```

`cwd` must be an absolute path. `claimed_files` is the only set the worker may write (file or directory prefix). `read_allowlist` is extra read-only context. Keep it small so the 27B context stays focused.

Status lands at `tasks/<id>.status.json`. Diff lands at `tasks/<id>.diff.patch`.

States: `running`, `succeeded`, `failed`, `violated_claim`, `timeout`.

# Grok master + local offload worker

Saved from the 2026-08-23 Grok Build session. Overlay code in this repo implements steps 1–4; live `/local-offload` smoke on a real feature is still open.

## Decisions

- **Slim dedicated worker** (not a Grok subagent on the local model). Tiny tool loop against llama-server `/v1/chat/completions`.
- **Shared workspace + exclusive file claims** (not git worktrees).
- **Keep original llama-server context: `--ctx-size 131072`.** Do not set 256000/262144. Qwen 3.8 27B is native to 256k, but ~4GB leftover VRAM after a 128k load is the OOM margin for prefill, mmproj, and a filling KV cache. A one-line ctx bump would likely fail to start or OOM on the first long prompt.
- llama-server stays `GOGO.cmd` as-is: Qwen 3.8 27B UD-Q5_K_XL, port 5001, `--parallel 1`, q8 KV, `--jinja`.
- Grok (`grok-4.6`) is master: plan, hard implementation, review, full tests. Local does easy, file-bounded work only.
- **Global, opt-in.** User skill at `~/.grok/skills/local-offload`. Off by default; only `/local-offload`, an explicit ask, or `LOCAL_AI_OFFLOAD=1` turns it on.

---

## Context

Grok Build cannot be forked (`grok.exe` is closed). The way to get “Grok as master, local model as junior coder” is an overlay: Grok keeps planning, hard implementation, review, and tests; a skill teaches it to dispatch **easy, file-bounded** work to a slim local worker that talks to the llama-server you already run.

That server is already the right backend:

- `C:\Users\Admin\Documents\llama-b10514-bin-win-cuda-13.3-x64\GOGO.cmd`
- Qwen 3.8 27B (`Qwen3.8-27B-UD-Q5_K_XL.gguf`) on `http://127.0.0.1:5001`
- `--parallel 1` (one local generation at a time; GPU is fully occupied)
- 128k context, `--jinja` (OpenAI-compatible tool calling)

This repo (`GrokBuildLocalAI`) is the overlay: worker code, Grok skill, and config. Use it from any project by pointing Grok at the skill (project skill, user skill, or plugin) and `LOCAL_AI_WORKER` if the worker is not in that repo.

## How a session runs

```
User: "build X"  (or /local-offload after a plan)
                │
                ▼
        Grok (grok-4.6) — master
        • plan + classify tasks  grok | local
        • claim files for local tasks
        • do hard work itself
        • keep the GPU busy with the next easy task
        • review local diffs, run tests, take over after 2 failures
                │
                │  background: python worker/local_worker.py run --task ...
                ▼
        local-worker.py  (one at a time)
        • 5 tools: read, list, grep, apply_patch, bash
        • hard-enforces claimed_files (not just a prompt)
                │
                ▼
        llama-server :5001  (Qwen 3.8 27B)
```

Grok never blocks the GPU waiting idly if there is another easy task. If Grok finishes a hard task first, it starts the next hard one (or waits on the worker only when Grok’s own queue is empty). When the worker finishes first, Grok reviews, then immediately dispatches the next local task.

## Classification (Grok decides, policy is in the skill)

**Offload to local** — bounded, pattern-following, one or a few files:

- Tests for code that already exists (given signatures + expected behavior)
- Boilerplate copied from a neighboring file (DTOs, serializers, simple CRUD)
- CSS / simple UI that matches an existing component
- Docs, comments, changelogs
- Mechanical edits inside claimed files (rename, fill in a schema)
- Config / CI YAML that copies a known pattern

**Grok keeps** — anything that needs judgment or can break the system:

- Architecture, new subsystems, public APIs
- Subtle bugs, concurrency, security, auth
- Cross-cutting refactors
- Test infrastructure other tests depend on
- Anything that overlaps an in-flight local claim
- Anything unclear, or that needs web search

If unsure → Grok keeps it. Local is a throughput helper, not a peer.

## File-claim protocol

Each run writes `.grok/local-offload/<run-id>/`:

| File | Role |
|---|---|
| `state.json` | queues, in-flight worker, results |
| `claims.json` | who currently owns which paths |
| `tasks/<id>.json` | task spec handed to the worker |
| `tasks/<id>.status.json` | worker heartbeat + final result |
| `tasks/<id>.diff.patch` | unified diff of claimed files |

A path may belong to at most one owner at a time (Grok or a local task). The **worker process** rejects writes outside `claimed_files` and reads outside `claimed_files ∪ read_allowlist`. Grok must not edit a claimed path until that task’s status is terminal and the claim is released.

Claims are files or directory prefixes. Creating a new file is allowed only under a claimed prefix. Forbidden globs (`.env`, secrets, lockfiles unless claimed) are always denied.

`--parallel 1` on llama-server means **at most one local task running**. The local queue is serial; Grok work is concurrent with that one GPU job.

## Worker

Python 3.12 CLI. Talks to `http://127.0.0.1:5001/v1` with the model alias `Qwen3.8:27b`. Does **not** use llama-server `--agent`; it owns the tool loop via `/v1/chat/completions` + `tools`.

```
python worker/local_worker.py health
python worker/local_worker.py run --task tasks/t-003.json --status tasks/t-003.status.json
```

Task spec (what Grok writes):

```json
{
  "id": "t-003",
  "goal": "Add pytest coverage for src/foo.py matching tests/test_bar.py style",
  "claimed_files": ["tests/test_foo.py"],
  "read_allowlist": ["src/foo.py", "tests/test_bar.py", "tests/conftest.py"],
  "cwd": "<project root>",
  "constraints": ["Do not modify production code"],
  "done_when": ["tests/test_foo.py exists", "pytest tests/test_foo.py -q passes"],
  "timeout_s": 600,
  "max_steps": 40
}
```

Five tools only, so the 27B model has a chance:

1. `read_file(path)`
2. `list_dir(path)`
3. `grep(pattern, path)`
4. `apply_patch(path, old, new)` — exact-match replace, claimed files only
5. `bash(command)` — allowlisted prefixes (pytest, tsc, cargo test, npm test, python -m, git diff/status). No `git commit`, `git push`, installs, or network.

Loop: send goal + constraints + claimed/allowlist paths → model tool-calls → execute → append results → repeat until the model calls `finish(summary)` or hits `max_steps` / `timeout_s`. Then write status + a unified diff of claimed files.

Config (env, with defaults):

- `LOCAL_AI_BASE_URL=http://127.0.0.1:5001/v1`
- `LOCAL_AI_MODEL=Qwen3.8:27b`

If health check fails, the skill falls back to Grok doing all work and tells you the server is down.

## Master skill (`.grok/skills/local-offload/SKILL.md`)

Grok stays a normal Grok Build session. The skill is the dispatcher. Slash command: `/local-offload`. Also auto-invoked when the user asks to build a multi-file feature and a local server is configured.

### Dispatcher loop

```
health-check llama-server
plan (or reuse the current plan)
split into tasks with owner grok|local and claimed_files
persist state.json

while local_queue or grok_queue or local_running:
    if local idle and local_queue:
        write task json, spawn worker background, record pid/task_id
    if grok_queue:
        Grok implements the next hard task itself (own tools)
        # this occupies the turn; local runs in parallel
    elif local_running:
        wait on worker (get_command_or_subagent_output / timeout)
    else:
        break

    if worker finished:
        review_gate(task)   # claims, diff, scoped tests
        if pass: release claim
        elif attempts < 2: requeue with correction notes
        else: Grok takes the task over
        dispatch next local task immediately if queue nonempty

run full test suite
Grok fixes remaining failures
report: grok files vs local files, failures taken over, test result
```

“If Grok is done first, give the local model a new task” is the idle-GPU rule: never leave the worker idle while `local_queue` has work. Grok only waits on the worker when Grok’s own queue is empty.

### Review gate (always Grok)

After each local task:

1. Confirm status is `succeeded` and every written path is inside the claim
2. Diff of claimed files — reject if anything else changed
3. Read the diff; it must match the goal (no drive-by refactors)
4. Run scoped `done_when` tests
5. Small leftover bugs: Grok may patch them itself if they are still easy
6. Two local failures on the same task → Grok owns it

Final step is always the **full** project test suite, then Grok fixes what broke.

## Repo layout

```
GrokBuildLocalAI/
  PLAN.md                            # this file
  README.md                          # how to run llama-server + use /local-offload
  pyproject.toml
  worker/
    local_worker.py                  # CLI: health | run
    agent_loop.py
    client.py
    claims.py
    tools.py
    bash_policy.py
    schemas.py
  tests/
    test_claims.py
    test_tools_enforcement.py
    test_bash_policy.py
    test_agent_loop.py
    test_cli_health.py
  .grok/skills/local-offload/
    SKILL.md
    references/classification.md
    references/task-schema.md
  examples/task.json
```

No Grok config model section is required for the slim-worker path. README shows an optional `[model.qwen-local]` block if you later want to chat with Qwen from `/model`.

## Implementation order

1. **Claims + tools + bash policy** — done. Writes outside a claim are refused; `rm` / `git push` / unallowlisted bash refused.
2. **CLI + status files + health** — done. `health` hits `/v1/models`; `run` writes status JSON and a patch file.
3. **Agent loop** — done. Mocked tool-calling (read → patch → finish). Retry once on malformed tool JSON. Cap steps/timeout.
4. **Skill + references** — done. `/local-offload` with classification, dispatcher, review gate, fallback when server is down.
5. **Live smoke** — open. With llama-server running, dispatch a real `/local-offload` on a small multi-file change; confirm Grok does the core file, local writes a claimed test file, Grok reviews, scoped then full tests run.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| 27B emits broken tool calls | Tiny tool schema; one retry; then `failed` so Grok takes over |
| Local model edits the wrong file | OS-level claim check in `tools.py`, not just the prompt |
| Grok and worker collide | Exclusive claims; Grok skill forbids touching in-flight claims |
| Worker hangs | `timeout_s`, `max_steps`, Grok kills the background command |
| llama-server down / busy | Health check; fallback to all-Grok; serial local queue |
| `--agent` on GOGO.cmd changes API | Worker uses `/v1/chat/completions` only |
| Huge read_allowlist blows 128k | Skill: only the files the task needs; worker truncates oversize reads |
| Tests fail after merge | Final full suite is Grok’s job; local only runs scoped `done_when` |
| Bumping ctx to 256k OOMs | Keep `--ctx-size 131072` |

## What we will not do

- Fork or patch `grok.exe`
- Spawn Grok subagents with the local model
- Git worktrees (file claims instead)
- More than one local generation at a time
- Let the local model commit, push, or change unclaimed files
- Raise llama-server `--ctx-size` past 128k without a measured long-prompt run that stays off OOM

## Verification

- `python -m pytest` — 36 passed, no llama-server required
- `python worker/local_worker.py health` — succeeded against the live server (`Qwen3.8:27b`)
- Live `/local-offload` on a real feature — still open
- Negative: a task that tries to patch an unclaimed file must end `violated_claim` / `failed`, and Grok must take it over

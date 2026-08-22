---
name: local-offload
description: >
  Opt-in local llama-server worker (Qwen) for easy, file-bounded coding tasks.
  Grok stays master. OFF by default — never use on ordinary builds.
  Use ONLY when the user explicitly asks to use the local AI worker, local
  offload, Qwen worker, says to turn local offload on, or runs /local-offload.
when-to-use: >
  User explicitly requests local offload / local AI worker / Qwen worker,
  says to turn it on, or runs /local-offload. Never auto-use for normal work.
argument-hint: "(opt-in) offload easy tasks to local Qwen"
---

# Local offload

You are Grok. You plan, implement the hard work, review local diffs, and run tests. A slim local worker (not a Grok subagent) handles easy tasks behind exclusive file claims.

Read `references/classification.md` and `references/task-schema.md` next to this file if you need examples. Do not spawn Grok subagents with a local model.

## Opt-in (required)

This skill is available in every project and **off by default**.

Offload only if **at least one** is true:

1. The user ran `/local-offload` this turn (or already opted in earlier in this conversation and has not said to stop).
2. The user clearly asked in this conversation to use the local AI worker — e.g. "use local AI", "offload to Qwen", "use the local worker", "turn local offload on".
3. Environment `LOCAL_AI_OFFLOAD` is `1`, `true`, or `on` (standing enable for that process).

If none of those: **do not offload**. Do not health-check, do not spawn the worker, implement everything yourself.

"Stop using local AI" / "local offload off" cancels the opt-in for the rest of the conversation even if `LOCAL_AI_OFFLOAD` is set.

## Resolve paths (once per run)

Host commands must work in PowerShell and bash. Use `run_terminal_command`. Do not run `python3`.

Find Python: try `python`, then `py -3`. Reject any path containing `WindowsApps`. If none works, tell the user to install Python 3.12+ and stop.

`SKILL_DIR` is the directory of this `SKILL.md`. `WORKER` is the first path that exists:

1. `$env:LOCAL_AI_WORKER` / `$LOCAL_AI_WORKER` if set
2. Three parents of `SKILL_DIR` plus `worker/local_worker.py` (this repo: `<repo>/.grok/skills/local-offload`)
3. `~/.grok/local-ai/worker/local_worker.py` if the user copied the overlay there

If none exist, stop and tell the user to clone this repo and set `LOCAL_AI_WORKER` to `<clone>/worker/local_worker.py`.

Inline the absolute `PYTHON` and `WORKER` paths in every later command. Default `cwd` for the worker is the user's project root (workspace), not the overlay repo, unless the user is working in the overlay repo.

Run id: 8 lowercase hex chars (from `python -c "import secrets; print(secrets.token_hex(4))"`). `RUN_DIR` = `<workspace>/.grok/local-offload/<run-id>/`. Create `RUN_DIR/tasks/`.

## Step 0: Health check

```
<PYTHON> <WORKER> health
```

`python <WORKER>` works because the script puts the overlay repo on `sys.path`.

If it fails: tell the user llama-server is down (expected `http://127.0.0.1:5001`, start `GOGO.cmd`). Continue **without** local offload — you do every task yourself. Do not fake worker results.

If it succeeds: proceed.

## Step 1: Plan and classify

Plan the work (or reuse the current plan). Split into tasks with `owner: grok | local` using `references/classification.md`. If unsure, `owner: grok`.

Assign `claimed_files` to every local task. Rules:

- A path belongs to at most one owner at a time (you or one local task)
- Local claims must not overlap each other or the files you are about to edit
- Prefer exact files over directory prefixes
- Keep `read_allowlist` to the few files the worker needs

Write `RUN_DIR/claims.json` and `RUN_DIR/state.json` (queues, in-flight worker, results). Update them after every dispatch and completion.

## Step 2: Dispatcher loop

llama-server is `--parallel 1`. At most **one** local worker at a time. Keep the GPU busy: if the local queue is nonempty and no worker is running, dispatch immediately.

```
while local_queue or grok_queue or local_running:
    if local idle and local_queue:
        write tasks/<id>.json (absolute cwd, see references/task-schema.md)
        start worker in background:
          <PYTHON> <WORKER> run --task <task.json> --status <status.json>
        record the background task_id
    if grok_queue:
        Implement the next hard task yourself with your own tools.
        Do not edit any path in an in-flight local claim.
    elif local_running:
        Wait with get_command_or_subagent_output on the worker task_id.
    else:
        break

    if worker finished:
        review_gate (Step 3)
        if local_queue: dispatch next immediately
```

Never idle the worker while `local_queue` has work. Only wait on the worker when your own grok queue is empty.

Do not `sleep` to poll. Use `get_command_or_subagent_output` with `timeout_ms`. If the worker exceeds `timeout_s` in the task JSON, `kill_command_or_subagent` and mark the task `timeout`.

## Step 3: Review gate (always you)

After each local task:

1. Read `tasks/<id>.status.json`. Accept only `state: succeeded` plus a diff that stays inside the claim.
2. Read `tasks/<id>.diff.patch`. Reject `violated_claim`, edits outside `claimed_files`, or drive-by refactors.
3. Run the scoped `done_when` checks (usually a single test file).
4. Small leftover bugs in claimed files: you may patch them yourself.
5. Same task failed twice (`failed` / `violated_claim` / `timeout` / review reject) → you take it over. Release the claim first.
6. On pass: release the claim in `claims.json`.

## Step 4: Full tests

When both queues are empty and no worker is running, run the **full** project test suite. You fix remaining failures. Re-queue to local only if the fix is still an easy, claimed, disjoint task.

## Step 5: Report

Tell the user:

- run id
- files you wrote vs files the local worker wrote
- tasks you took over
- full test result
- if health failed, that everything was Grok-only

## Fallback

No llama-server, worker crash, or repeated `violated_claim` → you do the work. Local is a throughput helper, not a requirement.

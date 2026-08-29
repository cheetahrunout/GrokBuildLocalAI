# Grok Build + local offload

Grok stays the master (plan, hard implementation, review, tests). Easy, file-bounded tasks go to a slim worker that talks to a local OpenAI-compatible server (llama-server, Ollama, LM Studio, …).

This is an overlay, not a fork of `grok.exe`. Architecture: [PLAN.md](PLAN.md).

**Off by default.** Ordinary Grok builds stay Grok-only until you opt in.

## Install (any machine)

```bash
git clone https://github.com/cheetahrunout/GrokBuildLocalAI.git
```

Point Grok at the skill (pick one):

**A. Extra skill path** (keeps the clone as the source of truth):

```toml
# ~/.grok/config.toml
[skills]
paths = ["~/GrokBuildLocalAI/.grok/skills"]
```

Use the real clone path. Three parents of `SKILL.md` then resolve to `worker/local_worker.py`.

**B. Copy into user skills:**

```bash
cp -r GrokBuildLocalAI/.grok/skills/local-offload ~/.grok/skills/local-offload
```

Then set the worker (Windows: `setx`, Unix: shell profile):

```bash
LOCAL_AI_WORKER=/path/to/GrokBuildLocalAI/worker/local_worker.py
```

Restart Grok (or wait a few seconds) so it reloads skills. Confirm with `grok inspect` — you should see `local-offload`.

## Opt in

Turn it on for a session with **one** of:

```
/local-offload
```

- Ask in chat: "use the local AI worker", "offload to Qwen", "turn local offload on"
- Standing enable: `LOCAL_AI_OFFLOAD=1` (Windows: `setx LOCAL_AI_OFFLOAD 1`)

Stop with "stop using local AI" / "local offload off".

## Requirements

- [Grok Build](https://grok.com)
- Python 3.12+
- A local OpenAI-compatible server on `http://127.0.0.1:5001/v1` (override with `LOCAL_AI_BASE_URL` / `LOCAL_AI_MODEL`)
- `--parallel 1` is assumed (one local generation at a time)

Example llama-server: Qwen 3.8 27B, `--ctx-size 131072`, `--jinja`, alias `Qwen3.8:27b`. Keep 128k context unless you have measured a larger window without OOM.

If the server is down, Grok does the work itself.

## What Grok does when opted in

1. Ping `python worker/local_worker.py health`
2. Split work into `grok` vs `local`
3. Claim files so the two never edit the same path
4. Do hard work itself while the GPU does one easy task
5. Review the local diff, run scoped tests, then the full suite

## Worker CLI

```bash
python worker/local_worker.py health
python worker/local_worker.py run --task examples/task.json --status .grok/local-offload/demo.status.json
```

Env defaults:

- `LOCAL_AI_BASE_URL=http://127.0.0.1:5001/v1`
- `LOCAL_AI_MODEL=Qwen3.8:27b`

## Tests (no GPU)

```bash
python -m pytest
```

## Optional: chat with the local model from Grok

Not required for offload.

```toml
[model.qwen-local]
model = "Qwen3.8:27b"
base_url = "http://127.0.0.1:5001/v1"
name = "Qwen 3.8 27B (local)"
context_window = 131072
```

## Also in this repo

`bricklink-cart` — fills a BrickLink shopping cart from a CSV part list (new parts, sellers who ship to you, colour checked against the page). Unrelated to the local worker; see [BRICKLINK_CART.md](BRICKLINK_CART.md).

```bash
python -m bricklink_cart check examples/lego_namen.csv
python -m bricklink_cart run examples/lego_namen.csv        # dry run
```

## License

MIT

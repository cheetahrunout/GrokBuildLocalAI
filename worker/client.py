"""OpenAI-compatible chat client for llama-server."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "http://127.0.0.1:5001/v1"
DEFAULT_MODEL = "Qwen3.8:27b"


def base_url() -> str:
    return os.environ.get("LOCAL_AI_BASE_URL", DEFAULT_BASE_URL).rstrip("/")


def model_name() -> str:
    return os.environ.get("LOCAL_AI_MODEL", DEFAULT_MODEL)


class LLMError(RuntimeError):
    """HTTP or protocol error talking to the local model."""


def _request(method: str, url: str, body: dict[str, Any] | None = None, timeout: float = 120.0) -> dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:2000]
        raise LLMError(f"HTTP {exc.code} from {url}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"could not reach {url}: {exc.reason}") from exc
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMError(f"non-JSON response from {url}: {raw[:500]}") from exc
    if not isinstance(parsed, dict):
        raise LLMError(f"expected JSON object from {url}")
    return parsed


def health() -> dict[str, Any]:
    url = f"{base_url()}/models"
    return _request("GET", url, timeout=5.0)


def chat_completions(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    *,
    temperature: float = 0.2,
    timeout: float = 180.0,
) -> dict[str, Any]:
    body = {
        "model": model_name(),
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": temperature,
        "stream": False,
    }
    return _request("POST", f"{base_url()}/chat/completions", body, timeout=timeout)

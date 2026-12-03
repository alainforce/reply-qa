"""Layer 2: light LLM via OpenRouter (stdlib only).

An LLM client here is just a callable ``(system_prompt, user_prompt) -> str``.
Tests inject fake callables, so they never touch the network.
"""

from __future__ import annotations

import json
import queue
import threading
import urllib.error
import urllib.request

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "nvidia/nemotron-3.5-lightning:free"


class LLMError(Exception):
    """Any failure of the LLM layer. `kind` is a short machine-readable tag."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


def make_openrouter_client(api_key: str, model: str = DEFAULT_MODEL, http_timeout_s: float = 10.0):
    """Return a callable that sends one chat completion and returns the text."""

    def call(system_prompt: str, user_prompt: str) -> str:
        body = {
            "model": model,
            "temperature": 0,
            "max_tokens": 300,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            # Ask reasoning-capable models not to spend the budget on thinking.
            "reasoning": {"enabled": False},
        }
        req = urllib.request.Request(
            OPENROUTER_URL,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "X-Title": "repli-qa phishing-kalkani router",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=http_timeout_s) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:  # never echo headers (they hold the key)
            raise LLMError("http_error", f"HTTP {e.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LLMError("network_error", type(e).__name__) from None
        try:
            return payload["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            err = payload.get("error", {}) if isinstance(payload, dict) else {}
            raise LLMError("bad_response", str(err.get("message", ""))[:120]) from None

    call.model = model  # type: ignore[attr-defined]
    return call


def call_with_timeout(fn, timeout_s: float, *args):
    """Run fn(*args) in a daemon thread; raise LLMError('timeout') if it overruns."""
    q: queue.Queue = queue.Queue(maxsize=1)

    def runner():
        try:
            q.put(("ok", fn(*args)))
        except Exception as e:  # noqa: BLE001 - every failure becomes a fallback
            q.put(("err", e))

    threading.Thread(target=runner, daemon=True).start()
    try:
        status, value = q.get(timeout=timeout_s)
    except queue.Empty:
        raise LLMError("timeout", f">{int(timeout_s * 1000)} ms") from None
    if status == "err":
        if isinstance(value, LLMError):
            raise value
        raise LLMError("client_error", type(value).__name__)
    return value


def _reject_duplicate_keys(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise LLMError("invalid_json", "duplicate keys")
    return dict(pairs)


def parse_llm_json(text: str) -> dict:
    """Strict: the whole reply must be exactly one JSON object.

    No extraction from surrounding prose, no ``` fences, no duplicate keys,
    no NaN/Infinity. Only leading/trailing whitespace is tolerated.
    """
    if not isinstance(text, str) or not text.strip():
        raise LLMError("empty_output")
    s = text.strip()
    if not (s.startswith("{") and s.endswith("}")):
        raise LLMError("invalid_json", "reply is not a bare JSON object")
    try:
        obj = json.loads(s, object_pairs_hook=_reject_duplicate_keys, parse_constant=_no_constants)
    except json.JSONDecodeError:
        raise LLMError("invalid_json", "decode error") from None
    if not isinstance(obj, dict):
        raise LLMError("invalid_json", "not an object")
    return obj


def _no_constants(name: str):
    raise LLMError("invalid_json", f"non-standard constant {name}")

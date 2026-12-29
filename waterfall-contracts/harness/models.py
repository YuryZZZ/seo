"""Chat-completions model adapters for the evaluation harness (standard library only).

Every model is a callable (system, user) -> str. Endpoint, key and model name are
read from environment variables at call time, so no provider is named here.
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Callable, Dict, List, Optional

ModelFn = Callable[[str, str], str]

REDACTED = "[REDACTED]"


class NotConfigured(RuntimeError):
    """A required environment variable is unset or empty. The message names variables only."""


class ModelError(RuntimeError):
    """The endpoint call failed or returned an unexpected shape. Never contains the key."""


def _default_transport(url: str, headers: Dict[str, str], body: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    """HTTPS POST of a JSON body; returns the parsed JSON response."""
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


# Tests replace this module attribute with a fake. chat_model looks it up at call time.
TRANSPORT: Callable[[str, Dict[str, str], Dict[str, Any], float], Dict[str, Any]] = _default_transport


def _redact(text: str, secrets: List[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return text


def _read_settings(base_url_env: str, api_key_env: str, model_env: str) -> Dict[str, str]:
    names = [base_url_env, api_key_env, model_env]
    values = {name: os.environ.get(name, "") for name in names}
    missing = [name for name in names if not values[name]]
    if missing:
        raise NotConfigured("missing environment variable(s): " + ", ".join(missing))
    return {"base_url": values[base_url_env], "api_key": values[api_key_env], "model": values[model_env]}


def chat_model(
    base_url_env: str,
    api_key_env: str,
    model_env: str,
    *,
    temperature: float = 0.0,
    max_tokens: int = 4000,
    timeout: float = 120,
) -> ModelFn:
    """Return a (system, user) -> str callable for any chat-completions-compatible endpoint."""

    def call(system: str, user: str) -> str:
        settings = _read_settings(base_url_env, api_key_env, model_env)
        url = settings["base_url"].rstrip("/") + "/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": "Bearer " + settings["api_key"],
        }
        body = {
            "model": settings["model"],
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        secrets = [settings["api_key"], headers["Authorization"]]

        # Raise outside the except block so no chained exception keeps the raw text.
        failure: Optional[str] = None
        response: Any = None
        try:
            response = TRANSPORT(url, headers, body, timeout)
        except Exception as exc:  # noqa: BLE001 - re-raised below, redacted
            failure = _redact(f"{type(exc).__name__}: {exc}", secrets)
        if failure is not None:
            raise ModelError("chat request failed: " + failure)

        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ModelError("unexpected response shape: no choices[0].message.content") from None
        if not isinstance(content, str):
            raise ModelError("unexpected response shape: message content is not a string")
        return content

    return call


def from_env(prefix: str) -> ModelFn:
    """Shorthand: chat_model(f"{prefix}_BASE_URL", f"{prefix}_API_KEY", f"{prefix}_MODEL")."""
    return chat_model(f"{prefix}_BASE_URL", f"{prefix}_API_KEY", f"{prefix}_MODEL")


def counting(model: ModelFn) -> ModelFn:
    """Wrap a model and record usage in `.stats`: calls, input_chars, output_chars."""
    stats: Dict[str, int] = {"calls": 0, "input_chars": 0, "output_chars": 0}

    def wrapper(system: str, user: str) -> str:
        stats["calls"] += 1
        stats["input_chars"] += len(system) + len(user)
        output = model(system, user)
        if isinstance(output, str):
            stats["output_chars"] += len(output)
        return output

    wrapper.stats = stats  # type: ignore[attr-defined]
    return wrapper

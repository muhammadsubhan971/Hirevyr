"""Small synchronous gateway for configurable chat providers."""

from __future__ import annotations

import os
from typing import Any

import httpx
from dotenv import load_dotenv


MAX_TOKENS = 1024
TIMEOUT_S = 60.0


class GatewayError(Exception):
    """A provider request could not be completed."""

    def __init__(self, message: str, exception_type: str = "GatewayError", http_status: int | None = None):
        super().__init__(message)
        self.exception_type = exception_type
        self.http_status = http_status


def _settings() -> tuple[str, str, str, str]:
    load_dotenv()
    provider = os.getenv("AI_PROVIDER", "fake").strip().lower()
    model = os.getenv("AI_MODEL", "").strip()
    api_key = os.getenv("AI_API_KEY", "").strip()
    base_url = os.getenv("AI_BASE_URL", "").strip().rstrip("/")
    return provider, model, api_key, base_url


def _response(text: str, input_tokens: int, output_tokens: int, provider: str, model: str) -> dict[str, Any]:
    return {
        "text": text,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "provider": provider,
        "model": model,
    }


def text_response(text: str, messages: list[dict[str, str]], system: str) -> dict[str, Any]:
    """Build the usual provider response envelope for a locally generated reply."""
    provider, model, _, _ = _settings()
    input_tokens = max(1, (len(system) + sum(len(item["content"]) for item in messages) + 3) // 4)
    output_tokens = max(1, (len(text) + 3) // 4)
    return _response(text, input_tokens, output_tokens, provider, model or provider)


def chat(messages: list[dict[str, str]], system: str) -> dict[str, Any]:
    provider, model, api_key, base_url = _settings()
    if provider == "fake":
        text = "Fake response"
        input_tokens = max(1, (len(system) + sum(len(item["content"]) for item in messages) + 3) // 4)
        return _response(text, input_tokens, 3, provider, model or "fake")
    if provider not in {"anthropic", "openai_compatible"} or not model or not api_key:
        raise GatewayError("AI provider is not configured")

    if provider == "anthropic":
        url = f"{base_url or 'https://api.anthropic.com'}/v1/messages"
        headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
        payload = {"model": model, "system": system, "messages": messages, "max_tokens": MAX_TOKENS}
    else:
        url = f"{base_url or 'https://api.openai.com/v1'}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}"}
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system}, *messages],
        }
        payload["max_completion_tokens" if not base_url else "max_tokens"] = MAX_TOKENS

    try:
        with httpx.Client(timeout=TIMEOUT_S) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
        if provider == "anthropic":
            text = "".join(block.get("text", "") for block in data["content"] if block.get("type") == "text")
            usage = data.get("usage", {})
            input_tokens = int(usage.get("input_tokens", 0))
            output_tokens = int(usage.get("output_tokens", 0))
        else:
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            input_tokens = int(usage.get("prompt_tokens", 0))
            output_tokens = int(usage.get("completion_tokens", 0))
        if not isinstance(text, str) or not text.strip():
            raise GatewayError("AI provider returned empty text", "EmptyReply")
        return _response(text, input_tokens, output_tokens, provider, model)
    except GatewayError:
        raise
    except Exception as exc:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
        raise GatewayError("AI provider request failed", type(exc).__name__, status) from exc

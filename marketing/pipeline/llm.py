"""Claude-kutsut rakenteisella tulosteella (Pydantic-skeema).

Käyttää palvelinpuolen fallbackia: jos malli kieltäytyy, API yrittää automaattisesti
toisella mallilla. Kaikki kutsut lokitetaan (tokenit), jotta kulut näkyvät.
"""
from __future__ import annotations

from typing import TypeVar

import anthropic
from pydantic import BaseModel

from .settings import env
from .state import log

T = TypeVar("T", bound=BaseModel)
_client: anthropic.Anthropic | None = None


def available() -> bool:
    from .settings import CONFIG
    if not CONFIG.get("claude", {}).get("use_api", True):
        return False
    return bool(env("ANTHROPIC_API_KEY") or env("ANTHROPIC_AUTH_TOKEN"))


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(max_retries=4)
    return _client


class LLMError(RuntimeError):
    pass


def structured(*, model: str, system: str, prompt: str, schema: type[T], effort: str = "high",
               max_tokens: int = 32000, tag: str = "llm") -> T:
    try:
        with client().beta.messages.stream(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
            output_format=schema,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            msg = stream.get_final_message()
    except anthropic.RateLimitError as e:
        raise LLMError(f"rate limit: {e}") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"API {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError(f"yhteysvirhe: {e}") from e

    log(f"{tag}.usage", model=msg.model, input=msg.usage.input_tokens, output=msg.usage.output_tokens,
        stop=msg.stop_reason)
    if msg.stop_reason == "refusal":
        raise LLMError("malli kieltäytyi")
    if msg.stop_reason == "max_tokens":
        raise LLMError("vastaus katkesi (max_tokens)")
    parsed = getattr(msg, "parsed_output", None)
    if parsed is None:
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        parsed = schema.model_validate_json(text)
    return parsed

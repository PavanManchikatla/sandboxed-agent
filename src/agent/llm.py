"""LLM client wrapper.

Exposes a small ``LLMClient`` protocol that the loop talks to. The real
implementation (``AnthropicLLM``) calls ``Anthropic.messages.create`` and
normalises the response into plain dicts so the loop never touches SDK
objects directly. ``ScriptedLLM`` is a deterministic stand-in for tests.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class LLMResponse:
    """Provider-agnostic response.

    ``content_blocks`` is a list of dicts. Each block has ``type`` of either
    ``"text"`` (with ``text``) or ``"tool_use"`` (with ``id``, ``name``,
    ``input``). Mirrors the Anthropic API exactly so we can pass it back
    into ``messages`` as the assistant turn without translation.
    """

    content_blocks: list[dict[str, Any]]
    stop_reason: str = ""
    usage: dict[str, int] = field(default_factory=dict)

    @property
    def tool_uses(self) -> list[dict[str, Any]]:
        return [b for b in self.content_blocks if b.get("type") == "tool_use"]

    @property
    def text(self) -> str:
        return "".join(
            b.get("text", "") for b in self.content_blocks if b.get("type") == "text"
        )


class LLMClient(Protocol):
    def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int = 4096,
    ) -> LLMResponse: ...


class AnthropicLLM:
    """Thin wrapper around the Anthropic SDK."""

    def __init__(self, model: str, api_key: str | None = None) -> None:
        try:
            from anthropic import Anthropic
        except ImportError as e:  # pragma: no cover
            raise RuntimeError(
                "The `anthropic` package is required. Install with `pip install anthropic`."
            ) from e
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Export it or pass api_key= to AnthropicLLM."
            )
        self.model = model
        self._client = Anthropic(api_key=key)

    def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int = 4096,
    ) -> LLMResponse:
        resp = self._client.messages.create(
            model=self.model,
            system=system,
            messages=messages,
            tools=tools,
            max_tokens=max_tokens,
        )
        blocks: list[dict[str, Any]] = []
        for b in resp.content:
            if b.type == "text":
                blocks.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": b.id,
                        "name": b.name,
                        "input": b.input,
                    }
                )
        return LLMResponse(
            content_blocks=blocks,
            stop_reason=resp.stop_reason or "",
            usage={
                "input_tokens": getattr(resp.usage, "input_tokens", 0),
                "output_tokens": getattr(resp.usage, "output_tokens", 0),
            },
        )


class ScriptedLLM:
    """Returns ``LLMResponse`` objects in order. For tests and replay."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int = 4096,
    ) -> LLMResponse:
        # Deep-copy the messages list. The caller (the loop) appends to the
        # same list after this call returns; without copying, every recorded
        # call would alias the final state and tests couldn't tell turns
        # apart. Do not "optimise" this away.
        self.calls.append(
            {
                "system": system,
                "messages": copy.deepcopy(messages),
                "tools": tools,
                "max_tokens": max_tokens,
            }
        )
        if not self._responses:
            raise AssertionError(
                f"ScriptedLLM exhausted after {len(self.calls)} call(s); "
                f"last messages tail: {messages[-1] if messages else 'n/a'}"
            )
        return self._responses.pop(0)


# --- helpers for building scripted responses ---------------------------------


def text_block(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def tool_use_block(tool_id: str, name: str, **input_kwargs: Any) -> dict[str, Any]:
    return {
        "type": "tool_use",
        "id": tool_id,
        "name": name,
        "input": dict(input_kwargs),
    }


def scripted_response(
    *blocks: dict[str, Any], stop_reason: str = "tool_use"
) -> LLMResponse:
    return LLMResponse(content_blocks=list(blocks), stop_reason=stop_reason)

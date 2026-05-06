"""Centralised settings. Anything tuneable from the CLI lives here."""

from __future__ import annotations

import os
from dataclasses import dataclass


DEFAULT_MODEL = "claude-sonnet-4-6"


@dataclass
class Config:
    model: str = DEFAULT_MODEL
    max_turns: int = 10
    exec_timeout_s: int = 30
    mem_mb: int = 512
    cpus: float = 1.0
    image: str = "sandboxed-agent:latest"
    network: bool = False
    max_tokens: int = 4096
    api_key: str | None = None  # falls back to $ANTHROPIC_API_KEY

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            model=os.environ.get("AGENT_MODEL", DEFAULT_MODEL),
            api_key=os.environ.get("ANTHROPIC_API_KEY"),
        )

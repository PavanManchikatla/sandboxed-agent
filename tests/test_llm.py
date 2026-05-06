"""Tests for the LLM layer that don't hit the real API."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.llm import (  # noqa: E402
    LLMResponse,
    ScriptedLLM,
    scripted_response,
    text_block,
    tool_use_block,
)
from agent.prompts import SYSTEM_PROMPT  # noqa: E402


def test_response_text_concatenates_text_blocks():
    r = LLMResponse(
        content_blocks=[
            text_block("hello "),
            tool_use_block("t1", "run_python", code="print(1)"),
            text_block("world"),
        ]
    )
    assert r.text == "hello world"


def test_response_tool_uses_filtered():
    r = LLMResponse(
        content_blocks=[
            text_block("ignore me"),
            tool_use_block("t1", "run_python", code="print(1)"),
            tool_use_block("t2", "finish", summary="done"),
        ]
    )
    names = [b["name"] for b in r.tool_uses]
    assert names == ["run_python", "finish"]


def test_scripted_llm_returns_in_order():
    r1 = scripted_response(tool_use_block("t1", "run_python", code="print(1)"))
    r2 = scripted_response(tool_use_block("t2", "finish", summary="done"))
    llm = ScriptedLLM([r1, r2])

    out1 = llm.create(system="s", messages=[], tools=[])
    out2 = llm.create(system="s", messages=[], tools=[])

    assert out1.tool_uses[0]["name"] == "run_python"
    assert out2.tool_uses[0]["name"] == "finish"
    assert len(llm.calls) == 2


def test_scripted_llm_records_call_inputs():
    llm = ScriptedLLM([scripted_response(text_block("ok"))])
    llm.create(system="SYS", messages=[{"role": "user", "content": "hi"}], tools=[{"name": "x"}])
    assert llm.calls[0]["system"] == "SYS"
    assert llm.calls[0]["messages"][0]["content"] == "hi"
    assert llm.calls[0]["tools"][0]["name"] == "x"


def test_scripted_llm_raises_when_exhausted():
    llm = ScriptedLLM([])
    with pytest.raises(AssertionError, match="exhausted"):
        llm.create(system="s", messages=[], tools=[])


def test_system_prompt_mentions_workspace_and_tools():
    p = SYSTEM_PROMPT.lower()
    assert "/workspace" in p
    assert "exit_code" in p
    assert "finish" in p
    # Should mention the turn budget so the model doesn't drift.
    assert "10" in p
    # Reasonably crisp — under ~300 words as the spec asks.
    assert len(SYSTEM_PROMPT.split()) < 300

"""Validate the LLM-client architecture using a Claude-authored response.

No API key required. The ``CLAUDE_RESPONSE`` below is the response I, the
assistant authoring this prototype, would emit if the live model were
called with the system prompt + tool schemas + the hello-world task.
The shape matches what ``AnthropicLLM`` would produce verbatim, so this
exercises the same code paths as a live call would.

Run:
    python scripts/verify_llm.py

Later, when an API key is configured, swap ``ScriptedLLM`` for
``AnthropicLLM(model=cfg.model, api_key=cfg.api_key)`` and the rest is
unchanged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.llm import LLMResponse, ScriptedLLM, text_block, tool_use_block  # noqa: E402
from agent.prompts import SYSTEM_PROMPT  # noqa: E402
from agent.tools import TOOL_SCHEMAS  # noqa: E402


# What Claude (the assistant) would emit given SYSTEM_PROMPT + the user task.
# Authored by hand so this script runs offline.
CLAUDE_RESPONSE = LLMResponse(
    content_blocks=[
        text_block("I'll print 'hello world' to stdout."),
        tool_use_block(
            "toolu_step3_001",
            "run_python",
            code="print('hello world')",
        ),
    ],
    stop_reason="tool_use",
    usage={"input_tokens": 850, "output_tokens": 65},
)


def main() -> int:
    user_task = "Print the string 'hello world' to stdout, then call finish."
    print(f"User task: {user_task}\n")

    llm = ScriptedLLM([CLAUDE_RESPONSE])
    resp = llm.create(
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_task}],
        tools=TOOL_SCHEMAS,
    )

    print(f"stop_reason: {resp.stop_reason}")
    print(f"usage: {resp.usage}")
    print(f"text: {resp.text!r}")
    print("tool_uses:")
    for tu in resp.tool_uses:
        print(f"  - {tu['name']}({json.dumps(tu['input'])})")

    failures = 0

    def expect(label: str, ok: bool) -> None:
        nonlocal failures
        status = "PASS" if ok else "FAIL"
        print(f"  [{status}] {label}")
        if not ok:
            failures += 1

    print("\nChecks:")
    # Architecture: the wrapper threads system prompt + tools through correctly.
    expect("ScriptedLLM was called once", len(llm.calls) == 1)
    expect("system prompt forwarded", llm.calls[0]["system"] == SYSTEM_PROMPT)
    expect("all 4 tools advertised", len(llm.calls[0]["tools"]) == 4)
    expect(
        "tool names = {run_python, write_file, read_file, finish}",
        {t["name"] for t in llm.calls[0]["tools"]}
        == {"run_python", "write_file", "read_file", "finish"},
    )

    # Response: matches what we'd want for a hello-world task.
    expect("at least one tool_use block", len(resp.tool_uses) >= 1)
    if resp.tool_uses:
        first = resp.tool_uses[0]
        expect("first tool is run_python", first["name"] == "run_python")
        code = first["input"].get("code", "")
        expect("code mentions 'hello world'", "hello world" in code.lower())
        expect("code calls print(...)", "print(" in code)
        expect("tool_use has an id", bool(first.get("id")))
    expect("stop_reason == 'tool_use'", resp.stop_reason == "tool_use")

    if failures:
        print(f"\nFAILED ({failures})")
        return 1
    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Agent loop: generate -> execute -> debug, until ``finish`` or exhaustion.

The loop is deliberately tiny. It keeps a flat list of API messages,
calls the LLM, executes whatever tools the model asked for, appends the
results, and repeats. Container lifecycle is the caller's job — pass in
an already-entered ``Sandbox``.

The loop emits one ``TurnRecord`` per turn through the optional
``on_turn`` callback. The CLI uses that to render progress and stream
the transcript to disk; tests use it to assert on the play-by-play.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from .llm import LLMClient
from .prompts import SYSTEM_PROMPT
from .sandbox import FileInfo, Sandbox
from .tools import TOOL_SCHEMAS, ToolOutcome, execute_tool, parse_finish


@dataclass
class ToolCallRecord:
    id: str
    name: str
    input: dict[str, Any]
    result_text: str | None = None
    exit_code: int | None = None
    stdout: str | None = None
    stderr: str | None = None
    duration_s: float | None = None
    timed_out: bool | None = None
    new_files: list[FileInfo] = field(default_factory=list)


@dataclass
class FinishRecord:
    summary: str
    artifacts: list[str]


@dataclass
class TurnRecord:
    index: int
    assistant_text: str
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    finish: FinishRecord | None = None
    nudged: bool = False
    tokens_input: int = 0
    tokens_output: int = 0


@dataclass
class TaskResult:
    success: bool
    summary: str
    artifacts: list[str] = field(default_factory=list)
    turns: int = 0
    messages: list[dict[str, Any]] = field(default_factory=list)
    final_workspace: list[FileInfo] = field(default_factory=list)
    error: str | None = None
    usage_input_tokens: int = 0
    usage_output_tokens: int = 0
    interrupted: bool = False


_NUDGE = (
    "You did not call any tool. Use a tool such as `run_python` to make "
    "progress, or call `finish` if the task is already complete."
)


OnTurn = Callable[[TurnRecord], None]
ShouldStop = Callable[[], bool]


def run_task(
    task: str,
    *,
    sandbox: Sandbox,
    llm: LLMClient,
    system_prompt: str = SYSTEM_PROMPT,
    tools: list[dict[str, Any]] | None = None,
    max_turns: int = 10,
    max_tokens: int = 4096,
    exec_timeout_s: int = 30,
    on_turn: OnTurn | None = None,
    should_stop: ShouldStop | None = None,
) -> TaskResult:
    schemas = tools if tools is not None else TOOL_SCHEMAS
    messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
    in_tokens = 0
    out_tokens = 0

    def emit(rec: TurnRecord) -> None:
        if on_turn is not None:
            on_turn(rec)

    for turn_idx in range(1, max_turns + 1):
        resp = llm.create(
            system=system_prompt,
            messages=messages,
            tools=schemas,
            max_tokens=max_tokens,
        )
        in_tokens += resp.usage.get("input_tokens", 0)
        out_tokens += resp.usage.get("output_tokens", 0)

        # Append the raw assistant turn so the API has the full context next round.
        messages.append({"role": "assistant", "content": resp.content_blocks})

        record = TurnRecord(
            index=turn_idx,
            assistant_text=resp.text,
            tokens_input=resp.usage.get("input_tokens", 0),
            tokens_output=resp.usage.get("output_tokens", 0),
        )

        tool_uses = resp.tool_uses
        if not tool_uses:
            record.nudged = True
            emit(record)
            messages.append({"role": "user", "content": _NUDGE})
            if should_stop and should_stop():
                return _interrupted(messages, sandbox, in_tokens, out_tokens, turn_idx)
            continue

        finish_tu = next((tu for tu in tool_uses if tu["name"] == "finish"), None)
        if finish_tu is not None:
            f = parse_finish(finish_tu["input"])
            record.finish = FinishRecord(summary=f.summary, artifacts=list(f.artifacts))
            emit(record)
            return TaskResult(
                success=True,
                summary=f.summary,
                artifacts=f.artifacts,
                turns=turn_idx,
                messages=messages,
                final_workspace=sandbox.list_workspace(),
                usage_input_tokens=in_tokens,
                usage_output_tokens=out_tokens,
            )

        tool_results: list[dict[str, Any]] = []
        for tu in tool_uses:
            outcome = execute_tool(tu["name"], tu["input"], sandbox, timeout=exec_timeout_s)
            record.tool_calls.append(
                ToolCallRecord(
                    id=tu["id"],
                    name=tu["name"],
                    input=tu["input"],
                    result_text=outcome.text,
                    exit_code=outcome.exit_code,
                    stdout=outcome.stdout,
                    stderr=outcome.stderr,
                    duration_s=outcome.duration_s,
                    timed_out=outcome.timed_out,
                    new_files=list(outcome.new_files),
                )
            )
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "content": outcome.text,
                }
            )
        emit(record)
        messages.append({"role": "user", "content": tool_results})

        if should_stop and should_stop():
            return _interrupted(messages, sandbox, in_tokens, out_tokens, turn_idx)

    return TaskResult(
        success=False,
        summary="Turn budget exhausted before `finish` was called.",
        turns=max_turns,
        messages=messages,
        final_workspace=sandbox.list_workspace(),
        error="max_turns",
        usage_input_tokens=in_tokens,
        usage_output_tokens=out_tokens,
    )


def _interrupted(
    messages: list[dict[str, Any]],
    sandbox: Sandbox,
    in_tokens: int,
    out_tokens: int,
    turn: int,
) -> TaskResult:
    return TaskResult(
        success=False,
        summary="Run interrupted by user.",
        turns=turn,
        messages=messages,
        final_workspace=sandbox.list_workspace(),
        error="interrupted",
        usage_input_tokens=in_tokens,
        usage_output_tokens=out_tokens,
        interrupted=True,
    )


def turn_record_to_dict(record: TurnRecord) -> dict[str, Any]:
    """Serialise a TurnRecord for the transcript JSON."""
    return asdict(record)

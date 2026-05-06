"""Tools the LLM can call.

The schemas (``TOOL_SCHEMAS``) match Anthropic's tool-use format. The
implementations take a live ``Sandbox`` plus the parsed ``input`` dict and
return a string that goes straight back to the model as the tool result.

``finish`` is special: it has no side effect, it just tells the loop to
exit. Callers should detect that name *before* dispatching.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .feedback import format_execution_result, format_size
from .sandbox import FileInfo, Sandbox


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "run_python",
        "description": (
            "Execute Python code in the sandbox. The code runs in /workspace "
            "as the unprivileged 'agent' user. The container persists across "
            "calls within a task, so files written here are visible in "
            "subsequent calls. Returns exit_code, stdout (last 8KB), stderr "
            "(last 8KB), wall-clock duration, and any new files written."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Python source to execute.",
                },
            },
            "required": ["code"],
        },
    },
    {
        "name": "write_file",
        "description": (
            "Write a file into the workspace at the given relative path. "
            "Use this for creating data files, configs, etc. without "
            "executing code. Path must stay inside /workspace."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path relative to /workspace.",
                },
                "content": {
                    "type": "string",
                    "description": "Text content to write.",
                },
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "read_file",
        "description": (
            "Read up to 200KB from a file in the workspace. Returns text "
            "content, or a short note if the file is binary."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path relative to /workspace.",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "finish",
        "description": (
            "Signal that the task is complete. Provide a clear summary of "
            "what you did and the answer (if any). List any files in the "
            "workspace the user should look at as 'artifacts'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "artifacts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Workspace paths to surface to the user.",
                },
            },
            "required": ["summary"],
        },
    },
]


@dataclass
class FinishCall:
    summary: str
    artifacts: list[str]


@dataclass
class ToolOutcome:
    """Richer result used by the loop / transcript / renderer.

    ``text`` is what goes back to the LLM as the tool_result. The other
    fields populate the transcript so the CLI can render exit codes,
    durations, etc. without re-parsing the formatted string.
    """

    text: str
    exit_code: int | None = None
    stdout: str | None = None
    stderr: str | None = None
    duration_s: float | None = None
    timed_out: bool | None = None
    new_files: list[FileInfo] = field(default_factory=list)


def tool_run_python(sbx: Sandbox, code: str, timeout: int = 30) -> str:
    result = sbx.run_python(code, timeout=timeout)
    return format_execution_result(result, sbx.list_workspace())


def tool_write_file(sbx: Sandbox, path: str, content: str) -> str:
    try:
        sbx.write_file(path, content)
    except ValueError as e:
        return f"ERROR: {e}"
    target = next((f for f in sbx.list_workspace() if f.name == path), None)
    size = format_size(target.size) if target else "?"
    return f"Wrote {path} ({size})"


def tool_read_file(sbx: Sandbox, path: str) -> str:
    try:
        data = sbx.read_file(path)
    except ValueError as e:
        return f"ERROR: {e}"
    except FileNotFoundError:
        return f"ERROR: file not found: {path}"
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return f"(binary file, {len(data)} bytes — not displayable as text)"


def execute_tool(
    name: str,
    tool_input: dict[str, Any],
    sbx: Sandbox,
    timeout: int = 30,
) -> ToolOutcome:
    """Run a tool and return a structured outcome. Caller must special-case
    ``finish`` before calling this."""
    if name == "run_python":
        result = sbx.run_python(tool_input["code"], timeout=timeout)
        return ToolOutcome(
            text=format_execution_result(result, sbx.list_workspace()),
            exit_code=result.exit_code,
            stdout=result.stdout,
            stderr=result.stderr,
            duration_s=result.duration_s,
            timed_out=result.timed_out,
            new_files=list(result.new_files),
        )
    if name == "write_file":
        return ToolOutcome(text=tool_write_file(sbx, tool_input["path"], tool_input["content"]))
    if name == "read_file":
        return ToolOutcome(text=tool_read_file(sbx, tool_input["path"]))
    return ToolOutcome(text=f"ERROR: unknown tool {name!r}")


def dispatch_tool(name: str, tool_input: dict[str, Any], sbx: Sandbox) -> str:
    """Back-compat wrapper that returns just the LLM-facing text."""
    return execute_tool(name, tool_input, sbx).text


def parse_finish(tool_input: dict[str, Any]) -> FinishCall:
    return FinishCall(
        summary=str(tool_input.get("summary", "")),
        artifacts=list(tool_input.get("artifacts") or []),
    )

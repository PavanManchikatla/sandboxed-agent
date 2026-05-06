"""Format ``ExecutionResult`` and friends into strings the LLM can read.

The shape and order matters — the model uses these strings to decide what
to do next, so the format optimises for: error tail visible, file changes
obvious, no surprise ambiguity (empty output is labelled, not blank).
"""

from __future__ import annotations

from .sandbox import ExecutionResult, FileInfo


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def format_files(files: list[FileInfo]) -> str:
    if not files:
        return "(none)"
    return ", ".join(f"{f.name} ({format_size(f.size)})" for f in files)


def format_execution_result(
    result: ExecutionResult, workspace_files: list[FileInfo]
) -> str:
    parts: list[str] = []
    if result.timed_out:
        parts.append(
            f"TIMED OUT after {result.duration_s:.1f}s — process killed"
        )
    parts.append(f"exit_code: {result.exit_code}")
    parts.append(f"duration: {result.duration_s:.2f}s")
    parts.append("")
    parts.append("stdout:")
    parts.append("---")
    parts.append(result.stdout if result.stdout.strip() else "(empty)")
    parts.append("---")
    parts.append("")
    parts.append("stderr:")
    parts.append("---")
    parts.append(result.stderr if result.stderr.strip() else "(empty)")
    parts.append("---")
    parts.append("")
    parts.append(f"new_files: {format_files(result.new_files)}")
    parts.append(f"workspace_files: {format_files(workspace_files)}")
    return "\n".join(parts)

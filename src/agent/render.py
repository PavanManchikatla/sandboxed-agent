"""Rich rendering of turns. Kept dumb so the CLI just calls render_turn(rec).

Two rules from the design notes:
1. Render the *progress*, not a log dump. Full stdout/stderr is in the
   transcript file — the terminal shows what just happened.
2. Per turn: tool call (name + truncated code) + result one-liner.
"""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text

from .feedback import format_size
from .loop import ToolCallRecord, TurnRecord


_CODE_LINE_LIMIT = 20


def _truncate_code(code: str, limit: int = _CODE_LINE_LIMIT) -> str:
    lines = code.splitlines()
    if len(lines) <= limit:
        return code
    return "\n".join(lines[:limit]) + f"\n# ... [{len(lines) - limit} more lines]"


def _exit_color(exit_code: int | None, timed_out: bool | None) -> str:
    if timed_out:
        return "yellow"
    if exit_code == 0:
        return "green"
    if exit_code is None:
        return "white"
    return "red"


def _first_nonempty_line(s: str) -> str:
    for line in s.splitlines():
        if line.strip():
            return line.strip()
    return ""


def render_tool_call(call: ToolCallRecord, turn_index: int, console: Console) -> None:
    title_parts = [f"Turn {turn_index}", call.name]
    if call.duration_s is not None:
        title_parts.append(f"{call.duration_s:.2f}s")
    if call.exit_code is not None:
        title_parts.append(f"exit {call.exit_code}")
    if call.timed_out:
        title_parts.append("TIMED OUT")
    title = " · ".join(title_parts)
    color = _exit_color(call.exit_code, call.timed_out)

    if call.name == "run_python":
        code = _truncate_code(str(call.input.get("code", "")))
        body: object = Syntax(code, "python", theme="monokai", line_numbers=False, word_wrap=False)
    elif call.name == "write_file":
        path = call.input.get("path", "")
        preview = str(call.input.get("content", ""))
        if len(preview) > 200:
            preview = preview[:200] + "…"
        body = Text(f"path: {path}\n---\n{preview}", style="dim")
    elif call.name == "read_file":
        body = Text(f"path: {call.input.get('path', '')}", style="dim")
    else:
        body = Text(repr(call.input)[:300], style="dim")

    console.print(Panel(body, title=title, border_style=color, title_align="left"))

    # Subtitle: one-line consequence.
    bits: list[str] = []
    if call.new_files:
        names = ", ".join(f"{f.name} ({format_size(f.size)})" for f in call.new_files[:5])
        bits.append(f"new files: {names}")
    if call.exit_code not in (None, 0) and call.stderr:
        first = _first_nonempty_line(call.stderr)
        if first:
            # Show only the LAST stderr line if the model is going to debug from it.
            tail = call.stderr.strip().splitlines()
            if tail:
                bits.append(f"stderr tail: {tail[-1][:160]}")
    if bits:
        console.print("  " + "  ·  ".join(bits), style="dim")


def render_turn(record: TurnRecord, console: Console) -> None:
    if record.nudged:
        console.print(
            f"[dim]Turn {record.index}: model emitted text only — nudging.[/dim]"
        )
        return

    if record.finish is not None:
        artifacts = ", ".join(record.finish.artifacts) or "(none)"
        body = Text()
        body.append(record.finish.summary + "\n\n", style="bold")
        body.append(f"artifacts: {artifacts}", style="dim")
        console.print(
            Panel(body, title=f"Turn {record.index} · finish", border_style="green", title_align="left")
        )
        return

    for call in record.tool_calls:
        render_tool_call(call, record.index, console)


def render_header(task: str, model: str, console: Console) -> None:
    console.print(f"[bold]Task[/bold]  {task}")
    console.print(f"[dim]Model: {model}[/dim]\n")


def render_footer(
    *,
    success: bool,
    error: str | None,
    turns: int,
    tokens_in: int,
    tokens_out: int,
    artifacts_dir: str | None,
    console: Console,
) -> None:
    if success:
        console.print(f"\n[green]✓ Done[/green] in {turns} turn(s).")
    elif error == "interrupted":
        console.print(f"\n[yellow]⚠ Interrupted[/yellow] after {turns} turn(s).")
    else:
        console.print(f"\n[red]✗ Failed[/red] after {turns} turn(s) — {error or 'unknown'}.")
    console.print(f"[dim]Tokens: in={tokens_in}, out={tokens_out}[/dim]")
    if artifacts_dir:
        console.print(f"[dim]Output dir: {artifacts_dir}[/dim]")

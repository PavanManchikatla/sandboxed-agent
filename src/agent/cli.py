"""CLI entry point: ``agent run "task..."``.

Wraps the loop with: output-dir bookkeeping, streaming transcript,
Rich rendering, signal handling (graceful first Ctrl-C, force on second),
and artifact copy *before* sandbox teardown.

Exit codes:
    0  success
    1  agent failure (turn budget, interrupted, runtime error in code)
    2  infrastructure failure (Docker down, API key missing, bad input)
"""

from __future__ import annotations

import shutil
import signal
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from .config import Config
from .llm import AnthropicLLM, LLMClient
from .loop import TaskResult, TurnRecord, run_task
from .render import render_footer, render_header, render_turn
from .sandbox import Sandbox, SandboxError
from .transcript import TranscriptWriter


app = typer.Typer(add_completion=False, no_args_is_help=True)


class StopController:
    """First Ctrl-C requests graceful stop after the current turn.
    Second restores the default handler so KeyboardInterrupt unwinds
    the stack and tears the container down."""

    def __init__(self, console: Console) -> None:
        self.stop_requested = False
        self._original: object | None = None
        self._console = console

    def __enter__(self) -> "StopController":
        self._original = signal.signal(signal.SIGINT, self._handle)
        return self

    def __exit__(self, *exc) -> None:
        if self._original is not None:
            signal.signal(signal.SIGINT, self._original)  # type: ignore[arg-type]

    def _handle(self, signum, frame) -> None:  # noqa: ARG002
        if self.stop_requested:
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            self._console.print(
                "\n[red]Force-killing — container will be torn down.[/red]"
            )
            raise KeyboardInterrupt
        self.stop_requested = True
        self._console.print(
            "\n[yellow]Stopping after current turn (Ctrl-C again to force kill).[/yellow]"
        )


def _make_output_dir(custom: Path | None) -> Path:
    if custom is not None:
        custom.mkdir(parents=True, exist_ok=True)
        return custom
    base = Path.cwd() / "agent-output"
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = base / ts
    out.mkdir(parents=True, exist_ok=True)
    return out


def _copy_artifacts(
    artifacts: list[str], workspace: Path, artifacts_dir: Path, console: Console
) -> None:
    """Copy named files out of the workspace BEFORE the container goes down."""
    for name in artifacts:
        src = (workspace / name).resolve()
        try:
            src.relative_to(workspace.resolve())
        except ValueError:
            console.print(f"[yellow]Skipping artifact outside workspace: {name}[/yellow]")
            continue
        if not src.is_file():
            console.print(f"[yellow]Artifact not found: {name}[/yellow]")
            continue
        dst = artifacts_dir / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def run_with_llm(
    task: str,
    *,
    llm: LLMClient,
    cfg: Config,
    output_dir: Path,
    inputs: list[Path] | None = None,
    console: Console | None = None,
) -> tuple[TaskResult | None, int]:
    """Run a task using the supplied LLM client. Returns (result, exit_code).

    Pulled out of ``run`` so demo scripts can drive the same path with a
    ``ScriptedLLM``.
    """
    console = console or Console()
    output_dir.mkdir(parents=True, exist_ok=True)

    artifacts_dir = output_dir / "artifacts"
    artifacts_dir.mkdir(exist_ok=True)
    (output_dir / "task.txt").write_text(task.rstrip() + "\n")

    workspace = output_dir / "workspace"
    workspace.mkdir(exist_ok=True)

    for inp in inputs or []:
        if not inp.is_file():
            console.print(f"[red]Input file not found: {inp}[/red]")
            return None, 2
        shutil.copy2(inp, workspace / inp.name)

    transcript = TranscriptWriter(
        output_dir / "transcript.json",
        task=task,
        model=cfg.model,
        config={
            "max_turns": cfg.max_turns,
            "exec_timeout_s": cfg.exec_timeout_s,
            "mem_mb": cfg.mem_mb,
            "cpus": cfg.cpus,
            "network": cfg.network,
            "image": cfg.image,
        },
    )

    render_header(task, cfg.model, console)

    def on_turn(rec: TurnRecord) -> None:
        transcript.append_turn(rec)
        render_turn(rec, console)

    result: TaskResult | None = None
    try:
        with Sandbox(
            image=cfg.image,
            workspace=workspace,
            network=cfg.network,
            mem_mb=cfg.mem_mb,
            cpus=cfg.cpus,
        ) as sbx:
            with StopController(console) as stopper:
                result = run_task(
                    task,
                    sandbox=sbx,
                    llm=llm,
                    max_turns=cfg.max_turns,
                    max_tokens=cfg.max_tokens,
                    exec_timeout_s=cfg.exec_timeout_s,
                    on_turn=on_turn,
                    should_stop=lambda: stopper.stop_requested,
                )
            _copy_artifacts(result.artifacts, workspace, artifacts_dir, console)
    except SandboxError as e:
        console.print(f"[red]Sandbox error: {e}[/red]")
        return None, 2
    except KeyboardInterrupt:
        console.print("\n[red]Force-killed; container torn down.[/red]")
        return None, 1

    transcript.finalize(result)
    render_footer(
        success=result.success,
        error=result.error,
        turns=result.turns,
        tokens_in=result.usage_input_tokens,
        tokens_out=result.usage_output_tokens,
        artifacts_dir=str(output_dir),
        console=console,
    )
    return result, (0 if result.success else 1)


@app.command()
def run(
    task: Optional[str] = typer.Argument(
        None, help="The task to run. Omit and pass --file to load from disk."
    ),
    file: Optional[Path] = typer.Option(
        None, "--file", "-f", help="Read task from file."
    ),
    inputs: Optional[list[Path]] = typer.Option(
        None, "--input", "-i", help="File(s) to copy into the workspace before running."
    ),
    max_turns: int = typer.Option(10, "--max-turns", help="LLM turn budget."),
    network: bool = typer.Option(False, "--network", help="Allow outbound network."),
    timeout: int = typer.Option(30, "--timeout", help="Per-call exec timeout (s)."),
    model: Optional[str] = typer.Option(None, "--model", help="Override model name."),
    output_dir: Optional[Path] = typer.Option(
        None, "--output-dir", "-o", help="Custom output directory."
    ),
):
    """Run an agent task end-to-end."""
    console = Console()

    if file is not None:
        if not file.is_file():
            console.print(f"[red]Task file not found: {file}[/red]")
            raise typer.Exit(2)
        task_text = file.read_text().strip()
    elif task:
        task_text = task
    else:
        console.print("[red]Provide a task as an argument or with --file.[/red]")
        raise typer.Exit(2)

    cfg = Config.from_env()
    if model:
        cfg.model = model
    cfg.max_turns = max_turns
    cfg.exec_timeout_s = timeout
    cfg.network = network

    try:
        llm: LLMClient = AnthropicLLM(model=cfg.model, api_key=cfg.api_key)
    except RuntimeError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    out_dir = _make_output_dir(output_dir)
    _, code = run_with_llm(
        task_text,
        llm=llm,
        cfg=cfg,
        output_dir=out_dir,
        inputs=list(inputs or []),
        console=console,
    )
    raise typer.Exit(code)


if __name__ == "__main__":
    app()

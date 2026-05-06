"""Pure formatter tests — no Docker required."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.feedback import format_execution_result, format_files, format_size  # noqa: E402
from agent.sandbox import ExecutionResult, FileInfo  # noqa: E402


def test_format_size_units():
    assert format_size(0) == "0 B"
    assert format_size(512) == "512 B"
    assert format_size(2048) == "2.0 KB"
    assert format_size(2 * 1024 * 1024) == "2.0 MB"


def test_format_files_empty():
    assert format_files([]) == "(none)"


def test_format_files_listed():
    files = [FileInfo("a.csv", 1024, 0.0), FileInfo("b.png", 2048, 0.0)]
    assert format_files(files) == "a.csv (1.0 KB), b.png (2.0 KB)"


def test_format_execution_result_success():
    r = ExecutionResult(
        exit_code=0,
        stdout="hello\n",
        stderr="",
        duration_s=0.123,
        timed_out=False,
        new_files=[FileInfo("out.txt", 5, 0.0)],
    )
    out = format_execution_result(r, [FileInfo("out.txt", 5, 0.0)])
    assert "exit_code: 0" in out
    assert "duration: 0.12s" in out
    assert "hello" in out
    assert "(empty)" in out  # stderr empty
    assert "new_files: out.txt (5 B)" in out
    assert "TIMED OUT" not in out


def test_format_execution_result_error_preserves_traceback():
    r = ExecutionResult(
        exit_code=1,
        stdout="",
        stderr="Traceback (most recent call last):\n  ...\nZeroDivisionError: division by zero\n",
        duration_s=0.05,
        timed_out=False,
    )
    out = format_execution_result(r, [])
    assert "exit_code: 1" in out
    assert "ZeroDivisionError" in out
    assert "new_files: (none)" in out
    assert "workspace_files: (none)" in out


def test_format_execution_result_timeout_flagged():
    r = ExecutionResult(
        exit_code=124,
        stdout="",
        stderr="",
        duration_s=30.4,
        timed_out=True,
    )
    out = format_execution_result(r, [])
    assert out.startswith("TIMED OUT after 30.4s")
    assert "exit_code: 124" in out


def test_format_execution_result_empty_outputs_labelled():
    r = ExecutionResult(
        exit_code=0,
        stdout="",
        stderr="",
        duration_s=0.01,
        timed_out=False,
    )
    out = format_execution_result(r, [])
    # Both stdout and stderr blocks present and labelled empty.
    assert out.count("(empty)") == 2

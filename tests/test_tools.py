"""Integration tests for the tool layer. Requires Docker + sandbox image."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.tools import (  # noqa: E402
    TOOL_SCHEMAS,
    dispatch_tool,
    parse_finish,
    tool_read_file,
    tool_run_python,
    tool_write_file,
)


def test_schemas_advertise_four_tools():
    names = {t["name"] for t in TOOL_SCHEMAS}
    assert names == {"run_python", "write_file", "read_file", "finish"}


def test_run_python_success(sandbox):
    out = tool_run_python(sandbox, "print('hello tools')")
    assert "exit_code: 0" in out
    assert "hello tools" in out


def test_run_python_error_surfaces_traceback(sandbox):
    out = tool_run_python(sandbox, "raise ValueError('boom')")
    assert "exit_code: 1" in out
    assert "ValueError: boom" in out


def test_run_python_lists_new_files(sandbox):
    out = tool_run_python(
        sandbox, "open('artifact.txt', 'w').write('made by agent')"
    )
    assert "exit_code: 0" in out
    assert "artifact.txt" in out  # appears in new_files line


def test_write_then_read_roundtrip(sandbox):
    write_msg = tool_write_file(sandbox, "notes.txt", "alpha\nbeta\n")
    assert write_msg.startswith("Wrote notes.txt")

    read_msg = tool_read_file(sandbox, "notes.txt")
    assert read_msg == "alpha\nbeta\n"


def test_write_file_blocks_path_traversal(sandbox):
    msg = tool_write_file(sandbox, "../escape.txt", "nope")
    assert msg.startswith("ERROR")


def test_read_file_missing(sandbox):
    msg = tool_read_file(sandbox, "does_not_exist.txt")
    assert msg.startswith("ERROR")
    assert "does_not_exist.txt" in msg


def test_read_file_binary_returns_note(sandbox):
    sandbox.write_file("blob.bin", b"\x00\x01\x02\xff\xfe")
    msg = tool_read_file(sandbox, "blob.bin")
    assert msg.startswith("(binary file")


def test_dispatch_run_python(sandbox):
    out = dispatch_tool("run_python", {"code": "print(2 + 2)"}, sandbox)
    assert "exit_code: 0" in out
    assert "4" in out


def test_dispatch_unknown_tool(sandbox):
    out = dispatch_tool("frobnicate", {}, sandbox)
    assert out.startswith("ERROR: unknown tool")


def test_parse_finish_with_artifacts():
    f = parse_finish({"summary": "done", "artifacts": ["a.png", "b.csv"]})
    assert f.summary == "done"
    assert f.artifacts == ["a.png", "b.csv"]


def test_parse_finish_without_artifacts():
    f = parse_finish({"summary": "done"})
    assert f.summary == "done"
    assert f.artifacts == []


def test_files_persist_across_run_python_calls(sandbox):
    # Step 1: write a value to a file.
    out1 = tool_run_python(sandbox, "open('seed.txt', 'w').write('42')")
    assert "exit_code: 0" in out1
    # Step 2: read that file from a separate exec.
    out2 = tool_run_python(sandbox, "print(open('seed.txt').read())")
    assert "exit_code: 0" in out2
    assert "42" in out2

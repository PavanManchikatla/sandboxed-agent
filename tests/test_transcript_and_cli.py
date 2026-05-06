"""Tests for transcript schema, on_turn callback, and CLI plumbing.

These exercise ``run_with_llm`` (the programmatic entry the CLI calls
into) using ``ScriptedLLM`` so we don't hit the real API.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.cli import run_with_llm  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.llm import ScriptedLLM, scripted_response, text_block, tool_use_block  # noqa: E402
from agent.loop import TurnRecord, run_task  # noqa: E402


def _cfg() -> Config:
    return Config(image="sandboxed-agent:latest", max_turns=10)


# --- on_turn callback ------------------------------------------------------


def test_on_turn_fires_per_turn_with_finish(sandbox):
    responses = [
        scripted_response(
            text_block("step 1"),
            tool_use_block("tu_1", "run_python", code="print('a')"),
        ),
        scripted_response(
            tool_use_block("tu_2", "finish", summary="ok"),
        ),
    ]
    captured: list[TurnRecord] = []
    run_task(
        "test on_turn",
        sandbox=sandbox,
        llm=ScriptedLLM(responses),
        on_turn=captured.append,
    )

    assert len(captured) == 2
    assert captured[0].index == 1
    assert captured[0].assistant_text == "step 1"
    assert len(captured[0].tool_calls) == 1
    assert captured[0].tool_calls[0].name == "run_python"
    assert captured[0].tool_calls[0].exit_code == 0
    assert captured[0].finish is None

    assert captured[1].index == 2
    assert captured[1].finish is not None
    assert captured[1].finish.summary == "ok"


def test_on_turn_marks_nudged_turns(sandbox):
    responses = [
        scripted_response(text_block("just thinking aloud")),
        scripted_response(tool_use_block("tu_2", "finish", summary="done")),
    ]
    captured: list[TurnRecord] = []
    run_task(
        "test nudge record",
        sandbox=sandbox,
        llm=ScriptedLLM(responses),
        on_turn=captured.append,
    )
    assert captured[0].nudged is True
    assert captured[0].tool_calls == []
    assert captured[1].nudged is False


def test_should_stop_breaks_after_current_turn(sandbox):
    # Five run_python responses, but should_stop returns True after turn 1.
    keep_going = scripted_response(
        tool_use_block("tu_x", "run_python", code="print('hi')")
    )
    triggered = {"count": 0}

    def stop():
        triggered["count"] += 1
        return triggered["count"] >= 1  # request stop on first check

    result = run_task(
        "should stop early",
        sandbox=sandbox,
        llm=ScriptedLLM([keep_going] * 5),
        should_stop=stop,
        max_turns=5,
    )
    assert result.interrupted is True
    assert result.error == "interrupted"
    assert result.turns == 1


# --- transcript schema -----------------------------------------------------


def test_transcript_schema_after_successful_run(tmp_path):
    responses = [
        scripted_response(
            text_block("write a file then finish"),
            tool_use_block(
                "tu_1",
                "run_python",
                code="open('out.txt', 'w').write('hi from agent')",
            ),
        ),
        scripted_response(
            tool_use_block(
                "tu_2",
                "finish",
                summary="Wrote out.txt",
                artifacts=["out.txt"],
            ),
        ),
    ]
    cfg = _cfg()
    result, code = run_with_llm(
        "Write a small file",
        llm=ScriptedLLM(responses),
        cfg=cfg,
        output_dir=tmp_path,
    )
    assert code == 0
    assert result is not None and result.success

    transcript_path = tmp_path / "transcript.json"
    assert transcript_path.is_file()
    data = json.loads(transcript_path.read_text())

    # Top-level shape.
    for key in (
        "task",
        "started_at",
        "ended_at",
        "model",
        "config",
        "result",
        "turns",
        "interrupted",
    ):
        assert key in data, f"missing top-level key {key!r}"

    assert data["task"] == "Write a small file"
    assert data["interrupted"] is False
    assert data["result"]["success"] is True
    assert data["result"]["artifacts"] == ["out.txt"]
    assert data["result"]["turns"] == 2
    assert data["result"]["tokens"] == {"input": 0, "output": 0}

    # Per-turn shape.
    assert len(data["turns"]) == 2
    t0 = data["turns"][0]
    for key in ("index", "assistant_text", "tool_calls", "finish", "nudged"):
        assert key in t0
    assert t0["index"] == 1
    assert len(t0["tool_calls"]) == 1
    tc = t0["tool_calls"][0]
    for key in (
        "id",
        "name",
        "input",
        "result_text",
        "exit_code",
        "stdout",
        "stderr",
        "duration_s",
        "timed_out",
        "new_files",
    ):
        assert key in tc, f"missing tool_call key {key!r}"
    assert tc["exit_code"] == 0
    assert tc["timed_out"] is False
    assert any(f["name"] == "out.txt" for f in tc["new_files"])

    t1 = data["turns"][1]
    assert t1["finish"] == {"summary": "Wrote out.txt", "artifacts": ["out.txt"]}


def test_artifacts_copied_to_output_dir(tmp_path):
    responses = [
        scripted_response(
            tool_use_block(
                "tu_1",
                "run_python",
                code=(
                    "open('a.txt', 'w').write('alpha')\n"
                    "open('b.txt', 'w').write('beta')\n"
                ),
            ),
        ),
        scripted_response(
            tool_use_block(
                "tu_2",
                "finish",
                summary="wrote both",
                artifacts=["a.txt", "b.txt"],
            ),
        ),
    ]
    result, code = run_with_llm(
        "make two files",
        llm=ScriptedLLM(responses),
        cfg=_cfg(),
        output_dir=tmp_path,
    )
    assert code == 0
    artifacts_dir = tmp_path / "artifacts"
    assert (artifacts_dir / "a.txt").read_text() == "alpha"
    assert (artifacts_dir / "b.txt").read_text() == "beta"


def test_input_files_copied_into_workspace(tmp_path):
    src = tmp_path / "input.csv"
    src.write_text("id,value\n1,42\n2,84\n")

    out = tmp_path / "out"
    responses = [
        scripted_response(
            tool_use_block(
                "tu_1",
                "run_python",
                code=(
                    "import pandas as pd\n"
                    "df = pd.read_csv('input.csv')\n"
                    "print('rows:', len(df))\n"
                    "print('sum:', df['value'].sum())\n"
                ),
            ),
        ),
        scripted_response(
            tool_use_block("tu_2", "finish", summary="done"),
        ),
    ]
    result, code = run_with_llm(
        "Sum the input.csv",
        llm=ScriptedLLM(responses),
        cfg=_cfg(),
        output_dir=out,
        inputs=[src],
    )
    assert code == 0
    # The model saw the actual numbers in the tool_result.
    transcript = json.loads((out / "transcript.json").read_text())
    stdout = transcript["turns"][0]["tool_calls"][0]["stdout"]
    assert "rows: 2" in stdout
    assert "sum: 126" in stdout


def test_failure_returns_exit_code_one(tmp_path):
    keep_going = scripted_response(
        tool_use_block("tu_x", "run_python", code="print('hi')")
    )
    result, code = run_with_llm(
        "never finish",
        llm=ScriptedLLM([keep_going] * 3),
        cfg=Config(image="sandboxed-agent:latest", max_turns=3),
        output_dir=tmp_path,
    )
    assert code == 1
    assert result is not None
    assert result.error == "max_turns"


def test_missing_input_returns_exit_code_two(tmp_path):
    result, code = run_with_llm(
        "task",
        llm=ScriptedLLM([]),
        cfg=_cfg(),
        output_dir=tmp_path,
        inputs=[Path("/nonexistent/does-not-exist.csv")],
    )
    assert code == 2
    assert result is None


# --- transcript persists partial state on early exit -----------------------


def test_transcript_flushed_per_turn(tmp_path):
    """Even before finalize(), each turn is on disk after it completes."""
    responses = [
        scripted_response(
            tool_use_block("tu_1", "run_python", code="print('one')"),
        ),
        scripted_response(
            tool_use_block("tu_2", "run_python", code="print('two')"),
        ),
        scripted_response(
            tool_use_block("tu_3", "finish", summary="done"),
        ),
    ]
    seen_per_turn: list[int] = []

    # Wrap the LLM so we can read the transcript file mid-run.
    real_llm = ScriptedLLM(responses)
    transcript_path = tmp_path / "transcript.json"

    class PeekingLLM:
        def create(self, **kw):
            if transcript_path.is_file():
                seen_per_turn.append(
                    len(json.loads(transcript_path.read_text())["turns"])
                )
            return real_llm.create(**kw)

    run_with_llm(
        "stream test",
        llm=PeekingLLM(),
        cfg=_cfg(),
        output_dir=tmp_path,
    )
    # Calls 2 and 3 happen AFTER turns 1 and 2 are flushed.
    # (Call 1 sees an empty turns list since no turn has finished yet.)
    assert seen_per_turn == [0, 1, 2]

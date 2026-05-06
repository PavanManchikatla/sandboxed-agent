"""End-to-end loop tests using ScriptedLLM (Claude-as-LLM authored responses).

These actually execute Python inside the sandbox container, so they
validate the whole stack: loop -> tools -> sandbox -> back to model.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.llm import ScriptedLLM, scripted_response, text_block, tool_use_block  # noqa: E402
from agent.loop import run_task  # noqa: E402


def _last_user_content(call: dict) -> list:
    last = call["messages"][-1]
    assert last["role"] == "user"
    return last["content"]


# 1. Print 1..10 — the simplest two-turn task.
def test_print_one_to_ten(sandbox):
    responses = [
        scripted_response(
            text_block("I'll print numbers 1 through 10."),
            tool_use_block(
                "tu_1",
                "run_python",
                code="for i in range(1, 11):\n    print(i)",
            ),
        ),
        scripted_response(
            text_block("All numbers printed."),
            tool_use_block(
                "tu_2", "finish", summary="Printed numbers 1 through 10."
            ),
        ),
    ]
    llm = ScriptedLLM(responses)
    result = run_task("Print numbers 1 to 10", sandbox=sandbox, llm=llm)

    assert result.success
    assert result.turns == 2
    assert "1 through 10" in result.summary

    # Turn-2 input must contain a tool_result with stdout from turn 1.
    tr = _last_user_content(llm.calls[1])
    assert tr[0]["type"] == "tool_result"
    assert tr[0]["tool_use_id"] == "tu_1"
    body = tr[0]["content"]
    assert "exit_code: 0" in body
    # All ten numbers should be in the captured stdout.
    for n in range(1, 11):
        assert f"\n{n}\n" in body or body.startswith(f"{n}\n") or f">\n{n}\n" in body


# 2. Monte Carlo pi.
def test_monte_carlo_pi(sandbox):
    code = (
        "import random\n"
        "random.seed(0)\n"
        "n = 100_000\n"
        "inside = 0\n"
        "for _ in range(n):\n"
        "    x, y = random.random(), random.random()\n"
        "    if x*x + y*y <= 1.0:\n"
        "        inside += 1\n"
        "pi_est = 4 * inside / n\n"
        "print(pi_est)\n"
    )
    responses = [
        scripted_response(
            text_block("Monte Carlo with 100k samples."),
            tool_use_block("tu_1", "run_python", code=code),
        ),
        scripted_response(
            tool_use_block(
                "tu_2",
                "finish",
                summary="Estimated pi via 100k Monte Carlo samples.",
            ),
        ),
    ]
    llm = ScriptedLLM(responses)
    result = run_task(
        "Estimate pi via Monte Carlo with 100k samples",
        sandbox=sandbox,
        llm=llm,
    )

    assert result.success
    body = _last_user_content(llm.calls[1])[0]["content"]
    assert "exit_code: 0" in body
    m = re.search(r"3\.\d+", body)
    assert m is not None
    pi_est = float(m.group())
    assert 3.10 < pi_est < 3.18


# 3. Multi-turn: create CSV, then plot it. Validates file persistence
#    between turns AND that the resulting PNG is real.
def test_csv_then_plot(sandbox):
    csv_code = (
        "import pandas as pd, random\n"
        "random.seed(42)\n"
        "regions = ['N', 'S', 'E', 'W']\n"
        "rows = [{'region': random.choice(regions), 'revenue': random.randint(100, 1000)} for _ in range(100)]\n"
        "pd.DataFrame(rows).to_csv('sales.csv', index=False)\n"
        "print('rows', len(rows))\n"
    )
    plot_code = (
        "import matplotlib\n"
        "matplotlib.use('Agg')\n"
        "import matplotlib.pyplot as plt\n"
        "import pandas as pd\n"
        "df = pd.read_csv('sales.csv')\n"
        "totals = df.groupby('region')['revenue'].sum().sort_values()\n"
        "fig, ax = plt.subplots()\n"
        "totals.plot(kind='bar', ax=ax)\n"
        "ax.set_title('Revenue per region')\n"
        "plt.tight_layout()\n"
        "plt.savefig('plot.png')\n"
        "print(totals.to_dict())\n"
    )
    responses = [
        scripted_response(
            text_block("Step 1: synthesise the CSV."),
            tool_use_block("tu_1", "run_python", code=csv_code),
        ),
        scripted_response(
            text_block("Step 2: aggregate and plot."),
            tool_use_block("tu_2", "run_python", code=plot_code),
        ),
        scripted_response(
            tool_use_block(
                "tu_3",
                "finish",
                summary="Wrote sales.csv (100 rows) and plot.png.",
                artifacts=["sales.csv", "plot.png"],
            ),
        ),
    ]
    llm = ScriptedLLM(responses)
    result = run_task(
        "Create 100 rows of fake sales data and plot revenue per region as plot.png",
        sandbox=sandbox,
        llm=llm,
    )

    assert result.success
    assert result.turns == 3
    assert set(result.artifacts) == {"sales.csv", "plot.png"}

    files = {f.name for f in sandbox.list_workspace()}
    assert "sales.csv" in files
    assert "plot.png" in files

    # PNG magic bytes — confirms matplotlib actually wrote a real image.
    png_head = sandbox.read_file("plot.png", max_bytes=8)
    assert png_head[:8] == b"\x89PNG\r\n\x1a\n"


# 4. Finish on the very first turn — no run_python at all.
def test_finish_in_first_turn(sandbox):
    responses = [
        scripted_response(
            tool_use_block("tu_1", "finish", summary="Nothing to do.")
        ),
    ]
    llm = ScriptedLLM(responses)
    result = run_task("noop", sandbox=sandbox, llm=llm)

    assert result.success
    assert result.turns == 1
    assert result.artifacts == []


# 5. Turn-budget exhaustion when the model never calls finish.
def test_max_turns_exhausted(sandbox):
    keep_going = scripted_response(
        tool_use_block("tu_x", "run_python", code="print('hi')")
    )
    llm = ScriptedLLM([keep_going] * 5)
    result = run_task("loop forever", sandbox=sandbox, llm=llm, max_turns=5)

    assert not result.success
    assert result.error == "max_turns"
    assert result.turns == 5


# 6. Nudge when a turn produces only text.
def test_nudge_on_text_only_turn(sandbox):
    responses = [
        scripted_response(text_block("hmm let me think")),
        scripted_response(tool_use_block("tu_2", "finish", summary="ok")),
    ]
    llm = ScriptedLLM(responses)
    result = run_task("test the nudge path", sandbox=sandbox, llm=llm)

    assert result.success
    # The 2nd LLM call must have seen a nudge as the trailing user message.
    nudge_msg = llm.calls[1]["messages"][-1]
    assert nudge_msg["role"] == "user"
    assert isinstance(nudge_msg["content"], str)
    assert "tool" in nudge_msg["content"].lower()


# 7. Error in turn 1 -> recovery in turn 2. (Light Step-5 preview.)
def test_recovers_from_runtime_error(sandbox):
    # Real input file with a typo'd column ('vlue' instead of 'value').
    sandbox.write_file("data.csv", "id,vlue\n1,10\n2,20\n3,30\n")

    bad_code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data.csv')\n"
        "print(df['value'].sum())\n"  # KeyError
    )
    good_code = (
        "import pandas as pd\n"
        "df = pd.read_csv('data.csv')\n"
        "print('cols:', list(df.columns))\n"
        "print('sum:', df['vlue'].sum())\n"
    )

    responses = [
        scripted_response(
            text_block("I'll sum the value column."),
            tool_use_block("tu_1", "run_python", code=bad_code),
        ),
        scripted_response(
            text_block(
                "KeyError on 'value'. Inspecting actual column names — "
                "looks like the header is 'vlue' (typo). Adjusting."
            ),
            tool_use_block("tu_2", "run_python", code=good_code),
        ),
        scripted_response(
            tool_use_block(
                "tu_3",
                "finish",
                summary="Sum is 60. The column is misspelled 'vlue' in the input.",
            ),
        ),
    ]
    llm = ScriptedLLM(responses)
    result = run_task("Sum the value column in data.csv", sandbox=sandbox, llm=llm)

    assert result.success
    assert result.turns == 3

    # Turn-2 input must show the KeyError from turn 1.
    body_2 = _last_user_content(llm.calls[1])[0]["content"]
    assert "KeyError" in body_2

    # Turn-3 input must show the recovered sum.
    body_3 = _last_user_content(llm.calls[2])[0]["content"]
    assert "exit_code: 0" in body_3
    assert "60" in body_3

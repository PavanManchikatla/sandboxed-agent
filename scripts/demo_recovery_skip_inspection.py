"""Credibility test for the recovery demo.

Same malformed CSV, same downstream task — but the agent never inspects
the file. After turn 1's KeyError, it jumps straight to ``skiprows=2``
based on the suspicious column name ``'Q3 2025 Sales Export'`` and the
``shape: (11, 1)`` it saw in stdout. Skips the "open() and look" beat.

If this also succeeds, the canonical demo is showing one valid path
among several — honest framing for the README. If only the inspecting
version succeeds, the inspection beat is load-bearing and that's worth
saying out loud.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.cli import run_with_llm  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.llm import ScriptedLLM, scripted_response, text_block, tool_use_block  # noqa: E402


TURN_1_TEXT = (
    "I'll load sales.csv, find the top 3 customers by revenue, and save "
    "a bar chart as top3.png in one pass."
)

TURN_1_CODE = """\
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

df = pd.read_csv('sales.csv')
print('shape:', df.shape)
print(df.head())

top3 = df.nlargest(3, 'revenue')[['name', 'revenue']]
print('Top 3:')
print(top3.to_string(index=False))

fig, ax = plt.subplots(figsize=(7, 4))
ax.bar(top3['name'], top3['revenue'])
ax.set_title('Top 3 customers by revenue')
ax.set_ylabel('Revenue ($)')
plt.tight_layout()
plt.savefig('top3.png')
print('saved top3.png')
"""


# Skip the inspection beat. Turn 2 jumps straight to skiprows=2 based on
# what was already visible in turn 1's stdout: shape (11, 1), column
# named "Q3 2025 Sales Export", which screams "title row pretending to
# be a header." The blank line is a guess, but it's the obvious next try.
TURN_2_TEXT = (
    "Shape was (11, 1) and the only column was 'Q3 2025 Sales Export' — "
    "looks like a title is being read as the header. Retrying with "
    "skiprows=2 to step over the title and a likely blank line."
)

TURN_2_CODE = """\
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

df = pd.read_csv('sales.csv', skiprows=2)
print('shape:', df.shape)
print('columns:', df.columns.tolist())

top3 = df.nlargest(3, 'revenue')[['name', 'revenue']]
print('\\nTop 3 customers by revenue:')
print(top3.to_string(index=False))

fig, ax = plt.subplots(figsize=(7, 4))
ax.bar(top3['name'], top3['revenue'], color=['#1f77b4', '#ff7f0e', '#2ca02c'])
ax.set_title('Top 3 customers by revenue')
ax.set_ylabel('Revenue ($)')
plt.tight_layout()
plt.savefig('top3.png')
print('saved top3.png')
"""


TURN_3_SUMMARY = (
    "Top 3 customers by revenue: Stark Industries ($33,400), Initech "
    "($21,500), Wayne Enterprises ($17,200). The CSV had a 2-line "
    "preamble; resolved by loading with skiprows=2."
)


RESPONSES = [
    scripted_response(
        text_block(TURN_1_TEXT),
        tool_use_block("tu_1", "run_python", code=TURN_1_CODE),
    ),
    scripted_response(
        text_block(TURN_2_TEXT),
        tool_use_block("tu_2", "run_python", code=TURN_2_CODE),
    ),
    scripted_response(
        tool_use_block(
            "tu_3",
            "finish",
            summary=TURN_3_SUMMARY,
            artifacts=["top3.png"],
        ),
    ),
]


def main() -> int:
    task = (
        "Load sales.csv, tell me the top 3 customers by revenue, and save "
        "a bar chart as top3.png."
    )
    out = ROOT / "agent-output" / "recovery-demo-skip-inspection"
    cfg = Config(image="sandboxed-agent:latest", model="claude-as-llm-stub")
    _, code = run_with_llm(
        task,
        llm=ScriptedLLM(RESPONSES),
        cfg=cfg,
        output_dir=out,
        inputs=[ROOT / "examples" / "data" / "sales.csv"],
    )
    return code


if __name__ == "__main__":
    sys.exit(main())

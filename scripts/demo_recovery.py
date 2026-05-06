"""Step 5 — recovery demo.

Hand-authored 4-turn dialogue against a malformed CSV (2-line preamble).
The agent attempts to load + plot in one shot (turn 1), gets a KeyError
plus a suspicious ``shape: (11, 1)``, inspects the raw file (turn 2),
discovers the preamble, applies ``skiprows=2`` and produces the plot
(turn 3), then calls finish (turn 4).

The point of the demo is to validate that the *inspection beat* in turn 2
happens — that the agent reads the file rather than guessing a magic
kwarg. Run, then read agent-output/recovery-demo/transcript.json to
verify what actually happened.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.cli import run_with_llm  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.llm import ScriptedLLM, scripted_response, text_block, tool_use_block  # noqa: E402


# ---- Hand-authored LLM responses ------------------------------------------
# Authored before running. I commit to these and let the transcript tell
# the truth about whether the resulting story is genuine or staged.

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


TURN_2_TEXT = (
    "That failed with KeyError on 'revenue', and the shape is (11, 1) — "
    "pandas read everything into a single column called 'Q3 2025 Sales "
    "Export'. The file is structurally not what I assumed. Let me look at "
    "the raw bytes before guessing."
)

TURN_2_CODE = """\
with open('sales.csv') as f:
    for i, line in enumerate(f):
        print(f'{i}: {line!r}')
        if i >= 6:
            break
"""


TURN_3_TEXT = (
    "The first two lines are a title and a blank — the real header is on "
    "line 2. Loading with skiprows=2 should give the columns I expected."
)

TURN_3_CODE = """\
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


TURN_4_SUMMARY = (
    "Top 3 customers by revenue: Stark Industries ($33,400), Initech "
    "($21,500), Wayne Enterprises ($17,200). The CSV had a 2-line "
    "preamble (title + blank line) before the real header; resolved by "
    "loading with skiprows=2."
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
        text_block(TURN_3_TEXT),
        tool_use_block("tu_3", "run_python", code=TURN_3_CODE),
    ),
    scripted_response(
        tool_use_block(
            "tu_4",
            "finish",
            summary=TURN_4_SUMMARY,
            artifacts=["top3.png"],
        ),
    ),
]


def main() -> int:
    task = (
        "Load sales.csv, tell me the top 3 customers by revenue, and save "
        "a bar chart as top3.png."
    )
    out = ROOT / "agent-output" / "recovery-demo"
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

"""Smoke-test the CLI rendering + transcript pipeline with a ScriptedLLM.

No API key needed. Mirrors what `agent run "..."` would do, with
hand-authored model responses standing in for the live LLM.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.cli import run_with_llm  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.llm import ScriptedLLM, scripted_response, text_block, tool_use_block  # noqa: E402


def main() -> int:
    csv_code = (
        "import pandas as pd, random\n"
        "random.seed(42)\n"
        "regions = ['North', 'South', 'East', 'West']\n"
        "rows = [{'region': random.choice(regions), 'revenue': random.randint(100, 1000)} for _ in range(100)]\n"
        "pd.DataFrame(rows).to_csv('sales.csv', index=False)\n"
        "print('rows', len(rows))\n"
    )
    plot_code = (
        "import matplotlib\n"
        "matplotlib.use('Agg')\n"
        "import matplotlib.pyplot as plt, pandas as pd\n"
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
                summary="Wrote sales.csv (100 rows) and plot.png with revenue per region.",
                artifacts=["sales.csv", "plot.png"],
            ),
        ),
    ]

    out = ROOT / "agent-output" / "smoke"
    cfg = Config(image="sandboxed-agent:latest", model="claude-as-llm-stub")
    _, code = run_with_llm(
        "Create 100 rows of fake sales data and plot revenue per region as plot.png",
        llm=ScriptedLLM(responses),
        cfg=cfg,
        output_dir=out,
    )
    return code


if __name__ == "__main__":
    sys.exit(main())

"""Live API run of the recovery demo — first-run rule applies.

The model gets the same task and the same malformed input as the
scripted version. Whatever it does goes in the README, regardless of
which path it picks (inspect-then-fix vs guess-and-retry).

Key handling: loads ANTHROPIC_API_KEY from .env.local at the project
root if present; otherwise inherits from the parent shell. The key is
never printed and is excluded from the transcript by design (only
``model``, ``max_turns``, ``image``, and other non-secret config fields
are written to transcript.json).

Cost guardrails:
    max_turns:  10   — hard ceiling on LLM round-trips
    max_tokens: 4096 — hard ceiling per response
    Worst case: 10 * 4096 output ≈ $0.60 on Sonnet 4.6.
    Expected:   4 turns, ~10K total ≈ $0.04.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


def _load_env_local() -> None:
    """Tiny .env loader (no python-dotenv dep). Loads .env.local values
    when the env var is unset *or empty* — an explicit non-empty
    ``export`` in the parent shell still wins."""
    path = ROOT / ".env.local"
    if not path.is_file():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and not os.environ.get(k):
            os.environ[k] = v


_load_env_local()


from agent.cli import run_with_llm  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.llm import AnthropicLLM  # noqa: E402


def main() -> int:
    cfg = Config.from_env()
    if not cfg.api_key:
        print(
            "ANTHROPIC_API_KEY is not set. Put it in .env.local at the project "
            "root, or export it in your shell.",
            file=sys.stderr,
        )
        return 2

    print(f"Model:    {cfg.model}")
    print(f"Budget:   max_turns={cfg.max_turns}, max_tokens={cfg.max_tokens}")
    print(f"Expected: ~$0.04. Hard ceiling: ~$0.60.\n")

    task = (
        "Load sales.csv, tell me the top 3 customers by revenue, and save "
        "a bar chart as top3.png."
    )
    out = ROOT / "agent-output" / "recovery-demo-live"
    llm = AnthropicLLM(model=cfg.model, api_key=cfg.api_key)
    _, code = run_with_llm(
        task,
        llm=llm,
        cfg=cfg,
        output_dir=out,
        inputs=[ROOT / "examples" / "data" / "sales.csv"],
    )
    return code


if __name__ == "__main__":
    sys.exit(main())

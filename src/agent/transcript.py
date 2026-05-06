"""Streaming transcript writer.

The transcript JSON is the source of truth — the Rich rendering in the
terminal is just a view over what's already on disk. After every turn we
re-dump the whole structure so a crash or Ctrl-C still leaves a usable
record. At this scale json.dump is fine; resist the urge to switch to
JSONL until you have a real reason.

Schema:

    {
      "task": "...",
      "started_at": "ISO-8601 UTC",
      "ended_at": "ISO-8601 UTC | null",
      "model": "...",
      "config": {...},
      "result": {...} | null,
      "turns": [TurnRecord, ...],
      "interrupted": false
    }
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .loop import TaskResult, TurnRecord


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TranscriptWriter:
    def __init__(
        self,
        path: Path,
        *,
        task: str,
        model: str,
        config: dict[str, Any],
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data: dict[str, Any] = {
            "task": task,
            "started_at": _now_iso(),
            "ended_at": None,
            "model": model,
            "config": config,
            "result": None,
            "turns": [],
            "interrupted": False,
        }
        self._flush()

    def append_turn(self, record: TurnRecord) -> None:
        self._data["turns"].append(asdict(record))
        self._flush()

    def finalize(self, result: TaskResult) -> None:
        self._data["ended_at"] = _now_iso()
        self._data["interrupted"] = bool(result.interrupted)
        self._data["result"] = {
            "success": result.success,
            "summary": result.summary,
            "artifacts": list(result.artifacts),
            "turns": result.turns,
            "error": result.error,
            "tokens": {
                "input": result.usage_input_tokens,
                "output": result.usage_output_tokens,
            },
        }
        self._flush()

    def _flush(self) -> None:
        # Write to a temp file then rename so we never leave a half-written
        # transcript on disk if the process dies mid-write.
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with tmp.open("w") as f:
            json.dump(self._data, f, indent=2, default=str)
        tmp.replace(self.path)

    @property
    def data(self) -> dict[str, Any]:
        return self._data

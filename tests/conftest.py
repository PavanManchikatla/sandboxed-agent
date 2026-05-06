from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent.sandbox import Sandbox  # noqa: E402

IMAGE = "sandboxed-agent:latest"


@pytest.fixture
def sandbox():
    with tempfile.TemporaryDirectory(prefix="sbx-test-") as tmp:
        with Sandbox(image=IMAGE, workspace=Path(tmp)) as sbx:
            yield sbx

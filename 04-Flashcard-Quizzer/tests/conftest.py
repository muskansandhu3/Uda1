"""Shared pytest fixtures."""

import json
import sys
from pathlib import Path
from typing import Any, Callable, List

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import Flashcard  # noqa: E402


@pytest.fixture
def cards() -> List[Flashcard]:
    return [
        Flashcard("API", "Application Programming Interface"),
        Flashcard("CPU", "Central Processing Unit"),
        Flashcard("DNS", "Domain Name System"),
    ]


@pytest.fixture
def write_json(tmp_path: Path) -> Callable[[Any, str], Path]:
    def _write(data: Any, name: str = "deck.json") -> Path:
        path = tmp_path / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    return _write

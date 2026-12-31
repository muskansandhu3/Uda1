"""Loading and validating flashcard decks, and persisting progress.

Two JSON layouts are supported:

* Array format: ``[{"front": "...", "back": "..."}, ...]``
* Object format: ``{"cards": [{"front": "...", "back": "..."}, ...]}``
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Union

from models import Flashcard, SessionStats

REQUIRED_FIELDS = ("front", "back")
MAX_FILE_BYTES = 5 * 1024 * 1024  # refuse absurdly large decks


class FlashcardLoadError(Exception):
    """Raised when a deck cannot be loaded; the message is user-facing."""


def load_flashcards(path: Union[str, Path]) -> List[Flashcard]:
    """Load and validate a deck of flashcards from a JSON file.

    Args:
        path: Location of the JSON deck.

    Returns:
        The cards in file order.

    Raises:
        FlashcardLoadError: If the file is missing, unreadable, malformed,
            or contains an invalid card.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise FlashcardLoadError(f"Deck file not found: {file_path}")
    if file_path.stat().st_size > MAX_FILE_BYTES:
        raise FlashcardLoadError(f"Deck file is too large (over 5 MB): {file_path}")

    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FlashcardLoadError(
            f"Invalid JSON in {file_path.name} at line {exc.lineno}, "
            f"column {exc.colno}: {exc.msg}"
        ) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise FlashcardLoadError(f"Could not read {file_path}: {exc}") from exc

    return parse_cards(raw, source=file_path.name)


def parse_cards(raw: Any, source: str = "deck") -> List[Flashcard]:
    """Validate already-decoded JSON and convert it into flashcards."""
    if isinstance(raw, dict):
        if "cards" not in raw:
            raise FlashcardLoadError(
                f"{source}: object format must contain a 'cards' list"
            )
        items = raw["cards"]
    else:
        items = raw

    if not isinstance(items, list):
        raise FlashcardLoadError(f"{source}: expected a list of cards")
    if not items:
        raise FlashcardLoadError(f"{source}: the deck contains no cards")

    return [_parse_card(item, index, source) for index, item in enumerate(items, 1)]


def _parse_card(item: Any, index: int, source: str) -> Flashcard:
    """Validate a single card dictionary."""
    if not isinstance(item, dict):
        raise FlashcardLoadError(f"{source}: card {index} must be an object")
    for name in REQUIRED_FIELDS:
        value = item.get(name)
        if not isinstance(value, str) or not value.strip():
            raise FlashcardLoadError(
                f"{source}: card {index} is missing a non-empty '{name}' field"
            )
    return Flashcard(front=item["front"].strip(), back=item["back"].strip())


def load_history(path: Union[str, Path]) -> Dict[str, Dict[str, int]]:
    """Load per-card progress history; return an empty history if absent.

    The history maps a card front to ``{"seen": n, "wrong": m}``. A corrupt
    file is ignored rather than stopping the quiz.
    """
    file_path = Path(path)
    if not file_path.is_file():
        return {}
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    history: Dict[str, Dict[str, int]] = {}
    for front, entry in data.items():
        if isinstance(entry, dict):
            history[str(front)] = {
                "seen": int(entry.get("seen", 0)),
                "wrong": int(entry.get("wrong", 0)),
            }
    return history


def update_history(
    history: Dict[str, Dict[str, int]], stats: SessionStats
) -> Dict[str, Dict[str, int]]:
    """Return ``history`` updated with the answers in ``stats``."""
    for record in stats.records:
        entry = history.setdefault(record.card.front, {"seen": 0, "wrong": 0})
        entry["seen"] += 1
        if not record.correct:
            entry["wrong"] += 1
    return history


def save_history(path: Union[str, Path], history: Dict[str, Dict[str, int]]) -> None:
    """Write progress history to ``path`` as JSON."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(json.dumps(history, indent=2), encoding="utf-8")


def export_results(path: Union[str, Path], stats: SessionStats) -> Path:
    """Export session answers to CSV or JSON, chosen by file extension.

    Raises:
        ValueError: If the extension is not ``.csv`` or ``.json``.
    """
    file_path = Path(path)
    rows = [
        {
            "front": record.card.front,
            "expected": record.card.back,
            "given": record.given,
            "correct": record.correct,
        }
        for record in stats.records
    ]
    suffix = file_path.suffix.lower()
    if suffix == ".json":
        payload = {
            "total": stats.total,
            "correct": stats.correct,
            "accuracy": stats.accuracy,
            "missed": stats.missed_terms,
            "answers": rows,
        }
        file_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    elif suffix == ".csv":
        with file_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=["front", "expected", "given", "correct"]
            )
            writer.writeheader()
            writer.writerows(rows)
    else:
        raise ValueError("Export file must end in .csv or .json")
    return file_path

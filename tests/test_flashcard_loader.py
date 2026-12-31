"""Tests for loading, validating and persisting deck data."""

import csv
import json
from pathlib import Path

import pytest

from models import AnswerRecord, Flashcard, SessionStats
from utils.file_handler import (
    FlashcardLoadError,
    export_results,
    load_flashcards,
    load_history,
    parse_cards,
    save_history,
    update_history,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_load_valid_flashcards_array(write_json):
    path = write_json([{"front": "API", "back": "Application Programming Interface"}])
    cards = load_flashcards(path)
    assert cards == [Flashcard("API", "Application Programming Interface")]


def test_load_valid_flashcards_object_format(write_json):
    path = write_json({"cards": [{"front": "def", "back": "function"}]})
    assert load_flashcards(path)[0].back == "function"


def test_load_sample_decks_shipped_with_project():
    assert len(load_flashcards(DATA_DIR / "glossary.json")) == 10
    assert len(load_flashcards(DATA_DIR / "python_basics.json")) == 8


def test_load_invalid_json(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('[{"front": "API", "back": }]', encoding="utf-8")
    with pytest.raises(FlashcardLoadError, match="Invalid JSON"):
        load_flashcards(path)


def test_load_missing_required_field(write_json):
    path = write_json([{"front": "API"}])
    with pytest.raises(FlashcardLoadError, match="card 1 is missing.*'back'"):
        load_flashcards(path)


def test_load_missing_file_reports_path(tmp_path):
    with pytest.raises(FlashcardLoadError, match="not found"):
        load_flashcards(tmp_path / "nope.json")


@pytest.mark.parametrize(
    "raw, message",
    [
        ({"deck": []}, "'cards' list"),
        ({"cards": "oops"}, "expected a list"),
        ([], "no cards"),
        (["just a string"], "must be an object"),
        ([{"front": "  ", "back": "x"}], "'front'"),
        ([{"front": "x", "back": 42}], "'back'"),
    ],
)
def test_parse_cards_rejects_bad_structures(raw, message):
    with pytest.raises(FlashcardLoadError, match=message):
        parse_cards(raw)


def test_parse_cards_strips_whitespace():
    cards = parse_cards([{"front": " API ", "back": " Interface "}])
    assert cards[0] == Flashcard("API", "Interface")


def test_load_rejects_oversized_file(tmp_path, monkeypatch):
    path = tmp_path / "big.json"
    path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr("utils.file_handler.MAX_FILE_BYTES", 1)
    with pytest.raises(FlashcardLoadError, match="too large"):
        load_flashcards(path)


def test_load_rejects_non_utf8_file(tmp_path):
    path = tmp_path / "latin.json"
    path.write_bytes(b'[{"front": "\xff", "back": "x"}]')
    with pytest.raises(FlashcardLoadError, match="Could not read"):
        load_flashcards(path)


def _stats() -> SessionStats:
    stats = SessionStats()
    stats.add(AnswerRecord(Flashcard("API", "a"), "a", True))
    stats.add(AnswerRecord(Flashcard("CPU", "c"), "x", False))
    return stats


def test_history_round_trip(tmp_path):
    path = tmp_path / "sub" / "progress.json"
    history = update_history({}, _stats())
    save_history(path, history)
    assert load_history(path) == {
        "API": {"seen": 1, "wrong": 0},
        "CPU": {"seen": 1, "wrong": 1},
    }


@pytest.mark.parametrize("content", ["not json", "[1, 2]"])
def test_load_history_ignores_corrupt_file(tmp_path, content):
    path = tmp_path / "progress.json"
    path.write_text(content, encoding="utf-8")
    assert load_history(path) == {}


def test_load_history_skips_bad_entries(tmp_path):
    path = tmp_path / "progress.json"
    path.write_text(json.dumps({"API": {"seen": 2}, "bad": 3}), encoding="utf-8")
    assert load_history(path) == {"API": {"seen": 2, "wrong": 0}}


def test_load_history_missing_file_is_empty(tmp_path):
    assert load_history(tmp_path / "none.json") == {}


def test_export_results_json(tmp_path):
    path = export_results(tmp_path / "out.json", _stats())
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["accuracy"] == 50.0
    assert data["missed"] == ["CPU"]
    assert len(data["answers"]) == 2


def test_export_results_csv(tmp_path):
    path = export_results(tmp_path / "out.csv", _stats())
    with path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[1] == {
        "front": "CPU",
        "expected": "c",
        "given": "x",
        "correct": "False",
    }


def test_export_results_rejects_unknown_extension(tmp_path):
    with pytest.raises(ValueError, match=".csv or .json"):
        export_results(tmp_path / "out.txt", _stats())

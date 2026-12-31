"""Tests for the quiz-mode strategies, the factory and the data models."""

import random

import pytest

from models import AnswerRecord, Flashcard, SessionStats
from quiz_engine import (
    AdaptiveMode,
    QuizMode,
    QuizModeFactory,
    RandomMode,
    SequentialMode,
)


def drain(mode: QuizMode) -> list:
    """Ask every card, answering correctly, and return the fronts in order."""
    order = []
    while mode.has_next():
        card = mode.next_card()
        order.append(card.front)
        mode.record_result(card, True)
    return order


@pytest.mark.parametrize(
    "name, expected",
    [
        ("sequential", SequentialMode),
        ("random", RandomMode),
        ("adaptive", AdaptiveMode),
        ("  Adaptive ", AdaptiveMode),
    ],
)
def test_quiz_mode_factory(cards, name, expected):
    mode = QuizModeFactory.create(name, cards)
    assert type(mode) is expected
    assert isinstance(mode, QuizMode)


def test_factory_rejects_unknown_mode(cards):
    with pytest.raises(ValueError, match="Unknown mode 'spaced'"):
        QuizModeFactory.create("spaced", cards)


def test_factory_lists_modes():
    assert QuizModeFactory.available_modes() == ["adaptive", "random", "sequential"]


def test_quiz_mode_is_abstract(cards):
    with pytest.raises(TypeError):
        QuizMode(cards)  # type: ignore[abstract]


def test_mode_requires_cards():
    with pytest.raises(ValueError):
        SequentialMode([])


def test_sequential_mode_keeps_file_order(cards):
    assert drain(SequentialMode(cards)) == ["API", "CPU", "DNS"]


def test_next_card_on_empty_queue_raises(cards):
    mode = SequentialMode(cards[:1])
    mode.next_card()
    with pytest.raises(IndexError):
        mode.next_card()


def test_random_mode_asks_each_card_once_in_seeded_order(cards):
    order = drain(RandomMode(cards, rng=random.Random(3)))
    assert sorted(order) == ["API", "CPU", "DNS"]
    assert order == drain(RandomMode(cards, rng=random.Random(3)))


def test_adaptive_mode_behavior(cards):
    """A wrong answer brings the same card back later in the session."""
    mode = AdaptiveMode(cards, reinsert_gap=1)
    first = mode.next_card()
    mode.record_result(first, False)
    asked = [mode.next_card().front for _ in range(mode.remaining)]
    assert asked.count(first.front) == 1
    assert asked[1] == first.front  # repeated after a gap of one card


def test_adaptive_mode_caps_repeats(cards):
    mode = AdaptiveMode(cards[:1], max_repeats=2)
    asked = 0
    while mode.has_next():
        card = mode.next_card()
        asked += 1
        mode.record_result(card, False)
    assert asked == 3  # original + 2 repeats, then it stops


def test_adaptive_mode_prioritises_past_misses(cards):
    history = {"DNS": {"seen": 2, "wrong": 2}, "CPU": {"seen": 2, "wrong": 1}}
    assert drain(AdaptiveMode(cards, history=history)) == ["DNS", "CPU", "API"]


def test_factory_passes_history_to_adaptive(cards):
    history = {"DNS": {"seen": 1, "wrong": 1}}
    mode = QuizModeFactory.create("adaptive", cards, history=history)
    assert mode.next_card().front == "DNS"


def test_adaptive_rejects_negative_settings(cards):
    with pytest.raises(ValueError):
        AdaptiveMode(cards, reinsert_gap=-1)


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("Domain Name System", True),
        ("domain name system", True),
        ("  DOMAIN   name system ", True),
        ("Domain System", False),
        ("", False),
    ],
)
def test_flashcard_matches_is_case_insensitive(answer, expected):
    assert Flashcard("DNS", "Domain Name System").matches(answer) is expected


def test_session_stats_empty():
    stats = SessionStats()
    assert stats.total == 0
    assert stats.accuracy == 0.0
    assert stats.missed_terms == []


def test_session_stats_deduplicates_missed_terms():
    card = Flashcard("API", "x")
    stats = SessionStats()
    for correct in (False, False, True):
        stats.add(AnswerRecord(card, "?", correct))
    assert stats.missed_terms == ["API"]
    assert stats.accuracy == pytest.approx(33.3)

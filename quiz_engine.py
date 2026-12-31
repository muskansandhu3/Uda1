"""Quiz engine: card-selection strategies, their factory, and the session.

Strategy pattern: every quiz mode implements :class:`QuizMode`, so the
session asks "what is the next card?" without knowing which algorithm
answers. A new mode (for example spaced repetition) is one new subclass
plus one line in :class:`QuizModeFactory`.
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from collections import deque
from typing import Callable, Deque, Dict, List, Mapping, Optional, Type

from models import AnswerRecord, Flashcard, SessionStats


class QuizMode(ABC):
    """Abstract strategy that decides the order cards are asked in."""

    name: str = "base"

    def __init__(self, cards: List[Flashcard]) -> None:
        if not cards:
            raise ValueError("A quiz needs at least one card")
        self._queue: Deque[Flashcard] = deque(self._initial_order(list(cards)))

    @abstractmethod
    def _initial_order(self, cards: List[Flashcard]) -> List[Flashcard]:
        """Return the order in which cards are first presented."""

    def has_next(self) -> bool:
        """Return True while there are cards left to ask."""
        return bool(self._queue)

    def next_card(self) -> Flashcard:
        """Remove and return the next card to ask."""
        if not self._queue:
            raise IndexError("No cards left in this quiz")
        return self._queue.popleft()

    def record_result(self, card: Flashcard, correct: bool) -> None:
        """Let the strategy react to an answer. Default: do nothing."""

    @property
    def remaining(self) -> int:
        """Number of cards still queued."""
        return len(self._queue)


class SequentialMode(QuizMode):
    """Ask cards in file order, 1 to N."""

    name = "sequential"

    def _initial_order(self, cards: List[Flashcard]) -> List[Flashcard]:
        return cards


class RandomMode(QuizMode):
    """Ask every card once, in shuffled order."""

    name = "random"

    def __init__(
        self, cards: List[Flashcard], rng: Optional[random.Random] = None
    ) -> None:
        self._rng = rng or random.Random()
        super().__init__(cards)

    def _initial_order(self, cards: List[Flashcard]) -> List[Flashcard]:
        shuffled = list(cards)
        self._rng.shuffle(shuffled)
        return shuffled


class AdaptiveMode(QuizMode):
    """Prioritise cards the user gets wrong.

    * Cards with the most past misses (from saved history) are asked first.
    * A card answered wrongly is put back in the queue a few cards later,
      so it is asked again in the same session, up to ``max_repeats`` times.
    """

    name = "adaptive"

    def __init__(
        self,
        cards: List[Flashcard],
        history: Optional[Mapping[str, Mapping[str, int]]] = None,
        reinsert_gap: int = 2,
        max_repeats: int = 2,
    ) -> None:
        if reinsert_gap < 0 or max_repeats < 0:
            raise ValueError("reinsert_gap and max_repeats must be non-negative")
        self._history: Mapping[str, Mapping[str, int]] = history or {}
        self._gap = reinsert_gap
        self._max_repeats = max_repeats
        self._repeats: Dict[Flashcard, int] = {}
        super().__init__(cards)

    def _miss_rate(self, card: Flashcard) -> float:
        entry = self._history.get(card.front, {})
        seen = entry.get("seen", 0)
        return entry.get("wrong", 0) / seen if seen else 0.0

    def _initial_order(self, cards: List[Flashcard]) -> List[Flashcard]:
        # sorted() is stable, so cards with equal miss rates keep file order.
        return sorted(cards, key=self._miss_rate, reverse=True)

    def record_result(self, card: Flashcard, correct: bool) -> None:
        if correct:
            return
        used = self._repeats.get(card, 0)
        if used >= self._max_repeats:
            return
        self._repeats[card] = used + 1
        position = min(self._gap, len(self._queue))
        self._queue.insert(position, card)


class QuizModeFactory:
    """Factory that builds the quiz strategy named on the command line."""

    _modes: Dict[str, Type[QuizMode]] = {
        SequentialMode.name: SequentialMode,
        RandomMode.name: RandomMode,
        AdaptiveMode.name: AdaptiveMode,
    }

    @classmethod
    def available_modes(cls) -> List[str]:
        """Names accepted by :meth:`create`."""
        return sorted(cls._modes)

    @classmethod
    def create(
        cls,
        mode: str,
        cards: List[Flashcard],
        history: Optional[Mapping[str, Mapping[str, int]]] = None,
    ) -> QuizMode:
        """Return a strategy instance for ``mode``.

        Raises:
            ValueError: If ``mode`` is not a known mode name.
        """
        key = mode.strip().lower()
        if key not in cls._modes:
            options = ", ".join(cls.available_modes())
            raise ValueError(f"Unknown mode '{mode}'. Choose one of: {options}")
        if key == AdaptiveMode.name:
            return AdaptiveMode(cards, history=history)
        return cls._modes[key](cards)


class QuitQuiz(Exception):
    """Raised by the input function when the user asks to stop."""


class QuizSession:
    """Runs the quiz loop with a given strategy.

    Input and output are injected as callables so the loop can be tested
    without a terminal.
    """

    def __init__(
        self,
        mode: QuizMode,
        ask: Callable[[Flashcard, int], str],
        on_result: Callable[[Flashcard, bool], None],
        limit: Optional[int] = None,
    ) -> None:
        if limit is not None and limit < 1:
            raise ValueError("limit must be at least 1")
        self._mode = mode
        self._ask = ask
        self._on_result = on_result
        self._limit = limit
        self.stats = SessionStats()
        self.completed = False

    def run(self) -> SessionStats:
        """Ask cards until the strategy runs out, the limit is hit, or the
        user quits. Returns the stats gathered so far in every case."""
        number = 0
        try:
            while self._mode.has_next():
                if self._limit is not None and number >= self._limit:
                    break
                card = self._mode.next_card()
                number += 1
                answer = self._ask(card, number)
                correct = card.matches(answer)
                self.stats.add(AnswerRecord(card=card, given=answer, correct=correct))
                self._mode.record_result(card, correct)
                self._on_result(card, correct)
            self.completed = True
        except QuitQuiz:
            self.completed = False
        return self.stats

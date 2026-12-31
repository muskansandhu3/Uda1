"""Core data models for the Flashcard Quizzer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass(frozen=True)
class Flashcard:
    """A single flashcard with a prompt (front) and an answer (back)."""

    front: str
    back: str

    def matches(self, answer: str) -> bool:
        """Return True if ``answer`` matches the back of the card.

        The comparison ignores case and surrounding whitespace, and treats
        runs of internal whitespace as a single space.
        """
        return _normalise(answer) == _normalise(self.back)


def _normalise(text: str) -> str:
    """Lower-case ``text`` and collapse whitespace for comparison."""
    return " ".join(text.split()).casefold()


@dataclass
class AnswerRecord:
    """The outcome of one question asked during a session."""

    card: Flashcard
    given: str
    correct: bool


@dataclass
class SessionStats:
    """Aggregated results of a quiz session."""

    records: List[AnswerRecord] = field(default_factory=list)

    @property
    def total(self) -> int:
        """Number of questions answered."""
        return len(self.records)

    @property
    def correct(self) -> int:
        """Number of correct answers."""
        return sum(1 for record in self.records if record.correct)

    @property
    def accuracy(self) -> float:
        """Percentage of correct answers, 0.0 when nothing was answered."""
        if self.total == 0:
            return 0.0
        return round(100.0 * self.correct / self.total, 1)

    @property
    def missed_terms(self) -> List[str]:
        """Fronts of cards answered wrongly, de-duplicated, in first-miss order."""
        seen: List[str] = []
        for record in self.records:
            if not record.correct and record.card.front not in seen:
                seen.append(record.card.front)
        return seen

    def add(self, record: AnswerRecord) -> None:
        """Append a single answer record."""
        self.records.append(record)

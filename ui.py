"""Terminal presentation: prompts, coloured feedback and the summary table."""

from __future__ import annotations

import sys
from typing import Callable, Dict, Optional, TextIO

from models import Flashcard, SessionStats
from quiz_engine import QuitQuiz

GREEN = "\033[32m"
RED = "\033[31m"
BOLD = "\033[1m"
RESET = "\033[0m"
EXIT_WORDS = {"exit", "quit"}
MAX_CELL = 60  # widest value shown in the summary table


class ConsoleUI:
    """Reads answers and prints feedback; colour can be turned off."""

    def __init__(
        self,
        input_func: Callable[[str], str] = input,
        out: Optional[TextIO] = None,
        use_color: bool = True,
    ) -> None:
        self._input = input_func
        self._out = out or sys.stdout
        self._color = use_color

    def _paint(self, text: str, color: str) -> str:
        return f"{color}{text}{RESET}" if self._color else text

    def write(self, text: str = "") -> None:
        """Print a line to the output stream."""
        print(text, file=self._out)

    def ask(self, card: Flashcard, number: int) -> str:
        """Show the front of ``card`` and return the typed answer.

        Raises:
            QuitQuiz: If the user types exit/quit, presses Ctrl+C or Ctrl+D.
        """
        self.write()
        self.write(self._paint(f"Q{number}: {card.front}", BOLD))
        try:
            answer = self._input("Your answer: ")
        except (KeyboardInterrupt, EOFError):
            self.write()
            raise QuitQuiz() from None
        if answer.strip().lower() in EXIT_WORDS:
            raise QuitQuiz()
        return answer

    def show_result(self, card: Flashcard, correct: bool) -> None:
        """Print Correct in green or Incorrect (with the answer) in red."""
        if correct:
            self.write(self._paint("Correct!", GREEN))
        else:
            self.write(self._paint(f"Incorrect. The answer is: {card.back}", RED))

    def show_summary(self, stats: SessionStats, completed: bool = True) -> None:
        """Print the end-of-session table."""
        self.write()
        title = "Session summary" if completed else "Session summary (stopped early)"
        self.write(self._paint(title, BOLD))
        self.write(render_summary(stats))

    def show_history(self, history: Dict[str, Dict[str, int]]) -> None:
        """Print lifetime stats per card, weakest cards first."""
        self.write(render_history(history))


def render_summary(stats: SessionStats) -> str:
    """Return the session summary as a plain-text table."""
    rows = [
        ("Total Questions", str(stats.total)),
        ("Correct", str(stats.correct)),
        ("Accuracy", f"{stats.accuracy:.1f}%"),
    ]
    missed = stats.missed_terms or ["None"]
    # One missed term per row, so long questions do not break the borders.
    rows.append(("Missed Terms", missed[0]))
    rows.extend(("", term) for term in missed[1:])

    label_width = max(len(label) for label, _ in rows)
    value_width = min(max(len(value) for _, value in rows), MAX_CELL)
    line = "+" + "-" * (label_width + 2) + "+" + "-" * (value_width + 2) + "+"
    body = [
        f"| {label:<{label_width}} | {_fit(value, value_width):<{value_width}} |"
        for label, value in rows
    ]
    return "\n".join([line, *body[:3], line, *body[3:], line])


def _fit(text: str, width: int) -> str:
    """Shorten ``text`` with an ellipsis so it fits in ``width`` characters."""
    return text if len(text) <= width else text[: width - 3] + "..."


def render_history(history: Dict[str, Dict[str, int]]) -> str:
    """Return lifetime per-card stats as a plain-text table."""
    if not history:
        return "No history yet. Finish a quiz to start tracking progress."
    lines = [f"{'Card':<40} {'Seen':>5} {'Wrong':>6} {'Accuracy':>9}"]
    ordered = sorted(
        history.items(),
        key=lambda item: item[1]["wrong"] / max(item[1]["seen"], 1),
        reverse=True,
    )
    for front, entry in ordered:
        seen = entry["seen"]
        accuracy = 100.0 * (seen - entry["wrong"]) / seen if seen else 0.0
        label = front if len(front) <= 40 else front[:37] + "..."
        lines.append(f"{label:<40} {seen:>5} {entry['wrong']:>6} {accuracy:>8.1f}%")
    return "\n".join(lines)

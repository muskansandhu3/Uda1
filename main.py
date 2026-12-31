"""Command-line entry point for the Flashcard Quizzer.

Examples:
    python main.py --help
    python main.py --mode sequential --file data/glossary.json
    python main.py -m adaptive -f data/python_basics.json
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Optional

from quiz_engine import QuizModeFactory, QuizSession
from ui import ConsoleUI
from utils.file_handler import (
    FlashcardLoadError,
    export_results,
    load_flashcards,
    load_history,
    save_history,
    update_history,
)

logger = logging.getLogger("flashcard_quizzer")


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog="flashcard-quizzer",
        description="Quiz yourself from a JSON flashcard deck in the terminal.",
        epilog="Type 'exit' or press Ctrl+C at any prompt to stop.",
    )
    parser.add_argument(
        "-f", "--file", required=True, help="path to a JSON flashcard deck"
    )
    parser.add_argument(
        "-m",
        "--mode",
        default="sequential",
        choices=QuizModeFactory.available_modes(),
        help="order of questions (default: sequential)",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="show lifetime per-card statistics for the deck and exit",
    )
    parser.add_argument(
        "-n", "--limit", type=int, help="stop after this many questions"
    )
    parser.add_argument(
        "--export", metavar="PATH", help="save session answers to a .csv or .json"
    )
    parser.add_argument(
        "--history",
        metavar="PATH",
        help="progress file (default: <deck>.progress.json next to the deck)",
    )
    parser.add_argument(
        "--no-color", action="store_true", help="disable coloured output"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="show debug logging"
    )
    return parser


def history_path_for(deck: str, override: Optional[str]) -> Path:
    """Return the progress file to use for ``deck``."""
    if override:
        return Path(override)
    deck_path = Path(deck)
    return deck_path.with_name(f"{deck_path.stem}.progress.json")


def main(argv: Optional[List[str]] = None, ui: Optional[ConsoleUI] = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    console = ui or ConsoleUI(use_color=not args.no_color)

    if args.limit is not None and args.limit < 1:
        console.write("Error: --limit must be at least 1")
        return 2

    history_file = history_path_for(args.file, args.history)
    history = load_history(history_file)
    logger.debug("Loaded history for %d cards from %s", len(history), history_file)

    if args.stats:
        console.show_history(history)
        return 0

    try:
        cards = load_flashcards(args.file)
    except FlashcardLoadError as exc:
        console.write(f"Error: {exc}")
        return 1
    logger.debug("Loaded %d cards from %s", len(cards), args.file)

    mode = QuizModeFactory.create(args.mode, cards, history=history)
    console.write(f"Starting {mode.name} quiz with {len(cards)} cards.")
    console.write("Type 'exit' or press Ctrl+C to stop.")

    session = QuizSession(
        mode, ask=console.ask, on_result=console.show_result, limit=args.limit
    )
    stats = session.run()
    console.show_summary(stats, completed=session.completed)

    if stats.total:
        try:
            save_history(history_file, update_history(history, stats))
        except OSError as exc:
            console.write(f"Warning: could not save progress: {exc}")

    if args.export:
        try:
            written = export_results(args.export, stats)
            console.write(f"Results exported to {written}")
        except (ValueError, OSError) as exc:
            console.write(f"Error: could not export results: {exc}")
            return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

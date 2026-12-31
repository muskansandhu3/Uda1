"""End-to-end tests: the session loop, the console UI and the CLI."""

import io
import json
from typing import Iterator, List

import pytest

from main import build_parser, history_path_for, main
from models import Flashcard
from quiz_engine import QuitQuiz, QuizSession, SequentialMode
from ui import ConsoleUI, render_history, render_summary


def scripted_input(answers: List[str]):
    """Return an input() replacement that replays ``answers``."""
    feed: Iterator[str] = iter(answers)

    def _input(_prompt: str) -> str:
        value = next(feed)
        if value == "^C":
            raise KeyboardInterrupt
        if value == "^D":
            raise EOFError
        return value

    return _input


def make_ui(answers: List[str]) -> "tuple[ConsoleUI, io.StringIO]":
    out = io.StringIO()
    return ConsoleUI(scripted_input(answers), out=out, use_color=False), out


def test_full_session(cards):
    """Simulate a user answering 3 questions and check the final stats."""
    ui, out = make_ui(["application programming interface", "wrong", "DNS?"])
    session = QuizSession(SequentialMode(cards), ui.ask, ui.show_result)
    stats = session.run()

    assert session.completed is True
    assert stats.total == 3
    assert stats.correct == 1
    assert stats.accuracy == pytest.approx(33.3)
    assert stats.missed_terms == ["CPU", "DNS"]
    assert "Incorrect. The answer is: Central Processing Unit" in out.getvalue()


@pytest.mark.parametrize("stop", ["exit", "QUIT", "^C", "^D"])
def test_user_can_quit_gracefully(cards, stop):
    ui, _ = make_ui(["application programming interface", stop])
    session = QuizSession(SequentialMode(cards), ui.ask, ui.show_result)
    stats = session.run()
    assert session.completed is False
    assert stats.total == 1


def test_session_limit_stops_early(cards):
    ui, _ = make_ui(["a", "b", "c"])
    stats = QuizSession(SequentialMode(cards), ui.ask, ui.show_result, limit=2).run()
    assert stats.total == 2


def test_session_rejects_bad_limit(cards):
    with pytest.raises(ValueError):
        QuizSession(SequentialMode(cards), str, print, limit=0)


def test_colored_output_uses_ansi_codes():
    out = io.StringIO()
    ui = ConsoleUI(out=out, use_color=True)
    ui.show_result(Flashcard("a", "b"), True)
    ui.show_result(Flashcard("a", "b"), False)
    text = out.getvalue()
    assert "\033[32mCorrect!" in text
    assert "\033[31mIncorrect" in text


def test_ask_raises_quit_on_exit_word():
    ui, _ = make_ui(["exit"])
    with pytest.raises(QuitQuiz):
        ui.ask(Flashcard("a", "b"), 1)


def test_render_summary_lists_missed_terms(cards):
    ui, _ = make_ui(["x", "x", "x"])
    stats = QuizSession(SequentialMode(cards), ui.ask, ui.show_result).run()
    table = render_summary(stats)
    assert "Total Questions" in table and "0.0%" in table
    for term in ("API", "CPU", "DNS"):
        assert term in table


def test_render_history_orders_weakest_first():
    text = render_history(
        {"easy": {"seen": 4, "wrong": 0}, "hard": {"seen": 4, "wrong": 3}}
    )
    lines = text.splitlines()
    assert lines[1].startswith("hard") and lines[2].startswith("easy")
    assert "No history yet" in render_history({})


def test_render_history_truncates_long_fronts():
    text = render_history({"x" * 60: {"seen": 0, "wrong": 0}})
    assert "..." in text


# ---- CLI -----------------------------------------------------------------


def test_parser_has_required_flags():
    help_text = build_parser().format_help()
    for flag in ("--file", "--mode", "--stats", "--limit", "--export", "--no-color"):
        assert flag in help_text


def test_history_path_defaults_next_to_deck(tmp_path):
    deck = tmp_path / "glossary.json"
    assert history_path_for(str(deck), None) == tmp_path / "glossary.progress.json"
    assert history_path_for(str(deck), "x.json").name == "x.json"


def test_cli_full_run_saves_history_and_exports(tmp_path, write_json):
    deck = write_json({"cards": [{"front": "def", "back": "function"}]})
    history = tmp_path / "progress.json"
    export = tmp_path / "result.json"
    ui, out = make_ui(["function"])
    code = main(
        [
            "-f",
            str(deck),
            "-m",
            "adaptive",
            "--history",
            str(history),
            "--export",
            str(export),
            "-v",
        ],
        ui=ui,
    )
    assert code == 0
    assert "Accuracy" in out.getvalue()
    assert json.loads(history.read_text())["def"] == {"seen": 1, "wrong": 0}
    assert json.loads(export.read_text())["accuracy"] == 100.0


def test_cli_stats_flag_prints_history(tmp_path, write_json):
    deck = write_json([{"front": "def", "back": "function"}])
    history = tmp_path / "progress.json"
    history.write_text(json.dumps({"def": {"seen": 2, "wrong": 1}}))
    ui, out = make_ui([])
    assert main(["-f", str(deck), "--stats", "--history", str(history)], ui=ui) == 0
    assert "50.0%" in out.getvalue()


def test_cli_reports_bad_deck_without_traceback(tmp_path):
    ui, out = make_ui([])
    code = main(["-f", str(tmp_path / "missing.json")], ui=ui)
    assert code == 1
    assert out.getvalue().startswith("Error: Deck file not found")


def test_cli_rejects_bad_limit(write_json):
    ui, out = make_ui([])
    assert main(["-f", str(write_json([])), "-n", "0"], ui=ui) == 2
    assert "--limit" in out.getvalue()


def test_cli_rejects_unknown_mode(write_json):
    with pytest.raises(SystemExit) as exc:
        main(["-f", str(write_json([])), "-m", "spaced"])
    assert exc.value.code == 2


def test_cli_bad_export_extension(tmp_path, write_json):
    deck = write_json([{"front": "def", "back": "function"}])
    ui, out = make_ui(["function"])
    code = main(
        [
            "-f",
            str(deck),
            "--history",
            str(tmp_path / "h.json"),
            "--export",
            str(tmp_path / "out.txt"),
        ],
        ui=ui,
    )
    assert code == 1
    assert "could not export" in out.getvalue()


def test_cli_warns_when_history_cannot_be_saved(tmp_path, write_json, monkeypatch):
    deck = write_json([{"front": "def", "back": "function"}])

    def boom(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("main.save_history", boom)
    ui, out = make_ui(["function"])
    assert main(["-f", str(deck), "--history", str(tmp_path / "h.json")], ui=ui) == 0
    assert "could not save progress" in out.getvalue()


def test_render_summary_keeps_borders_aligned_for_long_terms():
    from models import AnswerRecord, SessionStats

    stats = SessionStats()
    stats.add(AnswerRecord(Flashcard("Q" * 80, "a"), "x", False))
    stats.add(AnswerRecord(Flashcard("short", "a"), "x", False))
    lines = render_summary(stats).splitlines()
    assert len({len(line) for line in lines}) == 1
    assert any(line.rstrip(" |").endswith("...") for line in lines)

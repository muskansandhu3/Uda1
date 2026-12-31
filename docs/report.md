# AI-Assisted Development Project Report

**Student Name:** Muskan Sandhu
**Project Title:** Flashcard Quizzer: AI-Assisted CLI Learning Application
**Date:** 2026-12-18

## Executive Summary

I built the Flashcard Quizzer, a Python command-line tool that loads a flashcard deck from JSON and quizzes the user in sequential, random or adaptive order. It checks answers without regard to case or extra spaces, gives coloured feedback, and ends with a summary of total questions, accuracy and missed terms. Beyond the specification it saves per-card progress between sessions, shows lifetime statistics with `--stats`, exports answers to CSV or JSON, and can stop after a fixed number of questions.

I did not write the code by hand. I broke the specification into small prompts for Claude, reviewed every response against the course checklist, ran the tests, linters and the app itself, and re-prompted whenever something was wrong. The final code has 68 passing tests, 100% line coverage, and no flake8 or mypy findings.

## Project Overview

### Problem Statement

New hires need a lightweight way to memorise internal acronyms. The tool has to run in a terminal, read simple JSON decks, offer several quiz modes, never crash with a traceback on bad data, and be clean enough to extend later.

### Solution Approach

The code is split by responsibility:

- `models.py`: `Flashcard`, `AnswerRecord` and `SessionStats` (pure data and calculations)
- `utils/file_handler.py`: loading and validating decks, progress history, export
- `quiz_engine.py`: the `QuizMode` strategies, `QuizModeFactory` and the `QuizSession` loop
- `ui.py`: everything that touches the terminal
- `main.py`: `argparse`, wiring and exit codes

The application uses only the Python standard library, which keeps installation trivial. Quality tools (pytest, pytest-cov, black, isort, flake8, mypy) are development dependencies.

### Final Features

- [x] Load both JSON layouts with friendly validation errors
- [x] Quiz loop with case-insensitive matching and green/red feedback
- [x] Sequential, random and adaptive modes
- [x] Session summary with accuracy and missed terms
- [x] Persistent progress that drives adaptive ordering across sessions
- [x] `--stats`, `--export`, `--limit`, `--no-color`, `--verbose`
- [x] Graceful exit with `exit`, Ctrl+C or Ctrl+D

## AI Collaboration Experience

### AI Tools Used

- [x] Claude, working as an agent that could create files and run commands

### Collaboration Workflow

I worked phase by phase: data layer, quiz engine, CLI, then tests and tooling. Each prompt named the file, the function signatures, the types and every error case I expected, because vague prompts produced vague code. After each response I read the code against the review checklist, asked "how does this fail?" and "how does this end?", ran pytest, flake8 and mypy, and finally played the quiz myself. When something was wrong I rewrote the prompt rather than the Python, as the project tip recommends.

### Most Valuable AI Interactions

The full details are in `docs/ai_edit_log.md`. Three stand out.

**Testable quiz loop.** The first loop called `input()` and `print()` directly and the test patched built-ins. I asked for `ask` and `on_result` to be injected instead. That one change made the integration test simple, separated the UI from the logic, and exposed that Ctrl+D (`EOFError`) produced a traceback when input was piped.

**Adaptive mode termination.** The AI appended every wrong card to the end of the queue. Reviewing it, I saw that a user who never knows an answer would be stuck forever. I re-prompted for a re-insert gap and a per-card repeat limit, then added a test proving a card that is always wrong is asked exactly three times.

**Factory registry.** The first factory was an `if/elif` chain while the CLI listed modes separately. Asking what a fourth mode would require led to a dictionary registry that also feeds `argparse` choices, so a new mode is now one class and one line.

### Challenges with AI Collaboration

The AI was reliably good at boilerplate, dataclasses, `argparse`, docstrings and first drafts of tests. It was weakest at edge cases it was not told about: catch-all exception handling, unbounded loops, end-of-file input and layout assumptions. The clearest example was the summary table. Every test passed at 100% coverage, but running the second sample deck showed long questions pushing the table border out of line, because the AI had assumed short values. Configuration also needed review: a suggested `python_version` setting made mypy fail inside an unrelated library stub.

## Software Engineering Practices

### Code Quality Measures

- [x] Formatting with Black and isort
- [x] Linting with flake8 (no errors)
- [x] Static typing with mypy, `disallow_untyped_defs` on all application code
- [x] Docstrings on every public module, class and function
- [x] Specific exception handling with user-facing messages and exit codes

### Testing Strategy

The suite has three files, matching the required scenarios. `test_flashcard_loader.py` covers both layouts, invalid JSON, missing fields, six other malformed structures, oversized and non-UTF-8 files, history round-trips and both export formats. `test_quiz_modes.py` covers the factory, each strategy (with a seeded random generator), adaptive repetition, the repeat cap, history-based ordering and answer matching. `test_integration.py` simulates full sessions, every way of quitting, the `--limit`, `--stats` and `--export` flags, and CLI error paths. Coverage is 100% (`docs/coverage_report.txt`). I wrote the scenario list before generating the code, so the work was close to test-first.

### Design Patterns Used

- **Strategy:** `QuizMode` with `SequentialMode`, `RandomMode` and `AdaptiveMode`. They are different algorithms for one job, choosing the next card, so the session loop never branches on mode.
- **Factory:** `QuizModeFactory` turns the `--mode` string into a strategy and owns the list of valid names.
- **Dependency injection** of the input and output callables into `QuizSession`, which made the loop testable without a terminal.

### Code Structure and Organization

Each module has one reason to change. The main refactors were pulling shared queue logic into the base class, moving validation into `parse_cards()`, and separating the session loop from `ConsoleUI`.

## Technical Challenges and Solutions

### Challenge 1: Ending the adaptive session

**Problem:** Re-queuing wrong cards could create an endless session.
**Solution:** Re-insert two positions ahead, at most twice per card.
**AI Involvement:** Claude implemented the change after a specific re-prompt.
**Lessons Learned:** Check the termination of every loop the AI writes.

### Challenge 2: Output that tests did not check

**Problem:** The summary table broke on long questions despite full coverage.
**Solution:** A content-sized column capped at 60 characters, truncation, one missed term per row, and a test that all lines have equal length.
**AI Involvement:** Claude made the fix once I described the failure.
**Lessons Learned:** Coverage measures executed lines, not correct output; manual runs still matter.

## Code Quality Analysis

### Metrics

- Lines of code: 705 application, about 545 test
- Test coverage: 100% (68 tests)
- Functions/classes: 44 functions and methods, 12 classes
- Linting score: 0 flake8 errors, 0 mypy issues

### Self-Assessment

- **Code Readability:** 5 - small modules, descriptive names, docstrings throughout.
- **Code Maintainability:** 5 - adding a mode is one subclass plus one registry line.
- **Test Quality:** 4 - thorough, but formatting checks came late.
- **Documentation:** 5 - README, edit log and report cover usage and design.

## Learning Outcomes

I became more precise at specifying behaviour: naming every error case and requiring injectable dependencies changed the quality of what came back. I also learned to review AI code for what it omits rather than what it contains, because missing edge cases were far more common than wrong syntax. Finally, the Strategy and Factory patterns felt practical here instead of academic, because the AI's first versions showed what the code looks like without them.

## Reflection

### What Worked Well

Small, specific prompts per phase; writing the required test scenarios first; and running all four quality tools after every change.

### What Could Be Improved

I would test with both sample decks earlier and include output-format examples in prompts, so layout assumptions surface immediately.

### Future Enhancements

A spaced-repetition mode (now one new class), fuzzy matching for typos, multiple accepted answers per card, and a deck editor command.

## Conclusion

AI made me faster, but quality came from the review loop: precise prompts, reading the code critically, automated checks and actually using the app. I will keep treating AI output like a pull request from a capable but literal-minded colleague.

## Appendices

- **Appendix A:** `docs/ai_edit_log.md` (six detailed interactions)
- **Appendix B:** `docs/coverage_report.txt` and `htmlcov/`
- **Appendix C:** `ai_guidance/code_review_checklist.md`, `docs/design_patterns.md`

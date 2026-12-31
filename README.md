# Flashcard Quizzer

A command-line flashcard app that loads a deck from JSON and quizzes you in **sequential**, **random** or **adaptive** mode. It was built by directing an AI coding assistant, reviewing its output and refining it (see `docs/ai_edit_log.md` and `docs/report.md`).

## Features

- Loads decks in two JSON layouts: an array `[{"front": ..., "back": ...}]` or an object `{"cards": [...]}`
- Validates every deck and prints one friendly error line (no tracebacks) for a missing file, bad JSON, a non-list, an empty deck or a card without a `front`/`back`
- Case- and whitespace-insensitive answer checking with green/red feedback
- Three quiz modes built with the **Strategy** pattern and chosen through a **Factory**:
  - `sequential`: cards 1 to N
  - `random`: every card once, shuffled
  - `adaptive`: cards you missed in past sessions come first, and a card you get wrong comes back two cards later (up to two repeats)
- End-of-session summary: total questions, accuracy % and the list of missed terms
- Extra features:
  - **Progress tracking**: results are saved to `<deck>.progress.json`; adaptive mode uses them across sessions
  - **`--stats`**: lifetime per-card accuracy for a deck, weakest cards first
  - **`--export`**: save the session's answers to `.csv` or `.json`
  - **`--limit`**: stop after N questions
  - **`--no-color`** and **`--verbose`** (debug logging)
- Type `exit`/`quit`, or press Ctrl+C / Ctrl+D, to stop at any time; the summary is still shown

## Requirements

- Python 3.10 or higher
- pip and venv (no Poetry/Pipenv)

The app itself uses only the standard library. `requirements.txt` lists the quality tools (pytest, pytest-cov, black, flake8, isort, mypy).

## Installation

```bash
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
python -m pip install -r requirements.txt
```

## Usage

```bash
# Show every flag
python main.py --help

# Standard quiz
python main.py --mode sequential --file data/glossary.json

# Adaptive quiz on the object-format deck
python main.py -m adaptive -f data/python_basics.json

# Ten random questions, then export the answers
python main.py -m random -f data/glossary.json -n 10 --export results.csv

# Lifetime statistics for a deck
python main.py -f data/glossary.json --stats
```

| Flag | Description |
| --- | --- |
| `-f, --file PATH` | JSON deck to load (required) |
| `-m, --mode` | `sequential` (default), `random` or `adaptive` |
| `--stats` | Show lifetime per-card statistics and exit |
| `-n, --limit N` | Stop after N questions |
| `--export PATH` | Save the session's answers to `.csv` or `.json` |
| `--history PATH` | Use a different progress file |
| `--no-color` | Plain output |
| `-v, --verbose` | Debug logging |

Exit codes: `0` success, `1` deck or export error, `2` bad arguments.

### Example session

```
Starting adaptive quiz with 8 cards.
Type 'exit' or press Ctrl+C to stop.

Q1: Which keyword defines a function?
Your answer: def
Correct!
...
Session summary
+-----------------+-------------------------------------------------------+
| Total Questions | 9                                                     |
| Correct         | 8                                                     |
| Accuracy        | 88.9%                                                 |
+-----------------+-------------------------------------------------------+
| Missed Terms    | Which built-in function returns the length of a list? |
+-----------------+-------------------------------------------------------+
```

### Writing your own deck

Put a JSON file in `data/` using either layout:

```json
{"cards": [{"front": "TLS", "back": "Transport Layer Security"}]}
```

## Project structure

```
main.py                 CLI entry point (argparse, wiring, exit codes)
models.py               Flashcard, AnswerRecord, SessionStats
quiz_engine.py          QuizMode strategies, QuizModeFactory, QuizSession loop
ui.py                   ConsoleUI: prompts, colours, summary and history tables
utils/file_handler.py   Deck loading/validation, progress history, export
data/                   Sample decks (glossary.json, python_basics.json)
tests/                  pytest suite (loader, quiz modes, integration)
docs/                   AI edit log, final report, coverage report
```

Design notes: `QuizSession` receives `ask` and `on_result` callables, so the quiz loop has no dependency on the terminal and is tested with scripted input. Adding a new mode (for example spaced repetition) means one new `QuizMode` subclass and one entry in `QuizModeFactory._modes`.

## Quality checks

```bash
python -m pytest tests/                                  # 68 tests
python -m pytest --cov=. --cov-report=html --cov-report=term   # 100% coverage
flake8 .                                                 # no errors
mypy .                                                   # no issues
black --check . && isort --check --profile black .
```

The latest coverage output is saved in `docs/coverage_report.txt`, and the HTML report in `htmlcov/`.

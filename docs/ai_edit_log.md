# AI Edit Log

**Project:** Flashcard Quizzer
**AI tool:** Claude (Claude Code-style agent with a terminal: it wrote files, ran pytest, flake8, mypy and the CLI)
**Review aid:** `ai_guidance/code_review_checklist.md`

---

### 2026-12-18 - 1. Data layer: loader and validation

**Context:** Phase 1 needed a loader for both JSON layouts that never shows a raw traceback.

**AI Tool Used:** Claude

**Prompt/Request:** "In `utils/file_handler.py`, write `load_flashcards(path) -> list[Flashcard]`. Support `[{"front","back"}]` and `{"cards": [...]}`. Raise a custom `FlashcardLoadError` with a one-line, user-facing message for: missing file, malformed JSON (include line and column), a top-level value that is not a list, an empty deck, a card that is not an object, and a missing or empty `front`/`back` (say which card number). Put `Flashcard` in its own `models.py` as a frozen dataclass. Type hints and docstrings everywhere."

**AI Response:** A loader that handled both layouts and raised `FlashcardLoadError`. Its first draft wrapped the whole function in `except Exception` and turned everything into "Could not load deck".

**Changes Made:**
- Asked for specific handlers only: `json.JSONDecodeError` (with `lineno`/`colno`) and `OSError`/`UnicodeDecodeError` for unreadable files
- Asked for the validation to be split into `parse_cards()` so it can be tested without files
- Added a 5 MB size guard and whitespace stripping on `front`/`back`

**Reasoning:** A catch-all hides real programming bugs and gives the user nothing to act on. "line 1, column 11" and "card 3 is missing 'back'" can be fixed immediately. A non-UTF-8 file raised `UnicodeDecodeError`, which the first draft did not anticipate at all.

**Outcome:** `test_load_invalid_json`, `test_load_missing_required_field` and a parametrised test of six bad structures pass. Manual run: `Error: bad.json: card 1 is missing a non-empty 'back' field`.

**Lessons Learned:** Listing each failure case in the prompt gave much better error handling than "add error handling". Each listed case became a test.

---

### 2026-12-18 - 2. Strategy and Factory for quiz modes

**Context:** Phase 2 required a `QuizMode` abstract base class, three strategies and a factory.

**AI Tool Used:** Claude

**Prompt/Request:** "Create `quiz_engine.py` with an abstract `QuizMode` that owns a queue of cards and exposes `has_next()`, `next_card()` and `record_result(card, correct)`. Implement `SequentialMode`, `RandomMode` and `AdaptiveMode`. Add `QuizModeFactory.create(name, cards)` that raises `ValueError` listing valid modes for unknown names. `RandomMode` must accept an injectable `random.Random` so tests are deterministic."

**AI Response:** The three classes and a factory. The first version of the factory was an `if/elif` chain, and each subclass re-implemented `next_card()`.

**Changes Made:**
- Replaced the `if/elif` chain with a `{name: class}` registry and `available_modes()`, which `argparse` now uses for `choices=`
- Moved `next_card`/`has_next` into the base class; subclasses only override `_initial_order()` (and Adaptive overrides `record_result`)
- Made the factory normalise input (`"  Adaptive "` works)

**Reasoning:** With the `if/elif` chain, adding "spaced repetition" meant editing the factory logic and the CLI choices separately. Duplicated `next_card()` code in three classes is exactly what the pattern is meant to avoid.

**Outcome:** `test_quiz_mode_factory` checks all three types; the CLI help lists modes straight from the factory.

**Lessons Learned:** The AI produced a working pattern but not the simplest one. Asking "what has to change to add a fourth mode?" exposed the duplication.

---

### 2026-12-18 - 3. Adaptive mode could loop forever

**Context:** The adaptive mode must prioritise cards the user gets wrong.

**AI Tool Used:** Claude

**Prompt/Request:** "Implement `AdaptiveMode.record_result` so a wrong card is asked again later in the same session."

**AI Response:** It appended every wrong card to the end of the queue.

**Changes Made:**
- Reviewed the logic and found that a user who never knows one answer gets that card forever: the session never ends. Re-prompted: "Re-insert a wrong card `reinsert_gap` positions ahead (default 2) and cap repeats per card at `max_repeats` (default 2). Also order the initial queue by miss rate from saved history, keeping file order for ties."
- Added `test_adaptive_mode_caps_repeats` (one card always wrong is asked exactly 3 times) and `test_adaptive_mode_prioritises_past_misses`

**Reasoning:** Unbounded loops are a classic AI blind spot: the happy path works, the edge case hangs. Putting the card two places later (not at the end) is also better for learning on long decks.

**Outcome:** Manual run on `python_basics.json`: the missed "len" question came back as Q5 after being missed at Q2, and the session ended normally.

**Lessons Learned:** Always ask "how does this terminate?" for any loop the AI writes.

---

### 2026-12-18 - 4. Making the quiz loop testable (and Ctrl+D)

**Context:** `test_full_session` had to simulate a user answering three questions.

**AI Tool Used:** Claude

**Prompt/Request:** "Write the quiz loop and an integration test that answers three questions."

**AI Response:** A loop that called `input()` and `print()` directly, and a test that patched `builtins.input` with `monkeypatch`. It caught `KeyboardInterrupt` but not `EOFError`.

**Changes Made:**
- Refactored: `QuizSession` now receives `ask` and `on_result` callables; `ConsoleUI` provides real implementations, tests pass a scripted input function and a `StringIO`
- `ConsoleUI.ask` turns `exit`/`quit`, Ctrl+C and Ctrl+D (`EOFError`) into a `QuitQuiz` exception; the session catches it and still returns partial stats
- Added a parametrised test for all four ways of quitting

**Reasoning:** Patching built-ins makes tests fragile and mixes UI with logic. Piping input (`printf ... | python main.py`) ends with EOF, which crashed the AI's version with a traceback.

**Outcome:** The loop has no terminal dependency; `test_user_can_quit_gracefully` covers `exit`, `QUIT`, Ctrl+C and Ctrl+D.

**Lessons Learned:** Dependency injection is what makes AI-generated logic easy to verify.

---

### 2026-12-18 - 5. Summary table broke on long questions

**Context:** Manual testing of the CLI after all tests were green.

**AI Tool Used:** Claude

**Prompt/Request:** "Render the end-of-session summary as a table: Total Questions, Correct, Accuracy %, Missed Terms."

**AI Response:** A table with a fixed 40-character value column and missed terms joined by commas.

**Changes Made:**
- Running `python_basics.json` showed the right border pushed out of line by "Which built-in function returns the length of a list?". Re-prompted: "Size the value column to its content up to 60 characters, truncate longer values with '...', and put each missed term on its own row."
- Added `test_render_summary_keeps_borders_aligned_for_long_terms`, which asserts every line has the same length

**Reasoning:** The sample deck I tested with in the prompt had short acronyms, so the AI assumed short values. The second sample deck uses full questions.

**Outcome:** The table stays aligned for both decks.

**Lessons Learned:** 100% coverage did not catch this; actually running the app did. Tests prove what you thought to check, not that the output looks right.

---

### 2026-12-18 - 6. Tooling: mypy configuration error

**Context:** Definition of Done requires clean mypy and flake8.

**AI Tool Used:** Claude

**Prompt/Request:** "Add config files so `flake8 .` and `mypy .` run cleanly with an 88-character line length (Black's)."

**AI Response:** `.flake8`, `mypy.ini` with `python_version = 3.10`, and `setup.cfg`.

**Changes Made:** `mypy .` failed inside an unrelated site-packages stub ("Type statement is only supported in Python 3.12"), because the pinned version was older than the installed interpreter. Removed `python_version`, kept `disallow_untyped_defs = True` for app code and relaxed it only for `tests/`. Added `E203` to flake8's ignore list, the standard Black compatibility setting.

**Reasoning:** The goal was strict typing for the application, not a broken checker.

**Outcome:** `mypy .`: "Success: no issues found in 11 source files"; `flake8 .`: no output.

**Lessons Learned:** AI-written config needs the same review as code; plausible settings can still conflict with the environment.

---

## Summary Statistics

- **Total AI interactions:** about 15 prompts (6 documented above)
- **Lines of AI-generated code used:** about 1,250 (705 application, about 545 tests)
- **Lines of AI-generated code modified:** about 150 after review
- **Most helpful AI interaction:** #4, separating the loop from the terminal
- **Most challenging AI interaction:** #3, the adaptive loop that could never end
- **Biggest lesson learned:** green tests are necessary but not sufficient; run the app and ask how every loop ends

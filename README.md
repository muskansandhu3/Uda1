# Software engineering projects

Each directory is an independent project. Open a project to see its setup instructions or read the architecture report.

| Course | Project | What to explore |
| --- | --- | --- |
| 1 | [Udatracker](01-Udatracker/) | Create orders, update their status and filter them in the browser. |
| 2 | [Personal Finance Manager](02-Finance-Manager/) | Follow deposits, expenses and a freelance invoice through a single ledger. |
| 3 | [Real-Time Fraud Detection](03-Fraud-Detection/) | Trace a transaction from ingestion to analyst review and examine recovery scenarios. |
| 4 | [Flashcard Quizzer](04-Flashcard-Quizzer/) | Run a quiz, revisit missed questions and export results. |

## Running the tests

From the project folder, follow its README to install dependencies. For Courses 1 and 2, enter the starter directory first.

| Project | Command |
| --- | --- |
| Udatracker | `python -m pytest -q` |
| Personal Finance Manager | `python -m unittest discover` |
| Flashcard Quizzer | `python -m pytest --cov=. --cov-report=term` |

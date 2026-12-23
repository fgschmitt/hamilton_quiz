# RULES.md

## Tech Stack & Environment
- Python 3.11+ with an isolated virtual environment (`.venv`).
- GUI framework: **PySide6** (do not introduce `pygame` or mix multiple GUI toolkits).
- Testing: `pytest`. Prefer minimal, well-maintained dependencies (`rapidfuzz` for fuzzy line grading).

## Architecture Rules
- **Strict separation of concerns:** `gui/` may only display state and forward user events to `quiz_engine.py` and `leaderboard.py`. No CSV parsing, ambiguity indexing, or grading math inside widgets.
- **Immutability of source data:** Never overwrite the user's raw Kaggle CSV in place; write normalized caches or leaderboards to a separate local file (e.g., `local_data/leaderboard.json`).
- **Ambiguity-first data model:** Represent correct songs, speakers, and following lines as collections/sets so repeated lines across songs are handled cleanly.

## Grading & UX Rules
- Exclude the final line of a song from questions that require a following line.
- Use comboboxes/dropdowns for song title and speaker selection; use a text input for the following line.
- Grading must normalize case, whitespace, and punctuation, support fuzzy/spelling-tolerant matching for proper nouns and contractions, and surface the canonical lyric on every answered question.

## Scope & Quota Discipline
- Do not write code during planning turns.
- Ask concise clarifying questions only when a requirement blocks implementation.
- Prefer small, focused diffs and avoid speculative abstractions.
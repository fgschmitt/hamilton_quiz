# AGENTS.md

## Project Overview
Python desktop lyrics quiz for the musical *Hamilton*, backed by a ~4,000-row CSV (`title,speaker,lines`).

## Repository Map
- `SPEC.md`: Product requirements, data edge cases, and grading rules.
- `RULES.md`: Non-negotiable engineering, architecture, and workflow constraints.
- `data/`: Input CSV dataset (treat as read-only unless explicitly asked to clean).
- `src/hamilton_quiz/`: Core logic (`models.py`, `loader.py`, `ambiguity.py`, `grading.py`, `quiz_engine.py`, `leaderboard.py`) and `gui/`.
- `tests/`: `pytest` unit tests for data loading, ambiguity resolution, and grading.

## Agent Workflow
1. Always read `RULES.md` and `SPEC.md` before proposing changes.
2. Work in one phase at a time; do not refactor unrelated modules.
3. Keep business logic and grading strictly inside `src/hamilton_quiz/` (outside `gui/`).
4. After editing core logic, run `pytest` and report exact results.
5. Summarize every file created or modified and list any assumptions or edge cases left untested.
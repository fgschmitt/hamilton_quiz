# SPEC.md — *Hamilton* Lyrics Quiz

## 1. Overview
Build a desktop lyrics quiz application in Python for the musical *Hamilton*, backed by a ~4,000-row CSV dataset (`data/hamilton_lyrics.csv`) containing all songs, including *The Reynolds Pamphlet*. The application must support configurable difficulty modes, ambiguity-aware question generation, spelling-tolerant grading for the following line, a clean modern GUI built with **PySide6**, and a persistent local leaderboard.

## 2. Input Data & Schema
- **Source file:** `data/hamilton_lyrics.csv` (treated as read-only; never overwritten in place).
- **Columns:** `title`, `speaker`, `lines` (representing a single lyric line in song order).
- **Known data quirks to handle at load time:**
  - Spelling inconsistencies in raw titles or speakers (for example, `"The Reynolds Pamphet"` vs. `"The Reynolds Pamphlet"`): preserve raw values for display or record a non-destructive normalization mapping so filtering and tests remain deterministic.
  - Blank, whitespace-only, or stage-direction-only rows: handle safely without crashing indexers.
  - Song boundaries: track each line's position within its song so the **final line of a song** is marked as ineligible for prompts that require a following line.

## 3. Core Concepts & Ambiguity Handling
Many lines in *Hamilton* repeat across songs or are delivered by multiple speakers/ensembles (e.g., `"I am not throwing away my shot"`).
- Build an ambiguity index mapping each normalized prompt (1 line, or 2–3 consecutive lines when disambiguation is needed) to:
  - `valid_titles`: set of song titles containing the prompt
  - `valid_speakers`: set of speakers/characters/ensembles associated with the prompt
  - `valid_next_lines`: list of valid following lines across matching occurrences
- **Multi-line prompts:** Support expanding a prompt to 2–3 consecutive lines when needed (e.g., in harder modes or to disambiguate short repeated lines), while recording whether the prompt is ambiguous.

## 4. Game Modes, Difficulty & Question Flow
Users configure a session on the **Settings** screen before clicking **Start Quiz**:
- **Question count:** Configurable integer (e.g., 5, 10, 15, 20, or up to available eligible lines).
- **Difficulty tiers:**
  - **Easy:** Shows the prompt line (and optionally reveals the speaker, or asks for a single guided field) with low-friction selection.
  - **Medium:** Requires answering the **song title** and **speaker** (using searchable dropdowns/comboboxes).
  - **Hard:** Requires **song title**, **speaker** (via searchable dropdowns/comboboxes), and the **following line** (via free-text entry).
- **Ambiguous-line toggle:** Allow users to include or exclude ambiguous prompts (defaulting to supported in Medium/Hard). When ambiguous lines are enabled, **any** valid song title or speaker in the matched set counts as correct for that field.
- **Timer:** Track elapsed time per question and total quiz duration (`elapsed_seconds`).

## 5. Answer Controls & Grading Rules
- **Song & speaker inputs:** Searchable dropdowns/comboboxes populated from the dataset to prevent spelling errors on song titles and ensemble labels.
- **Following-line input:** Free-text entry box.
- **Normalization pipeline (before comparison):**
  - Lowercase and collapse repeated whitespace.
  - Strip/standardize punctuation and fold diacritics where appropriate.
  - Expand common contractions (e.g., `"i'm"` → `"i am"`).
- **Spelling-tolerant / fuzzy grading:**
  - Use `rapidfuzz` (token/edit similarity) plus optional phonetic checks (e.g., Soundex/Metaphone) to tolerate proper nouns, historical names, and tricky spellings (e.g., *Schuyler*, *Lafayette*, *Reynolds*, *Je suis*).
  - Classify line answers into clear outcomes: **Correct**, **Close (typo/near-match)**, or **Incorrect**.
  - Always display the canonical lyric line(s), speaker(s), and song title(s) on the answer feedback view.
- **Scoring & partial credit:**
  - Award points per component rather than all-or-nothing on Hard mode (e.g., 1 pt for song, 1 pt for speaker, 2 pts for following line, with optional bonus points for unambiguous prompts).
  - Track whether a run used hints, forgiving/close-match credit, or filtered out ambiguous lines.

## 6. GUI Screens & Architecture
Use **PySide6** with a clean, modern layout and strict separation between UI and logic:
- **Settings View:** Question count, difficulty selector, ambiguous-line toggle, timer display option, and **Start Quiz** button.
- **Quiz View:** Prompt display (1–3 lines), searchable song/speaker dropdowns, following-line text input, submit/next controls, running score & timer, and immediate feedback panel with canonical lyrics.
- **Summary & Leaderboard View:** End-of-game breakdown (score, max score, accuracy, time, per-question review) plus a persistent leaderboard table.

## 7. Leaderboard & Persistence
- Store entries locally in `local_data/leaderboard.json` (or SQLite), outside `data/`.
- Each record includes: `timestamp`, `score`, `max_score`, `accuracy`, `difficulty`, `question_count`, `elapsed_seconds`, `include_ambiguous`, and `grading_mode` (e.g., `strict` vs. `fuzzy_assisted`).
- Support sorting by score (primary) and completion time (tie-breaker), and optionally separating strict vs. assisted runs.

## 8. Non-Goals & Constraints
- No `pygame` or mixed GUI toolkits.
- No audio playback or external API calls required to run the quiz.
- Core logic (`models.py`, `loader.py`, `ambiguity.py`, `grading.py`, `quiz_engine.py`, `leaderboard.py`) must remain independent of PySide6 and covered by `pytest` unit tests.
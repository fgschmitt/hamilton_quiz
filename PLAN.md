# PLAN.md — *Hamilton* Lyrics Quiz (Finalized Build Plan)

> **For a fresh chat:** When asked to `"execute step 1 in PLAN.md"` (or any step), read [RULES.md](RULES.md), [AGENTS.md](AGENTS.md), [SPEC.md](SPEC.md), and this file, then implement **only that step**. Do not modify `data/hamilton_lyrics.csv`.

---

## 1. Verified Dataset Facts (`data/hamilton_lyrics.csv`)

Inspected read-only before planning (do not re-derive unless verifying tests):

- **Format:** UTF-8 (no BOM), CRLF line endings, header `title,speaker,lines`.
- **Size:** `3,709` data rows, `46` contiguous songs, `140` unique raw `speaker` strings (`139` excluding `Recorded Samples`), `0` blank/null/malformed rows, `0` embedded newlines.
- **Title spelling:** `"The Reynolds Pamphlet"` (75 rows) is already spelled correctly; no title-alias hack is needed for this dataset.
- **Shortest song:** `"Best of Wives and Best of Women"` (`12` rows).
- **Exact special rows** (`data` = 0-based row index after header; `csv_line` = 1-based line number in file):
  - **Exclude — `Recorded Samples`** (`9` rows, *Satisfied*, `data=928..936`).
  - **Exclude — pure `{...}` stage directions** (`2` rows):
    - `data=2440` (`csv_line=2442`): *The Room Where It Happens*, `COMPANY`, `{screams in chaos}`
    - `data=2829` (`csv_line=2831`): *I Know Him*, `SENTINEL`, `{whispers in King George's ear}`
  - **Exclude — punctuation-only lines** (`3` rows, *Yorktown (The World Turned Upside Down)*, line is `'`):
    - `data=1563` (`csv_line=1565`), `data=1571` (`csv_line=1573`), `data=1573` (`csv_line=1575`).
  - **Fix — literal UTF-8 replacement characters (`U+FFFD`, bytes `\xef\xbf\xbd`)** (`2` rows):
    - `data=1003` (`csv_line=1005`): `Have to be nave to set that aside` → `Have to be naive to set that aside`
    - `data=2382` (`csv_line=2384`): `And here's the pice de rsistance:` → `And here's the piece de resistance:`
  - **Standardize — curly apostrophes `’` (`U+2019`) → ASCII `'`** (`5` rows, all in *The Reynolds Pamphlet*): `data=3009, 3031, 3032, 3037, 3038`.
  - **Em-dash `—` (`U+2014`)** (`1` row): `data=3003` (`csv_line=3005`), `Angelica—` (normalize to `-` during grading comparison).
  - **Trailing whitespace:** `147` rows (`0` leading, `0` double spaces).
  - **Keep inline `(...)` overlapping vocals:** `7` rows (all in *The Reynolds Pamphlet*).
  - **Word counts** (after excluding `Recorded Samples` and `{...}`): `0` words = `3` rows (the `'` rows above), `1` word = `427` rows, `2` words = `295` rows, `3` words = `356` rows, `>= 2` words = `3,268` rows, `>= 3` words = `2,973` rows.
  - **Ambiguity snapshot (lowercased exact line):** `113` lines repeat across `>1` song; `206` across `>1` speaker; `221` consecutive identical lines exist within songs.

---

## 2. Environment, Packaging & Build Pipeline

- **Fresh isolated virtual environment:** Create `lyrics_quiz/.venv` from scratch with **no** system site packages (`python3 -m venv .venv`). Note: Python on this machine is `3.14.x`; `pyproject.toml` targets `>=3.11`.
- **Dependencies** (keep minimal per `RULES.md`):
  - Runtime: `rapidfuzz`, `PySide6` (no `pygame` or other GUI toolkit).
  - Dev/Test: `pytest` (optional: `build` only if producing distributions in Step 5).
- **`pyproject.toml` configuration:**
  - `src/` layout using `setuptools.build_meta` (`[tool.setuptools.packages.find]` with `where = ["src"]`).
  - `[project]` metadata, `requires-python = ">=3.11"`, `dependencies = ["rapidfuzz", "PySide6"]`, `[project.optional-dependencies] dev = ["pytest"]`.
  - `[tool.pytest.ini_options]`: `testpaths = ["tests"]`, `pythonpath = ["src"]`.
- **Build / Pipeline script (`scripts/build.sh`):**
  - Executable bash script (works from `lyrics_quiz/` with no `make` dependency) supporting subcommands/flags:
    - `setup`: create fresh `.venv` (if absent) and run `.venv/bin/python -m pip install --upgrade pip && .venv/bin/pip install -e ".[dev]"`.
    - `test`: run `.venv/bin/pytest -v`.
    - `check`: run `.venv/bin/python -m compileall src tests` and verify `data/hamilton_lyrics.csv` is present/readable.
    - `run`: launch the PySide6 app via `.venv/bin/python -m gui.app` (wired up in Step 4).
    - `all` (default): run `setup`, `check`, and `test`.
  - Add `.gitignore` covering `.venv/`, `local_data/`, `__pycache__/`, `.pytest_cache/`, `*.egg-info/`, `dist/`, `build/`.
- **Note on offline/sandboxed installs:** If creating `.venv` works offline but `pip install` needs network access, request/use network only for the single `pip install` step; otherwise run everything sandboxed.

---

## 3. Confirmed Data Rules (Non-Destructive)

All raw values (`raw_title`, `raw_speaker`, `raw_line`) are preserved on every loaded record. `data/hamilton_lyrics.csv` is strictly read-only.

### 3.1 Track & Line Ordering
- Assign `track_number` (`1`–`46`) sequentially from song order in the CSV (songs are contiguous).
- Assign `song_line_index` (`0`-based) within each track **after** excluded rows are skipped.
- Mark the final kept line of each track `is_last_line = True` (ineligible as a prompt that requires a following line).

### 3.2 Row Exclusions
Exclude from both prompts and following-line targets:
1. `speaker.strip() == "Recorded Samples"` (`9` rows).
2. Pure curly-brace stage directions matching `^\s*\{[^}]*\}\s*$` (`2` rows).
3. Punctuation-only lines with no alphanumeric character (`3` rows containing only `'`).

Adjacent valid lyric lines separated by an excluded row remain consecutive inside the same track.

### 3.3 Line Text Normalization (`display_line` vs. `norm_line`)
- **`display_line`** (shown to the user and saved as canonical reference):
  - Strip leading/trailing whitespace.
  - Replace curly apostrophes `’` (`\u2019`) with ASCII `'`.
  - Replace known `U+FFFD` corruptions with plain ASCII:
    - `na\ufffdve` → `naive`
    - `pi\ufffdce de r\ufffdsistance:` → `piece de resistance:`
  - Keep inline parentheses `(...)` overlapping vocals intact.
- **`norm_line`** (used for ambiguity grouping in `ambiguity.py`; extended in `grading.py`):
  - Lowercase, strip leading/trailing whitespace, collapse internal whitespace, unify `’` → `'`, `—` → `-`, and strip/standardize outer punctuation cleanly so `"Wait for it!"` and `"wait for it"` group sensibly while preserving distinct words.

### 3.4 Minimum Prompt Word Count & Persistent User Exclusions
- **Word count:** Count whitespace-separated tokens containing at least one alphanumeric character (`[A-Za-z0-9]`).
- **Default:** `min_prompt_words = 2` (excludes 0-word and 1-word lines from being **prompts**, yielding ~3,268 candidates before final-line, ambiguity, and user-exclusion filters). Keep an optional `3`-word setting for Settings UI.
- **Short 1-word lines** stay in the track sequence as valid *following lines* (unless excluded by Section 3.2).
- **Persistent user exclusions:** Support passing a `set[str]` of excluded line/prompt keys loaded from `local_data/excluded_lines.json` (never inside `data/`). Quiz View exposes an **"Exclude line from future runs"** button.

### 3.5 Speaker Normalization (`raw_speaker` → `canonical_speaker`)
Apply deterministic rules in order:
1. **Trim whitespace & normalize typos:**
   - `ANGLIECA` → `ANGELICA`
   - `EXEPT` → `EXCEPT`
2. **Strip performance-direction parentheticals:**
   - Remove `(whispering)` (so `FULL COMPANY EXCEPT HAMILTON (whispering)` becomes `COMPANY (EXCEPT HAMILTON)`).
3. **Normalize synonym group tokens** (token-level, preserving qualifiers & lead+group pairs):
   - `FEMALE ENSEMBLE` → `ENSEMBLE WOMEN`
   - `MALE ENSEMBLE`, `MALE COMPANY` → `ENSEMBLE MEN`
   - `FULL COMPANY` → `COMPANY`
   - `FULL ENSEMBLE` → `ENSEMBLE`
   - `ALL MEN` → `MEN`
   - `ALL WOMEN` → `WOMEN`
4. **Normalize exclusion syntax:**
   - Convert both `BASE EXCEPT <rest>` and `BASE (EXCEPT <rest>)` into `BASE (EXCEPT <sorted, ' & '-joined names>)`:
     - `COMPANY EXCEPT HAMILTON` → `COMPANY (EXCEPT HAMILTON)`
     - `COMPANY (EXCEPT HAMILTON/ELIZA)` → `COMPANY (EXCEPT ELIZA & HAMILTON)`
     - `COMPANY (EXCEPT HAMILTON AND ELIZA)` → `COMPANY (EXCEPT ELIZA & HAMILTON)`
     - `COMPANY (EXCEPT ANGLIECA & ELIZA & HAMILTON)` → `COMPANY (EXCEPT ANGELICA & ELIZA & HAMILTON)`
     - `FULL COMPANY (EXCEPT HAMILTON AND BURR)` → `COMPANY (EXCEPT BURR & HAMILTON)`
     - `WOMEN (EXEPT ELIZA)` → `WOMEN (EXCEPT ELIZA)`
     - `ALL MEN (EXCEPT HAMILTON)` → `MEN (EXCEPT HAMILTON)`
5. **Collapse order-dependent slash-group duplicates** (sort `/`-delimited tokens alphabetically when there are no mixed `&`/`,` clauses):
   - `BURR/JEFFERSON/MADISON`, `JEFFERSON/MADISON/BURR`, `MADISON/BURR/JEFFERSON` → `BURR/JEFFERSON/MADISON`
   - `LAFAYETTE/LAURENS/MULLIGAN`, `LAFAYETTE/MULLIGAN/LAURENS` → `LAFAYETTE/LAURENS/MULLIGAN`
   - Keep `LEAD & GROUP` distinct from solo `LEAD` or `GROUP` (e.g., `BURR & COMPANY` stays `BURR & COMPANY`).

### 3.6 Speaker Dropdown Ordering (`sort_speakers_for_display`)
Implement a reusable helper in `src/hamilton_quiz/loader.py` (used by GUI comboboxes so `gui/` contains no ranking logic):
1. **Tier 0 — Solo named characters** (no `/`, `&`, `,`, `(`, and not a generic group token like `COMPANY`, `ENSEMBLE`, `MEN`, `WOMEN`, `VOTERS`, `CROWD`, `BOTH`, `TWO MEN VOTERS`, `TWO WOMEN`, `ENSEMBLE 1`, `ENSEMBLE 2`, `ENSEMBLE MAN`, `ANOTHER ENSEMBLE MAN`, `MALE VOTER 1/2`, `FEMALE VOTER 1/2`, `ENSEMBLE MEN`, `ENSEMBLE WOMEN`), sorted by **line count descending**, then alphabetically. This puts `HAMILTON`, `BURR`, `ELIZA`, `WASHINGTON`, `ANGELICA`, `JEFFERSON`, `KING GEORGE`, `PHILIP`, `LAURENS`, `MADISON`, `LAFAYETTE`, `MULLIGAN`, `MARIA`, `SEABURY`, `LEE`, `GEORGE EACKER`, `JAMES REYNOLDS`, `PEGGY`, `DOCTOR`, `MARTHA`, `SENTINEL`, `DEEP VOICE`, `DOLLY` first.
2. **Tier 1 — Core unnamed groups** (`COMPANY`, `ENSEMBLE`, `WOMEN`, `MEN`, `VOTERS`, `ENSEMBLE WOMEN`, `ENSEMBLE MEN`, `CROWD`, etc., without exclusions or multi-character combos), sorted by **line count descending**, then alphabetically.
3. **Tier 2 — Multi-character / composite & exclusion labels** (containing `/`, `&`, `,`, or `EXCEPT`), sorted by **line count descending**, then alphabetically.

*(Note: `ENSEMBLE 1`, `ENSEMBLE 2`, `MALE VOTER 1/2`, etc. can sit at the end of Tier 1 or start of Tier 2; keep the rule simple and deterministic.)*

---

## 4. Difficulty Tiers, Ambiguity & Grading Rules

| Tier | Enum | Shown | Required Answers | Max Pts / Q |
| --- | --- | --- | --- | --- |
| 1 | `EASY` | Prompt line + speaker | Song title (searchable combobox) | `1` |
| 2 | `NORMAL` | Prompt line only | Song title (searchable combobox) | `1` |
| 3 | `MEDIUM` | Prompt line only | Song title + speaker (searchable comboboxes) | `2` (`1` + `1`) |
| 4 | `HARD` | Prompt line only | Song title + speaker + following line (free text) | `4` (`1` + `1` + `2`) |

- **Confirmed ambiguity acceptance rule:** When a prompt occurs multiple times, **any** matching occurrence's song title (`valid_titles`), speaker (`valid_speakers`), or following line (`valid_next_lines`) counts as correct.
- **Ambiguous-line toggle:** Users can include or exclude ambiguous prompts (`include_ambiguous`, default `True` for Normal/Medium/Hard).
- **Multi-line expansion:** Index `1`-line, `2`-line, and `3`-line consecutive prompts within the same song so prompts can be expanded to disambiguate short/repeated lines.
- **Close-match partial credit (Hard mode):** `rapidfuzz` grading returns `CORRECT` (`2` pts), `CLOSE` (`1` pt), or `INCORRECT` (`0` pts). Always show canonical lyric(s), speaker(s), and song title(s) in feedback. Track `grading_mode` (`strict` vs. `fuzzy_assisted`).

---

## 5. Module Layout & Contracts

```text
lyrics_quiz/
├── pyproject.toml
├── .gitignore
├── scripts/
│   └── build.sh                    # setup / check / test / run / all
├── data/
│   └── hamilton_lyrics.csv         # READ-ONLY
├── local_data/                     # runtime artifacts, gitignored
│   ├── leaderboard.json
│   └── excluded_lines.json
├── src/
│   ├── hamilton_quiz/
│   │   ├── __init__.py
│   │   ├── models.py               # LyricRow, SongTrack, PromptEntry, AmbiguityIndex, Difficulty, ...
│   │   ├── loader.py               # load_lyrics(), normalize_speaker(), sort_speakers_for_display(), exclusions
│   │   ├── ambiguity.py            # build_ambiguity_index(), get_eligible_prompts()
│   │   ├── grading.py              # normalize_for_grading(), grade_next_line(), GradeOutcome, GradeResult
│   │   ├── quiz_engine.py          # QuizConfig, QuizSession, timers, scoring, exclusion writer
│   │   └── leaderboard.py          # LeaderboardEntry, load/save/sort/filter leaderboard.json
│   └── gui/
│       ├── app.py                  # QMainWindow, stacked views
│       ├── settings_view.py        # config UI + Start Quiz
│       ├── quiz_view.py            # prompt, searchable comboboxes, line input, feedback, Exclude button
│       └── leaderboard_view.py     # summary review + leaderboard table
└── tests/
    ├── test_loader.py
    ├── test_ambiguity.py
    ├── test_grading.py
    ├── test_quiz_engine.py         # added in Step 3
    └── test_leaderboard.py         # added in Step 3
```

---

## 6. Five-Step Build Plan

### Step 1 — Environment, Build Script, `models.py`, `loader.py`, `ambiguity.py` & `pytest` *(NEXT)*
Deliverables:
1. **`.gitignore`**, **`pyproject.toml`**, and executable **`scripts/build.sh`** (`setup`, `check`, `test`, `run`, `all`).
2. **Fresh `.venv`** created from scratch (`python3 -m venv .venv`) and installed via `.venv/bin/pip install -e ".[dev]"` (`rapidfuzz`, `PySide6`, `pytest`).
   - *Note:* If `PySide6` download is undesirable during Step 1, it is fine to install `rapidfuzz` and `pytest` first or put `PySide6` under runtime deps in `pyproject.toml` and install `.[dev]` cleanly in one shot.
3. **`src/hamilton_quiz/models.py`** — immutable dataclasses:
   - `Difficulty(Enum)`: `EASY`, `NORMAL`, `MEDIUM`, `HARD`.
   - `LyricRow`: `row_id` (unique stable key, e.g., `f"{track_number}:{song_line_index}"`), `track_number`, `song_line_index`, `raw_title`, `title`, `raw_speaker`, `speaker` (canonical), `raw_line`, `display_line`, `norm_line`, `word_count`, `is_last_line`.
   - `SongTrack`: `track_number`, `title`, `rows: tuple[LyricRow, ...]`.
   - `PromptEntry`: `prompt_key` (normalized tuple/joined text), `span_length` (`1`, `2`, or `3`), `display_lines: tuple[str, ...]`, `occurrences: tuple[LyricRow, ...]` (starting row of each occurrence), `valid_titles: frozenset[str]`, `valid_speakers: frozenset[str]`, `valid_next_lines: tuple[str, ...]` (deduplicated preserving order, or only non-empty continuations from non-last occurrences), `is_ambiguous: bool`, `min_word_count: int`.
   - `AmbiguityIndex`: holds mappings by `span_length` (`1`, `2`, `3`) plus helper lookup/filter methods.
4. **`src/hamilton_quiz/loader.py`**:
   - `normalize_speaker(raw_speaker: str) -> str` implementing Section 3.5.
   - `normalize_display_line(raw_line: str) -> str` and `normalize_line_key(display_line: str) -> str` implementing Section 3.3.
   - `count_words(text: str) -> int` implementing Section 3.4.
   - `load_lyrics(csv_path: Path) -> list[SongTrack]` (read-only UTF-8 read, assigns `track_number` `1..46`, applies exclusions, builds `LyricRow`s and marks `is_last_line`).
   - `sort_speakers_for_display(tracks: Sequence[SongTrack]) -> list[str]` implementing Section 3.6.
   - `get_titles_in_order(tracks: Sequence[SongTrack]) -> list[str]` (or alphabetical — expose both/pick track order with clear docstring).
   - `load_excluded_lines(path: Path) -> set[str]` and `save_excluded_line(path: Path, key: str) -> None` (create parent dir only when writing).
5. **`src/hamilton_quiz/ambiguity.py`**:
   - `build_ambiguity_index(tracks: Sequence[SongTrack], max_span: int = 3) -> AmbiguityIndex`:
     - For `span` in `1..max_span`, slide over consecutive rows inside each `SongTrack`.
     - Populate `valid_titles`, `valid_speakers` (canonical), and `valid_next_lines` (from `track.rows[i + span].display_line` when `i + span < len(track.rows)`).
     - Mark `is_ambiguous = len(valid_titles) > 1 or len(valid_speakers) > 1 or len(set(norm_next_lines)) > 1` (document clearly that ambiguous means >1 title, >1 speaker, or >1 distinct following line — or provide `is_title_speaker_ambiguous` if helpful for Easy/Normal/Medium!).
   - `get_eligible_prompts(index: AmbiguityIndex, *, span: int = 1, require_next_line: bool = True, include_ambiguous: bool = True, min_prompt_words: int = 2, excluded_keys: AbstractSet[str] = frozenset()) -> list[PromptEntry]`.
6. **Tests (`tests/test_loader.py` and `tests/test_ambiguity.py`)**:
   - Synthetic tiny CSV fixtures (`tmp_path`) testing every edge case + read-only smoke test against `data/hamilton_lyrics.csv`.
   - Assert: `46` tracks, sequential `track_number`, `is_last_line` only on final kept row per track, `Recorded Samples` / `{...}` / `'` rows excluded, `(...)` overlapping vocals kept, `naive` and `piece de resistance:` fixed, no curly apostrophes `’`, no trailing whitespace, speaker typo/order/synonym/exclusion normalization, `sort_speakers_for_display()` puts main characters (`HAMILTON`, `BURR`, `ELIZA`, `WASHINGTON`, …) ahead of ensemble/multi-character labels, ambiguity sets across multiple songs/speakers, 2–3-line disambiguation, `min_prompt_words`, `excluded_keys`, and final-line exclusion.
7. **Verification:** Run `./scripts/build.sh` (or `.venv/bin/pytest -v`), report exact test counts, summarize files created/modified, and confirm `data/hamilton_lyrics.csv` is untouched.

### Step 2 — `grading.py` + `tests/test_grading.py`
- Full grading normalization pipeline: lowercase, collapse whitespace, fold diacritics, unify apostrophes/dashes, strip punctuation, expand common contractions (`"i'm"` → `"i am"`, `"don't"` → `"do not"`, `"gon'"` → `"going to"` etc.).
- `rapidfuzz` similarity matching (plus optional lightweight phonetic fallback for names like *Schuyler*, *Lafayette*, *Reynolds*, *Je suis*).
- Return `GradeResult` with `GradeOutcome` (`CORRECT`, `CLOSE`, `INCORRECT`), score, and canonical display lines.
- Unit tests covering exact matches, contractions, punctuation/case differences, proper-noun typos, and clear mismatches. Run `pytest`.

### Step 3 — `quiz_engine.py` + `leaderboard.py` + unit tests
- Session management for all 4 difficulty tiers (`EASY`, `NORMAL`, `MEDIUM`, `HARD`), question count, `include_ambiguous`, `show_timer`, `min_prompt_words`, and `local_data/excluded_lines.json` integration.
- Question sampling without replacement, component-level partial credit (with `CLOSE` credit and `strict` vs. `fuzzy_assisted` grading mode tracking), per-question and total `elapsed_seconds`.
- `leaderboard.py` JSON persistence at `local_data/leaderboard.json`, sorted by score descending then `elapsed_seconds` ascending, optional filter by `grading_mode`.
- Add `tests/test_quiz_engine.py` and `tests/test_leaderboard.py` using `tmp_path`. Run `pytest`.

### Step 4 — PySide6 GUI (`src/gui/`)
- `app.py` (navigation stack), `settings_view.py` (question count, 4-tier difficulty, ambiguous toggle, timer toggle, 2 vs. 3 min-word toggle, **Start Quiz**), `quiz_view.py` (1–3-line prompt, speaker shown on Tier 1, searchable comboboxes ordered by `sort_speakers_for_display()`, following-line text input on Tier 4, Submit/Next, live score & optional timer, canonical feedback panel, **"Exclude line from future runs"** button), `leaderboard_view.py` (summary breakdown, per-question review, sorted leaderboard table with strict/assisted filter).
- Strictly zero CSV parsing, ambiguity indexing, or grading math inside `src/gui/`.

### Step 5 — End-to-End Verification & Polish
- Run `./scripts/build.sh all` and confirm all tests pass.
- Manual smoke test of all 4 difficulty tiers, ambiguity/timer toggles, and persistent line exclusion in the PySide6 GUI.
- Confirm `data/hamilton_lyrics.csv` is unmodified and `local_data/` files persist across restarts.
- Add concise usage instructions (setup/test/run).

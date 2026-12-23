"""Unit tests for hamilton_quiz.quiz_engine."""

from __future__ import annotations

import csv
import random
from pathlib import Path

import pytest

from hamilton_quiz.grading import GradeOutcome
from hamilton_quiz.leaderboard import load_leaderboard
from hamilton_quiz.loader import load_excluded_lines, load_lyrics, normalize_line_key
from hamilton_quiz.models import Difficulty
from hamilton_quiz.quiz_engine import QuizConfig, QuizSession


class _FakeClock:
    """Deterministic monotonic clock for testing per-question and total timers."""

    def __init__(self, times: list[float]) -> None:
        self._times = list(times)
        self._idx = 0

    def __call__(self) -> float:
        value = self._times[self._idx]
        if self._idx < len(self._times) - 1:
            self._idx += 1
        return value


def _write_csv(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["title", "speaker", "lines"])
        writer.writerows(rows)
    return path


def _sample_tracks(tmp_path: Path):
    return load_lyrics(
        _write_csv(
            tmp_path / "quiz.csv",
            [
                ("Song A", "HAMILTON", "I am not throwing away my shot"),
                ("Song A", "HAMILTON", "Next line in A"),
                ("Song A", "BURR", "Final line of A"),
                ("Song B", "LAURENS", "I am not throwing away my shot!"),
                ("Song B", "LAURENS", "Next line in B"),
                ("Song B", "ELIZA", "Unique line in B"),
                ("Song B", "ELIZA", "Final line of B"),
            ],
        )
    )


def test_easy_and_normal_difficulty_contracts(tmp_path: Path) -> None:
    tracks = _sample_tracks(tmp_path)

    easy = QuizSession.from_tracks(
        tracks,
        QuizConfig(difficulty=Difficulty.EASY, question_count=2),
        rng=random.Random(1),
        clock=_FakeClock([10.0, 13.5, 20.0, 22.0]),
    )
    q = easy.start_question()
    assert q is not None
    assert q.show_speaker is True
    assert q.shown_speakers
    assert q.requires_speaker is False
    assert q.requires_next_line is False
    assert q.max_points == 1

    rec = easy.submit_answer(title=next(iter(q.prompt.valid_titles)))
    assert rec.title_correct is True
    assert rec.speaker_correct is None
    assert rec.next_line_result is None
    assert rec.points == 1
    assert rec.elapsed_seconds == 3.5

    normal = QuizSession.from_tracks(
        tracks,
        QuizConfig(difficulty=Difficulty.NORMAL, question_count=2),
        rng=random.Random(1),
    )
    nq = normal.start_question()
    assert nq is not None
    assert nq.show_speaker is False
    assert nq.shown_speakers == ()
    assert nq.requires_speaker is False
    assert nq.max_points == 1


def test_medium_accepts_any_valid_title_and_speaker_for_ambiguous_prompt(
    tmp_path: Path,
) -> None:
    tracks = _sample_tracks(tmp_path)
    session = QuizSession.from_tracks(
        tracks,
        QuizConfig(
            difficulty=Difficulty.MEDIUM,
            question_count=10,
            include_ambiguous=True,
        ),
        rng=random.Random(7),
    )

    shot_key = normalize_line_key("I am not throwing away my shot")
    checked_shot = False
    while not session.is_complete:
        q = session.start_question()
        assert q is not None
        assert q.max_points == 2
        if q.prompt.prompt_key == shot_key:
            # Cross-pair Song A title with Song B speaker -> both are in valid sets
            rec = session.submit_answer(title="Song A", speaker="LAURENS")
            assert rec.title_correct is True
            assert rec.speaker_correct is True
            assert rec.points == 2
            assert rec.canonical_titles == ("Song A", "Song B")
            assert rec.canonical_speakers == ("HAMILTON", "LAURENS")
            checked_shot = True
        else:
            rec = session.submit_answer(
                title=next(iter(q.prompt.valid_titles)),
                speaker="WRONG SPEAKER",
            )
            assert rec.title_correct is True
            assert rec.speaker_correct is False
            assert rec.points == 1

    assert checked_shot is True
    assert session.is_complete is True
    assert session.current_question is None
    with pytest.raises(RuntimeError, match="already complete"):
        session.submit_answer(title="Song A")


def test_hard_partial_credit_fuzzy_assisted_and_leaderboard_persistence(
    tmp_path: Path,
) -> None:
    tracks = _sample_tracks(tmp_path)
    lb_path = tmp_path / "local_data" / "leaderboard.json"

    session = QuizSession.from_tracks(
        tracks,
        QuizConfig(
            difficulty=Difficulty.HARD,
            question_count=2,
            include_ambiguous=False,
        ),
        rng=random.Random(3),
        clock=_FakeClock([0.0, 5.25, 10.0, 14.75]),
    )
    assert session.total_questions == 2
    assert session.total_max_score == 8
    # Final lines are never asked in HARD mode
    while not session.is_complete:
        q = session.start_question()
        assert q is not None
        assert q.prompt.valid_next_lines
        assert q.max_points == 4

        target_next = q.prompt.valid_next_lines[0]
        if session.current_index == 0:
            # Close typo on next line -> 1 (title) + 1 (speaker) + 1 (close) = 3
            typo_next = target_next[:-1] + "xx"
            rec = session.submit_answer(
                title=next(iter(q.prompt.valid_titles)),
                speaker=next(iter(q.prompt.valid_speakers)),
                next_line=typo_next,
            )
            assert rec.next_line_result is not None
            assert rec.next_line_result.outcome is GradeOutcome.CLOSE
            assert rec.points == 3
            assert rec.used_fuzzy_credit is True
        else:
            # Wrong title, right speaker, exact next line -> 0 + 1 + 2 = 3
            rec = session.submit_answer(
                title="Wrong Song",
                speaker=next(iter(q.prompt.valid_speakers)),
                next_line=target_next,
            )
            assert rec.next_line_result is not None
            assert rec.next_line_result.outcome is GradeOutcome.CORRECT
            assert rec.points == 3

    summary = session.build_summary()
    assert summary.score == 6
    assert summary.max_score == 8
    assert summary.accuracy == 75.0
    assert summary.elapsed_seconds == 10.0
    assert summary.grading_mode == "fuzzy_assisted"

    saved = session.record_to_leaderboard(lb_path, timestamp="2026-12-23T15:00:00Z")
    assert len(saved) == 1
    assert load_leaderboard(lb_path) == saved
    assert saved[0].grading_mode == "fuzzy_assisted"


def test_hard_strict_mode_disables_fuzzy_credit(tmp_path: Path) -> None:
    tracks = _sample_tracks(tmp_path)
    session = QuizSession.from_tracks(
        tracks,
        QuizConfig(
            difficulty=Difficulty.HARD,
            question_count=1,
            include_ambiguous=False,
            allow_fuzzy_credit=False,
        ),
        rng=random.Random(1),
    )
    q = session.start_question()
    assert q is not None
    target_next = q.prompt.valid_next_lines[0]
    rec = session.submit_answer(
        title=next(iter(q.prompt.valid_titles)),
        speaker=next(iter(q.prompt.valid_speakers)),
        next_line=target_next[:-1] + "xx",
    )
    assert rec.next_line_result is not None
    assert rec.next_line_result.outcome is GradeOutcome.INCORRECT
    assert rec.next_line_result.points == 0
    assert rec.used_fuzzy_credit is False
    assert session.grading_mode == "strict"


def test_exclude_current_and_last_answered_persist_across_sessions(
    tmp_path: Path,
) -> None:
    tracks = _sample_tracks(tmp_path)
    excl_path = tmp_path / "local_data" / "excluded_lines.json"

    s1 = QuizSession.from_tracks(
        tracks,
        QuizConfig(
            difficulty=Difficulty.NORMAL,
            question_count=10,
            excluded_lines_path=excl_path,
        ),
        rng=random.Random(2),
    )
    first_count = s1.total_questions
    excluded_key_1 = s1.exclude_current_prompt()
    q1 = s1.start_question()
    assert q1 is not None
    s1.submit_answer(title=next(iter(q1.prompt.valid_titles)))
    assert s1.exclude_last_answered_prompt() == excluded_key_1

    q2 = s1.start_question()
    assert q2 is not None
    excluded_key_2 = s1.exclude_current_prompt()
    assert excluded_key_2 != excluded_key_1
    assert load_excluded_lines(excl_path) == {excluded_key_1, excluded_key_2}

    # New session honors persisted exclusions
    s2 = QuizSession.from_tracks(
        tracks,
        QuizConfig(
            difficulty=Difficulty.NORMAL,
            question_count=10,
            excluded_lines_path=excl_path,
        ),
        rng=random.Random(2),
    )
    assert s2.total_questions == first_count - 2
    remaining_keys = set()
    while not s2.is_complete:
        q = s2.start_question()
        assert q is not None
        remaining_keys.add(q.prompt.prompt_key)
        s2.submit_answer(title="anything")
    assert excluded_key_1 not in remaining_keys
    assert excluded_key_2 not in remaining_keys


def test_config_validation_and_empty_pool_raise(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="question_count"):
        QuizConfig(question_count=0)
    with pytest.raises(ValueError, match="min_prompt_words"):
        QuizConfig(min_prompt_words=0)
    with pytest.raises(ValueError, match="prompt_span"):
        QuizConfig(prompt_span=4)

    tracks = _sample_tracks(tmp_path)
    with pytest.raises(ValueError, match="No eligible prompts"):
        QuizSession.from_tracks(
            tracks,
            QuizConfig(min_prompt_words=99),
        )


def test_hard_mode_next_line_hint_and_merged_continuation(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "flow.csv",
        [
            ("Song A", "BURR", "Plannin' for the future see him now"),
            ("Song A", "COMPANY", "ooh"),
            ("Song A", "BURR", "The bow of a ship"),
            ("Song A", "BURR", "headed for a new land"),
        ],
    )
    tracks = load_lyrics(csv_path)

    with_hint = QuizSession.from_tracks(
        tracks,
        QuizConfig(
            difficulty=Difficulty.HARD,
            question_count=1,
            include_ambiguous=False,
            min_prompt_words=5,
            show_next_line_hint=True,
        ),
        rng=random.Random(1),
    )
    q = with_hint.start_question()
    assert q is not None
    assert q.prompt.display_lines == ("Plannin' for the future see him now",)
    assert q.next_line_hint == "5 words"

    # Merged 2-line answer across the short CSV line break scores full credit
    rec = with_hint.submit_answer(
        title="Song A",
        speaker="BURR",
        next_line="The bow of a ship headed for a new land",
    )
    assert rec.next_line_result is not None
    assert rec.next_line_result.outcome is GradeOutcome.CORRECT
    assert rec.next_line_result.points == 2
    assert rec.canonical_next_lines == ("The bow of a ship",)
    assert rec.next_line_result.matched_line == "The bow of a ship headed for a new land"

    # Hint can be turned off cleanly in config
    no_hint = QuizSession.from_tracks(
        tracks,
        QuizConfig(
            difficulty=Difficulty.HARD,
            question_count=1,
            include_ambiguous=False,
            min_prompt_words=5,
            show_next_line_hint=False,
        ),
        rng=random.Random(1),
    )
    nq = no_hint.start_question()
    assert nq is not None
    assert nq.next_line_hint is None


def test_song_balanced_sampling_equalizes_songs_and_allows_wraparound(
    tmp_path: Path,
) -> None:
    rows: list[tuple[str, str, str]] = []
    # One huge song (30 distinct lines) and 4 tiny songs (2 lines each)
    for idx in range(30):
        rows.append(("Huge Song", "HAMILTON", f"Unique huge line number {idx}"))
    for song_num in range(1, 5):
        rows.append((f"Tiny Song {song_num}", "ELIZA", f"Tiny prompt line {song_num}"))
        rows.append((f"Tiny Song {song_num}", "ELIZA", f"Tiny ending line {song_num}"))

    tracks = load_lyrics(_write_csv(tmp_path / "balance.csv", rows))

    # Over 300 1-question quizzes, Huge Song should appear ~1/5 of the time (not 30/38)
    huge_picks = 0
    rng = random.Random(42)
    for _ in range(300):
        s = QuizSession.from_tracks(
            tracks,
            QuizConfig(difficulty=Difficulty.NORMAL, question_count=1),
            rng=rng,
        )
        q = s.start_question()
        assert q is not None
        if q.prompt.valid_titles == frozenset({"Huge Song"}):
            huge_picks += 1
    assert 35 <= huge_picks <= 90  # expected ~60

    # Asking for 7 questions across 5 songs still succeeds by softly repeating songs
    s_wrap = QuizSession.from_tracks(
        tracks,
        QuizConfig(difficulty=Difficulty.NORMAL, question_count=7),
        rng=random.Random(12),
    )
    assert s_wrap.total_questions == 7
    seen_prompt_keys: set[str] = set()
    while not s_wrap.is_complete:
        q = s_wrap.start_question()
        assert q is not None
        assert q.prompt.prompt_key not in seen_prompt_keys
        seen_prompt_keys.add(q.prompt.prompt_key)
        s_wrap.submit_answer(title=next(iter(q.prompt.valid_titles)))


def test_real_dataset_46_question_quiz_visits_every_song_once() -> None:
    dataset_path = (
        Path(__file__).resolve().parent.parent / "data" / "hamilton_lyrics.csv"
    )
    tracks = load_lyrics(dataset_path)
    all_titles = {t.title for t in tracks}
    assert len(all_titles) == 46

    session = QuizSession.from_tracks(
        tracks,
        QuizConfig(
            difficulty=Difficulty.NORMAL,
            question_count=46,
            include_ambiguous=False,
        ),
        rng=random.Random(99),
    )
    assert session.total_questions == 46
    picked_titles: set[str] = set()
    while not session.is_complete:
        q = session.start_question()
        assert q is not None
        assert len(q.prompt.valid_titles) == 1
        title = next(iter(q.prompt.valid_titles))
        picked_titles.add(title)
        session.submit_answer(title=title)

    assert picked_titles == all_titles

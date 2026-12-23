"""Unit tests for hamilton_quiz.leaderboard."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hamilton_quiz.leaderboard import (
    LeaderboardEntry,
    clear_leaderboard,
    delete_leaderboard_entry,
    filter_entries,
    load_leaderboard,
    save_leaderboard_entry,
    sort_entries,
)


def _entry(
    *,
    timestamp: str = "2026-12-23T12:00:00Z",
    score: int = 8,
    max_score: int = 10,
    difficulty: str = "hard",
    question_count: int = 5,
    elapsed_seconds: float = 30.0,
    include_ambiguous: bool = True,
    grading_mode: str = "strict",
) -> LeaderboardEntry:
    accuracy = round((score / max_score) * 100.0, 2)
    return LeaderboardEntry(
        timestamp=timestamp,
        score=score,
        max_score=max_score,
        accuracy=accuracy,
        difficulty=difficulty,
        question_count=question_count,
        elapsed_seconds=elapsed_seconds,
        include_ambiguous=include_ambiguous,
        grading_mode=grading_mode,
    )


def test_load_missing_leaderboard_returns_empty(tmp_path: Path) -> None:
    path = tmp_path / "local_data" / "leaderboard.json"
    assert load_leaderboard(path) == []


def test_save_and_load_round_trip_sorted(tmp_path: Path) -> None:
    path = tmp_path / "local_data" / "leaderboard.json"
    slow_high = _entry(timestamp="2026-12-23T12:01:00Z", score=10, elapsed_seconds=45.5)
    fast_high = _entry(timestamp="2026-12-23T12:02:00Z", score=10, elapsed_seconds=22.1)
    mid = _entry(
        timestamp="2026-12-23T12:00:00Z",
        score=7,
        elapsed_seconds=18.0,
        grading_mode="fuzzy_assisted",
    )

    save_leaderboard_entry(path, slow_high)
    save_leaderboard_entry(path, mid)
    returned = save_leaderboard_entry(path, fast_high)

    assert returned == [fast_high, slow_high, mid]
    assert load_leaderboard(path) == [fast_high, slow_high, mid]


def test_sort_and_filter_entries() -> None:
    e1 = _entry(score=6, elapsed_seconds=20.0, difficulty="medium", grading_mode="strict")
    e2 = _entry(score=9, elapsed_seconds=35.0, difficulty="hard", grading_mode="fuzzy_assisted")
    e3 = _entry(score=9, elapsed_seconds=28.0, difficulty="hard", grading_mode="strict")

    assert sort_entries([e1, e2, e3]) == [e3, e2, e1]
    assert filter_entries([e1, e2, e3], grading_mode="strict") == [e3, e1]
    assert filter_entries([e1, e2, e3], grading_mode="fuzzy_assisted") == [e2]
    assert filter_entries([e1, e2, e3], difficulty="hard") == [e3, e2]
    assert (
        filter_entries([e1, e2, e3], grading_mode="strict", difficulty="hard") == [e3]
    )


def test_invalid_leaderboard_payload_raises(tmp_path: Path) -> None:
    bad_type = tmp_path / "bad_type.json"
    bad_type.write_text(json.dumps({"not": "a list"}), encoding="utf-8")
    with pytest.raises(ValueError, match="JSON list"):
        load_leaderboard(bad_type)

    missing_keys = tmp_path / "missing.json"
    missing_keys.write_text(json.dumps([{"score": 5}]), encoding="utf-8")
    with pytest.raises(ValueError, match="missing keys"):
        load_leaderboard(missing_keys)


def test_delete_and_clear_leaderboard_entries(tmp_path: Path) -> None:
    path = tmp_path / "local_data" / "leaderboard.json"
    assert clear_leaderboard(path) == []

    e1 = _entry(timestamp="2026-12-23T12:00:00Z", score=8, elapsed_seconds=25.0)
    e2 = _entry(timestamp="2026-12-23T12:01:00Z", score=9, elapsed_seconds=30.0)
    save_leaderboard_entry(path, e1)
    save_leaderboard_entry(path, e2)
    save_leaderboard_entry(path, e1)  # duplicate entry

    # Deletes only one matching copy of e1
    after_one = delete_leaderboard_entry(path, e1)
    assert after_one == [e2, e1]
    assert load_leaderboard(path) == [e2, e1]

    # Deleting a non-existent entry leaves file intact
    ghost = _entry(timestamp="2020-01-01T00:00:00Z", score=1, elapsed_seconds=99.0)
    assert delete_leaderboard_entry(path, ghost) == [e2, e1]

    # Clear removes everything
    assert clear_leaderboard(path) == []
    assert load_leaderboard(path) == []

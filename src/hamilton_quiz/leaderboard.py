"""Persistent JSON leaderboard storage, sorting, and filtering."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

DEFAULT_LEADERBOARD_PATH = Path("local_data") / "leaderboard.json"


@dataclass(frozen=True)
class LeaderboardEntry:
    """A single recorded quiz session result."""

    timestamp: str
    score: int
    max_score: int
    accuracy: float
    difficulty: str
    question_count: int
    elapsed_seconds: float
    include_ambiguous: bool
    grading_mode: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this entry to a JSON-compatible dictionary."""
        return {
            "timestamp": self.timestamp,
            "score": self.score,
            "max_score": self.max_score,
            "accuracy": self.accuracy,
            "difficulty": self.difficulty,
            "question_count": self.question_count,
            "elapsed_seconds": self.elapsed_seconds,
            "include_ambiguous": self.include_ambiguous,
            "grading_mode": self.grading_mode,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LeaderboardEntry:
        """Deserialize and validate an entry from a JSON dictionary."""
        required_keys = {
            "timestamp",
            "score",
            "max_score",
            "accuracy",
            "difficulty",
            "question_count",
            "elapsed_seconds",
            "include_ambiguous",
            "grading_mode",
        }
        missing = required_keys - data.keys()
        if missing:
            raise ValueError(f"Leaderboard entry missing keys: {sorted(missing)}")

        return cls(
            timestamp=str(data["timestamp"]),
            score=int(data["score"]),
            max_score=int(data["max_score"]),
            accuracy=float(data["accuracy"]),
            difficulty=str(data["difficulty"]),
            question_count=int(data["question_count"]),
            elapsed_seconds=float(data["elapsed_seconds"]),
            include_ambiguous=bool(data["include_ambiguous"]),
            grading_mode=str(data["grading_mode"]),
        )


def sort_entries(entries: Sequence[LeaderboardEntry]) -> list[LeaderboardEntry]:
    """Sort entries by score descending, elapsed time ascending, then timestamp."""
    return sorted(
        entries,
        key=lambda entry: (-entry.score, entry.elapsed_seconds, entry.timestamp),
    )


def filter_entries(
    entries: Sequence[LeaderboardEntry],
    *,
    grading_mode: str | None = None,
    difficulty: str | None = None,
) -> list[LeaderboardEntry]:
    """Filter leaderboard entries optionally by grading mode and/or difficulty."""
    filtered: list[LeaderboardEntry] = []
    for entry in entries:
        if grading_mode is not None and entry.grading_mode != grading_mode:
            continue
        if difficulty is not None and entry.difficulty != difficulty:
            continue
        filtered.append(entry)
    return sort_entries(filtered)


def load_leaderboard(path: Path) -> list[LeaderboardEntry]:
    """Load and sort leaderboard entries from a JSON file outside `data/`."""
    target = Path(path)
    if not target.exists():
        return []
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Leaderboard file at {target} must contain a JSON list")
    entries = [LeaderboardEntry.from_dict(item) for item in raw]
    return sort_entries(entries)


def save_leaderboard_entry(
    path: Path,
    entry: LeaderboardEntry,
) -> list[LeaderboardEntry]:
    """Append an entry, persist sorted JSON to disk, and return all sorted entries."""
    target = Path(path)
    entries = load_leaderboard(target)
    entries.append(entry)
    return _write_sorted_entries(target, entries)


def delete_leaderboard_entry(
    path: Path,
    entry: LeaderboardEntry,
) -> list[LeaderboardEntry]:
    """Remove the first exact matching entry from disk and return remaining sorted entries."""
    target = Path(path)
    entries = load_leaderboard(target)
    try:
        entries.remove(entry)
    except ValueError:
        return entries
    return _write_sorted_entries(target, entries)


def clear_leaderboard(path: Path) -> list[LeaderboardEntry]:
    """Remove all saved leaderboard entries from disk and return an empty list."""
    target = Path(path)
    if target.exists():
        return _write_sorted_entries(target, [])
    return []


def _write_sorted_entries(
    target: Path,
    entries: Sequence[LeaderboardEntry],
) -> list[LeaderboardEntry]:
    sorted_entries = sort_entries(entries)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = [item.to_dict() for item in sorted_entries]
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return sorted_entries

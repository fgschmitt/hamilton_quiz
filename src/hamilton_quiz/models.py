"""Immutable domain models for the Hamilton Lyrics Quiz."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping


class Difficulty(Enum):
    """Supported quiz difficulty tiers."""

    EASY = "easy"
    NORMAL = "normal"
    MEDIUM = "medium"
    HARD = "hard"


@dataclass(frozen=True)
class LyricRow:
    """A single valid lyric row within a song track.

    Raw CSV values are preserved alongside normalized representations so
    downstream modules remain deterministic and non-destructive.
    """

    row_id: str
    track_number: int
    song_line_index: int
    raw_title: str
    title: str
    raw_speaker: str
    speaker: str
    raw_line: str
    display_line: str
    norm_line: str
    word_count: int
    is_last_line: bool


@dataclass(frozen=True)
class SongTrack:
    """An ordered sequence of valid lyric rows belonging to one song."""

    track_number: int
    title: str
    rows: tuple[LyricRow, ...]


@dataclass(frozen=True)
class PromptSolution:
    """One distinct canonical (song, speaker, next line) match for a prompt."""

    title: str
    speaker: str
    next_line: str | None


@dataclass(frozen=True)
class PromptEntry:
    """Aggregated ambiguity record for a 1–3 line normalized prompt."""

    prompt_key: str
    span_length: int
    display_lines: tuple[str, ...]
    occurrences: tuple[LyricRow, ...]
    valid_titles: frozenset[str]
    valid_speakers: frozenset[str]
    valid_next_lines: tuple[str, ...]
    is_ambiguous: bool
    min_word_count: int
    accepted_next_line_alts: tuple[str, ...] = ()
    solutions: tuple[PromptSolution, ...] = ()


@dataclass(frozen=True)
class AmbiguityIndex:
    """Precomputed prompt ambiguity lookup tables keyed by span length."""

    max_span: int
    entries_by_span: Mapping[int, Mapping[str, PromptEntry]]

    def get_entry(self, span: int, prompt_key: str) -> PromptEntry | None:
        """Return the PromptEntry for the given span and normalized key, if present."""
        span_map = self.entries_by_span.get(span)
        if span_map is None:
            return None
        return span_map.get(prompt_key)

    def entries_for_span(self, span: int) -> tuple[PromptEntry, ...]:
        """Return all PromptEntry items for the requested span length."""
        span_map = self.entries_by_span.get(span)
        if span_map is None:
            return ()
        return tuple(span_map.values())

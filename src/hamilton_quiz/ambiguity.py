"""Ambiguity indexing and eligible-prompt filtering across song tracks."""

from __future__ import annotations

import re
from collections import defaultdict
from types import MappingProxyType
from typing import AbstractSet, Sequence

from .models import AmbiguityIndex, LyricRow, PromptEntry, PromptSolution, SongTrack

_PROMPT_KEY_SEP = "\n"
_MAX_SKIPPED_ADLIBS = 2

_ADLIB_TOKENS: frozenset[str] = frozenset(
    {
        "ooh",
        "oooh",
        "oh",
        "whoa",
        "woah",
        "whoo",
        "woo",
        "unh",
        "uh",
        "um",
        "ah",
        "aah",
        "aaaah",
        "aaaaah",
        "aaa-ooo",
        "ha",
        "haha",
        "hey",
        "yo",
        "boom",
        "wow",
        "boo",
        "boooo",
        "hmm",
        "mm",
        "mmm",
        "shh",
        "yeah",
        "yay",
        "ayy",
        "aye",
        "aw",
        "eh",
        "ow",
        "phew",
        "ooh-oh",
        "uh-huh",
        "uh-oh",
        "yes",
        "no",
        "work",
    }
)
_STRETCHED_VOCAL_RE = re.compile(r"^(?:a+h*|o+h*|u+h*|w+h?o+a*|b+o+|h+a+|m+|a+y+)$")
_STRIP_OUTER_RE = re.compile(r"^[^a-z0-9]+|[^a-z0-9]+$")


def _is_adlib_row(row: LyricRow, prev_speaker: str) -> bool:
    """Return True for short vocalizations or 1-word cross-speaker interjections."""
    cleaned = _STRIP_OUTER_RE.sub("", row.display_line.lower())
    if cleaned in _ADLIB_TOKENS:
        return True
    if row.word_count == 1 and _STRETCHED_VOCAL_RE.fullmatch(cleaned):
        return True
    # Avoid treating hyphen-spelled words like "A-L-E-X-A-N-D" as ad-libs.
    if row.word_count == 1 and row.speaker != prev_speaker and "-" not in cleaned:
        return True
    return False


def _build_span_entries(
    tracks: Sequence[SongTrack],
    span: int,
) -> MappingProxyType[str, PromptEntry]:
    """Build immutable PromptEntry records for one consecutive line span length."""
    grouped: dict[str, list[tuple[tuple[LyricRow, ...], int, tuple[LyricRow, ...]]]] = (
        defaultdict(list)
    )

    for track in tracks:
        rows = track.rows
        row_count = len(rows)
        if row_count < span:
            continue
        for start in range(row_count - span + 1):
            window = rows[start : start + span]
            next_idx = start + span
            key = _PROMPT_KEY_SEP.join(row.norm_line for row in window)
            grouped[key].append((window, next_idx, rows))

    entries: dict[str, PromptEntry] = {}
    for key, hits in grouped.items():
        first_window = hits[0][0]
        display_lines = tuple(row.display_line for row in first_window)
        occurrences = tuple(window[0] for window, _, _ in hits)

        valid_titles: set[str] = set()
        valid_speakers: set[str] = set()
        valid_next_lines: list[str] = []
        seen_next_norm: set[str] = set()
        seen_literal_next_norm: set[str] = set()
        accepted_alts: list[str] = []
        seen_alt_lower: set[str] = set()
        solutions: list[PromptSolution] = []
        seen_solutions: set[tuple[str, str, str | None]] = set()

        def _add_alt(text: str) -> None:
            lowered = text.strip().lower()
            if lowered and lowered not in seen_alt_lower:
                seen_alt_lower.add(lowered)
                accepted_alts.append(text)

        for window, next_idx, track_rows in hits:
            hit_title = window[0].title
            hit_speaker = window[0].speaker
            valid_titles.add(hit_title)
            valid_speakers.add(hit_speaker)

            row_count = len(track_rows)
            if next_idx >= row_count:
                sol_key = (hit_title, hit_speaker, None)
                if sol_key not in seen_solutions:
                    seen_solutions.add(sol_key)
                    solutions.append(
                        PromptSolution(
                            title=hit_title,
                            speaker=hit_speaker,
                            next_line=None,
                        )
                    )
                continue

            literal_next = track_rows[next_idx]
            seen_literal_next_norm.add(literal_next.norm_line)

            # Skip up to _MAX_SKIPPED_ADLIBS consecutive ad-libs when a substantive
            # line follows inside the same song; still accept skipped ad-libs as alts.
            target_idx = next_idx
            prompt_end_speaker = window[-1].speaker
            while (
                target_idx + 1 < row_count
                and (target_idx - next_idx) < _MAX_SKIPPED_ADLIBS
                and _is_adlib_row(track_rows[target_idx], prompt_end_speaker)
            ):
                _add_alt(track_rows[target_idx].display_line)
                target_idx += 1

            primary_next = track_rows[target_idx]
            if primary_next.norm_line not in seen_next_norm:
                seen_next_norm.add(primary_next.norm_line)
                valid_next_lines.append(primary_next.display_line)

            sol_key = (hit_title, hit_speaker, primary_next.norm_line)
            if sol_key not in seen_solutions:
                seen_solutions.add(sol_key)
                solutions.append(
                    PromptSolution(
                        title=hit_title,
                        speaker=hit_speaker,
                        next_line=primary_next.display_line,
                    )
                )

            # Accept merged 2-line continuations when a player types across a short
            # CSV line break (literal or post-ad-lib).
            if target_idx + 1 < row_count:
                _add_alt(
                    f"{primary_next.display_line} {track_rows[target_idx + 1].display_line}"
                )
            if target_idx > next_idx and next_idx + 1 < row_count:
                _add_alt(
                    f"{literal_next.display_line} {track_rows[next_idx + 1].display_line}"
                )

        primary_lower = {line.strip().lower() for line in valid_next_lines}
        filtered_alts = tuple(
            alt for alt in accepted_alts if alt.strip().lower() not in primary_lower
        )

        min_word_count = min(sum(row.word_count for row in window) for window, _, _ in hits)
        # Ambiguous if the prompt appears in >1 song, has >1 canonical speaker,
        # or leads to >1 distinct normalized literal following line.
        is_ambiguous = (
            len(valid_titles) > 1
            or len(valid_speakers) > 1
            or len(seen_literal_next_norm) > 1
        )

        entries[key] = PromptEntry(
            prompt_key=key,
            span_length=span,
            display_lines=display_lines,
            occurrences=occurrences,
            valid_titles=frozenset(valid_titles),
            valid_speakers=frozenset(valid_speakers),
            valid_next_lines=tuple(valid_next_lines),
            is_ambiguous=is_ambiguous,
            min_word_count=min_word_count,
            accepted_next_line_alts=filtered_alts,
            solutions=tuple(solutions),
        )

    return MappingProxyType(entries)


def build_ambiguity_index(
    tracks: Sequence[SongTrack],
    max_span: int = 3,
) -> AmbiguityIndex:
    """Index 1..max_span consecutive lyric line prompts across all song tracks."""
    if max_span < 1:
        raise ValueError(f"max_span must be >= 1, got {max_span}")

    entries_by_span = {
        span: _build_span_entries(tracks, span) for span in range(1, max_span + 1)
    }
    return AmbiguityIndex(
        max_span=max_span,
        entries_by_span=MappingProxyType(entries_by_span),
    )


def get_eligible_prompts(
    index: AmbiguityIndex,
    *,
    span: int = 1,
    require_next_line: bool = True,
    include_ambiguous: bool = True,
    min_prompt_words: int = 2,
    excluded_keys: AbstractSet[str] = frozenset(),
) -> list[PromptEntry]:
    """Return prompts matching eligibility filters for the given span length.

    Args:
        index: Precomputed `AmbiguityIndex`.
        span: Consecutive line count to query (1..index.max_span).
        require_next_line: When True, require at least one valid following line
            (excludes prompts that only occur at the end of a track).
        include_ambiguous: When False, drop prompts with multiple valid titles,
            speakers, or distinct following lines.
        min_prompt_words: Minimum total word count required for the prompt.
        excluded_keys: Normalized prompt keys excluded by user preference.
    """
    if span not in index.entries_by_span:
        raise ValueError(f"span must be in 1..{index.max_span}, got {span}")

    eligible: list[PromptEntry] = []
    for entry in index.entries_for_span(span):
        if entry.prompt_key in excluded_keys:
            continue
        if entry.min_word_count < min_prompt_words:
            continue
        if require_next_line and not entry.valid_next_lines:
            continue
        if not include_ambiguous and entry.is_ambiguous:
            continue
        eligible.append(entry)
    return eligible

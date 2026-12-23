"""Read-only CSV loader, text/speaker normalization, and exclusion storage."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Sequence

from .models import LyricRow, SongTrack

_STAGE_DIRECTION_RE = re.compile(r"^\s*\{[^}]*\}\s*$")
_ASCII_ALNUM_TOKEN_RE = re.compile(r"[A-Za-z0-9]")
_WHITESPACE_RE = re.compile(r"\s+")
_WHISPERING_RE = re.compile(r"\s*\(whispering\)", re.IGNORECASE)
_EXCLUSION_RE = re.compile(
    r"^(?P<base>.+?)\s*(?:\(\s*EXCEPT\s+(?P<paren>[^)]+)\s*\)|EXCEPT\s+(?P<bare>.+))$",
    re.IGNORECASE,
)
_EXCLUSION_SPLIT_RE = re.compile(r"\s*(?:/|&|,|\bAND\b)\s*", re.IGNORECASE)

_TYPO_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bANGLIECA\b", re.IGNORECASE), "ANGELICA"),
    (re.compile(r"\bEXEPT\b", re.IGNORECASE), "EXCEPT"),
)

_SYNONYM_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bFEMALE ENSEMBLE\b", re.IGNORECASE), "ENSEMBLE WOMEN"),
    (re.compile(r"\bMALE ENSEMBLE\b", re.IGNORECASE), "ENSEMBLE MEN"),
    (re.compile(r"\bMALE COMPANY\b", re.IGNORECASE), "ENSEMBLE MEN"),
    (re.compile(r"\bFULL COMPANY\b", re.IGNORECASE), "COMPANY"),
    (re.compile(r"\bFULL ENSEMBLE\b", re.IGNORECASE), "ENSEMBLE"),
    (re.compile(r"\bALL MEN\b", re.IGNORECASE), "MEN"),
    (re.compile(r"\bALL WOMEN\b", re.IGNORECASE), "WOMEN"),
)

_DISPLAY_FFFD_FIXES: tuple[tuple[str, str], ...] = (
    ("na\ufffdve", "naive"),
    ("pi\ufffdce de r\ufffdsistance:", "piece de resistance:"),
)

_OUTER_PUNCT_CHARS = " \t\r\n.,!?;:\"“”-"

_UNNAMED_GROUP_SPEAKERS: frozenset[str] = frozenset(
    {
        "COMPANY",
        "ENSEMBLE",
        "MEN",
        "WOMEN",
        "VOTERS",
        "CROWD",
        "BOTH",
        "TWO MEN VOTERS",
        "TWO WOMEN",
        "ENSEMBLE 1",
        "ENSEMBLE 2",
        "ENSEMBLE MAN",
        "ANOTHER ENSEMBLE MAN",
        "MALE VOTER 1",
        "MALE VOTER 2",
        "FEMALE VOTER 1",
        "FEMALE VOTER 2",
        "ENSEMBLE MEN",
        "ENSEMBLE WOMEN",
    }
)


def _is_excluded_row(raw_speaker: str, raw_line: str) -> bool:
    """Return True if a raw CSV row must be excluded from prompts and targets."""
    if raw_speaker.strip() == "Recorded Samples":
        return True
    if _STAGE_DIRECTION_RE.match(raw_line):
        return True
    if not any(ch.isalnum() for ch in raw_line):
        return True
    return False


def normalize_display_line(raw_line: str) -> str:
    """Normalize a raw lyric line for user-facing display without altering content."""
    text = raw_line.strip().replace("\u2019", "'")
    for broken, fixed in _DISPLAY_FFFD_FIXES:
        text = text.replace(broken, fixed)
    return text


def normalize_line_key(display_line: str) -> str:
    """Normalize a lyric line for deterministic ambiguity grouping.

    Lowercases, collapses internal whitespace, unifies curly apostrophes and
    em-dashes, and strips outer sentence punctuation while keeping inline
    overlapping-vocal parentheses and internal contractions intact.
    """
    text = display_line.strip().lower()
    text = text.replace("\u2019", "'").replace("\u2014", "-")
    text = _WHITESPACE_RE.sub(" ", text)
    return text.strip(_OUTER_PUNCT_CHARS)


def count_words(text: str) -> int:
    """Count whitespace-separated tokens containing at least one ASCII alphanumeric."""
    return sum(1 for token in text.split() if _ASCII_ALNUM_TOKEN_RE.search(token))


def normalize_speaker(raw_speaker: str) -> str:
    """Deterministically normalize a raw speaker label into its canonical form."""
    speaker = _WHITESPACE_RE.sub(" ", raw_speaker.strip())

    # 1. Fix known dataset typos.
    for pattern, replacement in _TYPO_REPLACEMENTS:
        speaker = pattern.sub(replacement, speaker)

    # 2. Strip performance-direction parentheticals.
    speaker = _WHISPERING_RE.sub("", speaker)
    speaker = _WHITESPACE_RE.sub(" ", speaker).strip()

    # 3. Normalize synonym group tokens while preserving qualifiers and combinations.
    for pattern, replacement in _SYNONYM_REPLACEMENTS:
        speaker = pattern.sub(replacement, speaker)
    speaker = _WHITESPACE_RE.sub(" ", speaker).strip()

    # 4. Standardize exclusion clauses into "BASE (EXCEPT A & B)".
    match = _EXCLUSION_RE.match(speaker)
    if match is not None:
        base = match.group("base").strip()
        rest = match.group("paren") if match.group("paren") is not None else match.group("bare")
        excluded_parts = [
            part.strip() for part in _EXCLUSION_SPLIT_RE.split(rest) if part.strip()
        ]
        sorted_excluded = " & ".join(sorted(excluded_parts))
        return f"{base} (EXCEPT {sorted_excluded})"

    # 5. Collapse order-dependent pure slash-group duplicates.
    if "/" in speaker and "&" not in speaker and "," not in speaker and "(" not in speaker:
        parts = [part.strip() for part in speaker.split("/") if part.strip()]
        return "/".join(sorted(parts))

    return speaker


def load_lyrics(csv_path: Path) -> list[SongTrack]:
    """Load and normalize lyrics from a read-only CSV file into ordered song tracks.

    Args:
        csv_path: Path to `hamilton_lyrics.csv` (columns: title, speaker, lines).

    Returns:
        A list of `SongTrack` objects in sequential CSV order with excluded rows
        removed and `is_last_line` set only on each track's final kept row.
    """
    path = Path(csv_path)
    grouped_tracks: list[tuple[str, list[tuple[str, str, str]]]] = []

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        expected = {"title", "speaker", "lines"}
        if reader.fieldnames is None or not expected.issubset(reader.fieldnames):
            raise ValueError(
                f"CSV at {path} must contain columns {sorted(expected)}, got {reader.fieldnames}"
            )

        current_title: str | None = None
        current_rows: list[tuple[str, str, str]] = []

        for raw_row in reader:
            raw_title = raw_row["title"]
            raw_speaker = raw_row["speaker"]
            raw_line = raw_row["lines"]

            title = raw_title.strip()
            if title != current_title:
                if current_title is not None:
                    grouped_tracks.append((current_title, current_rows))
                current_title = title
                current_rows = []

            if _is_excluded_row(raw_speaker, raw_line):
                continue

            current_rows.append((raw_title, raw_speaker, raw_line))

        if current_title is not None:
            grouped_tracks.append((current_title, current_rows))

    tracks: list[SongTrack] = []
    for track_number, (track_title, raw_entries) in enumerate(grouped_tracks, start=1):
        last_idx = len(raw_entries) - 1
        rows: list[LyricRow] = []
        for song_line_index, (raw_title, raw_speaker, raw_line) in enumerate(raw_entries):
            display_line = normalize_display_line(raw_line)
            norm_line = normalize_line_key(display_line)
            speaker = normalize_speaker(raw_speaker)
            rows.append(
                LyricRow(
                    row_id=f"{track_number}:{song_line_index}",
                    track_number=track_number,
                    song_line_index=song_line_index,
                    raw_title=raw_title,
                    title=track_title,
                    raw_speaker=raw_speaker,
                    speaker=speaker,
                    raw_line=raw_line,
                    display_line=display_line,
                    norm_line=norm_line,
                    word_count=count_words(display_line),
                    is_last_line=(song_line_index == last_idx),
                )
            )
        tracks.append(
            SongTrack(
                track_number=track_number,
                title=track_title,
                rows=tuple(rows),
            )
        )

    return tracks


def _speaker_display_tier(speaker: str) -> int:
    """Return display tier: 0 solo named, 1 unnamed group, 2 composite/exclusion."""
    if any(token in speaker for token in ("/", "&", ",", "(")) or "EXCEPT" in speaker:
        return 2
    if speaker in _UNNAMED_GROUP_SPEAKERS:
        return 1
    return 0


def sort_speakers_for_display(tracks: Sequence[SongTrack]) -> list[str]:
    """Return canonical speakers ordered for GUI dropdowns.

    Orders solo named characters first, then unnamed groups, then multi-character
    or exclusion labels; within each tier sorts by line count descending and then
    alphabetically.
    """
    counts: Counter[str] = Counter()
    for track in tracks:
        for row in track.rows:
            counts[row.speaker] += 1

    return sorted(
        counts.keys(),
        key=lambda speaker: (_speaker_display_tier(speaker), -counts[speaker], speaker),
    )


def get_titles_in_order(tracks: Sequence[SongTrack]) -> list[str]:
    """Return song titles ordered sequentially by track number."""
    return [track.title for track in sorted(tracks, key=lambda t: t.track_number)]


def load_excluded_lines(path: Path) -> set[str]:
    """Load persistently excluded prompt keys from a JSON file."""
    target = Path(path)
    if not target.exists():
        return set()
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise ValueError(f"Excluded lines file at {target} must contain a JSON list of strings")
    return set(data)


def save_excluded_line(path: Path, key: str) -> None:
    """Persistently add a prompt key to the excluded-lines JSON file."""
    target = Path(path)
    excluded = load_excluded_lines(target)
    excluded.add(key)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(sorted(excluded), indent=2) + "\n", encoding="utf-8")

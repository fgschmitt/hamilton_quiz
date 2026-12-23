"""Unit and dataset smoke tests for hamilton_quiz.ambiguity."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from hamilton_quiz.ambiguity import build_ambiguity_index, get_eligible_prompts
from hamilton_quiz.loader import load_lyrics, normalize_line_key

DATASET_PATH = Path(__file__).resolve().parent.parent / "data" / "hamilton_lyrics.csv"


def _write_csv(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["title", "speaker", "lines"])
        writer.writerows(rows)
    return path


def test_ambiguity_across_songs_and_speakers(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "ambig.csv",
        [
            ("Song A", "HAMILTON", "I am not throwing away my shot"),
            ("Song A", "HAMILTON", "Line after A"),
            ("Song A", "BURR", "Wait"),
            ("Song A", "BURR", "Final line A"),
            ("Song B", "LAURENS", "I am not throwing away my shot!"),
            ("Song B", "LAURENS", "Line after B"),
            ("Song B", "ELIZA", "Unique prompt line"),
            ("Song B", "ELIZA", "Unique answer line"),
        ],
    )
    tracks = load_lyrics(csv_path)
    index = build_ambiguity_index(tracks, max_span=3)

    shot_key = normalize_line_key("I am not throwing away my shot")
    entry = index.get_entry(1, shot_key)
    assert entry is not None
    assert entry.is_ambiguous is True
    assert entry.valid_titles == frozenset({"Song A", "Song B"})
    assert entry.valid_speakers == frozenset({"HAMILTON", "LAURENS"})
    assert entry.valid_next_lines == ("Line after A", "Line after B")
    assert len(entry.occurrences) == 2

    unique_key = normalize_line_key("Unique prompt line")
    unique_entry = index.get_entry(1, unique_key)
    assert unique_entry is not None
    assert unique_entry.is_ambiguous is False
    assert unique_entry.valid_titles == frozenset({"Song B"})
    assert unique_entry.valid_speakers == frozenset({"ELIZA"})
    assert unique_entry.valid_next_lines == ("Unique answer line",)


def test_multiline_disambiguation(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "multi.csv",
        [
            ("Song A", "HAMILTON", "Wait for it"),
            ("Song A", "HAMILTON", "Alpha line here"),
            ("Song A", "HAMILTON", "After alpha"),
            ("Song B", "BURR", "Wait for it"),
            ("Song B", "BURR", "Beta line here"),
            ("Song B", "BURR", "After beta"),
        ],
    )
    tracks = load_lyrics(csv_path)
    index = build_ambiguity_index(tracks, max_span=3)

    single = index.get_entry(1, normalize_line_key("Wait for it"))
    assert single is not None
    assert single.is_ambiguous is True

    two_line_key = f"{normalize_line_key('Wait for it')}\n{normalize_line_key('Alpha line here')}"
    two_line = index.get_entry(2, two_line_key)
    assert two_line is not None
    assert two_line.is_ambiguous is False
    assert two_line.valid_titles == frozenset({"Song A"})
    assert two_line.valid_speakers == frozenset({"HAMILTON"})
    assert two_line.valid_next_lines == ("After alpha",)


def test_multiline_dialogue_not_falsely_ambiguous(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "dialogue.csv",
        [
            ("Song A", "HAMILTON", "First speaker line"),
            ("Song A", "BURR", "Second speaker line"),
            ("Song A", "ELIZA", "Third speaker line"),
        ],
    )
    tracks = load_lyrics(csv_path)
    index = build_ambiguity_index(tracks, max_span=2)
    key = (
        f"{normalize_line_key('First speaker line')}\n"
        f"{normalize_line_key('Second speaker line')}"
    )
    entry = index.get_entry(2, key)
    assert entry is not None
    assert entry.is_ambiguous is False
    assert entry.valid_speakers == frozenset({"HAMILTON"})
    assert entry.valid_next_lines == ("Third speaker line",)


def test_get_eligible_prompts_filters(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "filters.csv",
        [
            ("Song A", "HAMILTON", "One"),
            ("Song A", "HAMILTON", "Two words"),
            ("Song A", "HAMILTON", "Three nice words"),
            ("Song A", "HAMILTON", "Repeated prompt line"),
            ("Song A", "HAMILTON", "Ending line A"),
            ("Song B", "BURR", "Repeated prompt line"),
            ("Song B", "BURR", "Ending line B"),
            ("Song B", "BURR", "User excluded line"),
            ("Song B", "BURR", "Final line B"),
        ],
    )
    tracks = load_lyrics(csv_path)
    index = build_ambiguity_index(tracks, max_span=3)

    # Default filters: span=1, require_next_line=True, include_ambiguous=True, min_words=2
    eligible = get_eligible_prompts(
        index,
        excluded_keys={normalize_line_key("User excluded line")},
    )
    keys = {e.prompt_key for e in eligible}
    assert normalize_line_key("One") not in keys
    assert normalize_line_key("Final line B") not in keys
    assert normalize_line_key("User excluded line") not in keys
    assert normalize_line_key("Two words") in keys
    assert normalize_line_key("Three nice words") in keys
    assert normalize_line_key("Repeated prompt line") in keys

    # Exclude ambiguous
    unambiguous = get_eligible_prompts(index, include_ambiguous=False)
    unambig_keys = {e.prompt_key for e in unambiguous}
    assert normalize_line_key("Repeated prompt line") not in unambig_keys

    # Min 3 words
    min3 = get_eligible_prompts(index, min_prompt_words=3)
    min3_keys = {e.prompt_key for e in min3}
    assert normalize_line_key("Two words") not in min3_keys
    assert normalize_line_key("Three nice words") in min3_keys

    # Allow final lines when require_next_line=False
    allow_last = get_eligible_prompts(index, require_next_line=False)
    assert normalize_line_key("Final line B") in {e.prompt_key for e in allow_last}


def test_invalid_span_or_max_span_raises(tmp_path: Path) -> None:
    tracks = load_lyrics(
        _write_csv(tmp_path / "one.csv", [("Song", "BURR", "Hello there")])
    )
    with pytest.raises(ValueError, match="max_span"):
        build_ambiguity_index(tracks, max_span=0)

    index = build_ambiguity_index(tracks, max_span=2)
    with pytest.raises(ValueError, match="span"):
        get_eligible_prompts(index, span=3)


def test_real_dataset_ambiguity_smoke() -> None:
    tracks = load_lyrics(DATASET_PATH)
    index = build_ambiguity_index(tracks, max_span=3)

    eligible_default = get_eligible_prompts(index)
    assert len(eligible_default) > 2000
    assert all(e.min_word_count >= 2 for e in eligible_default)
    assert all(e.valid_next_lines for e in eligible_default)

    eligible_unambig = get_eligible_prompts(index, include_ambiguous=False)
    assert 0 < len(eligible_unambig) < len(eligible_default)
    assert all(not e.is_ambiguous for e in eligible_unambig)

    # Known repeated line across songs should be flagged ambiguous
    shot_key = normalize_line_key("I am not throwing away my shot")
    shot_entry = index.get_entry(1, shot_key)
    assert shot_entry is not None
    assert shot_entry.is_ambiguous is True
    assert len(shot_entry.valid_titles) >= 2


def test_adlib_skipped_as_primary_but_accepted_as_alt(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "adlib.csv",
        [
            ("Song A", "ANGELICA", "And when I meet Thomas Jefferson"),
            ("Song A", "COMPANY", "Unh!"),
            ("Song A", "ANGELICA", "I'm 'a compel him to include women in the sequel"),
            ("Song A", "WOMEN", "Work!"),
            ("Song A", "ELIZA", "Look around at how lucky we are"),
        ],
    )
    tracks = load_lyrics(csv_path)
    index = build_ambiguity_index(tracks, max_span=2)

    entry = index.get_entry(1, normalize_line_key("And when I meet Thomas Jefferson"))
    assert entry is not None
    assert entry.valid_next_lines == (
        "I'm 'a compel him to include women in the sequel",
    )
    assert "Unh!" in entry.accepted_next_line_alts
    # Merged 2-line continuation also included in alternates
    assert (
        "I'm 'a compel him to include women in the sequel Work!"
        in entry.accepted_next_line_alts
    )
    assert (
        "Unh! I'm 'a compel him to include women in the sequel"
        in entry.accepted_next_line_alts
    )


def test_grouped_solutions_preserve_occurrence_tuples_and_dedupe(
    tmp_path: Path,
) -> None:
    csv_path = _write_csv(
        tmp_path / "solutions.csv",
        [
            ("Ten Duel Commandments", "ENSEMBLE", "Look him in the eye"),
            ("Ten Duel Commandments", "ENSEMBLE", "The challenge demands satisfaction"),
            # Exact same occurrence repeated inside the same song -> deduplicated
            ("Ten Duel Commandments", "ENSEMBLE", "Look him in the eye"),
            ("Ten Duel Commandments", "ENSEMBLE", "The challenge demands satisfaction"),
            ("Satisfied", "ANGELICA", "Look him in the eye"),
            ("Satisfied", "ANGELICA", "I am a girl in a world"),
        ],
    )
    tracks = load_lyrics(csv_path)
    index = build_ambiguity_index(tracks, max_span=1)
    entry = index.get_entry(1, normalize_line_key("Look him in the eye"))
    assert entry is not None
    assert [(s.speaker, s.title, s.next_line) for s in entry.solutions] == [
        ("ENSEMBLE", "Ten Duel Commandments", "The challenge demands satisfaction"),
        ("ANGELICA", "Satisfied", "I am a girl in a world"),
    ]

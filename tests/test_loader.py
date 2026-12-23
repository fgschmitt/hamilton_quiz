"""Unit and dataset smoke tests for hamilton_quiz.loader."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from hamilton_quiz.loader import (
    count_words,
    get_titles_in_order,
    load_excluded_lines,
    load_lyrics,
    normalize_display_line,
    normalize_line_key,
    normalize_speaker,
    save_excluded_line,
    sort_speakers_for_display,
)

DATASET_PATH = Path(__file__).resolve().parent.parent / "data" / "hamilton_lyrics.csv"


def _write_csv(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["title", "speaker", "lines"])
        writer.writerows(rows)
    return path


def test_normalize_speaker_rules() -> None:
    # Typos and performance directions
    assert normalize_speaker("COMPANY (EXCEPT ANGLIECA & ELIZA & HAMILTON)") == (
        "COMPANY (EXCEPT ANGELICA & ELIZA & HAMILTON)"
    )
    assert normalize_speaker("WOMEN (EXEPT ELIZA)") == "WOMEN (EXCEPT ELIZA)"
    assert normalize_speaker("FULL COMPANY EXCEPT HAMILTON (whispering)") == (
        "COMPANY (EXCEPT HAMILTON)"
    )

    # Synonym group normalization (preserving lead + group combos)
    assert normalize_speaker("FEMALE ENSEMBLE") == "ENSEMBLE WOMEN"
    assert normalize_speaker("MALE ENSEMBLE") == "ENSEMBLE MEN"
    assert normalize_speaker("MALE COMPANY") == "ENSEMBLE MEN"
    assert normalize_speaker("FULL COMPANY") == "COMPANY"
    assert normalize_speaker("FULL ENSEMBLE") == "ENSEMBLE"
    assert normalize_speaker("ALL MEN") == "MEN"
    assert normalize_speaker("ALL WOMEN") == "WOMEN"
    assert normalize_speaker("ALL MEN (EXCEPT HAMILTON)") == "MEN (EXCEPT HAMILTON)"
    assert normalize_speaker("BURR & ALL WOMEN") == "BURR & WOMEN"
    assert normalize_speaker("ANGELICA & MALE ENSEMBLE") == "ANGELICA & ENSEMBLE MEN"

    # Exclusion clause canonicalization
    assert normalize_speaker("COMPANY EXCEPT HAMILTON") == "COMPANY (EXCEPT HAMILTON)"
    assert normalize_speaker("COMPANY (EXCEPT HAMILTON/ELIZA)") == (
        "COMPANY (EXCEPT ELIZA & HAMILTON)"
    )
    assert normalize_speaker("COMPANY (EXCEPT HAMILTON AND ELIZA)") == (
        "COMPANY (EXCEPT ELIZA & HAMILTON)"
    )
    assert normalize_speaker("FULL COMPANY (EXCEPT HAMILTON AND BURR)") == (
        "COMPANY (EXCEPT BURR & HAMILTON)"
    )

    # Order-dependent slash-group collapse
    assert normalize_speaker("BURR/JEFFERSON/MADISON") == "BURR/JEFFERSON/MADISON"
    assert normalize_speaker("JEFFERSON/MADISON/BURR") == "BURR/JEFFERSON/MADISON"
    assert normalize_speaker("MADISON/BURR/JEFFERSON") == "BURR/JEFFERSON/MADISON"
    assert normalize_speaker("LAFAYETTE/MULLIGAN/LAURENS") == "LAFAYETTE/LAURENS/MULLIGAN"

    # Lead & group remains distinct from solo lead or group
    assert normalize_speaker("BURR & COMPANY") == "BURR & COMPANY"


def test_line_normalization_and_word_count() -> None:
    assert normalize_display_line("  Have to be na\ufffdve to set that aside   ") == (
        "Have to be naive to set that aside"
    )
    assert normalize_display_line("And here's the pi\ufffdce de r\ufffdsistance:") == (
        "And here's the piece de resistance:"
    )
    assert normalize_display_line("I\u2019m not here for you") == "I'm not here for you"
    assert normalize_display_line("Buy a ticket (hey)") == "Buy a ticket (hey)"

    assert normalize_line_key("Wait for it!") == "wait for it"
    assert normalize_line_key("wait for it") == "wait for it"
    assert normalize_line_key("Angelica\u2014") == "angelica"
    assert normalize_line_key("I\u2019m not here for you") == "i'm not here for you"

    assert count_words("'") == 0
    assert count_words("Wait") == 1
    assert count_words("Wait for it!") == 3
    assert count_words("Buy a ticket (hey)") == 4


def test_load_lyrics_synthetic_exclusions_and_boundaries(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "mini.csv",
        [
            ("Song One", "HAMILTON", "  First line here  "),
            ("Song One", "Recorded Samples", "Ignored sample"),
            ("Song One", "COMPANY", "{screams in chaos}"),
            ("Song One", "LAFAYETTE", "'"),
            ("Song One", "BURR", "Second valid line (overlap)"),
            ("Song One", "ELIZA", "Third I\u2019m final"),
            ("Song Two", "MADISON/BURR", "Have to be na\ufffdve"),
            ("Song Two", "FULL COMPANY EXCEPT HAMILTON (whispering)", "Last line of two"),
        ],
    )

    tracks = load_lyrics(csv_path)
    assert len(tracks) == 2
    assert get_titles_in_order(tracks) == ["Song One", "Song Two"]

    t1, t2 = tracks
    assert t1.track_number == 1
    assert len(t1.rows) == 3
    assert [r.song_line_index for r in t1.rows] == [0, 1, 2]
    assert [r.is_last_line for r in t1.rows] == [False, False, True]
    assert t1.rows[0].display_line == "First line here"
    assert t1.rows[0].raw_line == "  First line here  "
    assert t1.rows[1].display_line == "Second valid line (overlap)"
    assert t1.rows[2].display_line == "Third I'm final"

    assert t2.track_number == 2
    assert len(t2.rows) == 2
    assert [r.is_last_line for r in t2.rows] == [False, True]
    assert t2.rows[0].speaker == "BURR/MADISON"
    assert t2.rows[0].display_line == "Have to be naive"
    assert t2.rows[1].speaker == "COMPANY (EXCEPT HAMILTON)"
    assert t2.rows[1].raw_speaker == "FULL COMPANY EXCEPT HAMILTON (whispering)"


def test_load_lyrics_missing_columns_raises(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("song,who,text\nA,B,C\n", encoding="utf-8")
    with pytest.raises(ValueError, match="columns"):
        load_lyrics(bad_csv)


def test_excluded_lines_persistence(tmp_path: Path) -> None:
    path = tmp_path / "local_data" / "excluded_lines.json"
    assert load_excluded_lines(path) == set()

    save_excluded_line(path, "wait for it")
    save_excluded_line(path, "alexander hamilton")
    save_excluded_line(path, "wait for it")  # duplicate is idempotent
    assert load_excluded_lines(path) == {"alexander hamilton", "wait for it"}


def test_sort_speakers_for_display_tiers(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "speakers.csv",
        [
            ("T", "COMPANY", "c1"),
            ("T", "COMPANY", "c2"),
            ("T", "COMPANY", "c3"),
            ("T", "COMPANY", "c4"),
            ("T", "BURR/HAMILTON", "bh1"),
            ("T", "BURR/HAMILTON", "bh2"),
            ("T", "BURR/HAMILTON", "bh3"),
            ("T", "COMPANY EXCEPT HAMILTON", "ex1"),
            ("T", "ENSEMBLE", "e1"),
            ("T", "ELIZA", "el1"),
            ("T", "HAMILTON", "h1"),
            ("T", "HAMILTON", "h2"),
        ],
    )
    tracks = load_lyrics(csv_path)
    ordered = sort_speakers_for_display(tracks)
    assert ordered == [
        "HAMILTON",
        "ELIZA",
        "COMPANY",
        "ENSEMBLE",
        "BURR/HAMILTON",
        "COMPANY (EXCEPT HAMILTON)",
    ]


def test_real_dataset_smoke() -> None:
    tracks = load_lyrics(DATASET_PATH)
    assert len(tracks) == 46
    assert [t.track_number for t in tracks] == list(range(1, 47))

    all_rows = [row for track in tracks for row in track.rows]
    # 3,709 raw - 9 Recorded Samples - 2 {...} - 3 "'" = 3,695 kept rows
    assert len(all_rows) == 3695

    for track in tracks:
        assert track.rows[-1].is_last_line is True
        assert all(not r.is_last_line for r in track.rows[:-1])
        assert all(r.raw_speaker.strip() != "Recorded Samples" for r in track.rows)
        assert all("\ufffd" not in r.display_line for r in track.rows)
        assert all("\u2019" not in r.display_line for r in track.rows)
        assert all(r.display_line == r.display_line.strip() for r in track.rows)
        assert all(r.word_count >= 1 for r in track.rows)

    display_lines = {r.display_line for r in all_rows}
    assert "Have to be naive to set that aside" in display_lines
    assert "And here's the piece de resistance:" in display_lines
    assert not any(ln.startswith("{") and ln.endswith("}") for ln in display_lines)

    # Inline overlapping-vocal parentheses preserved (7 rows in The Reynolds Pamphlet)
    reynolds = next(t for t in tracks if t.title == "The Reynolds Pamphlet")
    assert sum("(" in r.display_line and ")" in r.display_line for r in reynolds.rows) == 7

    # Main solo characters appear ahead of groups and composite/exclusion labels
    ordered_speakers = sort_speakers_for_display(tracks)
    assert ordered_speakers[:4] == ["HAMILTON", "BURR", "ELIZA", "WASHINGTON"]
    assert ordered_speakers.index("HAMILTON") < ordered_speakers.index("COMPANY")
    assert ordered_speakers.index("COMPANY") < ordered_speakers.index("BURR/HAMILTON")
    assert "SENTINEL" not in ordered_speakers  # only row was a {...} stage direction

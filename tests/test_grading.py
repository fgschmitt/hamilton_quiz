"""Unit tests for hamilton_quiz.grading."""

from __future__ import annotations

import pytest

from hamilton_quiz.grading import (
    GradeOutcome,
    grade_next_line,
    normalize_for_grading,
    soundex,
)


def test_normalize_for_grading_pipeline() -> None:
    assert normalize_for_grading("  I\u2019m NOT throwin' away my shot!  ") == (
        "i am not throwing away my shot"
    )
    assert normalize_for_grading("Well he's never gon' be President now.") == (
        "well he's never going to be president now"
    )
    assert normalize_for_grading("Well hes never gon' be President now.") == (
        "well he's never going to be president now"
    )
    assert normalize_for_grading("Well he is never going to be President now.") == (
        "well he is never going to be president now"
    )
    assert normalize_for_grading("And here's the pi\u00e8ce de r\u00e9sistance:") == (
        "and here's the piece de resistance"
    )
    assert normalize_for_grading("Angelica\u2014") == "angelica"
    assert normalize_for_grading("Don't tell 'em ev'rything!") == (
        "do not tell them everything"
    )
    assert normalize_for_grading("I can't / I cannot wait") == (
        "i can not i can not wait"
    )
    assert normalize_for_grading("Have to be na\u00efve to set that aside") == (
        "have to be naive to set that aside"
    )


def test_ambiguous_contraction_variants_accepted() -> None:
    canonical = ["Well he's never gon' be President now!"]
    for answer in (
        "Well he's never gon' be President now",
        "well hes never going to be president now",
        "well he is never going to be president now",
        "well he has never going to be president now",
    ):
        result = grade_next_line(answer, canonical)
        assert result.outcome is GradeOutcome.CORRECT, answer
        assert result.points == 2, answer
        assert result.similarity == 100.0, answer
        assert result.used_fuzzy_credit is False, answer

    # Canonical expanded form accepts contracted and apostrophe-less forms too
    assert (
        grade_next_line("hes the best", ["He is the best"]).outcome
        is GradeOutcome.CORRECT
    )
    assert (
        grade_next_line("he's the best", ["He is the best"]).outcome
        is GradeOutcome.CORRECT
    )
    assert (
        grade_next_line("its quiet uptown", ["It's quiet uptown"]).outcome
        is GradeOutcome.CORRECT
    )
    assert (
        grade_next_line("i would rather be divisive", ["I'd rather be divisive"]).outcome
        is GradeOutcome.CORRECT
    )
    assert (
        grade_next_line("i had been waiting", ["I'd been waiting"]).outcome
        is GradeOutcome.CORRECT
    )
    # Two uncontracted different verbs should not falsely collapse to 100%
    diff_verbs = grade_next_line("he has the best", ["He is the best"])
    assert diff_verbs.similarity < 100.0


def test_soundex_proper_nouns_and_french() -> None:
    assert soundex("Schuyler") == soundex("Skylar")
    assert soundex("Lafayette") == soundex("Laffayett")
    assert soundex("Reynolds") == soundex("Renolds")
    assert soundex("suis") == soundex("swees")
    assert soundex("suis") == "S200"
    assert soundex("swee") == "S000"


def test_exact_match_after_normalization_awards_full_strict_credit() -> None:
    result = grade_next_line(
        "well he is never going to be president now",
        ["Well he's never gon' be President now!"],
    )
    assert result.outcome is GradeOutcome.CORRECT
    assert result.points == 2
    assert result.max_points == 2
    assert result.similarity == 100.0
    assert result.used_fuzzy_credit is False
    assert result.used_phonetic_fallback is False
    assert result.matched_line == "Well he's never gon' be President now!"
    assert result.canonical_lines == ("Well he's never gon' be President now!",)


def test_diacritics_and_em_dash_match_exactly() -> None:
    result = grade_next_line(
        "and here's the pi\u00e8ce de r\u00e9sistance",
        ["And here's the piece de resistance:"],
    )
    assert result.outcome is GradeOutcome.CORRECT
    assert result.points == 2
    assert result.used_fuzzy_credit is False

    dash_result = grade_next_line("Angelica", ["Angelica\u2014"])
    assert dash_result.outcome is GradeOutcome.CORRECT
    assert dash_result.points == 2
    assert dash_result.used_fuzzy_credit is False


def test_proper_noun_typos_and_phonetic_fallback() -> None:
    # Close proper-noun spelling error on Schuyler
    schuyler = grade_next_line("The Skylar sisters", ["The Schuyler Sisters"])
    assert schuyler.outcome in (GradeOutcome.CORRECT, GradeOutcome.CLOSE)
    assert schuyler.points >= 1
    assert schuyler.used_fuzzy_credit is True
    assert schuyler.canonical_lines == ("The Schuyler Sisters",)

    # French phrase phonetic near-match
    french = grade_next_line("Je swee", ["Je suis"])
    assert french.outcome is GradeOutcome.CLOSE
    assert french.points == 1
    assert french.used_phonetic_fallback is True
    assert french.used_fuzzy_credit is True

    # Reynolds / Lafayette typos
    reynolds = grade_next_line("James Renolds", ["James Reynolds"])
    assert reynolds.outcome is GradeOutcome.CORRECT
    assert reynolds.points == 2

    lafayette = grade_next_line(
        "America's favorite fighting Frenchman Laffayett",
        ["America's favorite fighting Frenchman Lafayette"],
    )
    assert lafayette.outcome is GradeOutcome.CORRECT
    assert lafayette.points == 2


def test_multiple_valid_next_lines_picks_best_and_surfaces_all() -> None:
    candidates = ("Line after A", "I am Alexander Hamilton")
    result = grade_next_line("I'm Alexander Hamilton", candidates)
    assert result.outcome is GradeOutcome.CORRECT
    assert result.matched_line == "I am Alexander Hamilton"
    assert result.canonical_lines == candidates


def test_clear_mismatch_and_blank_input_are_incorrect() -> None:
    mismatch = grade_next_line(
        "The world turned upside down",
        ["Raise a glass to freedom"],
    )
    assert mismatch.outcome is GradeOutcome.INCORRECT
    assert mismatch.points == 0
    assert mismatch.used_fuzzy_credit is False
    assert mismatch.canonical_lines == ("Raise a glass to freedom",)

    blank = grade_next_line("   !!!   ", ["Raise a glass to freedom"])
    assert blank.outcome is GradeOutcome.INCORRECT
    assert blank.points == 0
    assert blank.similarity == 0.0
    assert blank.used_fuzzy_credit is False


def test_empty_valid_next_lines_raises() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        grade_next_line("anything", [])


def test_alternate_lines_accepted_without_polluting_canonical_feedback() -> None:
    primary = ("I'm 'a compel him to include women in the sequel",)
    alts = ("Unh!", "I'm 'a compel him to include women in the sequel Work!")

    adlib_res = grade_next_line("Unh!", primary, alternate_lines=alts)
    assert adlib_res.outcome is GradeOutcome.CORRECT
    assert adlib_res.points == 2
    assert adlib_res.matched_line == "Unh!"
    assert adlib_res.canonical_lines == primary
    assert adlib_res.used_fuzzy_credit is False

    merged_res = grade_next_line(
        "I'm 'a compel him to include women in the sequel work",
        primary,
        alternate_lines=alts,
    )
    assert merged_res.outcome is GradeOutcome.CORRECT
    assert merged_res.points == 2
    assert merged_res.canonical_lines == primary
    assert merged_res.used_fuzzy_credit is False

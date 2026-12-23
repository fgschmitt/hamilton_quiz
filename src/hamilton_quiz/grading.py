"""Normalized, fuzzy, and phonetic grading for following-line answers."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import Sequence

from rapidfuzz import fuzz

_APOSTROPHE_RE = re.compile(r"[\u2018\u2019`]")
_DASH_RE = re.compile(r"[\u2013\u2014\-]+")
_IN_ELISION_RE = re.compile(r"\b([a-z]{3,})in'(?!\w)")
_KEPT_APOSTROPHE = "\x01"
_NON_ALNUM_SPACE_RE = re.compile(r"[^a-z0-9\s\x01]")
_WHITESPACE_RE = re.compile(r"\s+")

# Unambiguous contractions, apostrophe-less spellings (only where not real words),
# and Hamilton lyric elisions. Keys must be lowercase with ASCII apostrophes.
_CONTRACTIONS: dict[str, str] = {
    "i'm": "i am",
    "im": "i am",
    "i'll": "i will",
    "i've": "i have",
    "you're": "you are",
    "youre": "you are",
    "you'll": "you will",
    "you've": "you have",
    "he'll": "he will",
    "she'll": "she will",
    "it'll": "it will",
    "we're": "we are",
    "we'll": "we will",
    "we've": "we have",
    "they're": "they are",
    "theyre": "they are",
    "they'll": "they will",
    "they've": "they have",
    "that'll": "that will",
    "there'll": "there will",
    "who'll": "who will",
    "what'd": "what did",
    "let's": "let us",
    "don't": "do not",
    "dont": "do not",
    "doesn't": "does not",
    "doesnt": "does not",
    "didn't": "did not",
    "didnt": "did not",
    "can't": "can not",
    "cant": "can not",
    "cannot": "can not",
    "won't": "will not",
    "wont": "will not",
    "wouldn't": "would not",
    "wouldnt": "would not",
    "couldn't": "could not",
    "couldnt": "could not",
    "shouldn't": "should not",
    "shouldnt": "should not",
    "isn't": "is not",
    "isnt": "is not",
    "aren't": "are not",
    "arent": "are not",
    "wasn't": "was not",
    "wasnt": "was not",
    "weren't": "were not",
    "werent": "were not",
    "haven't": "have not",
    "havent": "have not",
    "hasn't": "has not",
    "hasnt": "has not",
    "hadn't": "had not",
    "hadnt": "had not",
    "mustn't": "must not",
    "needn't": "need not",
    "ain't": "is not",
    "aint": "is not",
    "y'all": "you all",
    "yall": "you all",
    "gon'": "going to",
    "gonna": "going to",
    "wanna": "want to",
    "gotta": "got to",
    "ev'ry": "every",
    "evry": "every",
    "ev'rything": "everything",
    "evrything": "everything",
    "ev'rybody": "everybody",
    "ev'ryone": "everyone",
    "'em": "them",
    "'cause": "because",
    "cuz": "because",
    "c'mon": "come on",
    "cmon": "come on",
}

# Ambiguous contractions (e.g. "he's" can mean "he is" or "he has") stay in
# canonical contraction form inside normalize_for_grading() so we don't force
# one meaning; grade_next_line() accepts any listed equivalent when a
# contraction appears on either side.
_AMBIGUOUS_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "he's": ("he is", "he has"),
    "she's": ("she is", "she has"),
    "it's": ("it is", "it has", "its"),
    "that's": ("that is", "that has"),
    "there's": ("there is", "there has"),
    "here's": ("here is", "here has"),
    "what's": ("what is", "what has"),
    "who's": ("who is", "who has"),
    "where's": ("where is", "where has"),
    "when's": ("when is", "when has"),
    "how's": ("how is", "how has"),
    "i'd": ("i would", "i had"),
    "you'd": ("you would", "you had"),
    "he'd": ("he would", "he had"),
    "she'd": ("she would", "she had"),
    "we'd": ("we would", "we had"),
    "they'd": ("they would", "they had"),
    "it'd": ("it would", "it had"),
}

# Unambiguous apostrophe-less spellings of ambiguous contractions ("its" is
# intentionally omitted here because it is a real possessive word).
_AMBIGUOUS_APOSTROPHELESS: dict[str, str] = {
    "hes": "he's",
    "shes": "she's",
    "thats": "that's",
    "theres": "there's",
    "heres": "here's",
    "whats": "what's",
    "whos": "who's",
    "wheres": "where's",
    "whens": "when's",
    "hows": "how's",
}

_CONTRACTION_RE = re.compile(
    r"(?<!\w)(?:"
    + "|".join(re.escape(key) for key in sorted(_CONTRACTIONS, key=len, reverse=True))
    + r")(?!\w)"
)

_AMBIGUOUS_ALIAS_RE = re.compile(
    r"(?<!\w)(?:"
    + "|".join(
        re.escape(key)
        for key in sorted(_AMBIGUOUS_APOSTROPHELESS, key=len, reverse=True)
    )
    + r")(?!\w)"
)

_AMBIGUOUS_KEEP_RE = re.compile(
    r"(?<!\w)(?:"
    + "|".join(re.escape(key) for key in sorted(_AMBIGUOUS_EXPANSIONS, key=len, reverse=True))
    + r")(?!\w)"
)

_AMBIGUOUS_FORM_PATTERNS: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = tuple(
    (
        contraction,
        re.compile(rf"(?<!\w){re.escape(contraction)}(?!\w)"),
        re.compile(
            r"(?<!\w)(?:"
            + "|".join(re.escape(form) for form in sorted(forms, key=len, reverse=True))
            + r")(?!\w)"
        ),
    )
    for contraction, forms in _AMBIGUOUS_EXPANSIONS.items()
)

_SOUNDEX_MAP: dict[str, str] = {
    "b": "1",
    "f": "1",
    "p": "1",
    "v": "1",
    "c": "2",
    "g": "2",
    "j": "2",
    "k": "2",
    "q": "2",
    "s": "2",
    "x": "2",
    "z": "2",
    "d": "3",
    "t": "3",
    "l": "4",
    "m": "5",
    "n": "5",
    "r": "6",
}


class GradeOutcome(Enum):
    """Classification for a graded following-line answer."""

    CORRECT = "correct"
    CLOSE = "close"
    INCORRECT = "incorrect"


@dataclass(frozen=True)
class GradeResult:
    """Detailed outcome and feedback payload from grading a following-line answer."""

    outcome: GradeOutcome
    points: int
    max_points: int
    similarity: float
    matched_line: str
    canonical_lines: tuple[str, ...]
    used_phonetic_fallback: bool
    used_fuzzy_credit: bool


def normalize_for_grading(text: str) -> str:
    """Normalize a lyric answer for grading comparison.

    Folds diacritics to ASCII, lowercases, unifies apostrophes, turns dashes
    into spaces, expands unambiguous contractions and lyric elisions (including
    `-in'` endings), normalizes safe apostrophe-less spellings (e.g. `hes` ->
    `he's`), preserves ambiguous contractions (e.g. `he's`, `i'd`) for
    equivalence matching in `grade_next_line()`, strips punctuation, and
    collapses whitespace.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_folded = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = ascii_folded.lower()
    lowered = _APOSTROPHE_RE.sub("'", lowered)
    lowered = _DASH_RE.sub(" ", lowered)
    expanded = _CONTRACTION_RE.sub(lambda match: _CONTRACTIONS[match.group(0)], lowered)
    expanded = _IN_ELISION_RE.sub(r"\1ing", expanded)
    expanded = _AMBIGUOUS_ALIAS_RE.sub(
        lambda match: _AMBIGUOUS_APOSTROPHELESS[match.group(0)], expanded
    )
    protected = _AMBIGUOUS_KEEP_RE.sub(
        lambda match: match.group(0).replace("'", _KEPT_APOSTROPHE), expanded
    )
    cleaned = _NON_ALNUM_SPACE_RE.sub("", protected).replace(_KEPT_APOSTROPHE, "'")
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _collapse_ambiguous_pair(norm_user: str, norm_cand: str) -> tuple[str, str]:
    """Collapse ambiguous contraction expansions symmetrically when contracted on either side."""
    eq_user = norm_user
    eq_cand = norm_cand
    for contraction, contraction_re, forms_re in _AMBIGUOUS_FORM_PATTERNS:
        if contraction_re.search(eq_user) or contraction_re.search(eq_cand):
            eq_user = forms_re.sub(contraction, eq_user)
            eq_cand = forms_re.sub(contraction, eq_cand)
    return eq_user, eq_cand


def soundex(word: str) -> str:
    """Compute the 4-character American Soundex code for a single token."""
    letters = [ch for ch in word.lower() if "a" <= ch <= "z"]
    if not letters:
        return word.lower()

    first = letters[0].upper()
    digits: list[str] = []
    prev_code = _SOUNDEX_MAP.get(letters[0], "")

    for ch in letters[1:]:
        code = _SOUNDEX_MAP.get(ch, "")
        if code and code != prev_code:
            digits.append(code)
            if len(digits) == 3:
                break
        if ch not in ("h", "w"):
            prev_code = code

    return (first + "".join(digits)).ljust(4, "0")


def _phonetic_similarity(norm_user: str, norm_candidate: str) -> float:
    """Return Soundex-based sequence similarity (0–100) between normalized strings."""
    user_codes = [soundex(token) for token in norm_user.split()]
    cand_codes = [soundex(token) for token in norm_candidate.split()]
    if not user_codes or not cand_codes:
        return 0.0
    if abs(len(user_codes) - len(cand_codes)) > 1:
        return 0.0
    return float(fuzz.ratio(" ".join(user_codes), " ".join(cand_codes)))


def grade_next_line(
    user_answer: str,
    valid_next_lines: Sequence[str],
    *,
    alternate_lines: Sequence[str] = (),
    max_points: int = 2,
    close_points: int = 1,
    correct_threshold: float = 92.0,
    close_threshold: float = 72.0,
    use_phonetic: bool = True,
) -> GradeResult:
    """Grade a free-text following-line answer against valid canonical lines.

    Uses exact normalized comparison first (including ambiguous contraction
    equivalences), then `rapidfuzz` edit similarity and an optional Soundex
    phonetic fallback for proper nouns and French phrases (e.g., *Schuyler*,
    *Lafayette*, *Reynolds*, *Je suis*).

    `alternate_lines` accepts additional valid answers (such as skipped ad-libs
    or merged 2-line continuations) without altering `GradeResult.canonical_lines`.
    """
    canonical = tuple(valid_next_lines)
    if not canonical:
        raise ValueError("valid_next_lines must be non-empty")

    norm_user = normalize_for_grading(user_answer)
    if not norm_user:
        return GradeResult(
            outcome=GradeOutcome.INCORRECT,
            points=0,
            max_points=max_points,
            similarity=0.0,
            matched_line=canonical[0],
            canonical_lines=canonical,
            used_phonetic_fallback=False,
            used_fuzzy_credit=False,
        )

    canonical_set = set(canonical)
    candidates = canonical + tuple(
        alt for alt in alternate_lines if alt and alt not in canonical_set
    )

    best_score = -1.0
    best_line = canonical[0]
    best_used_phonetic = False

    for candidate in candidates:
        norm_cand = normalize_for_grading(candidate)
        eq_user, eq_cand = _collapse_ambiguous_pair(norm_user, norm_cand)
        if norm_user == norm_cand or eq_user == eq_cand:
            return GradeResult(
                outcome=GradeOutcome.CORRECT,
                points=max_points,
                max_points=max_points,
                similarity=100.0,
                matched_line=candidate,
                canonical_lines=canonical,
                used_phonetic_fallback=False,
                used_fuzzy_credit=False,
            )

        edit_score = max(
            float(fuzz.ratio(norm_user, norm_cand)),
            float(fuzz.ratio(eq_user, eq_cand)),
        )
        score = edit_score
        used_phonetic = False

        if use_phonetic and edit_score >= 55.0:
            phon_score = _phonetic_similarity(eq_user, eq_cand)
            if phon_score >= 88.0:
                blended = min(88.0, 0.45 * edit_score + 0.55 * phon_score)
                if blended > score:
                    score = blended
                    used_phonetic = True

        if score > best_score:
            best_score = score
            best_line = candidate
            best_used_phonetic = used_phonetic

    similarity = round(best_score, 2)
    if similarity >= correct_threshold:
        return GradeResult(
            outcome=GradeOutcome.CORRECT,
            points=max_points,
            max_points=max_points,
            similarity=similarity,
            matched_line=best_line,
            canonical_lines=canonical,
            used_phonetic_fallback=best_used_phonetic,
            used_fuzzy_credit=True,
        )
    if similarity >= close_threshold:
        return GradeResult(
            outcome=GradeOutcome.CLOSE,
            points=close_points,
            max_points=max_points,
            similarity=similarity,
            matched_line=best_line,
            canonical_lines=canonical,
            used_phonetic_fallback=best_used_phonetic,
            used_fuzzy_credit=True,
        )
    return GradeResult(
        outcome=GradeOutcome.INCORRECT,
        points=0,
        max_points=max_points,
        similarity=similarity,
        matched_line=best_line,
        canonical_lines=canonical,
        used_phonetic_fallback=False,
        used_fuzzy_credit=False,
    )

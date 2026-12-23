"""Quiz session orchestration, timing, scoring, and exclusion integration."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Sequence

from .ambiguity import build_ambiguity_index, get_eligible_prompts
from .grading import GradeOutcome, GradeResult, grade_next_line
from .leaderboard import LeaderboardEntry, save_leaderboard_entry
from .loader import count_words, load_excluded_lines, save_excluded_line
from .models import (
    AmbiguityIndex,
    Difficulty,
    PromptEntry,
    PromptSolution,
    SongTrack,
)

_POINTS_TITLE = 1
_POINTS_SPEAKER = 1
_POINTS_NEXT_LINE = 2
_CLOSE_POINTS_NEXT_LINE = 1


@dataclass(frozen=True)
class QuizConfig:
    """Configuration options controlling a single quiz session."""

    difficulty: Difficulty = Difficulty.NORMAL
    question_count: int = 10
    include_ambiguous: bool = True
    show_timer: bool = True
    min_prompt_words: int = 2
    prompt_span: int = 1
    excluded_lines_path: Path | None = None
    allow_fuzzy_credit: bool = True
    use_phonetic: bool = True
    show_next_line_hint: bool = True

    def __post_init__(self) -> None:
        if self.question_count < 1:
            raise ValueError(f"question_count must be >= 1, got {self.question_count}")
        if self.min_prompt_words < 1:
            raise ValueError(
                f"min_prompt_words must be >= 1, got {self.min_prompt_words}"
            )
        if self.prompt_span not in (1, 2, 3):
            raise ValueError(f"prompt_span must be 1, 2, or 3, got {self.prompt_span}")


@dataclass(frozen=True)
class Question:
    """A single prompt prepared for presentation under a difficulty tier."""

    index: int
    prompt: PromptEntry
    show_speaker: bool
    shown_speakers: tuple[str, ...]
    requires_speaker: bool
    requires_next_line: bool
    max_points: int
    next_line_hint: str | None = None


@dataclass(frozen=True)
class AnswerRecord:
    """Graded result and canonical feedback data for one answered question."""

    question: Question
    submitted_title: str
    submitted_speaker: str | None
    submitted_next_line: str | None
    title_correct: bool
    speaker_correct: bool | None
    next_line_result: GradeResult | None
    points: int
    max_points: int
    elapsed_seconds: float
    used_fuzzy_credit: bool
    canonical_titles: tuple[str, ...]
    canonical_speakers: tuple[str, ...]
    canonical_next_lines: tuple[str, ...]
    solutions: tuple[PromptSolution, ...] = ()


@dataclass(frozen=True)
class QuizSummary:
    """Aggregate breakdown of a completed or in-progress quiz session."""

    difficulty: Difficulty
    question_count: int
    score: int
    max_score: int
    accuracy: float
    elapsed_seconds: float
    include_ambiguous: bool
    grading_mode: str
    answers: tuple[AnswerRecord, ...]

    def to_leaderboard_entry(
        self,
        *,
        timestamp: str | None = None,
    ) -> LeaderboardEntry:
        """Convert this summary into a persistable `LeaderboardEntry`."""
        ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return LeaderboardEntry(
            timestamp=ts,
            score=self.score,
            max_score=self.max_score,
            accuracy=self.accuracy,
            difficulty=self.difficulty.value,
            question_count=self.question_count,
            elapsed_seconds=self.elapsed_seconds,
            include_ambiguous=self.include_ambiguous,
            grading_mode=self.grading_mode,
        )


def _sample_song_balanced(
    eligible: Sequence[PromptEntry],
    count: int,
    sampler: random.Random,
) -> list[PromptEntry]:
    """Sample unique prompts in shuffled song cycles for equal song coverage.

    Each cycle shuffles all songs that still have unused eligible prompts and
    picks one random prompt per song. As a result, a quiz of up to N songs
    (e.g., 46 on the full dataset) visits every song at most once—and exactly
    once when `count == len(songs)`—while longer quizzes wrap around cleanly
    in a new shuffled cycle with no duplicate prompts.
    """
    prompts_by_song: dict[str, list[PromptEntry]] = {}
    for entry in eligible:
        for title in sorted(entry.valid_titles):
            prompts_by_song.setdefault(title, []).append(entry)

    used_keys: set[str] = set()
    chosen: list[PromptEntry] = []

    while len(chosen) < count:
        active_songs = [
            title
            for title, entries in prompts_by_song.items()
            if any(e.prompt_key not in used_keys for e in entries)
        ]
        if not active_songs:
            break

        sampler.shuffle(active_songs)
        for song_title in active_songs:
            if len(chosen) >= count:
                break
            available = [
                e
                for e in prompts_by_song[song_title]
                if e.prompt_key not in used_keys
            ]
            if not available:
                # An earlier multi-song ambiguous prompt in this cycle may have
                # used this song's last remaining prompt.
                continue
            picked_entry = sampler.choice(available)
            chosen.append(picked_entry)
            used_keys.add(picked_entry.prompt_key)

    return chosen


def _format_next_line_hint(entry: PromptEntry) -> str | None:
    """Return a concise word-count hint for the primary following line(s)."""
    if not entry.valid_next_lines:
        return None
    counts = [count_words(line) for line in entry.valid_next_lines]
    low, high = min(counts), max(counts)
    if low == high:
        return "1 word" if low == 1 else f"{low} words"
    return f"{low}\u2013{high} words"


def _question_spec_for_difficulty(
    difficulty: Difficulty,
) -> tuple[bool, bool, bool, int]:
    """Return (show_speaker, requires_speaker, requires_next_line, max_points)."""
    if difficulty is Difficulty.EASY:
        return True, False, False, _POINTS_TITLE
    if difficulty is Difficulty.NORMAL:
        return False, False, False, _POINTS_TITLE
    if difficulty is Difficulty.MEDIUM:
        return False, True, False, _POINTS_TITLE + _POINTS_SPEAKER
    if difficulty is Difficulty.HARD:
        return False, True, True, _POINTS_TITLE + _POINTS_SPEAKER + _POINTS_NEXT_LINE
    raise ValueError(f"Unsupported difficulty: {difficulty}")


class QuizSession:
    """Stateful session controller for stepping through and grading a quiz."""

    def __init__(
        self,
        questions: Sequence[Question],
        config: QuizConfig,
        *,
        clock: Callable[[], float] = time.monotonic,
        excluded_keys: set[str] | None = None,
    ) -> None:
        if not questions:
            raise ValueError("QuizSession requires at least one question")
        self._questions: tuple[Question, ...] = tuple(questions)
        self._config = config
        self._clock = clock
        self._excluded_keys: set[str] = set(excluded_keys or ())
        self._current_index = 0
        self._answers: list[AnswerRecord] = []
        self._question_started_at: float | None = None

    @classmethod
    def from_tracks(
        cls,
        tracks: Sequence[SongTrack],
        config: QuizConfig,
        *,
        index: AmbiguityIndex | None = None,
        rng: random.Random | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> QuizSession:
        """Build a sampled session without replacement from loaded song tracks."""
        ambiguity_index = (
            index
            if index is not None
            else build_ambiguity_index(tracks, max_span=max(3, config.prompt_span))
        )
        excluded_keys: set[str] = (
            load_excluded_lines(config.excluded_lines_path)
            if config.excluded_lines_path is not None
            else set()
        )
        require_next_line = config.difficulty is Difficulty.HARD
        eligible = get_eligible_prompts(
            ambiguity_index,
            span=config.prompt_span,
            require_next_line=require_next_line,
            include_ambiguous=config.include_ambiguous,
            min_prompt_words=config.min_prompt_words,
            excluded_keys=excluded_keys,
        )
        if not eligible:
            raise ValueError("No eligible prompts match the current quiz configuration")

        sampler = rng if rng is not None else random.Random()
        sample_size = min(config.question_count, len(eligible))
        chosen = _sample_song_balanced(eligible, sample_size, sampler)

        show_speaker, req_speaker, req_next_line, max_points = (
            _question_spec_for_difficulty(config.difficulty)
        )
        questions = [
            Question(
                index=idx,
                prompt=entry,
                show_speaker=show_speaker,
                shown_speakers=tuple(sorted(entry.valid_speakers)) if show_speaker else (),
                requires_speaker=req_speaker,
                requires_next_line=req_next_line,
                max_points=max_points,
                next_line_hint=(
                    _format_next_line_hint(entry)
                    if req_next_line and config.show_next_line_hint
                    else None
                ),
            )
            for idx, entry in enumerate(chosen)
        ]
        return cls(
            questions,
            config,
            clock=clock,
            excluded_keys=excluded_keys,
        )

    @property
    def config(self) -> QuizConfig:
        """Return the session's immutable `QuizConfig`."""
        return self._config

    @property
    def total_questions(self) -> int:
        """Total number of questions scheduled in this session."""
        return len(self._questions)

    @property
    def current_index(self) -> int:
        """Zero-based index of the current question."""
        return self._current_index

    @property
    def is_complete(self) -> bool:
        """True once every scheduled question has been answered."""
        return self._current_index >= len(self._questions)

    @property
    def current_question(self) -> Question | None:
        """Return the active `Question`, or `None` when the session is complete."""
        if self.is_complete:
            return None
        return self._questions[self._current_index]

    @property
    def score(self) -> int:
        """Cumulative points earned so far."""
        return sum(record.points for record in self._answers)

    @property
    def max_score_so_far(self) -> int:
        """Maximum points possible across answered questions so far."""
        return sum(record.max_points for record in self._answers)

    @property
    def total_max_score(self) -> int:
        """Maximum points possible across the entire session."""
        return sum(question.max_points for question in self._questions)

    @property
    def elapsed_seconds(self) -> float:
        """Cumulative elapsed seconds across all answered questions."""
        return round(sum(record.elapsed_seconds for record in self._answers), 2)

    @property
    def answers(self) -> tuple[AnswerRecord, ...]:
        """All graded `AnswerRecord` items recorded so far."""
        return tuple(self._answers)

    @property
    def grading_mode(self) -> str:
        """Return `'fuzzy_assisted'` if any answer used fuzzy/phonetic credit."""
        if any(record.used_fuzzy_credit for record in self._answers):
            return "fuzzy_assisted"
        return "strict"

    @property
    def excluded_keys(self) -> frozenset[str]:
        """Normalized prompt keys currently marked as excluded."""
        return frozenset(self._excluded_keys)

    def start_question(self) -> Question | None:
        """Start the timer for the active question (idempotent) and return it."""
        question = self.current_question
        if question is None:
            return None
        if self._question_started_at is None:
            self._question_started_at = self._clock()
        return question

    def submit_answer(
        self,
        *,
        title: str,
        speaker: str | None = None,
        next_line: str | None = None,
    ) -> AnswerRecord:
        """Grade the active question, record the result, and advance."""
        question = self.current_question
        if question is None:
            raise RuntimeError("Cannot submit answer: quiz session is already complete")

        now = self._clock()
        started = self._question_started_at if self._question_started_at is not None else now
        elapsed = round(max(0.0, now - started), 2)

        prompt = question.prompt
        cleaned_title = title.strip()
        title_correct = cleaned_title in prompt.valid_titles
        points = _POINTS_TITLE if title_correct else 0

        speaker_correct: bool | None = None
        cleaned_speaker: str | None = None
        if question.requires_speaker:
            cleaned_speaker = (speaker or "").strip()
            speaker_correct = cleaned_speaker in prompt.valid_speakers
            if speaker_correct:
                points += _POINTS_SPEAKER

        next_line_result: GradeResult | None = None
        submitted_next: str | None = None
        used_fuzzy = False
        if question.requires_next_line:
            submitted_next = next_line or ""
            raw_result = grade_next_line(
                submitted_next,
                prompt.valid_next_lines,
                alternate_lines=prompt.accepted_next_line_alts,
                max_points=_POINTS_NEXT_LINE,
                close_points=_CLOSE_POINTS_NEXT_LINE,
                use_phonetic=self._config.use_phonetic,
            )
            if not self._config.allow_fuzzy_credit and raw_result.used_fuzzy_credit:
                next_line_result = replace(
                    raw_result,
                    outcome=GradeOutcome.INCORRECT,
                    points=0,
                    used_fuzzy_credit=False,
                )
            else:
                next_line_result = raw_result
            points += next_line_result.points
            used_fuzzy = next_line_result.used_fuzzy_credit

        record = AnswerRecord(
            question=question,
            submitted_title=cleaned_title,
            submitted_speaker=cleaned_speaker,
            submitted_next_line=submitted_next,
            title_correct=title_correct,
            speaker_correct=speaker_correct,
            next_line_result=next_line_result,
            points=points,
            max_points=question.max_points,
            elapsed_seconds=elapsed,
            used_fuzzy_credit=used_fuzzy,
            canonical_titles=tuple(sorted(prompt.valid_titles)),
            canonical_speakers=tuple(sorted(prompt.valid_speakers)),
            canonical_next_lines=prompt.valid_next_lines,
            solutions=prompt.solutions,
        )
        self._answers.append(record)
        self._current_index += 1
        self._question_started_at = None
        return record

    def exclude_current_prompt(self) -> str:
        """Persistently exclude the active prompt key from future sessions."""
        question = self.current_question
        if question is None:
            raise RuntimeError("Cannot exclude prompt: quiz session is already complete")
        return self._persist_exclusion(question.prompt.prompt_key)

    def exclude_last_answered_prompt(self) -> str:
        """Persistently exclude the most recently answered prompt key."""
        if not self._answers:
            raise RuntimeError("Cannot exclude prompt: no question has been answered yet")
        return self._persist_exclusion(self._answers[-1].question.prompt.prompt_key)

    def _persist_exclusion(self, key: str) -> str:
        self._excluded_keys.add(key)
        if self._config.excluded_lines_path is not None:
            save_excluded_line(self._config.excluded_lines_path, key)
        return key

    def build_summary(self) -> QuizSummary:
        """Build an aggregate summary snapshot of the current session state."""
        score = self.score
        max_score = self.total_max_score
        accuracy = round((score / max_score) * 100.0, 2) if max_score > 0 else 0.0
        return QuizSummary(
            difficulty=self._config.difficulty,
            question_count=self.total_questions,
            score=score,
            max_score=max_score,
            accuracy=accuracy,
            elapsed_seconds=self.elapsed_seconds,
            include_ambiguous=self._config.include_ambiguous,
            grading_mode=self.grading_mode,
            answers=self.answers,
        )

    def record_to_leaderboard(
        self,
        path: Path,
        *,
        timestamp: str | None = None,
    ) -> list[LeaderboardEntry]:
        """Persist this session's summary to the leaderboard JSON file."""
        entry = self.build_summary().to_leaderboard_entry(timestamp=timestamp)
        return save_leaderboard_entry(path, entry)

"""Hamilton Lyrics Quiz core package."""

from .ambiguity import build_ambiguity_index, get_eligible_prompts
from .grading import (
    GradeOutcome,
    GradeResult,
    grade_next_line,
    normalize_for_grading,
    soundex,
)
from .leaderboard import (
    DEFAULT_LEADERBOARD_PATH,
    LeaderboardEntry,
    clear_leaderboard,
    delete_leaderboard_entry,
    filter_entries,
    load_leaderboard,
    save_leaderboard_entry,
    sort_entries,
)
from .loader import (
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
from .models import (
    AmbiguityIndex,
    Difficulty,
    LyricRow,
    PromptEntry,
    PromptSolution,
    SongTrack,
)
from .quiz_engine import AnswerRecord, Question, QuizConfig, QuizSession, QuizSummary

__all__ = [
    "AmbiguityIndex",
    "AnswerRecord",
    "DEFAULT_LEADERBOARD_PATH",
    "Difficulty",
    "GradeOutcome",
    "GradeResult",
    "LeaderboardEntry",
    "LyricRow",
    "PromptEntry",
    "PromptSolution",
    "Question",
    "QuizConfig",
    "QuizSession",
    "QuizSummary",
    "SongTrack",
    "build_ambiguity_index",
    "clear_leaderboard",
    "count_words",
    "delete_leaderboard_entry",
    "filter_entries",
    "get_eligible_prompts",
    "get_titles_in_order",
    "grade_next_line",
    "load_excluded_lines",
    "load_leaderboard",
    "load_lyrics",
    "normalize_display_line",
    "normalize_for_grading",
    "normalize_line_key",
    "normalize_speaker",
    "save_excluded_line",
    "save_leaderboard_entry",
    "sort_entries",
    "sort_speakers_for_display",
    "soundex",
]

"""Settings screen for configuring a Hamilton Lyrics Quiz session."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from hamilton_quiz.models import Difficulty
from hamilton_quiz.quiz_engine import QuizConfig

_DIFFICULTY_DESCRIPTIONS: dict[Difficulty, str] = {
    Difficulty.EASY: "Shows prompt line + speaker. Answer: song title (1 pt).",
    Difficulty.NORMAL: "Shows prompt line only. Answer: song title (1 pt).",
    Difficulty.MEDIUM: "Shows prompt line only. Answer: song title + speaker (2 pts).",
    Difficulty.HARD: (
        "Shows prompt line only. Answer: song title + speaker + following line (4 pts)."
    ),
}


class SettingsView(QWidget):
    """Session configuration view emitting `start_requested` and `leaderboard_requested`."""

    start_requested = Signal(object)
    leaderboard_requested = Signal()

    def __init__(
        self,
        *,
        excluded_lines_path: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._excluded_lines_path = excluded_lines_path
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 28, 36, 28)
        root.setSpacing(18)

        title = QLabel("Hamilton Lyrics Quiz")
        title.setObjectName("appTitle")
        subtitle = QLabel("Configure your session and test your memory of all 46 tracks.")
        subtitle.setObjectName("appSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 22, 24, 22)
        card_layout.setSpacing(16)

        # Difficulty selector
        diff_label = QLabel("Difficulty")
        diff_label.setObjectName("fieldLabel")
        card_layout.addWidget(diff_label)

        self._diff_combo = QComboBox()
        for label, tier in (
            ("Easy — Song Title (Speaker Shown)", Difficulty.EASY),
            ("Normal — Song Title", Difficulty.NORMAL),
            ("Medium — Song Title + Speaker", Difficulty.MEDIUM),
            ("Hard — Song Title + Speaker + Following Line", Difficulty.HARD),
        ):
            self._diff_combo.addItem(label, tier)
        self._diff_combo.setCurrentIndex(1)  # Default: Normal
        self._diff_combo.currentIndexChanged.connect(self._update_difficulty_hint)
        card_layout.addWidget(self._diff_combo)

        self._diff_hint = QLabel()
        self._diff_hint.setObjectName("mutedLabel")
        self._diff_hint.setWordWrap(True)
        card_layout.addWidget(self._diff_hint)
        self._update_difficulty_hint()

        # Question count + quick presets
        count_row = QHBoxLayout()
        count_row.setSpacing(10)
        count_label = QLabel("Questions")
        count_label.setObjectName("fieldLabel")
        count_row.addWidget(count_label)

        self._count_spin = QSpinBox()
        self._count_spin.setRange(1, 100)
        self._count_spin.setValue(10)
        self._count_spin.setFixedWidth(84)
        count_row.addWidget(self._count_spin)

        preset_group = QButtonGroup(self)
        for preset in (5, 10, 20, 30, 40, 46):
            btn = QPushButton(str(preset))
            btn.setObjectName("presetButton")
            btn.setFixedWidth(48)
            btn.clicked.connect(lambda _checked=False, value=preset: self._count_spin.setValue(value))
            preset_group.addButton(btn)
            count_row.addWidget(btn)
        count_row.addStretch(1)
        card_layout.addLayout(count_row)

        # Prompt span & minimum words row
        options_row = QHBoxLayout()
        options_row.setSpacing(20)

        span_col = QVBoxLayout()
        span_label = QLabel("Prompt Lines")
        span_label.setObjectName("fieldLabel")
        self._span_combo = QComboBox()
        self._span_combo.addItem("1 line (default)", 1)
        self._span_combo.addItem("2 consecutive lines", 2)
        self._span_combo.addItem("3 consecutive lines", 3)
        span_col.addWidget(span_label)
        span_col.addWidget(self._span_combo)
        options_row.addLayout(span_col, 1)

        min_words_col = QVBoxLayout()
        min_words_label = QLabel("Minimum Prompt Words")
        min_words_label.setObjectName("fieldLabel")
        self._min_words_combo = QComboBox()
        self._min_words_combo.addItem("2 words (default)", 2)
        self._min_words_combo.addItem("3 words", 3)
        min_words_col.addWidget(min_words_label)
        min_words_col.addWidget(self._min_words_combo)
        options_row.addLayout(min_words_col, 1)

        card_layout.addLayout(options_row)

        # Toggles
        self._ambiguous_check = QCheckBox(
            "Include ambiguous / repeated lines (any valid match accepted)"
        )
        self._ambiguous_check.setChecked(True)
        card_layout.addWidget(self._ambiguous_check)

        self._timer_check = QCheckBox("Show elapsed timer during quiz")
        self._timer_check.setChecked(True)
        card_layout.addWidget(self._timer_check)

        self._fuzzy_check = QCheckBox(
            "Allow fuzzy / close-match credit for following line (Hard mode)"
        )
        self._fuzzy_check.setChecked(True)
        card_layout.addWidget(self._fuzzy_check)

        self._hint_check = QCheckBox(
            "Show word-count hint for following line (Hard mode)"
        )
        self._hint_check.setChecked(True)
        card_layout.addWidget(self._hint_check)

        self._excluded_label = QLabel("Excluded lines: 0")
        self._excluded_label.setObjectName("mutedLabel")
        card_layout.addWidget(self._excluded_label)

        root.addWidget(card)
        root.addStretch(1)

        # Footer buttons
        footer = QHBoxLayout()
        footer.setSpacing(12)
        leaderboard_btn = QPushButton("View Leaderboard")
        leaderboard_btn.setObjectName("secondaryButton")
        leaderboard_btn.clicked.connect(self.leaderboard_requested.emit)
        footer.addWidget(leaderboard_btn)

        footer.addStretch(1)

        start_btn = QPushButton("Start Quiz")
        start_btn.setObjectName("primaryButton")
        start_btn.setMinimumWidth(160)
        start_btn.clicked.connect(self._emit_start)
        footer.addWidget(start_btn)

        root.addLayout(footer)

    def _update_difficulty_hint(self) -> None:
        difficulty = self._diff_combo.currentData()
        if isinstance(difficulty, Difficulty):
            self._diff_hint.setText(_DIFFICULTY_DESCRIPTIONS[difficulty])

    def set_excluded_count(self, count: int) -> None:
        """Update the displayed count of persistently excluded prompt keys."""
        suffix = "line" if count == 1 else "lines"
        self._excluded_label.setText(
            f"{count} {suffix} excluded from future runs (local_data/excluded_lines.json)."
        )

    def current_config(self) -> QuizConfig:
        """Construct a `QuizConfig` reflecting current control selections."""
        return QuizConfig(
            difficulty=self._diff_combo.currentData(),
            question_count=self._count_spin.value(),
            include_ambiguous=self._ambiguous_check.isChecked(),
            show_timer=self._timer_check.isChecked(),
            min_prompt_words=self._min_words_combo.currentData(),
            prompt_span=self._span_combo.currentData(),
            excluded_lines_path=self._excluded_lines_path,
            allow_fuzzy_credit=self._fuzzy_check.isChecked(),
            show_next_line_hint=self._hint_check.isChecked(),
        )

    def _emit_start(self) -> None:
        self.start_requested.emit(self.current_config())

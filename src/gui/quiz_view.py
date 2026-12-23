"""Active quiz view with searchable comboboxes, feedback, timer, and exclusion."""

from __future__ import annotations

import html
import time
from typing import Sequence

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hamilton_quiz.grading import GradeOutcome
from hamilton_quiz.quiz_engine import AnswerRecord, Question, QuizSession


def _make_searchable_combo(items: Sequence[str], placeholder: str) -> QComboBox:
    """Create a case-insensitive substring-searchable editable combobox."""
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    combo.addItems(list(items))
    combo.setCurrentIndex(-1)

    line_edit = combo.lineEdit()
    if line_edit is not None:
        line_edit.setPlaceholderText(placeholder)
        line_edit.setClearButtonEnabled(True)

    completer = QCompleter(list(items), combo)
    completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    completer.setFilterMode(Qt.MatchFlag.MatchContains)
    completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
    combo.setCompleter(completer)
    return combo


class QuizView(QWidget):
    """Displays prompts, captures answers, renders canonical feedback, and forwards events."""

    session_finished = Signal(object)
    quit_requested = Signal()
    exclusions_changed = Signal(int)

    def __init__(
        self,
        *,
        titles: Sequence[str],
        speakers: Sequence[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._titles = list(titles)
        self._speakers = list(speakers)
        self._session: QuizSession | None = None
        self._awaiting_next = False
        self._question_wall_start = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._update_timer_label)

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 24, 36, 28)
        root.setSpacing(16)

        # Header bar
        header = QHBoxLayout()
        self._progress_label = QLabel("Question 1 of 10")
        self._progress_label.setObjectName("fieldLabel")
        header.addWidget(self._progress_label)

        header.addStretch(1)

        self._score_label = QLabel("Score: 0 / 0")
        self._score_label.setObjectName("badgeNeutral")
        header.addWidget(self._score_label)

        self._timer_label = QLabel("Elapsed: 0.0s")
        self._timer_label.setObjectName("badgeNeutral")
        header.addWidget(self._timer_label)

        quit_btn = QPushButton("Quit")
        quit_btn.setObjectName("secondaryButton")
        quit_btn.clicked.connect(self._handle_quit)
        header.addWidget(quit_btn)
        root.addLayout(header)

        # Prompt card
        prompt_card = QFrame()
        prompt_card.setObjectName("promptCard")
        prompt_layout = QVBoxLayout(prompt_card)
        prompt_layout.setContentsMargins(28, 24, 28, 24)
        prompt_layout.setSpacing(12)

        badge_row = QHBoxLayout()
        self._speaker_hint_badge = QLabel()
        self._speaker_hint_badge.setObjectName("badgeGold")
        badge_row.addWidget(self._speaker_hint_badge)

        self._ambig_badge = QLabel("Repeated line — any valid match accepted")
        self._ambig_badge.setObjectName("badgeNeutral")
        badge_row.addWidget(self._ambig_badge)
        badge_row.addStretch(1)
        prompt_layout.addLayout(badge_row)

        self._prompt_label = QLabel()
        self._prompt_label.setObjectName("promptText")
        self._prompt_label.setWordWrap(True)
        self._prompt_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        prompt_layout.addWidget(self._prompt_label)

        root.addWidget(prompt_card)

        # Answer form card
        answer_card = QFrame()
        answer_card.setObjectName("card")
        answer_layout = QVBoxLayout(answer_card)
        answer_layout.setContentsMargins(24, 20, 24, 20)
        answer_layout.setSpacing(12)

        title_label = QLabel("Song Title")
        title_label.setObjectName("fieldLabel")
        self._title_combo = _make_searchable_combo(
            self._titles, "Type to search song title…"
        )
        answer_layout.addWidget(title_label)
        answer_layout.addWidget(self._title_combo)

        self._speaker_label = QLabel("Speaker / Character / Ensemble")
        self._speaker_label.setObjectName("fieldLabel")
        self._speaker_combo = _make_searchable_combo(
            self._speakers, "Type to search speaker…"
        )
        answer_layout.addWidget(self._speaker_label)
        answer_layout.addWidget(self._speaker_combo)

        self._next_line_label = QLabel("Following Line")
        self._next_line_label.setObjectName("fieldLabel")
        self._next_line_input = QLineEdit()
        self._next_line_input.setPlaceholderText("Type the line that comes immediately after…")
        self._next_line_input.returnPressed.connect(self._handle_primary_action)
        answer_layout.addWidget(self._next_line_label)
        answer_layout.addWidget(self._next_line_input)

        root.addWidget(answer_card)

        # Feedback panel (hidden until submitted)
        self._feedback_card = QFrame()
        self._feedback_card.setObjectName("feedbackCard")
        fb_layout = QVBoxLayout(self._feedback_card)
        fb_layout.setContentsMargins(22, 16, 22, 16)
        fb_layout.setSpacing(8)

        fb_header = QHBoxLayout()
        self._fb_outcome_label = QLabel()
        self._fb_outcome_label.setObjectName("feedbackTitle")
        fb_header.addWidget(self._fb_outcome_label)
        fb_header.addStretch(1)
        self._fb_points_label = QLabel()
        self._fb_points_label.setObjectName("badgeGold")
        fb_header.addWidget(self._fb_points_label)
        fb_layout.addLayout(fb_header)

        self._fb_details_label = QLabel()
        self._fb_details_label.setWordWrap(True)
        self._fb_details_label.setTextFormat(Qt.TextFormat.RichText)
        fb_layout.addWidget(self._fb_details_label)

        self._feedback_card.hide()
        root.addWidget(self._feedback_card)

        root.addStretch(1)

        # Action row
        actions = QHBoxLayout()
        actions.setSpacing(12)

        self._exclude_btn = QPushButton("Exclude line from future runs")
        self._exclude_btn.setObjectName("secondaryButton")
        self._exclude_btn.clicked.connect(self._handle_exclude)
        actions.addWidget(self._exclude_btn)

        actions.addStretch(1)

        self._primary_btn = QPushButton("Submit Answer")
        self._primary_btn.setObjectName("primaryButton")
        self._primary_btn.setMinimumWidth(170)
        self._primary_btn.clicked.connect(self._handle_primary_action)
        actions.addWidget(self._primary_btn)

        root.addLayout(actions)

    def start_session(self, session: QuizSession) -> None:
        """Bind a new `QuizSession` and display its first question."""
        self._session = session
        self._timer_label.setVisible(session.config.show_timer)
        self._show_current_question()

    def _show_current_question(self) -> None:
        if self._session is None:
            return
        question = self._session.start_question()
        if question is None:
            self._finish_session()
            return

        self._awaiting_next = False
        self._question_wall_start = time.monotonic()

        self._progress_label.setText(
            f"Question {question.index + 1} of {self._session.total_questions}"
        )
        self._score_label.setText(
            f"Score: {self._session.score} / {self._session.max_score_so_far}"
        )

        self._prompt_label.setText("\n".join(question.prompt.display_lines))

        if question.show_speaker:
            label = "Speaker" if len(question.shown_speakers) == 1 else "Speakers"
            self._speaker_hint_badge.setText(
                f"{label}: {' / '.join(question.shown_speakers)}"
            )
            self._speaker_hint_badge.show()
        else:
            self._speaker_hint_badge.hide()

        self._ambig_badge.setVisible(question.prompt.is_ambiguous)

        self._reset_input_fields(question)
        self._feedback_card.hide()

        already_excluded = question.prompt.prompt_key in self._session.excluded_keys
        self._exclude_btn.setEnabled(not already_excluded)
        self._exclude_btn.setText(
            "Excluded from future runs"
            if already_excluded
            else "Exclude line from future runs"
        )

        self._primary_btn.setText("Submit Answer")
        if self._session.config.show_timer:
            self._update_timer_label()
            self._timer.start()
        else:
            self._timer.stop()

        self._title_combo.setFocus()

    def _reset_input_fields(self, question: Question) -> None:
        self._title_combo.setCurrentIndex(-1)
        self._title_combo.setEditText("")
        self._title_combo.setEnabled(True)

        self._speaker_label.setVisible(question.requires_speaker)
        self._speaker_combo.setVisible(question.requires_speaker)
        self._speaker_combo.setCurrentIndex(-1)
        self._speaker_combo.setEditText("")
        self._speaker_combo.setEnabled(True)

        self._next_line_label.setText(
            f"Following Line ({question.next_line_hint})"
            if question.next_line_hint
            else "Following Line"
        )
        self._next_line_label.setVisible(question.requires_next_line)
        self._next_line_input.setVisible(question.requires_next_line)
        self._next_line_input.clear()
        self._next_line_input.setEnabled(True)

    def _update_timer_label(self) -> None:
        if self._session is None:
            return
        current_q_elapsed = (
            max(0.0, time.monotonic() - self._question_wall_start)
            if not self._awaiting_next
            else 0.0
        )
        total = self._session.elapsed_seconds + current_q_elapsed
        self._timer_label.setText(f"Elapsed: {total:.1f}s")

    def _handle_primary_action(self) -> None:
        if self._session is None:
            return
        if self._awaiting_next:
            if self._session.is_complete:
                self._finish_session()
            else:
                self._show_current_question()
            return

        record = self._session.submit_answer(
            title=self._title_combo.currentText(),
            speaker=self._speaker_combo.currentText()
            if self._speaker_combo.isVisible()
            else None,
            next_line=self._next_line_input.text()
            if self._next_line_input.isVisible()
            else None,
        )
        self._timer.stop()
        self._awaiting_next = True
        self._show_feedback(record)

    def _show_feedback(self, record: AnswerRecord) -> None:
        self._title_combo.setEnabled(False)
        self._speaker_combo.setEnabled(False)
        self._next_line_input.setEnabled(False)

        assert self._session is not None
        self._score_label.setText(
            f"Score: {self._session.score} / {self._session.max_score_so_far}"
        )
        if self._session.config.show_timer:
            self._timer_label.setText(f"Elapsed: {self._session.elapsed_seconds:.1f}s")

        if record.points == record.max_points:
            outcome_text = "Correct!"
            outcome_id = "outcomeCorrect"
        elif record.points > 0:
            outcome_text = "Partial Credit"
            outcome_id = "outcomePartial"
        else:
            outcome_text = "Incorrect"
            outcome_id = "outcomeIncorrect"

        self._fb_outcome_label.setText(outcome_text)
        self._fb_outcome_label.setObjectName(outcome_id)
        self._fb_outcome_label.style().unpolish(self._fb_outcome_label)
        self._fb_outcome_label.style().polish(self._fb_outcome_label)
        self._fb_points_label.setText(f"+{record.points} / {record.max_points} pts")

        status_parts: list[str] = []
        title_mark = "✓" if record.title_correct else "✗"
        status_parts.append(f"<b>Song:</b> {title_mark}")
        if record.speaker_correct is not None:
            sp_mark = "✓" if record.speaker_correct else "✗"
            status_parts.append(f"<b>Speaker:</b> {sp_mark}")
        if record.next_line_result is not None:
            nl = record.next_line_result
            if nl.outcome is GradeOutcome.CORRECT:
                nl_tag = f"Correct ({nl.similarity:.0f}%)"
            elif nl.outcome is GradeOutcome.CLOSE:
                nl_tag = f"Close match ({nl.similarity:.0f}%)"
            else:
                nl_tag = f"Incorrect ({nl.similarity:.0f}%)"
            status_parts.append(f"<b>Next line:</b> {nl_tag}")

        sections: list[str] = [" &nbsp;•&nbsp; ".join(status_parts)]

        if (
            record.next_line_result is not None
            and record.next_line_result.points > 0
            and record.next_line_result.matched_line not in record.canonical_next_lines
        ):
            sections.append(
                f"<i>Accepted alternate: "
                f"{html.escape(record.next_line_result.matched_line)}</i>"
            )

        max_shown = 5
        solutions = record.solutions
        if solutions:
            blocks: list[str] = []
            for sol in solutions[:max_shown]:
                block_lines = [
                    f"<b>Speaker:</b> {html.escape(sol.speaker)}",
                    f"<b>Song:</b> {html.escape(sol.title)}",
                ]
                if sol.next_line is not None:
                    block_lines.append(
                        f"<b>Next line:</b> {html.escape(sol.next_line)}"
                    )
                blocks.append("<br>".join(block_lines))
            or_divider = (
                "<br><span style='color:#7d8594; font-weight:700;'>OR</span><br>"
            )
            grouped_html = or_divider.join(blocks)
            if len(solutions) > max_shown:
                remaining = len(solutions) - max_shown
                grouped_html += (
                    f"<br><i>…and {remaining} more matching occurrence(s).</i>"
                )
            sections.append(grouped_html)
        else:
            fallback_lines = [
                f"<b>Speaker:</b> {html.escape(' / '.join(record.canonical_speakers))}",
                f"<b>Song:</b> {html.escape(' / '.join(record.canonical_titles))}",
            ]
            if record.canonical_next_lines:
                fallback_lines.append(
                    f"<b>Next line:</b> "
                    f"{html.escape(' / '.join(record.canonical_next_lines))}"
                )
            sections.append("<br>".join(fallback_lines))

        self._fb_details_label.setText("<br><br>".join(sections))
        self._feedback_card.show()

        self._primary_btn.setText(
            "View Summary" if self._session.is_complete else "Next Question"
        )
        self._primary_btn.setFocus()

    def _handle_exclude(self) -> None:
        if self._session is None:
            return
        if self._awaiting_next:
            self._session.exclude_last_answered_prompt()
        elif not self._session.is_complete:
            self._session.exclude_current_prompt()
        else:
            return

        self._exclude_btn.setEnabled(False)
        self._exclude_btn.setText("Excluded from future runs")
        self.exclusions_changed.emit(len(self._session.excluded_keys))

    def _handle_quit(self) -> None:
        self._timer.stop()
        self.quit_requested.emit()

    def _finish_session(self) -> None:
        self._timer.stop()
        if self._session is None:
            return
        self.session_finished.emit(self._session.build_summary())

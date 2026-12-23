"""Session summary review and persistent leaderboard screen."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from hamilton_quiz.leaderboard import LeaderboardEntry, filter_entries
from hamilton_quiz.quiz_engine import QuizSummary


class LeaderboardView(QWidget):
    """Displays optional end-of-game breakdown plus a filterable leaderboard table."""

    settings_requested = Signal()
    play_again_requested = Signal()
    delete_entry_requested = Signal(object)
    clear_leaderboard_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entries: list[LeaderboardEntry] = []
        self._displayed_entries: list[LeaderboardEntry] = []
        self._current_summary: QuizSummary | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 24, 36, 28)
        root.setSpacing(16)

        title = QLabel("Summary & Leaderboard")
        title.setObjectName("appTitle")
        root.addWidget(title)

        # Session summary card (hidden when browsing leaderboard directly)
        self._summary_card = QFrame()
        self._summary_card.setObjectName("promptCard")
        sum_layout = QVBoxLayout(self._summary_card)
        sum_layout.setContentsMargins(20, 16, 20, 16)
        sum_layout.setSpacing(10)

        self._summary_headline = QLabel()
        self._summary_headline.setObjectName("feedbackTitle")
        sum_layout.addWidget(self._summary_headline)

        self._summary_meta = QLabel()
        self._summary_meta.setObjectName("mutedLabel")
        sum_layout.addWidget(self._summary_meta)

        self._review_table = QTableWidget(0, 6)
        self._review_table.setHorizontalHeaderLabels(
            ["#", "Prompt", "Your Answer", "Canonical", "Pts", "Time"]
        )
        self._review_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._review_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self._review_table.verticalHeader().setVisible(False)
        review_header = self._review_table.horizontalHeader()
        review_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        review_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        review_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        review_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        review_header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        review_header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self._review_table.setMaximumHeight(210)
        sum_layout.addWidget(self._review_table)

        self._summary_card.hide()
        root.addWidget(self._summary_card)

        # Leaderboard controls
        lb_header = QHBoxLayout()
        lb_title = QLabel("Saved Runs")
        lb_title.setObjectName("fieldLabel")
        lb_header.addWidget(lb_title)
        lb_header.addStretch(1)

        lb_header.addWidget(QLabel("Mode:"))
        self._mode_filter = QComboBox()
        self._mode_filter.addItem("All modes", None)
        self._mode_filter.addItem("strict", "strict")
        self._mode_filter.addItem("fuzzy_assisted", "fuzzy_assisted")
        self._mode_filter.currentIndexChanged.connect(self._refresh_table)
        lb_header.addWidget(self._mode_filter)

        lb_header.addWidget(QLabel("Difficulty:"))
        self._diff_filter = QComboBox()
        self._diff_filter.addItem("All tiers", None)
        for tier in ("easy", "normal", "medium", "hard"):
            self._diff_filter.addItem(tier, tier)
        self._diff_filter.currentIndexChanged.connect(self._refresh_table)
        lb_header.addWidget(self._diff_filter)
        root.addLayout(lb_header)

        self._lb_table = QTableWidget(0, 9)
        self._lb_table.setHorizontalHeaderLabels(
            [
                "Rank",
                "Timestamp (UTC)",
                "Score",
                "Accuracy",
                "Difficulty",
                "Qs",
                "Time",
                "Ambiguous",
                "Mode",
            ]
        )
        self._lb_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._lb_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._lb_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._lb_table.verticalHeader().setVisible(False)
        self._lb_table.itemSelectionChanged.connect(self._update_action_buttons)
        lb_hdr = self._lb_table.horizontalHeader()
        lb_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        lb_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col in range(2, 9):
            lb_hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self._lb_table, 1)

        # Footer buttons
        footer = QHBoxLayout()
        settings_btn = QPushButton("Back to Settings")
        settings_btn.setObjectName("secondaryButton")
        settings_btn.clicked.connect(self.settings_requested.emit)
        footer.addWidget(settings_btn)

        self._delete_btn = QPushButton("Delete Selected")
        self._delete_btn.setObjectName("dangerButton")
        self._delete_btn.setEnabled(False)
        self._delete_btn.clicked.connect(self._confirm_delete_selected)
        footer.addWidget(self._delete_btn)

        self._clear_btn = QPushButton("Clear Leaderboard")
        self._clear_btn.setObjectName("dangerButton")
        self._clear_btn.setEnabled(False)
        self._clear_btn.clicked.connect(self._confirm_clear_leaderboard)
        footer.addWidget(self._clear_btn)

        footer.addStretch(1)

        self._play_again_btn = QPushButton("Play Again")
        self._play_again_btn.setObjectName("primaryButton")
        self._play_again_btn.clicked.connect(self.play_again_requested.emit)
        footer.addWidget(self._play_again_btn)
        root.addLayout(footer)

    def show_leaderboard(
        self,
        entries: Sequence[LeaderboardEntry],
        *,
        summary: QuizSummary | None = None,
    ) -> None:
        """Populate leaderboard rows and optionally show the finished session breakdown."""
        self._entries = list(entries)
        self._current_summary = summary
        if summary is None:
            self._summary_card.hide()
            self._play_again_btn.hide()
        else:
            self._summary_card.show()
            self._play_again_btn.show()
            self._populate_summary(summary)
        self._refresh_table()

    def update_entries(self, entries: Sequence[LeaderboardEntry]) -> None:
        """Replace leaderboard entries while keeping the current summary state."""
        self._entries = list(entries)
        self._refresh_table()

    def _populate_summary(self, summary: QuizSummary) -> None:
        self._summary_headline.setText(
            f"Final Score: {summary.score} / {summary.max_score} ({summary.accuracy:.1f}%)"
        )
        ambig_label = "included" if summary.include_ambiguous else "excluded"
        self._summary_meta.setText(
            f"Difficulty: {summary.difficulty.value}  •  "
            f"Questions: {summary.question_count}  •  "
            f"Time: {summary.elapsed_seconds:.1f}s  •  "
            f"Ambiguous: {ambig_label}  •  "
            f"Mode: {summary.grading_mode}"
        )

        self._review_table.setRowCount(len(summary.answers))
        for row_idx, rec in enumerate(summary.answers):
            prompt_text = " / ".join(rec.question.prompt.display_lines)

            submitted_parts = [rec.submitted_title or "(blank)"]
            if rec.submitted_speaker is not None:
                submitted_parts.append(rec.submitted_speaker or "(blank)")
            if rec.submitted_next_line is not None:
                submitted_parts.append(rec.submitted_next_line or "(blank)")

            canonical_parts = [" / ".join(rec.canonical_titles)]
            if rec.speaker_correct is not None:
                canonical_parts.append(" / ".join(rec.canonical_speakers))
            if rec.next_line_result is not None:
                canonical_parts.append(" / ".join(rec.canonical_next_lines))

            values = [
                str(row_idx + 1),
                prompt_text,
                " | ".join(submitted_parts),
                " | ".join(canonical_parts),
                f"{rec.points}/{rec.max_points}",
                f"{rec.elapsed_seconds:.1f}s",
            ]
            for col_idx, val in enumerate(values):
                item = QTableWidgetItem(val)
                item.setToolTip(val)
                if col_idx in (0, 4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._review_table.setItem(row_idx, col_idx, item)

    def _refresh_table(self) -> None:
        filtered = filter_entries(
            self._entries,
            grading_mode=self._mode_filter.currentData(),
            difficulty=self._diff_filter.currentData(),
        )
        self._displayed_entries = filtered
        self._lb_table.clearSelection()
        self._lb_table.setRowCount(len(filtered))
        for row_idx, entry in enumerate(filtered):
            values = [
                str(row_idx + 1),
                entry.timestamp,
                f"{entry.score} / {entry.max_score}",
                f"{entry.accuracy:.1f}%",
                entry.difficulty,
                str(entry.question_count),
                f"{entry.elapsed_seconds:.1f}s",
                "Yes" if entry.include_ambiguous else "No",
                entry.grading_mode,
            ]
            for col_idx, val in enumerate(values):
                item = QTableWidgetItem(val)
                if col_idx != 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._lb_table.setItem(row_idx, col_idx, item)
        self._update_action_buttons()

    def _selected_entry(self) -> LeaderboardEntry | None:
        selected = self._lb_table.selectedItems()
        if not selected:
            return None
        row = selected[0].row()
        if 0 <= row < len(self._displayed_entries):
            return self._displayed_entries[row]
        return None

    def _update_action_buttons(self) -> None:
        self._delete_btn.setEnabled(self._selected_entry() is not None)
        self._clear_btn.setEnabled(len(self._entries) > 0)

    def _confirm_delete_selected(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        reply = QMessageBox.question(
            self,
            "Delete Entry",
            (
                "Are you sure you want to delete this entry?\n\n"
                f"{entry.timestamp} — {entry.score}/{entry.max_score} "
                f"({entry.difficulty}, {entry.grading_mode})"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.delete_entry_requested.emit(entry)

    def _confirm_clear_leaderboard(self) -> None:
        count = len(self._entries)
        if count == 0:
            return
        noun = "entry" if count == 1 else "entries"
        reply = QMessageBox.question(
            self,
            "Clear Leaderboard",
            f"Are you sure you want to delete all {count} leaderboard {noun}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.clear_leaderboard_requested.emit()

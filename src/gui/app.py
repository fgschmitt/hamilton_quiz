"""Main PySide6 window and entry point for the Hamilton Lyrics Quiz."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gui.leaderboard_view import LeaderboardView
from gui.quiz_view import QuizView
from gui.settings_view import SettingsView
from hamilton_quiz.ambiguity import build_ambiguity_index
from hamilton_quiz.leaderboard import (
    LeaderboardEntry,
    clear_leaderboard,
    delete_leaderboard_entry,
    load_leaderboard,
    save_leaderboard_entry,
)
from hamilton_quiz.loader import (
    get_titles_in_order,
    load_excluded_lines,
    load_lyrics,
    sort_speakers_for_display,
)
from hamilton_quiz.quiz_engine import QuizConfig, QuizSession, QuizSummary

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_CSV_PATH = PROJECT_ROOT / "data" / "hamilton_lyrics.csv"
LOCAL_DATA_DIR = PROJECT_ROOT / "local_data"
LEADERBOARD_PATH = LOCAL_DATA_DIR / "leaderboard.json"
EXCLUDED_LINES_PATH = LOCAL_DATA_DIR / "excluded_lines.json"

_LIGHT_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #f7f4ee;
    color: #1f2430;
    font-family: "DejaVu Sans", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel, QCheckBox {
    background-color: transparent;
}
#topBar {
    background-color: #f7f4ee;
    border-bottom: 1px solid #e3dccd;
}
#appTitle {
    font-size: 26px;
    font-weight: 700;
    color: #1b2a4a;
}
#appSubtitle {
    font-size: 13px;
    color: #525b6c;
    margin-bottom: 4px;
}
#card, #feedbackCard {
    background-color: #ffffff;
    border: 1px solid #dfd8ca;
    border-radius: 10px;
}
#promptCard {
    background-color: #1b2a4a;
    border: 1px solid #16233e;
    border-radius: 10px;
}
#promptText {
    background-color: transparent;
    color: #fdfaf3;
    font-family: "DejaVu Serif", "Georgia", serif;
    font-size: 21px;
    font-weight: 600;
}
#fieldLabel {
    font-weight: 600;
    color: #1b2a4a;
}
#mutedLabel {
    color: #5c6577;
    font-size: 12px;
}
#badgeNeutral {
    background-color: #ece6d9;
    color: #1f2430;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 600;
    font-size: 12px;
}
#badgeGold {
    background-color: #c8963e;
    color: #1b2a4a;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 700;
    font-size: 12px;
}
#feedbackTitle {
    background-color: transparent;
    font-size: 18px;
    font-weight: 700;
    color: #1b2a4a;
}
#outcomeCorrect {
    background-color: transparent;
    font-size: 18px;
    font-weight: 700;
    color: #2e7d32;
}
#outcomePartial {
    background-color: transparent;
    font-size: 18px;
    font-weight: 700;
    color: #b26a00;
}
#outcomeIncorrect {
    background-color: transparent;
    font-size: 18px;
    font-weight: 700;
    color: #b71c1c;
}
#promptCard #feedbackTitle {
    background-color: transparent;
    color: #fdfaf3;
}
#promptCard #mutedLabel {
    background-color: transparent;
    color: #d6cbb5;
}
QPushButton#themeToggleButton {
    background-color: #ece6d9;
    color: #1b2a4a;
    border: 1px solid #c9c0ad;
    border-radius: 16px;
    font-size: 16px;
    padding: 2px 10px;
    min-width: 38px;
    min-height: 28px;
}
QPushButton#themeToggleButton:hover {
    background-color: #e0d7c3;
}
QPushButton#primaryButton {
    background-color: #1b2a4a;
    color: #fdfaf3;
    border: none;
    border-radius: 8px;
    padding: 10px 18px;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background-color: #273c68;
}
QPushButton#primaryButton:disabled {
    background-color: #9ba3b2;
}
QPushButton#secondaryButton, QPushButton#presetButton {
    background-color: #ffffff;
    color: #1b2a4a;
    border: 1px solid #c9c0ad;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton#secondaryButton:hover, QPushButton#presetButton:hover {
    background-color: #efe9dc;
}
QPushButton#secondaryButton:disabled {
    color: #8a92a1;
    border-color: #ded7c8;
}
QPushButton#dangerButton {
    background-color: #ffffff;
    color: #a62b2b;
    border: 1px solid #dfb4b4;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton#dangerButton:hover {
    background-color: #fbecec;
}
QPushButton#dangerButton:disabled {
    color: #b4a3a3;
    border-color: #e4d9d9;
}
QComboBox, QLineEdit, QSpinBox {
    background-color: #ffffff;
    color: #1f2430;
    border: 1px solid #c9c0ad;
    border-radius: 6px;
    padding: 7px 10px;
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #1f2430;
    selection-background-color: #1b2a4a;
    selection-color: #fdfaf3;
}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {
    border-color: #c8963e;
}
QTableWidget {
    background-color: #ffffff;
    color: #1f2430;
    border: 1px solid #dfd8ca;
    border-radius: 6px;
    gridline-color: #ebe5d8;
    selection-background-color: #dfe6f2;
    selection-color: #1b2a4a;
}
QHeaderView::section {
    background-color: #ece6d9;
    color: #1b2a4a;
    font-weight: 700;
    padding: 5px;
    border: none;
    border-bottom: 1px solid #d5ccb8;
}
QMessageBox {
    background-color: #f7f4ee;
}
"""

_DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #101828;
    color: #f2ede2;
    font-family: "DejaVu Sans", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel, QCheckBox {
    background-color: transparent;
}
#topBar {
    background-color: #101828;
    border-bottom: 1px solid #24334f;
}
#appTitle {
    font-size: 26px;
    font-weight: 700;
    color: #f2ede2;
}
#appSubtitle {
    font-size: 13px;
    color: #a8b2c5;
    margin-bottom: 4px;
}
#card, #feedbackCard {
    background-color: #19243b;
    border: 1px solid #2b3b5c;
    border-radius: 10px;
}
#promptCard {
    background-color: #223254;
    border: 1px solid #354a73;
    border-radius: 10px;
}
#promptText {
    background-color: transparent;
    color: #fdfaf3;
    font-family: "DejaVu Serif", "Georgia", serif;
    font-size: 21px;
    font-weight: 600;
}
#fieldLabel {
    font-weight: 600;
    color: #e6dfd0;
}
#mutedLabel {
    color: #a8b2c5;
    font-size: 12px;
}
#badgeNeutral {
    background-color: #24334f;
    color: #f2ede2;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 600;
    font-size: 12px;
}
#badgeGold {
    background-color: #d9a94e;
    color: #101828;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 700;
    font-size: 12px;
}
#feedbackTitle {
    background-color: transparent;
    font-size: 18px;
    font-weight: 700;
    color: #f2ede2;
}
#outcomeCorrect {
    background-color: transparent;
    font-size: 18px;
    font-weight: 700;
    color: #66bb6a;
}
#outcomePartial {
    background-color: transparent;
    font-size: 18px;
    font-weight: 700;
    color: #ffb74d;
}
#outcomeIncorrect {
    background-color: transparent;
    font-size: 18px;
    font-weight: 700;
    color: #ef6c6c;
}
#promptCard #feedbackTitle {
    background-color: transparent;
    color: #fdfaf3;
}
#promptCard #mutedLabel {
    background-color: transparent;
    color: #d2c6ad;
}
QPushButton#themeToggleButton {
    background-color: #1e2c47;
    color: #f2ede2;
    border: 1px solid #354a73;
    border-radius: 16px;
    font-size: 16px;
    padding: 2px 10px;
    min-width: 38px;
    min-height: 28px;
}
QPushButton#themeToggleButton:hover {
    background-color: #2a3d61;
}
QPushButton#primaryButton {
    background-color: #d9a94e;
    color: #101828;
    border: none;
    border-radius: 8px;
    padding: 10px 18px;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background-color: #e4ba67;
}
QPushButton#primaryButton:disabled {
    background-color: #556178;
    color: #a8b2c5;
}
QPushButton#secondaryButton, QPushButton#presetButton {
    background-color: #1e2c47;
    color: #f2ede2;
    border: 1px solid #354a73;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton#secondaryButton:hover, QPushButton#presetButton:hover {
    background-color: #2a3d61;
}
QPushButton#secondaryButton:disabled {
    color: #6b768c;
    border-color: #25334e;
}
QPushButton#dangerButton {
    background-color: #2c1e26;
    color: #f29494;
    border: 1px solid #6b3b42;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton#dangerButton:hover {
    background-color: #3d252f;
}
QPushButton#dangerButton:disabled {
    color: #7c6267;
    border-color: #3a2d33;
}
QComboBox, QLineEdit, QSpinBox {
    background-color: #141e33;
    color: #f2ede2;
    border: 1px solid #354a73;
    border-radius: 6px;
    padding: 7px 10px;
}
QComboBox QAbstractItemView {
    background-color: #19243b;
    color: #f2ede2;
    selection-background-color: #d9a94e;
    selection-color: #101828;
}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {
    border-color: #d9a94e;
}
QTableWidget {
    background-color: #141e33;
    color: #f2ede2;
    border: 1px solid #2b3b5c;
    border-radius: 6px;
    gridline-color: #24334f;
    selection-background-color: #2c416b;
    selection-color: #fdfaf3;
}
QHeaderView::section {
    background-color: #223254;
    color: #f2ede2;
    font-weight: 700;
    padding: 5px;
    border: none;
    border-bottom: 1px solid #354a73;
}
QMessageBox {
    background-color: #19243b;
}
"""

_APP_STYLESHEET = _LIGHT_STYLESHEET


class MainWindow(QMainWindow):
    """Top-level stacked window coordinating Settings, Quiz, and Leaderboard views."""

    def __init__(
        self,
        *,
        csv_path: Path = DATA_CSV_PATH,
        leaderboard_path: Path = LEADERBOARD_PATH,
        excluded_lines_path: Path = EXCLUDED_LINES_PATH,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Hamilton Lyrics Quiz")
        self.resize(920, 720)

        self._leaderboard_path = leaderboard_path
        self._excluded_lines_path = excluded_lines_path
        self._last_config: QuizConfig | None = None
        self._dark_mode = False

        self._tracks = load_lyrics(csv_path)
        self._index = build_ambiguity_index(self._tracks, max_span=3)
        titles = get_titles_in_order(self._tracks)
        speakers = sort_speakers_for_display(self._tracks)

        container = QWidget()
        outer_layout = QVBoxLayout(container)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        # Persistent top bar with theme toggle visible on every screen
        top_bar = QWidget()
        top_bar.setObjectName("topBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(20, 8, 20, 8)
        top_layout.addStretch(1)

        self._theme_btn = QPushButton()
        self._theme_btn.setObjectName("themeToggleButton")
        self._theme_btn.clicked.connect(self._toggle_theme)
        top_layout.addWidget(self._theme_btn)
        outer_layout.addWidget(top_bar)

        self._stack = QStackedWidget()
        outer_layout.addWidget(self._stack, 1)
        self.setCentralWidget(container)

        self._settings_view = SettingsView(excluded_lines_path=excluded_lines_path)
        self._quiz_view = QuizView(titles=titles, speakers=speakers)
        self._leaderboard_view = LeaderboardView()

        self._stack.addWidget(self._settings_view)
        self._stack.addWidget(self._quiz_view)
        self._stack.addWidget(self._leaderboard_view)

        self._settings_view.start_requested.connect(self._start_quiz)
        self._settings_view.leaderboard_requested.connect(self._open_leaderboard)
        self._quiz_view.session_finished.connect(self._handle_session_finished)
        self._quiz_view.quit_requested.connect(self._show_settings)
        self._quiz_view.exclusions_changed.connect(
            self._settings_view.set_excluded_count
        )
        self._leaderboard_view.settings_requested.connect(self._show_settings)
        self._leaderboard_view.play_again_requested.connect(self._play_again)
        self._leaderboard_view.delete_entry_requested.connect(
            self._handle_delete_leaderboard_entry
        )
        self._leaderboard_view.clear_leaderboard_requested.connect(
            self._handle_clear_leaderboard
        )

        self._apply_theme()
        self._settings_view.set_excluded_count(
            len(load_excluded_lines(excluded_lines_path))
        )
        self._show_settings()

    def _toggle_theme(self) -> None:
        self._dark_mode = not self._dark_mode
        self._apply_theme()

    def _apply_theme(self) -> None:
        stylesheet = _DARK_STYLESHEET if self._dark_mode else _LIGHT_STYLESHEET
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(stylesheet)
        else:
            self.setStyleSheet(stylesheet)
        if self._dark_mode:
            self._theme_btn.setText("☀")
            self._theme_btn.setToolTip("Switch to light mode")
        else:
            self._theme_btn.setText("☾")
            self._theme_btn.setToolTip("Switch to dark mode")

    def _show_settings(self) -> None:
        self._settings_view.set_excluded_count(
            len(load_excluded_lines(self._excluded_lines_path))
        )
        self._stack.setCurrentWidget(self._settings_view)

    def _start_quiz(self, config: QuizConfig) -> None:
        try:
            session = QuizSession.from_tracks(
                self._tracks,
                config,
                index=self._index,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot Start Quiz", str(exc))
            return

        self._last_config = config
        self._quiz_view.start_session(session)
        self._stack.setCurrentWidget(self._quiz_view)

    def _handle_session_finished(self, summary: QuizSummary) -> None:
        entries = save_leaderboard_entry(
            self._leaderboard_path,
            summary.to_leaderboard_entry(),
        )
        self._leaderboard_view.show_leaderboard(entries, summary=summary)
        self._stack.setCurrentWidget(self._leaderboard_view)

    def _handle_delete_leaderboard_entry(self, entry: LeaderboardEntry) -> None:
        entries = delete_leaderboard_entry(self._leaderboard_path, entry)
        self._leaderboard_view.update_entries(entries)

    def _handle_clear_leaderboard(self) -> None:
        entries = clear_leaderboard(self._leaderboard_path)
        self._leaderboard_view.update_entries(entries)

    def _open_leaderboard(self) -> None:
        entries = load_leaderboard(self._leaderboard_path)
        self._leaderboard_view.show_leaderboard(entries, summary=None)
        self._stack.setCurrentWidget(self._leaderboard_view)

    def _play_again(self) -> None:
        config = self._last_config or self._settings_view.current_config()
        self._start_quiz(config)


def main() -> int:
    """Launch the PySide6 Hamilton Lyrics Quiz application."""
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

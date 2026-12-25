"""Main application window: filters and grouping above the timeline grid."""

from __future__ import annotations

import csv
from pathlib import Path

import polars as pl
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from omoikane.core.data_loader import load_csv
from omoikane.core.schema_mapping import ToolType, get_date_columns
from omoikane.models.timeline_model import TimelineModel, friendly_column_name
from omoikane.ui.column_header import GroupBox
from omoikane.ui.filter_bar import FilterBar
from omoikane.ui.shortcuts import install_clear_filters_shortcut
from omoikane.ui.timeline_view import TimelineView

_TOOL_LABELS = {ToolType.MFTECMD: "MFTECmd", ToolType.UNKNOWN: "Generic CSV"}


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Omoikane - Timeline Explorer")

        self.tree_view = TimelineView()

        self.filter_bar = FilterBar()
        self.filter_bar.filtersChanged.connect(self._on_filters_changed)

        self.group_box = GroupBox()
        self.group_box.groupingRequested.connect(self._on_grouping_requested)
        self.group_box.groupingLevelRemoved.connect(self._on_grouping_level_removed)
        self.group_box.groupingCleared.connect(lambda: self._apply_grouping([]))

        self.workspace = QWidget()
        workspace_layout = QVBoxLayout(self.workspace)
        workspace_layout.setContentsMargins(12, 8, 12, 4)
        workspace_layout.setSpacing(10)
        workspace_layout.addWidget(self.filter_bar)
        workspace_layout.addWidget(self.group_box)
        workspace_layout.addWidget(self.tree_view, stretch=1)

        open_action = QAction("&Open CSV...", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self._prompt_open_csv)

        self.empty_state = self._build_empty_state()
        self.view_stack = QStackedWidget()
        self.view_stack.addWidget(self.empty_state)
        self.view_stack.addWidget(self.workspace)
        self.setCentralWidget(self.view_stack)

        self.menuBar().addMenu("&File").addAction(open_action)
        self.menuBar().addMenu("&Edit").addAction(install_clear_filters_shortcut(self.tree_view, self.filter_bar))

        self.statusBar().showMessage("No file loaded")

    def _build_empty_state(self) -> QWidget:
        title = QLabel("Open a timeline")
        title.setObjectName("emptyTitle")
        hint = QLabel("Load a CSV exported by MFTECmd, or any other CSV file.")
        hint.setObjectName("emptyHint")
        button = QPushButton("Open CSV...")
        button.setObjectName("primary")
        button.clicked.connect(self._prompt_open_csv)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)
        layout.addStretch(2)
        layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(hint, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(8)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(3)
        return page

    def _model(self) -> TimelineModel | None:
        return self.tree_view.model()

    def _prompt_open_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open CSV", "", "CSV Files (*.csv)")
        if not path:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.load_csv(path)
        except (OSError, UnicodeDecodeError, csv.Error, pl.exceptions.PolarsError) as exc:
            QApplication.restoreOverrideCursor()
            reason = (str(exc).splitlines() or [type(exc).__name__])[0]
            QMessageBox.critical(self, "Could not open CSV", f"{Path(path).name} could not be loaded.\n\n{reason}")
        else:
            QApplication.restoreOverrideCursor()

    def load_csv(self, path: str) -> None:
        timeline = load_csv(path)
        model = TimelineModel(timeline, parent=self)
        model.modelReset.connect(self._update_status)
        self.tree_view.show_timeline(model)
        self.filter_bar.reset()
        # Without a known schema, any column might hold dates.
        self.filter_bar.set_columns(timeline.columns, get_date_columns(timeline.tool_type) or timeline.columns)
        self.group_box.set_grouped_columns([])
        self.view_stack.setCurrentWidget(self.workspace)
        self._update_status()

    def _on_filters_changed(self, filters) -> None:
        # Triggers modelReset, which refreshes the status bar.
        self._model().set_filters(filters)

    def _on_grouping_requested(self, column: str) -> None:
        model = self._model()
        # Grouped columns leave the grid, so the last one has to stay.
        if column not in model.group_columns and model.columnCount() > 1:
            self._apply_grouping([*model.group_columns, column])

    def _on_grouping_level_removed(self, column: str) -> None:
        self._apply_grouping([c for c in self._model().group_columns if c != column])

    def _apply_grouping(self, columns: list[str]) -> None:
        # Triggers modelReset, which refreshes the status bar.
        self.tree_view.set_grouping(columns)
        self.group_box.set_grouped_columns(columns)

    def _update_status(self) -> None:
        model = self._model()
        timeline = model.timeline_data
        if model.is_grouped:
            friendly_columns = " → ".join(friendly_column_name(c) for c in model.group_columns)
            count_label = f"{model.rowCount():,} groups by {friendly_columns}"
        else:
            count_label = f"{model.rowCount():,} of {timeline.row_count():,} rows"
        parts = (timeline.csv_path.name, _TOOL_LABELS[timeline.tool_type], count_label)
        self.statusBar().showMessage("   ·   ".join(parts))

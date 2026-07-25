"""Main application window: a flat QTreeView over a TimelineModel."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QFileDialog, QLabel, QMainWindow, QStackedWidget, QTreeView, QVBoxLayout, QWidget

from omoikane.core.data_loader import load_csv
from omoikane.models.timeline_model import TimelineModel, friendly_column_name
from omoikane.ui.column_header import DraggableHeaderView, GroupBox
from omoikane.ui.filter_bar import FilterBar
from omoikane.ui.shortcuts import install_clear_filters_shortcut


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Omoikane - Timeline Explorer")

        self.tree_view = QTreeView(self)
        self.tree_view.setRootIsDecorated(False)
        self.tree_view.setItemsExpandable(False)
        self.tree_view.setUniformRowHeights(True)
        self.tree_view.setAlternatingRowColors(True)
        self.tree_view.setHeader(DraggableHeaderView(parent=self.tree_view))

        self.filter_bar = FilterBar(self)
        self.filter_bar.filtersChanged.connect(self._on_filters_changed)

        self.group_box = GroupBox(self)
        self.group_box.groupingRequested.connect(self._on_grouping_requested)
        self.group_box.groupingLevelRemoved.connect(self._on_grouping_level_removed)
        self.group_box.groupingCleared.connect(self._on_grouping_cleared)

        self.empty_state_label = QLabel("No CSV loaded.\n\nUse File → Open CSV… (Ctrl+O) to get started.")
        self.empty_state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.view_stack = QStackedWidget(self)
        self.view_stack.addWidget(self.empty_state_label)
        self.view_stack.addWidget(self.tree_view)
        self.view_stack.setCurrentWidget(self.empty_state_label)

        central_widget = QWidget(self)
        layout = QVBoxLayout(central_widget)
        layout.addWidget(self.filter_bar)
        layout.addWidget(self.group_box)
        layout.addWidget(self.view_stack, stretch=1)
        self.setCentralWidget(central_widget)

        install_clear_filters_shortcut(self.tree_view, self.filter_bar)

        open_action = QAction("&Open CSV...", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self._prompt_open_csv)

        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(open_action)

        self.statusBar().showMessage("No file loaded")

    def _prompt_open_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open CSV", "", "CSV Files (*.csv)")
        if path:
            self.load_csv(path)

    def load_csv(self, path: str) -> None:
        timeline = load_csv(path)
        model = TimelineModel(timeline, parent=self)
        model.modelReset.connect(self._update_status)
        self.tree_view.setModel(model)
        self.filter_bar.reset()
        self.filter_bar.set_columns(timeline.columns)
        self.group_box.set_grouped_columns([])
        self.tree_view.setRootIsDecorated(False)
        self.tree_view.setItemsExpandable(False)
        self.view_stack.setCurrentWidget(self.tree_view)
        self._update_status()

    def _on_filters_changed(self, filters) -> None:
        model = self.tree_view.model()
        if isinstance(model, TimelineModel):
            # Triggers modelReset, which refreshes the status bar.
            model.set_filters(filters)

    def _on_grouping_requested(self, column: str) -> None:
        self._add_grouping_level(column)

    def _add_grouping_level(self, column: str) -> None:
        model = self.tree_view.model()
        if not isinstance(model, TimelineModel):
            return
        current = model.group_columns
        if column in current:
            return
        self._apply_grouping([*current, column])

    def _apply_grouping(self, columns: list[str]) -> None:
        model = self.tree_view.model()
        if not isinstance(model, TimelineModel):
            return
        # Triggers modelReset, which refreshes the status bar.
        model.set_grouping(columns)
        self.group_box.set_grouped_columns(columns)
        self.tree_view.setRootIsDecorated(True)
        self.tree_view.setItemsExpandable(True)

    def _on_grouping_level_removed(self, column: str) -> None:
        model = self.tree_view.model()
        if not isinstance(model, TimelineModel):
            return
        remaining = [c for c in model.group_columns if c != column]
        if remaining:
            self._apply_grouping(remaining)
        else:
            self._on_grouping_cleared()
            self.group_box.set_grouped_columns([])

    def _on_grouping_cleared(self) -> None:
        model = self.tree_view.model()
        if not isinstance(model, TimelineModel):
            return
        model.clear_grouping()
        self.tree_view.setRootIsDecorated(False)
        self.tree_view.setItemsExpandable(False)

    def _update_status(self) -> None:
        model = self.tree_view.model()
        if not isinstance(model, TimelineModel):
            return
        timeline = model.timeline_data
        if model.is_grouped:
            friendly_columns = " → ".join(friendly_column_name(c) for c in model.group_columns)
            count_label = f"{model.rowCount()} groups (grouped by {friendly_columns})"
        else:
            count_label = f"{model.rowCount()} / {timeline.row_count()} rows"
        self.statusBar().showMessage(f"{timeline.tool_type.value} - {count_label} - {timeline.csv_path.name}")

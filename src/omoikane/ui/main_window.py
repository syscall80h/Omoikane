"""Main application window: filters and grouping above the timeline grid."""

from __future__ import annotations

import csv
from pathlib import Path

import polars as pl
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from omoikane.core.csv_export import export_csv
from omoikane.core.data_loader import CACHE_MAX_AGE_DAYS, cache_size, clear_cache, load_csv
from omoikane.core.filters import FilterSet
from omoikane.core.schema_mapping import ToolType, get_date_columns
from omoikane.models.timeline_model import TimelineModel, friendly_column_name
from omoikane.ui.background import run_in_background
from omoikane.ui.cell_dialog import CellDialog
from omoikane.ui.column_header import GroupBox
from omoikane.ui.filter_bar import FilterBar
from omoikane.ui.settings import settings
from omoikane.ui.shortcuts import install_clear_filters_shortcut
from omoikane.ui.theme import APPEARANCES, PALETTES, set_theme, theme_choice
from omoikane.ui.timeline_view import TimelineView
from omoikane.ui.value_popup import ValuePopup

_TOOL_LABELS = {
    ToolType.MFTECMD: "MFTECmd $MFT",
    ToolType.MFTECMD_J: "MFTECmd $J",
    ToolType.EVTXECMD: "EvtxECmd",
    ToolType.PECMD: "PECmd",
    ToolType.PECMD_TIMELINE: "PECmd timeline",
    ToolType.PLASO: "Super timeline",
    ToolType.UNKNOWN: "Generic CSV",
}


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Omoikane - Timeline Explorer")

        self.grid = TimelineView()
        self.grid.sortRequested.connect(self._on_sort_requested)
        self.grid.filterRequested.connect(self._on_values_requested)
        self.grid.cellOpened.connect(self._on_cell_opened)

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
        workspace_layout.addWidget(self.grid, stretch=1)

        open_action = QAction("&Open CSV...", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self._prompt_open_csv)

        self.empty_state = self._build_empty_state()
        self.view_stack = QStackedWidget()
        self.view_stack.addWidget(self.empty_state)
        self.view_stack.addWidget(self.workspace)
        self.setCentralWidget(self.view_stack)

        self.export_action = QAction("&Export Rows to CSV...", self)
        self.export_action.setShortcut(QKeySequence.StandardKey.Save)
        self.export_action.triggered.connect(self._prompt_export_csv)

        delete_cache_action = QAction("&Delete Cached Copies...", self)
        delete_cache_action.triggered.connect(self._prompt_delete_cache)

        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(open_action)
        file_menu.addAction(self.export_action)
        file_menu.addSeparator()
        file_menu.addAction(delete_cache_action)
        copy_headers_action = QAction("Copy Cells with &Headers", self)
        copy_headers_action.setCheckable(True)
        copy_headers_action.setChecked(settings().value("copy/headers", True, type=bool))
        self.grid.copy_headers = copy_headers_action.isChecked()
        copy_headers_action.toggled.connect(self._set_copy_headers)

        edit_menu = self.menuBar().addMenu("&Edit")
        edit_menu.addAction(install_clear_filters_shortcut(self.grid, self.filter_bar))
        edit_menu.addAction(copy_headers_action)

        self._build_theme_menu()

        self._update_status()

    def _set_copy_headers(self, enabled: bool) -> None:
        self.grid.copy_headers = enabled
        settings().setValue("copy/headers", enabled)

    def _build_theme_menu(self) -> None:
        menu = self.menuBar().addMenu("&View").addMenu("&Theme")
        palette, appearance = theme_choice()
        palettes = {name: label for name, (label, _light, _dark) in PALETTES.items()}
        groups = []
        for labels, current in ((palettes, palette), (APPEARANCES, appearance)):
            if groups:
                menu.addSeparator()
            group = QActionGroup(self)
            for name, label in labels.items():
                action = group.addAction(label)
                action.setData(name)
                action.setCheckable(True)
                action.setChecked(name == current)
                menu.addAction(action)
            groups.append(group)
        for group in groups:
            group.triggered.connect(lambda _action: set_theme(*(g.checkedAction().data() for g in groups)))

    def _build_empty_state(self) -> QWidget:
        title = QLabel("Open a timeline")
        title.setObjectName("emptyTitle")
        hint = QLabel("Load a CSV exported by MFTECmd, EvtxECmd or PECmd, or any other CSV file.")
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
        return self.grid.timeline_model

    def _prompt_open_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open CSV", "", "CSV Files (*.csv *.tsv *.txt);;All Files (*)")
        if not path:
            return
        self.statusBar().showMessage(f"Opening {Path(path).name}...")
        try:
            self.load_csv(path)
        except (OSError, UnicodeDecodeError, csv.Error, pl.exceptions.PolarsError) as exc:
            self._update_status()
            reason = (str(exc).splitlines() or [type(exc).__name__])[0]
            QMessageBox.critical(self, "Could not open CSV", f"{Path(path).name} could not be loaded.\n\n{reason}\n\n{path}")

    def load_csv(self, path: str) -> None:
        timeline = run_in_background(lambda: load_csv(path))
        model = TimelineModel(timeline)
        self.grid.show_timeline(model)
        # After the grid's own connections: the status describes what it shows.
        model.modelReset.connect(self._update_status)
        self.filter_bar.reset()
        # Without a known schema, any column might hold dates.
        self.filter_bar.set_columns(timeline.columns, get_date_columns(timeline.tool_type) or timeline.columns)
        self.group_box.set_grouped_columns([])
        self.view_stack.setCurrentWidget(self.workspace)
        self._update_status()

    def _prompt_export_csv(self) -> None:
        model = self._model()
        suggested_name = f"{model.timeline_data.csv_path.stem}_export.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Export rows to CSV", suggested_name, "CSV Files (*.csv)")
        if not path:
            return
        self.statusBar().showMessage(f"Exporting to {Path(path).name}...")
        row_ids = model.displayed_row_ids()
        try:
            count = run_in_background(lambda: export_csv(model.timeline_data, row_ids, Path(path)))
        except (OSError, ValueError, pl.exceptions.PolarsError) as exc:
            self._update_status()
            QMessageBox.critical(self, "Could not export", f"{Path(path).name} was not written.\n\n{exc}")
        else:
            self.statusBar().showMessage(f"Exported {count:,} rows to {path}")

    def _close_timeline(self) -> None:
        self.grid.show_timeline(None)
        self.view_stack.setCurrentWidget(self.empty_state)
        self._update_status()

    def _prompt_delete_cache(self) -> None:
        answer = QMessageBox.question(
            self,
            "Delete cached copies",
            f"Omoikane keeps a copy of the files you open ({cache_size() / 1e6:,.0f} MB in total), "
            f"for {CACHE_MAX_AGE_DAYS} days after you last open them.\n\n"
            "Delete all copies now? This closes the current timeline, and any other Omoikane window "
            "will have to reopen its file. Your CSV files are not affected.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._close_timeline()
        failed = clear_cache()
        if failed:
            names = "\n".join(str(path) for path in failed)
            QMessageBox.warning(self, "Delete cached copies", f"These copies could not be deleted:\n\n{names}")

    def _on_filters_changed(self, filters: FilterSet) -> None:
        model = self._model()
        self.statusBar().showMessage("Filtering...")
        matches = run_in_background(lambda: model.find_matches(filters))
        # Triggers modelReset, which refreshes the status bar.
        model.apply_matches(filters, matches)

    def _on_values_requested(self, column: str, position: QPoint) -> None:
        model = self._model()
        self.statusBar().showMessage("Listing values...")
        values = run_in_background(lambda: model.column_values(column))
        self._update_status()
        self.value_popup = ValuePopup(values, model.selected_values(column), self)
        self.value_popup.applied.connect(lambda picked: self.filter_bar.set_value_filter(column, picked))
        self.value_popup.popup(position)

    def _on_cell_opened(self, column: str, value: str) -> None:
        self.cell_dialog = CellDialog(
            friendly_column_name(column), value, lambda: self.grid.clipboard_text(column, value), self
        )
        self.cell_dialog.show()

    def _on_sort_requested(self, column: str) -> None:
        """Cycle a column through ascending, descending, then file order."""
        model = self._model()
        current = model.sort_state
        is_sorted_by_it = current is not None and current.column == column
        if is_sorted_by_it and current.descending:
            sort = None
        else:
            self.statusBar().showMessage("Sorting...")
            sort = run_in_background(lambda: model.find_sort(column, descending=is_sorted_by_it))
        self.grid.set_sort(sort)
        self._update_status()

    def _on_grouping_requested(self, column: str) -> None:
        model = self._model()
        # Grouped columns leave the grid, so the last one has to stay.
        if column not in model.group_columns and model.columnCount() > 1:
            self._apply_grouping([*model.group_columns, column])

    def _on_grouping_level_removed(self, column: str) -> None:
        self._apply_grouping([c for c in self._model().group_columns if c != column])

    def _apply_grouping(self, columns: list[str]) -> None:
        # Triggers modelReset, which refreshes the status bar.
        self.grid.set_grouping(columns)
        self.group_box.set_grouped_columns(columns)

    def _update_status(self) -> None:
        model = self._model()
        self.export_action.setEnabled(model is not None)
        if model is None:
            self.statusBar().showMessage("No file loaded")
            return
        timeline = model.timeline_data
        if model.is_grouped:
            friendly_columns = " → ".join(friendly_column_name(c) for c in model.group_columns)
            count_label = f"{model.rowCount():,} groups by {friendly_columns}"
        else:
            count_label = f"{model.rowCount():,} of {timeline.row_count():,} rows"
        parts = [timeline.csv_path.name, _TOOL_LABELS[timeline.tool_type], count_label]
        if (sort := model.sort_state) is not None:
            direction = "descending" if sort.descending else "ascending"
            parts.append(f"sorted by {friendly_column_name(sort.column)}, {direction}")
        self.statusBar().showMessage("   ·   ".join(parts))

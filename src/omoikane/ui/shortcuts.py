"""Ctrl+E: clear all active filters while keeping the current selection.

Sequence: capture the selected row's _row_id in the filtered view -> clear
filters -> locate that _row_id in the now-unfiltered dataset -> scroll to
and reselect it.

While grouped, top-level rows are groups rather than records, so a flat
_row_id position can't be turned back into a valid tree index: filters are
still cleared, but reselection is skipped.
"""

from __future__ import annotations

from PySide6.QtGui import QAction, QKeySequence

from omoikane.core.filters import FilterSet
from omoikane.ui.filter_bar import FilterBar
from omoikane.ui.timeline_view import TimelineView


def install_clear_filters_shortcut(grid: TimelineView, filter_bar: FilterBar) -> QAction:
    action = QAction("Clear Filters (Keep Selection)", grid)
    action.setShortcut(QKeySequence("Ctrl+E"))
    action.triggered.connect(lambda: _clear_filters_keep_selection(grid, filter_bar))
    grid.addAction(action)
    return action


def _clear_filters_keep_selection(grid: TimelineView, filter_bar: FilterBar) -> None:
    model = grid.timeline_model
    if model is None:
        return

    row_id = None if model.is_grouped else grid.current_row_id()
    column = grid.currentIndex().column()

    model.set_filters(FilterSet())
    filter_bar.reset()

    if row_id is None:
        return

    new_index = grid.model().index(model.locate_row(row_id), column)
    grid.setCurrentIndex(new_index)
    grid.scrollTo(new_index)

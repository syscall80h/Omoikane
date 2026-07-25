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
from PySide6.QtWidgets import QTreeView

from omoikane.core.filters import FilterSet
from omoikane.models.timeline_model import ROW_ID_ROLE, TimelineModel
from omoikane.ui.filter_bar import FilterBar


def install_clear_filters_shortcut(tree_view: QTreeView, filter_bar: FilterBar) -> QAction:
    action = QAction("Clear Filters (Keep Selection)", tree_view)
    action.setShortcut(QKeySequence("Ctrl+E"))
    action.triggered.connect(lambda: _clear_filters_keep_selection(tree_view, filter_bar))
    tree_view.addAction(action)
    return action


def _clear_filters_keep_selection(tree_view: QTreeView, filter_bar: FilterBar) -> None:
    model = tree_view.model()
    if not isinstance(model, TimelineModel):
        return

    if model.is_grouped:
        model.set_filters(FilterSet())
        filter_bar.reset()
        return

    selection = tree_view.selectionModel()
    selected_index = selection.currentIndex() if selection is not None else None
    row_id = None
    if selected_index is not None and selected_index.isValid():
        row_id = model.data(selected_index, ROW_ID_ROLE)

    model.set_filters(FilterSet())
    filter_bar.reset()

    if row_id is None:
        return

    new_row = model.locate_row(row_id)
    if new_row is None:
        return

    column = selected_index.column() if selected_index.isValid() else 0
    new_index = model.index(new_row, column)
    tree_view.setCurrentIndex(new_index)
    tree_view.scrollTo(new_index)

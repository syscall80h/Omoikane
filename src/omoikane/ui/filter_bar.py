"""Filter bar: global search + regex toggle, and per-column filters.

Emits a fully-formed FilterSet on every change; callers (MainWindow) push
it to TimelineModel.set_filters(). Not a filter DSL builder: the four
operators exposed here are exactly the ones filters.py understands.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from omoikane.core.filters import ColumnFilter, FilterOperator, FilterSet


class FilterBar(QWidget):
    filtersChanged = Signal(object)  # emits a FilterSet

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._column_filters: list[ColumnFilter] = []

        self._global_edit = QLineEdit()
        self._global_edit.setPlaceholderText("Search all columns... (Enter to apply)")
        self._global_edit.returnPressed.connect(self._on_global_changed)

        self._global_regex_checkbox = QCheckBox("Regex")
        self._global_regex_checkbox.toggled.connect(self._on_global_changed)

        self._global_case_insensitive_checkbox = QCheckBox("Case insensitive")
        self._global_case_insensitive_checkbox.toggled.connect(self._on_global_changed)

        global_row = QHBoxLayout()
        global_row.addWidget(QLabel("Global filter:"))
        global_row.addWidget(self._global_edit, stretch=1)
        global_row.addWidget(self._global_regex_checkbox)
        global_row.addWidget(self._global_case_insensitive_checkbox)

        self._column_combo = QComboBox()

        self._operator_combo = QComboBox()
        for operator in FilterOperator:
            self._operator_combo.addItem(operator.value, operator)
        self._operator_combo.currentIndexChanged.connect(self._update_value_widget)

        self._text_value_edit = QLineEdit()
        self._text_value_edit.setPlaceholderText("Value...")

        self._date_start_edit = QDateTimeEdit(QDateTime(datetime.now() - timedelta(days=365 * 5)))
        self._date_end_edit = QDateTimeEdit(QDateTime(datetime.now()))
        for date_edit in (self._date_start_edit, self._date_end_edit):
            date_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
            date_edit.setCalendarPopup(True)

        date_range_widget = QWidget()
        date_range_layout = QHBoxLayout(date_range_widget)
        date_range_layout.setContentsMargins(0, 0, 0, 0)
        date_range_layout.addWidget(QLabel("From"))
        date_range_layout.addWidget(self._date_start_edit)
        date_range_layout.addWidget(QLabel("To"))
        date_range_layout.addWidget(self._date_end_edit)

        self._value_stack = QStackedWidget()
        self._value_stack.addWidget(self._text_value_edit)
        self._value_stack.addWidget(date_range_widget)

        add_button = QPushButton("Add Filter")
        add_button.clicked.connect(self._add_column_filter)

        column_row = QHBoxLayout()
        column_row.addWidget(QLabel("Column filter:"))
        column_row.addWidget(self._column_combo)
        column_row.addWidget(self._operator_combo)
        column_row.addWidget(self._value_stack, stretch=1)
        column_row.addWidget(add_button)

        self._filters_list = QListWidget()
        self._filters_list.setMaximumHeight(80)

        remove_button = QPushButton("Remove Selected Filter")
        remove_button.clicked.connect(self._remove_selected_filter)

        list_row = QHBoxLayout()
        list_row.addWidget(self._filters_list, stretch=1)
        list_row.addWidget(remove_button)

        layout = QVBoxLayout(self)
        layout.addLayout(global_row)
        layout.addLayout(column_row)
        layout.addLayout(list_row)

        self._update_value_widget()

    def set_columns(self, columns: list[str]) -> None:
        self._column_combo.clear()
        self._column_combo.addItems(columns)

    def reset(self) -> None:
        """Clear all filter UI state without re-emitting filtersChanged.

        Used after an external clear (e.g. Ctrl+E) has already applied the
        empty FilterSet to the model, so the bar's widgets just need to
        reflect that state.
        """
        self._global_edit.clear()
        self._global_regex_checkbox.setChecked(False)
        self._global_case_insensitive_checkbox.setChecked(False)
        self._column_filters.clear()
        self._filters_list.clear()

    def _current_operator(self) -> FilterOperator:
        # PySide6 collapses a (str, Enum) member stored as combo box userData
        # back to a plain str on retrieval, so it must be re-wrapped here.
        return FilterOperator(self._operator_combo.currentData())

    def _update_value_widget(self) -> None:
        operator = self._current_operator()
        self._value_stack.setCurrentIndex(1 if operator is FilterOperator.DATE_RANGE else 0)

    def _add_column_filter(self) -> None:
        if self._column_combo.count() == 0:
            return

        column = self._column_combo.currentText()
        operator = self._current_operator()

        if operator is FilterOperator.DATE_RANGE:
            value = (self._date_start_edit.dateTime().toPython(), self._date_end_edit.dateTime().toPython())
            label = f"{column} between {value[0]} and {value[1]}"
        else:
            text = self._text_value_edit.text()
            if not text:
                return
            value = text
            label = f"{column} {operator.value} '{text}'"
            self._text_value_edit.clear()

        self._column_filters.append(ColumnFilter(column, operator, value))
        self._filters_list.addItem(label)
        self._emit_changed()

    def _remove_selected_filter(self) -> None:
        row = self._filters_list.currentRow()
        if row < 0:
            return
        self._filters_list.takeItem(row)
        del self._column_filters[row]
        self._emit_changed()

    def _on_global_changed(self) -> None:
        self._emit_changed()

    def _emit_changed(self) -> None:
        filter_set = FilterSet(
            global_text=self._global_edit.text(),
            global_regex=self._global_regex_checkbox.isChecked(),
            global_case_insensitive=self._global_case_insensitive_checkbox.isChecked(),
            column_filters=list(self._column_filters),
        )
        self.filtersChanged.emit(filter_set)

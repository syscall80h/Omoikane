"""Filter bar: global search + regex toggle, and per-column filters.

Emits a fully-formed FilterSet on every change; callers (MainWindow) push
it to TimelineModel.set_filters(). Not a filter DSL builder: the
operators are exactly the ones filters.py understands. Lists of values are
picked from the column headers, through set_value_filter().
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from omoikane.core.filters import ColumnFilter, FilterOperator, FilterSet, regex_error
from omoikane.models.timeline_model import friendly_column_name
from omoikane.ui.flow_layout import FlowLayout
from omoikane.ui.theme import icon
from omoikane.ui.value_popup import shorten

_OPERATOR_LABELS = {
    FilterOperator.CONTAINS: "contains",
    FilterOperator.EQUALS: "equals",
    FilterOperator.REGEX: "matches regex",
    FilterOperator.DATE_RANGE: "is between",
}


_VALUES_SHOWN = 3
_VALUE_LENGTH = 40


def _describe(column_filter: ColumnFilter) -> str:
    name = friendly_column_name(column_filter.column)
    if column_filter.operator is FilterOperator.IN:
        values = column_filter.value
        shown = ", ".join(f"“{shorten(v, _VALUE_LENGTH)}”" if v else "(blank)" for v in values[:_VALUES_SHOWN])
        more = f" +{len(values) - _VALUES_SHOWN}" if len(values) > _VALUES_SHOWN else ""
        return f"{name} is one of {shown}{more}"
    label = _OPERATOR_LABELS[column_filter.operator]
    if column_filter.operator is FilterOperator.DATE_RANGE:
        start, end = column_filter.value
        return f"{name} {label} {start:%Y-%m-%d %H:%M:%S} and {end:%Y-%m-%d %H:%M:%S}"
    return f"{name} {label} “{column_filter.value}”"


class FilterBar(QWidget):
    filtersChanged = Signal(object)  # emits a FilterSet

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._column_filters: list[ColumnFilter] = []
        self._date_columns: Collection[str] = ()
        # Last valid global search, as opposed to what is being typed.
        self._applied_global = FilterSet()

        self._global_edit = QLineEdit()
        self._global_edit.setPlaceholderText("Search all columns... (Enter to apply)")
        self._global_edit.setAccessibleName("Search all columns")
        self._global_edit.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self._global_edit.returnPressed.connect(self._on_global_changed)

        self._global_regex_checkbox = QCheckBox("Regex")
        self._global_regex_checkbox.toggled.connect(self._on_global_changed)

        self._global_case_insensitive_checkbox = QCheckBox("Case insensitive")
        self._global_case_insensitive_checkbox.toggled.connect(self._on_global_changed)

        global_row = QHBoxLayout()
        global_row.setSpacing(12)
        global_row.addWidget(self._global_edit, stretch=1)
        global_row.addWidget(self._global_regex_checkbox)
        global_row.addWidget(self._global_case_insensitive_checkbox)

        self._column_combo = QComboBox()
        self._column_combo.setAccessibleName("Column to filter")
        self._column_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._column_combo.currentIndexChanged.connect(self._update_date_operator)

        self._operator_combo = QComboBox()
        self._operator_combo.setAccessibleName("Filter operator")
        self._operator_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for operator, label in _OPERATOR_LABELS.items():
            self._operator_combo.addItem(label, operator)
        self._operator_combo.currentIndexChanged.connect(self._update_value_widget)

        self._text_value_edit = QLineEdit()
        self._text_value_edit.setPlaceholderText("Value...")
        self._text_value_edit.setAccessibleName("Filter value")
        self._text_value_edit.returnPressed.connect(self._add_column_filter)

        self._date_start_edit = QDateTimeEdit(QDateTime(datetime.now() - timedelta(days=365 * 5)))
        self._date_end_edit = QDateTimeEdit(QDateTime(datetime.now()))
        for date_edit in (self._date_start_edit, self._date_end_edit):
            date_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
            date_edit.setCalendarPopup(True)

        date_range_widget = QWidget()
        date_range_layout = QHBoxLayout(date_range_widget)
        date_range_layout.setContentsMargins(0, 0, 0, 0)
        date_range_layout.addWidget(self._date_start_edit, stretch=1)
        date_range_layout.addWidget(QLabel("and"))
        date_range_layout.addWidget(self._date_end_edit, stretch=1)

        self._value_stack = QStackedWidget()
        self._value_stack.addWidget(self._text_value_edit)
        self._value_stack.addWidget(date_range_widget)

        add_button = QPushButton("Add filter")
        add_button.clicked.connect(self._add_column_filter)

        column_row = QHBoxLayout()
        column_row.setSpacing(8)
        column_row.addWidget(self._column_combo)
        column_row.addWidget(self._operator_combo)
        column_row.addWidget(self._value_stack, stretch=1)
        column_row.addWidget(add_button)

        self._error_label = QLabel()
        self._error_label.setObjectName("filterError")
        self._error_label.setTextFormat(Qt.TextFormat.PlainText)
        self._error_label.hide()

        self._chips = QWidget()
        self._chips_layout = FlowLayout(spacing=6)
        self._chips.setLayout(self._chips_layout)
        self._chips.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(global_row)
        layout.addLayout(column_row)
        layout.addWidget(self._error_label)
        layout.addWidget(self._chips)

    def set_columns(self, columns: list[str], date_columns: Collection[str]) -> None:
        """Offer `columns` for filtering; only `date_columns` accept a date range."""
        self._date_columns = date_columns
        self._column_combo.clear()
        for column in columns:
            self._column_combo.addItem(friendly_column_name(column), column)

    def set_value_filter(self, column: str, values: tuple[str, ...]) -> None:
        """Keep only `values` in `column`, or every value if there are none."""
        others = [
            f for f in self._column_filters if not (f.column == column and f.operator is FilterOperator.IN)
        ]
        if not values and len(others) == len(self._column_filters):
            return
        self._column_filters = others + ([ColumnFilter(column, FilterOperator.IN, values)] if values else [])
        self._render_chips()
        self._emit_changed()

    def reset(self) -> None:
        """Clear all filter UI state without re-emitting filtersChanged.

        Used after an external clear (e.g. Ctrl+E) has already applied the
        empty FilterSet to the model, so the bar's widgets just need to
        reflect that state.
        """
        # Unchecking emits toggled, which would re-apply the column filters
        # still held here to whatever model is now displayed.
        for checkbox in (self._global_regex_checkbox, self._global_case_insensitive_checkbox):
            with QSignalBlocker(checkbox):
                checkbox.setChecked(False)
        self._global_edit.clear()
        self._text_value_edit.clear()
        self._applied_global = FilterSet()
        self._column_filters.clear()
        self._show_error(None)
        self._render_chips()

    def _current_operator(self) -> FilterOperator:
        # PySide6 collapses a (str, Enum) member stored as combo box userData
        # back to a plain str on retrieval, so it must be re-wrapped here.
        return FilterOperator(self._operator_combo.currentData())

    def _update_value_widget(self) -> None:
        operator = self._current_operator()
        self._value_stack.setCurrentIndex(1 if operator is FilterOperator.DATE_RANGE else 0)

    def _update_date_operator(self) -> None:
        is_date = self._column_combo.currentData() in self._date_columns
        date_index = list(_OPERATOR_LABELS).index(FilterOperator.DATE_RANGE)
        self._operator_combo.model().item(date_index).setEnabled(is_date)
        if not is_date and self._operator_combo.currentIndex() == date_index:
            self._operator_combo.setCurrentIndex(0)

    def _add_column_filter(self) -> None:
        column = self._column_combo.currentData()
        if column is None:
            return

        operator = self._current_operator()
        if operator is FilterOperator.DATE_RANGE:
            # The fields show whole seconds but timestamps go further: include
            # everything that happened within the first and last second.
            start = self._date_start_edit.dateTime().toPython().replace(microsecond=0)
            end = self._date_end_edit.dateTime().toPython().replace(microsecond=999_999)
            value = (start, end)
        else:
            value = self._text_value_edit.text()
            if not value:
                return
            if operator is FilterOperator.REGEX and not self._check_regex(value, self._text_value_edit):
                return
            self._text_value_edit.clear()

        self._show_error(None)
        self._column_filters.append(ColumnFilter(column, operator, value))
        self._render_chips()
        self._emit_changed()

    def _remove_column_filter(self, column_filter: ColumnFilter) -> None:
        self._column_filters.remove(column_filter)
        self._render_chips()
        self._emit_changed()

    def _render_chips(self) -> None:
        while (item := self._chips_layout.takeAt(0)) is not None:
            item.widget().hide()
            item.widget().deleteLater()
        for column_filter in self._column_filters:
            description = _describe(column_filter)
            # "&" would otherwise be swallowed as a keyboard mnemonic marker.
            chip = QPushButton(icon("close"), description.replace("&", "&&"))
            chip.setObjectName("filterChip")
            chip.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # icon after the text
            chip.setToolTip("Remove this filter")
            if column_filter.operator is FilterOperator.IN:
                chip.setToolTip("Remove this filter:\n" + "\n".join(column_filter.value)[:2000])
            chip.setAccessibleName(f"Remove filter: {description}")
            chip.clicked.connect(lambda _checked=False, f=column_filter: self._remove_column_filter(f))
            self._chips_layout.addWidget(chip)
        self._chips.setVisible(bool(self._column_filters))

    def _on_global_changed(self) -> None:
        text = self._global_edit.text()
        regex = self._global_regex_checkbox.isChecked()
        if regex and not self._check_regex(text, self._global_edit):
            return
        self._show_error(None)
        self._applied_global = FilterSet(
            global_text=text,
            global_regex=regex,
            global_case_insensitive=self._global_case_insensitive_checkbox.isChecked(),
        )
        self._emit_changed()

    def _check_regex(self, pattern: str, field: QLineEdit) -> bool:
        reason = regex_error(pattern)
        if reason is not None:
            self._show_error(f"Invalid regex, filter not applied: {reason}", field)
        return reason is None

    def _show_error(self, message: str | None, field: QLineEdit | None = None) -> None:
        self._error_label.setText(message or "")
        self._error_label.setVisible(message is not None)
        for edit in (self._global_edit, self._text_value_edit):
            edit.setProperty("invalid", edit is field)
            # Dynamic properties are only re-read by the stylesheet on polish.
            edit.style().unpolish(edit)
            edit.style().polish(edit)

    def _emit_changed(self) -> None:
        self.filtersChanged.emit(
            FilterSet(
                global_text=self._applied_global.global_text,
                global_regex=self._applied_global.global_regex,
                global_case_insensitive=self._applied_global.global_case_insensitive,
                column_filters=list(self._column_filters),
            )
        )

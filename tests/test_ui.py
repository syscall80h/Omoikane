from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

import polars as pl
import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QAction, QDropEvent, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QToolButton

from omoikane.core.event_category import EventCategory
from omoikane.core.filters import FilterOperator
from omoikane.models.timeline_model import CATEGORY_ROLE, GROUP_ROLE
from omoikane.ui.column_header import COLUMN_MIME_TYPE, GroupBox
from omoikane.ui.main_window import MainWindow
from omoikane.ui.shortcuts import _clear_filters_keep_selection
from omoikane.ui import theme as themes
from omoikane.ui.theme import DARK, LATTE, LIGHT, MOCHA, apply_theme, current_theme
from omoikane.ui.value_popup import ValuePopup

SAMPLE_CSV = Path(__file__).parent.parent / "testdata" / "sample_mftecmd.csv"
DOCX_ROWS = 32


@pytest.fixture
def window(qapp) -> MainWindow:
    window = MainWindow()
    window.load_csv(str(SAMPLE_CSV))
    return window


def _select(combo, data) -> None:
    combo.setCurrentIndex(combo.findData(data))


def _add_filter(window: MainWindow, column: str, operator: FilterOperator, value: str) -> None:
    bar = window.filter_bar
    _select(bar._column_combo, column)
    _select(bar._operator_combo, operator)
    bar._text_value_edit.setText(value)
    bar._add_column_filter()


def test_loading_another_file_drops_the_previous_filters(window: MainWindow) -> None:
    # Regression: with "Regex" checked, resetting the bar re-applied the old
    # column filters to the new file while showing none.
    window.filter_bar._global_regex_checkbox.setChecked(True)
    _add_filter(window, "Extension", FilterOperator.EQUALS, "docx")
    assert window._model().rowCount() == DOCX_ROWS

    window.load_csv(str(SAMPLE_CSV))
    assert window._model().rowCount() == 300


def test_clear_filters_shortcut_clears_everything_and_keeps_selection(window: MainWindow) -> None:
    window.filter_bar._global_regex_checkbox.setChecked(True)
    _add_filter(window, "Extension", FilterOperator.EQUALS, "docx")
    index = window.grid.model().index(5, 0)
    window.grid.setCurrentIndex(index)
    entry_number = index.data()

    _clear_filters_keep_selection(window.grid, window.filter_bar)

    assert window._model().rowCount() == 300
    assert window.grid.currentIndex().data() == entry_number


def test_invalid_regex_is_reported_and_not_applied(window: MainWindow) -> None:
    bar = window.filter_bar
    _add_filter(window, "FileName", FilterOperator.REGEX, "(")
    assert "unclosed group" in bar._error_label.text()
    assert bar._column_filters == []

    bar._global_edit.setText("(")
    bar._global_regex_checkbox.setChecked(True)
    assert "unclosed group" in bar._error_label.text()

    # A pending invalid search must not get in the way of other filters.
    _add_filter(window, "Extension", FilterOperator.EQUALS, "docx")
    assert window._model().rowCount() == DOCX_ROWS


def test_filter_chip_removes_its_filter(window: MainWindow) -> None:
    _add_filter(window, "Extension", FilterOperator.EQUALS, "docx")
    window.filter_bar._chips_layout.itemAt(0).widget().click()
    assert window._model().rowCount() == 300
    assert window.filter_bar._chips_layout.count() == 0


def test_date_range_is_only_offered_on_date_columns(window: MainWindow) -> None:
    bar = window.filter_bar
    _select(bar._column_combo, "Created0x10")
    _select(bar._operator_combo, FilterOperator.DATE_RANGE)
    assert bar._current_operator() is FilterOperator.DATE_RANGE

    _select(bar._column_combo, "EntryNumber")
    assert bar._current_operator() is FilterOperator.CONTAINS


def test_date_range_includes_the_whole_last_second(window: MainWindow) -> None:
    # The first row was created at 2019-04-08 04:47:06.709570.
    bar = window.filter_bar
    _select(bar._column_combo, "Created0x10")
    _select(bar._operator_combo, FilterOperator.DATE_RANGE)
    for edit in (bar._date_start_edit, bar._date_end_edit):
        edit.setDateTime(datetime(2019, 4, 8, 4, 47, 6))
    bar._add_column_filter()
    assert window._model().rowCount() == 1


def test_regrouping_keeps_column_widths(window: MainWindow) -> None:
    view, model = window.grid, window._model()
    file_name = model._display_columns.index("FileName")
    first_width = view.columnWidth(0)
    view.setColumnWidth(file_name, 222)

    window._on_grouping_requested("ParentPath")
    assert view.columnWidth(model._display_columns.index("FileName")) == 222

    window._on_grouping_level_removed("ParentPath")
    assert not model.is_grouped
    assert view.columnWidth(file_name) == 222
    assert view.columnWidth(0) == first_width


def test_dropping_a_header_groups_and_the_pill_button_ungroups(window: MainWindow) -> None:
    mime_data = QMimeData()
    mime_data.setData(COLUMN_MIME_TYPE, b"Extension")
    position, action = QPointF(5, 5), Qt.DropAction.MoveAction
    drop = QDropEvent(position, action, mime_data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    window.group_box.dropEvent(drop)
    assert window._model().group_columns == ["Extension"]

    window.group_box.findChild(QToolButton).click()
    assert not window._model().is_grouped
    # Regression: the hint used to be recreated without ever being shown.
    assert not window.group_box._placeholder.isHidden()


def test_the_last_column_cannot_be_grouped_away(qapp, tmp_path: Path) -> None:
    csv_path = tmp_path / "single.csv"
    csv_path.write_text("Name\na\nb\n")
    window = MainWindow()
    window.load_csv(str(csv_path))
    window._on_grouping_requested("Name")
    assert window._model().columnCount() == 1


def test_unreadable_csv_shows_an_error(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    csv_path = tmp_path / "empty.csv"
    csv_path.write_text("")
    messages = []
    monkeypatch.setattr("omoikane.ui.main_window.QFileDialog.getOpenFileName", lambda *args: (str(csv_path), ""))
    monkeypatch.setattr(QMessageBox, "critical", lambda _parent, _title, text: messages.append(text))

    window = MainWindow()
    window._prompt_open_csv()

    assert len(messages) == 1
    assert messages[0] == f"empty.csv could not be loaded.\n\nThis file is empty (0 bytes).\n\n{csv_path}"
    assert window.view_stack.currentWidget() is window.empty_state
    assert qapp.overrideCursor() is None


def _click_header(window: MainWindow, column: str) -> None:
    header = window.grid.horizontalHeader()
    section = window._model()._display_columns.index(column)
    center = header.sectionViewportPosition(section) + header.sectionSize(section) // 2
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(center, 10))


def test_clicking_a_header_cycles_the_sort_and_follows_the_selection(window: MainWindow) -> None:
    window.resize(1200, 800)
    window.show()
    header, rows = window.grid.horizontalHeader(), window.grid.model()
    window.grid.setCurrentIndex(rows.index(5, 0))
    selected = rows.index(5, 0).data()
    in_file_order = [rows.index(row, 0).data() for row in range(20)]

    _click_header(window, "FileName")
    assert header.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
    _click_header(window, "FileName")
    assert header.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
    assert "sorted by File Name, descending" in window.statusBar().currentMessage()
    assert rows.index(0, 0).data() == "304"
    assert window.grid.currentIndex().data() == selected

    _click_header(window, "FileName")
    assert header.sortIndicatorSection() == -1
    assert [rows.index(row, 0).data() for row in range(20)] == in_file_order
    assert window.grid.currentIndex().data() == selected


def test_sort_indicator_follows_its_column_when_grouping(window: MainWindow) -> None:
    window._on_sort_requested("FileName")
    window._on_grouping_requested("ParentPath")
    section = window.grid.horizontalHeader().sortIndicatorSection()
    assert window.grid.model().column_at(section) == "FileName"


def test_export_writes_the_displayed_rows(window: MainWindow, tmp_path: Path, monkeypatch) -> None:
    out = tmp_path / "out.csv"
    monkeypatch.setattr("omoikane.ui.main_window.QFileDialog.getSaveFileName", lambda *args: (str(out), ""))
    _add_filter(window, "Extension", FilterOperator.EQUALS, "docx")
    window._on_sort_requested("Created0x10")
    window._on_grouping_requested("ParentPath")

    window.export_action.trigger()

    with out.open(encoding="utf-8-sig", newline="") as f:
        exported = list(csv.DictReader(f))
    created = [row["Created0x10"] for row in exported]
    assert len(exported) == DOCX_ROWS
    assert {row["Extension"] for row in exported} == {"docx"}
    assert created == sorted(created)
    assert "Exported 32 rows" in window.statusBar().currentMessage()


def test_export_errors_are_reported(window: MainWindow, monkeypatch) -> None:
    messages = []
    monkeypatch.setattr("omoikane.ui.main_window.QFileDialog.getSaveFileName", lambda *args: (str(SAMPLE_CSV), ""))
    monkeypatch.setattr(QMessageBox, "critical", lambda _parent, _title, text: messages.append(text))
    window.export_action.trigger()
    assert "being analyzed" in messages[0]


def test_export_needs_an_open_file(qapp) -> None:
    assert not MainWindow().export_action.isEnabled()


def test_groups_expand_with_mouse_and_keyboard(window: MainWindow) -> None:
    window.resize(1200, 800)
    window.show()
    window._on_grouping_requested("Extension")
    grid, rows = window.grid, window.grid.model()
    collapsed = rows.rowCount()
    second_row = QPoint(10, grid.rowViewportPosition(1) + 10)

    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=second_row)
    assert rows.is_expanded(1)
    assert grid.currentIndex().row() == 1

    QTest.keyClick(grid, Qt.Key.Key_Left)
    assert rows.rowCount() == collapsed
    QTest.keyClick(grid, Qt.Key.Key_Right)
    assert rows.is_expanded(1)

    QTest.mouseDClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=second_row + QPoint(200, 0))
    assert rows.rowCount() == collapsed


@pytest.mark.parametrize("answer", [QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No])
def test_deleting_cached_copies(answer, qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: answer)
    window = MainWindow()
    window.load_csv(str(SAMPLE_CSV))
    copy = window._model().timeline_data.parquet_path

    window._prompt_delete_cache()

    confirmed = answer == QMessageBox.StandardButton.Yes
    assert copy.exists() is not confirmed
    assert (window._model() is None) is confirmed
    assert (window.view_stack.currentWidget() is window.empty_state) is confirmed


def _contrast(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize("theme", [LIGHT, DARK, LATTE, MOCHA], ids=["light", "dark", "latte", "mocha"])
def test_text_contrast_meets_wcag_aa(theme) -> None:
    pairs = {
        "text": (
            theme.text,
            [theme.shell, theme.surface, theme.stripe, theme.band, theme.selection]
            + [getattr(theme, category.value) for category in EventCategory],
        ),
        "muted": (theme.muted, [theme.shell, theme.surface, theme.band, theme.selection]),
        "danger": (theme.danger, [theme.shell]),
        "on_accent": (theme.on_accent, [theme.accent]),
    }
    failures = {
        (name, background): round(_contrast(color, background), 2)
        for name, (color, backgrounds) in pairs.items()
        for background in backgrounds
        if _contrast(color, background) < 4.5
    }
    assert failures == {}


SUPER_TIMELINE_ROWS = [
    ("mft", None),
    ("winreg/bam", "execution"),
    ("lnk/shell_items", "opening"),
    ("sqlite/chrome_27_history", "web"),
    ("winevtx", "event_log"),
    ("winreg/winreg_default", "registry"),
]


@pytest.fixture
def styled_app(qapp):
    # The stylesheet decides whether the colors of rows are visible.
    apply_theme(qapp)
    yield qapp
    qapp.setStyleSheet("")


def _load_super_timeline(tmp_path: Path) -> MainWindow:
    path = tmp_path / "supertimeline.csv"
    lines = ["datetime,timestamp_desc,source,source_long,message,parser,display_name,tag"]
    lines += [f"2026-01-01T00:00:0{i}+00:00,d,S,L,m,{parser},f,-" for i, (parser, _) in enumerate(SUPER_TIMELINE_ROWS)]
    path.write_text("\n".join(lines) + "\n")
    window = MainWindow()
    window.load_csv(str(path))
    window.resize(1200, 700)
    window.show()
    return window


def _row_color(window: MainWindow, row: int, offset: int = 3) -> str:
    """Color in the padding of the second cell, where there is no text."""
    grid = window.grid
    image = grid.viewport().grab().toImage()
    ratio = image.devicePixelRatio()
    x, y = grid.columnViewportPosition(1) + 2, grid.rowViewportPosition(row) + offset
    return image.pixelColor(int(x * ratio), int(y * ratio)).name()


def test_rows_of_super_timeline_are_colored_by_category(styled_app, tmp_path: Path) -> None:
    window = _load_super_timeline(tmp_path)
    theme = current_theme()
    expected = [getattr(theme, category) if category else theme.surface for _, category in SUPER_TIMELINE_ROWS]
    assert [_row_color(window, row) for row in range(len(expected))] == expected

    window.grid.selectRow(1)
    assert _row_color(window, 1) == theme.selection
    assert _row_color(window, 1, offset=0) == theme.accent


def test_colors_remain_when_grouped_by_parser(styled_app, tmp_path: Path) -> None:
    window = _load_super_timeline(tmp_path)
    window.grid.set_grouping(["parser"])
    rows = window.grid.model()
    group = next(row for row in range(rows.rowCount()) if rows.index(row, 0).data(GROUP_ROLE)[1] == "winreg/bam")
    assert rows.index(group, 0).data(CATEGORY_ROLE) is None
    rows.set_expanded(group, True)
    assert _row_color(window, group + 1) == current_theme().execution


def test_other_files_are_not_colored(styled_app, window: MainWindow) -> None:
    assert window.grid.model().index(0, 0).data(CATEGORY_ROLE) is None
    window.show()
    window.grid.selectRow(0)
    assert _row_color(window, 0, offset=0) == current_theme().selection


def test_date_range_on_super_timeline(styled_app, tmp_path: Path) -> None:
    window = _load_super_timeline(tmp_path)
    bar = window.filter_bar
    assert bar._date_columns == {"datetime"}

    _select(bar._column_combo, "datetime")
    _select(bar._operator_combo, FilterOperator.DATE_RANGE)
    bar._date_start_edit.setDateTime(datetime(2026, 1, 1, 0, 0, 2))
    bar._date_end_edit.setDateTime(datetime(2026, 1, 1, 0, 0, 4))
    bar._add_column_filter()
    assert window._model().rowCount() == 3


def _click_funnel(window: MainWindow, column: str) -> ValuePopup:
    header, rows = window.grid.horizontalHeader(), window.grid.model()
    section = [rows.column_at(s) for s in range(rows.columnCount())].index(column)
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=header.funnel_rect(section).center())
    return window.value_popup


def _item(popup: ValuePopup, value: str):
    items = (popup.list.item(row) for row in range(popup.list.count()))
    return next(item for item in items if item.data(Qt.ItemDataRole.UserRole) == value)


def test_picking_values_from_a_column_header(window: MainWindow) -> None:
    window.resize(1600, 900)
    window.show()
    popup = _click_funnel(window, "Extension")
    assert window.grid.horizontalHeader().sortIndicatorSection() == -1
    _item(popup, "docx").setCheckState(Qt.CheckState.Checked)
    popup.search_edit.setText("pd")
    _item(popup, "pdf").setCheckState(Qt.CheckState.Checked)
    popup.search_edit.setText("")
    _item(popup, "").setCheckState(Qt.CheckState.Checked)  # empty cells
    popup._apply()
    model = window._model()
    picked = model.rowCount()
    assert DOCX_ROWS < picked < 300
    assert model.is_filtered("Extension")

    # The other values stay available, with the ticks.
    popup = _click_funnel(window, "Extension")
    assert _item(popup, "txt").checkState() == Qt.CheckState.Unchecked
    assert _item(popup, "docx").checkState() == Qt.CheckState.Checked
    popup.close()

    _clear_filters_keep_selection(window.grid, window.filter_bar)
    assert model.rowCount() == 300
    assert not model.is_filtered("Extension")


def test_picking_numbers_and_clearing(window: MainWindow) -> None:
    window.show()
    popup = _click_funnel(window, "EntryNumber")
    assert popup.list.item(1).data(Qt.ItemDataRole.UserRole) == "6"  # numeric order
    _item(popup, "6").setCheckState(Qt.CheckState.Checked)
    popup._apply()
    assert window._model().rowCount() == 1

    popup = _click_funnel(window, "EntryNumber")
    popup._finish(())
    assert window._model().rowCount() == 300


@pytest.mark.parametrize("x_from_left", [8, 80], ids=["box", "label"])
def test_clicking_a_value_ticks_it_once(window: MainWindow, x_from_left: int) -> None:
    window.show()
    popup = _click_funnel(window, "Extension")
    item = _item(popup, "docx")
    rect = popup.list.visualItemRect(item)
    position = QPoint(rect.left() + x_from_left, rect.center().y())
    for expected in (Qt.CheckState.Checked, Qt.CheckState.Unchecked):
        QTest.mouseClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=position)
        assert item.checkState() == expected
    popup.close()


def test_a_ticked_value_hidden_by_other_filters_can_be_unticked(window: MainWindow) -> None:
    window.show()
    window.filter_bar.set_value_filter("Extension", ("docx",))
    _add_filter(window, "FileName", FilterOperator.CONTAINS, ".pdf")
    popup = _click_funnel(window, "Extension")
    assert popup.list.item(0).text() == "docx  (0)"
    assert popup.list.item(0).checkState() == Qt.CheckState.Checked
    popup.list.item(0).setCheckState(Qt.CheckState.Unchecked)
    popup._apply()
    assert not window._model().is_filtered("Extension")


def test_picked_values_add_up_with_the_other_filters(window: MainWindow) -> None:
    window.filter_bar.set_value_filter("Extension", ("docx", "pdf"))
    _add_filter(window, "FileName", FilterOperator.CONTAINS, ".docx")
    window.filter_bar._global_edit.setText("file_")
    window.filter_bar._on_global_changed()
    assert window._model().rowCount() == DOCX_ROWS


def test_long_values_are_shortened_for_display_only(qapp, tmp_path: Path) -> None:
    value = "first line\n" + "x" * 5000
    path = tmp_path / "long.csv"
    with path.open("w", newline="") as f:
        csv.writer(f).writerows([["Payload"], [value], ["short"]])
    window = MainWindow()
    window.load_csv(str(path))
    window.filter_bar.set_value_filter("Payload", (value,))
    assert window._model().rowCount() == 1
    chip = window.filter_bar._chips_layout.itemAt(0).widget()
    assert len(chip.text()) < 80 and "\n" not in chip.text()


def test_choosing_a_theme_applies_and_remembers_it(styled_app) -> None:
    window = MainWindow()
    actions = {a.data(): a for a in window.findChildren(QAction) if a.actionGroup() is not None}
    try:
        actions["catppuccin"].trigger()
        actions["dark"].trigger()
        assert current_theme() == MOCHA
        assert MOCHA.accent in styled_app.styleSheet()

        themes._select(None, None)
        themes.load_theme_choice()
        assert themes.theme_choice() == ("catppuccin", "dark")
    finally:
        themes._select(None, None)


def test_double_click_or_enter_opens_the_whole_cell(window: MainWindow) -> None:
    window.show()
    grid = window.grid
    index = grid.model().index(0, 5)
    position = grid.visualRect(index).center()
    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=position)
    QTest.mouseDClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=position)
    dialog = window.cell_dialog
    assert dialog.windowTitle() == "Parent Path"
    assert dialog.text.toPlainText() == index.data()
    dialog.close()

    grid.setCurrentIndex(grid.model().index(1, 6))
    QTest.keyClick(grid, Qt.Key.Key_Return)
    assert window.cell_dialog.text.toPlainText() == grid.currentIndex().data()
    window.cell_dialog.close()


def test_copying_a_cell_with_or_without_its_header(window: MainWindow) -> None:
    grid = window.grid
    grid.setCurrentIndex(grid.model().index(0, 5))
    value = grid.currentIndex().data()
    QTest.keyClick(grid, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QApplication.clipboard().text() == f"Parent Path\n{value}"

    action = next(a for a in window.findChildren(QAction) if a.text() == "Copy Cells with &Headers")
    action.trigger()
    QTest.keyClick(grid, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QApplication.clipboard().text() == value
    assert not MainWindow().grid.copy_headers  # remembered


@pytest.fixture
def image_tag(qapp: QApplication, tmp_path: Path) -> str:
    """What a hostile CSV could hold to make Qt load a file, possibly from the network."""
    image = QPixmap(300, 300)
    image.fill("red")
    image.save(str(tmp_path / "image.png"))
    return f'<img src="{(tmp_path / "image.png").as_posix()}">'


def test_the_tooltip_of_a_value_is_not_read_as_html(qapp: QApplication, image_tag: str) -> None:
    popup = ValuePopup(pl.DataFrame({"Name": [image_tag], "_count": [1]}), ())
    label = QLabel(popup.list.item(0).toolTip())  # reads its text as tooltips do
    assert label.sizeHint().height() < 100


def test_the_name_of_a_grouped_column_is_not_read_as_html(qapp: QApplication, image_tag: str) -> None:
    box = GroupBox()
    box.set_grouped_columns([image_tag])
    assert all(label.sizeHint().height() < 100 for label in box.findChildren(QLabel))

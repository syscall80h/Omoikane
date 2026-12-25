from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QModelIndex, Qt

from omoikane.core.data_loader import load_csv
from omoikane.core.filters import ColumnFilter, FilterOperator, FilterSet
from omoikane.models.timeline_model import ROW_ID_ROLE, WINDOW_SIZE, TimelineModel, friendly_column_name

SAMPLE_CSV = Path(__file__).parent.parent / "testdata" / "sample_mftecmd.csv"


def _model() -> TimelineModel:
    return TimelineModel(load_csv(SAMPLE_CSV))


def test_row_count_matches_dataset() -> None:
    model = _model()
    assert model.rowCount() == 300


def test_column_count_matches_headers() -> None:
    model = _model()
    timeline = load_csv(SAMPLE_CSV)
    assert model.columnCount() == len(timeline.columns)


def test_flat_mode_has_no_children() -> None:
    model = _model()
    root_index = model.index(0, 0)
    assert model.rowCount(root_index) == 0
    assert not model.parent(root_index).isValid()


def test_header_data_returns_column_names() -> None:
    model = _model()
    assert model.headerData(0, Qt.Orientation.Horizontal) == "Entry Number"


def test_data_matches_raw_csv_for_first_rows() -> None:
    import csv

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))

    for row in (0, 1, 5):
        index = model.index(row, 0)
        assert model.data(index) == rows[row]["EntryNumber"]

        file_name_col = model._display_columns.index("FileName")
        index = model.index(row, file_name_col)
        assert model.data(index) == rows[row]["FileName"]


def test_data_beyond_initial_window_triggers_refetch() -> None:
    import csv

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))

    far_row = WINDOW_SIZE + 50
    file_name_col = model._display_columns.index("FileName")
    index = model.index(far_row, file_name_col)
    assert model.data(index) == rows[far_row]["FileName"]


def test_row_id_role_matches_original_position() -> None:
    model = _model()
    for row in (0, 42, 299):
        index = model.index(row, 0)
        assert model.data(index, ROW_ID_ROLE) == row


def test_set_filters_reduces_row_count_and_content() -> None:
    import csv

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))
    expected = sum(1 for r in rows if r["Extension"] == "docx")

    filters = FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "docx")])
    model.set_filters(filters)

    assert model.rowCount() == expected
    extension_col = model._display_columns.index("Extension")
    for row in range(model.rowCount()):
        assert model.data(model.index(row, extension_col)) == "docx"


def test_clear_filters_restores_full_dataset() -> None:
    model = _model()
    filters = FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "docx")])
    model.set_filters(filters)
    assert model.rowCount() < 300

    model.clear_filters()
    assert model.rowCount() == 300
    assert model.filters.is_empty()


def test_locate_row_after_clearing_filters_matches_original_row_id() -> None:
    model = _model()
    filters = FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "docx")])
    model.set_filters(filters)

    selected_row_id = model.data(model.index(0, 0), ROW_ID_ROLE)

    model.clear_filters()
    located_row = model.locate_row(selected_row_id)

    assert located_row is not None
    assert model.data(model.index(located_row, 0), ROW_ID_ROLE) == selected_row_id


def test_grouping_creates_one_top_level_node_per_distinct_value() -> None:
    import csv

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))
    distinct_extensions = set(r["Extension"] or None for r in rows)

    model.set_grouping(["Extension"])

    assert model.is_grouped
    assert model.group_columns == ["Extension"]
    assert model.rowCount() == len(distinct_extensions)


def test_group_node_has_no_parent() -> None:
    model = _model()
    model.set_grouping(["Extension"])
    group_index = model.index(0, 0)
    assert not model.parent(group_index).isValid()


def _find_group_row(model: TimelineModel, parent: QModelIndex, label_prefix: str) -> int:
    return next(
        row
        for row in range(model.rowCount(parent))
        if (model.data(model.index(row, 0, parent)) or "").startswith(label_prefix)
    )


def test_group_node_child_count_matches_group_size() -> None:
    import csv
    from collections import Counter

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))
    expected_docx_count = Counter(r["Extension"] for r in rows)["docx"]

    model.set_grouping(["Extension"])
    docx_group_row = _find_group_row(model, QModelIndex(), "Extension: docx (")
    group_index = model.index(docx_group_row, 0)
    assert model.rowCount(group_index) == expected_docx_count


def test_group_child_parent_points_back_to_its_group() -> None:
    model = _model()
    model.set_grouping(["Extension"])
    group_index = model.index(0, 0)
    child_index = model.index(0, 0, group_index)
    assert model.parent(child_index) == group_index


def test_group_child_data_matches_filtered_raw_rows() -> None:
    import csv

    model = _model()
    with SAMPLE_CSV.open() as f:
        docx_rows = [r for r in csv.DictReader(f) if r["Extension"] == "docx"]

    model.set_grouping(["Extension"])
    docx_group_row = _find_group_row(model, QModelIndex(), "Extension: docx (")
    group_index = model.index(docx_group_row, 0)
    file_name_col = model._display_columns.index("FileName")

    for i in range(5):
        child_index = model.index(i, file_name_col, group_index)
        assert model.data(child_index) == docx_rows[i]["FileName"]


def test_group_child_row_id_role_matches_original_csv_position() -> None:
    import csv

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))
    docx_positions = [i for i, r in enumerate(rows) if r["Extension"] == "docx"]

    model.set_grouping(["Extension"])
    docx_group_row = _find_group_row(model, QModelIndex(), "Extension: docx (")
    group_index = model.index(docx_group_row, 0)

    for i in range(5):
        child_index = model.index(i, 0, group_index)
        assert model.data(child_index, ROW_ID_ROLE) == docx_positions[i]


def test_group_children_are_not_fetched_until_requested() -> None:
    model = _model()
    model.set_grouping(["Extension"])
    assert model._leaf_windows == {}

    group_index = model.index(0, 0)
    node_id = model._resolve_node_id(group_index)
    model.data(model.index(0, 0, group_index))

    assert list(model._leaf_windows.keys()) == [node_id]


def test_clear_grouping_returns_to_flat_mode() -> None:
    model = _model()
    model.set_grouping(["Extension"])
    assert model.is_grouped

    model.clear_grouping()

    assert not model.is_grouped
    assert model.rowCount() == 300
    flat_index = model.index(0, 0)
    assert model.rowCount(flat_index) == 0


def test_grouping_respects_active_filters() -> None:
    model = _model()
    filters = FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "docx")])
    model.set_filters(filters)
    model.set_grouping(["ParentPath"])

    total_children = sum(model.rowCount(model.index(row, 0)) for row in range(model.rowCount()))
    assert total_children == 32


def test_null_group_value_label() -> None:
    model = _model()
    model.set_grouping(["Extension"])
    null_group_row = next(
        row for row in range(model.rowCount()) if "(empty)" in (model.data(model.index(row, 0)) or "")
    )
    assert model.data(model.index(null_group_row, 0)).startswith("Extension: (empty)")


def test_two_level_grouping_nests_second_column_under_first() -> None:
    import csv
    from collections import Counter

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))
    docx_rows = [r for r in rows if r["Extension"] == "docx"]
    expected_docx_by_parent = Counter(r["ParentPath"] for r in docx_rows)

    # Dragging "ParentPath" onto "Extension": Extension is the outer level,
    # ParentPath the nested level, matching the drop-target = outer-level rule.
    model.set_grouping(["Extension", "ParentPath"])

    assert model.group_columns == ["Extension", "ParentPath"]
    docx_row = _find_group_row(model, QModelIndex(), "Extension: docx (")
    docx_index = model.index(docx_row, 0)
    assert model.rowCount(docx_index) == len(expected_docx_by_parent)

    for sub_row in range(model.rowCount(docx_index)):
        sub_index = model.index(sub_row, 0, docx_index)
        label = model.data(sub_index)
        assert label.startswith("Parent Path: ")
        parent_path = label.removeprefix("Parent Path: ").rsplit(" (", 1)[0]
        assert f"(Count={expected_docx_by_parent[parent_path]})" in label


def test_two_level_grouping_leaves_show_full_rows() -> None:
    import csv

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))
    matching = [r for r in rows if r["Extension"] == "docx" and r["ParentPath"] == r".\Users\alice\Documents"]

    model.set_grouping(["Extension", "ParentPath"])
    docx_row = _find_group_row(model, QModelIndex(), "Extension: docx (")
    docx_index = model.index(docx_row, 0)
    documents_row = _find_group_row(model, docx_index, "Parent Path: .\\Users\\alice\\Documents (")
    documents_index = model.index(documents_row, 0, docx_index)

    assert model.rowCount(documents_index) == len(matching)
    file_name_col = model._display_columns.index("FileName")
    for i in range(min(3, len(matching))):
        leaf_index = model.index(i, file_name_col, documents_index)
        assert model.data(leaf_index) == matching[i]["FileName"]
        assert model.parent(leaf_index) == documents_index


def test_two_level_grouping_second_level_lazy_until_expanded() -> None:
    model = _model()
    model.set_grouping(["Extension", "ParentPath"])

    docx_row = _find_group_row(model, QModelIndex(), "Extension: docx (")
    docx_index = model.index(docx_row, 0)
    docx_node_id = model._resolve_node_id(docx_index)

    assert docx_node_id not in model._group_child_counts
    assert docx_node_id not in model._group_windows

    # rowCount() must not turn any sub-group into Python objects.
    model.rowCount(docx_index)
    assert docx_node_id in model._group_child_counts
    assert docx_node_id not in model._group_windows

    # Only actually indexing a child materializes that child's group node.
    model.data(model.index(0, 0, docx_index))
    assert docx_node_id in model._group_windows


def test_top_level_group_values_are_windowed_not_fully_materialized() -> None:
    # Regression: grouping used to eagerly convert every distinct value of
    # the grouped column into a Python object as soon as set_grouping() was
    # called, which froze the UI on a high-cardinality column in a large
    # file. rowCount() must answer from a cheap count query, and index()
    # must only ever materialize a bounded window of group values.
    # FileName is (almost) unique per row (300 distinct values), so it makes
    # a good stand-in for a high-cardinality column here.
    model = _model()
    model.set_grouping(["FileName"])
    assert model._group_windows == {}  # rowCount() alone must not fetch any values

    total_groups = model.rowCount()
    assert total_groups > WINDOW_SIZE

    model.data(model.index(0, 0))  # fetch just the first row
    window = model._group_windows[TimelineModel._TOP_LEVEL]
    assert len(window.node_ids) <= WINDOW_SIZE
    assert len(window.node_ids) < total_groups


def test_leaf_row_count_is_zero_even_at_the_last_group_level() -> None:
    # Regression: QTreeView asks rowCount() on every row it renders to decide
    # whether to draw an expand arrow, including leaf rows nested under the
    # last grouping level. rowCount() must recognize those as leaves (not try
    # to resolve them as group nodes) instead of crashing.
    model = _model()
    model.set_grouping(["Extension", "ParentPath"])
    docx_row = _find_group_row(model, QModelIndex(), "Extension: docx (")
    docx_index = model.index(docx_row, 0)
    sub_row = _find_group_row(model, docx_index, "Parent Path: ")
    sub_index = model.index(sub_row, 0, docx_index)

    assert model.rowCount(sub_index) > 0  # the last-level group's own leaf count

    leaf_index = model.index(0, 0, sub_index)
    assert model.rowCount(leaf_index) == 0


def test_friendly_column_name_inserts_spaces_at_camel_case_boundaries() -> None:
    assert friendly_column_name("ParentPath") == "Parent Path"
    assert friendly_column_name("EntryNumber") == "Entry Number"
    assert friendly_column_name("ParentEntryNumber") == "Parent Entry Number"
    assert friendly_column_name("InUse") == "In Use"
    assert friendly_column_name("IsDirectory") == "Is Directory"


def test_friendly_column_name_does_not_split_before_digits() -> None:
    # Matches EZ Tools' own convention: "Created0x10", not "Created 0x10".
    assert friendly_column_name("Created0x10") == "Created0x10"
    assert friendly_column_name("LastModified0x10") == "Last Modified0x10"


def test_grouped_columns_are_removed_from_the_grid() -> None:
    model = _model()
    timeline = load_csv(SAMPLE_CSV)
    model.set_grouping(["Extension", "ParentPath"])

    assert "Extension" not in model._display_columns
    assert "ParentPath" not in model._display_columns
    assert model.columnCount() == len(timeline.columns) - 2
    assert "FileName" in model._display_columns


def test_clearing_grouping_restores_all_columns() -> None:
    model = _model()
    timeline = load_csv(SAMPLE_CSV)
    model.set_grouping(["Extension"])
    model.clear_grouping()

    assert model.columnCount() == len(timeline.columns)
    assert model._display_columns == timeline.columns


def test_column_at_returns_raw_name_not_friendly_name() -> None:
    model = _model()
    entry_number_col = model._display_columns.index("EntryNumber")
    assert model.column_at(entry_number_col) == "EntryNumber"
    assert model.headerData(entry_number_col, Qt.Orientation.Horizontal) == "Entry Number"


def test_scrolling_back_to_earlier_rows_still_works() -> None:
    import csv

    model = _model()
    with SAMPLE_CSV.open() as f:
        rows = list(csv.DictReader(f))

    file_name_col = model._display_columns.index("FileName")
    model.data(model.index(280, file_name_col))  # move window forward
    index = model.index(3, file_name_col)
    assert model.data(index) == rows[3]["FileName"]


def test_group_children_keep_their_identity_when_the_window_moves() -> None:
    # Regression: scrolling past WINDOW_SIZE groups and back gave every group
    # a new id, so the view lost track of expanded and selected rows.
    model = _model()
    model.set_grouping(["FileName", "ParentPath"])
    before = model.index(0, 0, model.index(0, 0))
    model.data(model.index(model.rowCount() - 1, 0))
    after = model.index(0, 0, model.index(0, 0))
    assert before == after


def test_flat_index_rejects_out_of_range_rows() -> None:
    model = _model()
    assert not model.index(300, 0).isValid()
    assert not model.index(0, model.columnCount()).isValid()


def test_scrolling_a_filtered_view_does_not_run_the_filter_again(monkeypatch) -> None:
    # Regression: every window of a filtered view used to re-run the filter on
    # the whole file, freezing the interface for seconds on a large one.
    model = _model()
    filters = FilterSet(global_text="alice")
    model.set_filters(filters)
    model.set_grouping(["Extension"])

    def fail(*args):
        raise AssertionError("filter evaluated again")

    monkeypatch.setattr("omoikane.models.timeline_model.build_expression", fail)
    monkeypatch.setattr("omoikane.models.timeline_model.matching_row_ids", fail)
    group_index = model.index(0, 0)
    assert "alice" in model.data(model.index(0, model._display_columns.index("ParentPath"), group_index))

    model.clear_grouping()
    last = model.index(model.rowCount() - 1, model._display_columns.index("ParentPath"))
    assert "alice" in model.data(last)


def test_locate_row_in_a_filtered_view() -> None:
    model = _model()
    model.set_filters(FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "docx")]))
    row_id = model.data(model.index(7, 0), ROW_ID_ROLE)
    assert model.locate_row(row_id) == 7
    model.set_filters(FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "pdf")]))
    assert model.locate_row(row_id) is None


def _column(model: TimelineModel, name: str, parent: QModelIndex = QModelIndex()) -> list[str]:
    section = model._display_columns.index(name)
    return [model.data(model.index(row, section, parent)) for row in range(model.rowCount(parent))]


def test_sort_applies_to_the_filtered_rows() -> None:
    model = _model()
    model.apply_sort(model.find_sort("Created0x10", descending=True))
    everything = _column(model, "Created0x10")
    assert everything == sorted(everything, reverse=True)

    # Filtering keeps the sort, whichever comes first.
    model.set_filters(FilterSet(column_filters=[ColumnFilter("Extension", FilterOperator.EQUALS, "docx")]))
    docx = _column(model, "Created0x10")
    assert len(docx) == 32
    assert docx == sorted(docx, reverse=True)
    assert set(_column(model, "Extension")) == {"docx"}

    row_id = model.data(model.index(4, 0), ROW_ID_ROLE)
    assert model.locate_row(row_id) == 4

    model.apply_sort(None)
    entries = [int(value) for value in _column(model, "EntryNumber")]
    assert entries == sorted(entries)


def test_sort_applies_within_each_group() -> None:
    model = _model()
    model.set_grouping(["Extension"])
    labels = [model.data(model.index(row, 0)) for row in range(model.rowCount())]
    group_index = model.index(3, 0)
    unsorted = _column(model, "FileSize", group_index)

    model.apply_sort(model.find_sort("FileSize", descending=False))

    assert _column(model, "FileSize", group_index) == sorted(unsorted, key=int)
    assert [model.data(model.index(row, 0)) for row in range(model.rowCount())] == labels

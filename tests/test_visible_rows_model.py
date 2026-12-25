from __future__ import annotations

import random
from pathlib import Path

import pytest
from PySide6.QtCore import QModelIndex

from omoikane.core.data_loader import load_csv
from omoikane.models.timeline_model import TimelineModel
from omoikane.models.visible_rows_model import VisibleRowsModel

SAMPLE_CSV = Path(__file__).parent.parent / "testdata" / "sample_mftecmd.csv"


@pytest.fixture
def rows() -> VisibleRowsModel:
    return VisibleRowsModel(TimelineModel(load_csv(SAMPLE_CSV)))


def _labels(rows: VisibleRowsModel) -> list[str]:
    return [rows.index(row, 0).data() for row in range(rows.rowCount())]


def test_flat_timeline_shows_every_row(rows: VisibleRowsModel) -> None:
    assert rows.rowCount() == 300
    assert rows.index(299, 0).data() == "304"
    assert not rows.is_group(0)


def test_expanding_a_group_inserts_its_rows_below_it(rows: VisibleRowsModel) -> None:
    rows.timeline_model.set_grouping(["Extension"])
    groups = _labels(rows)
    size = rows.timeline_model.rowCount(rows.timeline_model.index(1, 0))

    rows.set_expanded(1, True)

    labels = _labels(rows)
    assert labels[:2] == groups[:2]
    assert labels[2 + size :] == groups[2:]
    assert rows.depth(2) == 1
    assert not rows.is_group(2)

    rows.set_expanded(1, False)
    assert _labels(rows) == groups


def test_reopening_a_group_finds_its_subgroups_as_they_were(rows: VisibleRowsModel) -> None:
    rows.timeline_model.set_grouping(["Extension", "ParentPath"])
    rows.set_expanded(0, True)
    rows.set_expanded(1, True)
    expected = _labels(rows)
    rows.set_expanded(0, False)
    rows.set_expanded(0, True)
    assert _labels(rows) == expected


def test_random_expansions_match_a_walk_of_the_tree(rows: VisibleRowsModel) -> None:
    source = rows.timeline_model
    source.set_grouping(["Extension", "ParentPath"])
    open_groups: set[tuple[str, ...]] = set()
    rng = random.Random(0)

    def walk(parent: QModelIndex, path: tuple[str, ...]) -> list[tuple[tuple[str, ...], int]]:
        found = []
        for row in range(source.rowCount(parent)):
            index = source.index(row, 0, parent)
            here = (*path, index.data())
            found.append((here, len(path)))
            if here in open_groups:
                found += walk(index, here)
        return found

    for _step in range(40):
        visible = walk(QModelIndex(), ())
        assert [(path[-1], depth) for path, depth in visible] == [
            (rows.index(row, 0).data(), rows.depth(row)) for row in range(rows.rowCount())
        ]
        row = rng.choice([r for r in range(rows.rowCount()) if rows.is_group(r)])
        open_groups ^= {visible[row][0]}
        rows.set_expanded(row, not rows.is_expanded(row))


def test_regrouping_starts_collapsed(rows: VisibleRowsModel) -> None:
    rows.timeline_model.set_grouping(["Extension"])
    rows.set_expanded(0, True)
    rows.timeline_model.set_grouping(["ParentPath"])
    assert all(rows.is_group(row) for row in range(rows.rowCount()))


def test_sorting_keeps_groups_open(rows: VisibleRowsModel) -> None:
    source = rows.timeline_model
    source.set_grouping(["Extension"])
    rows.set_expanded(1, True)
    count = rows.rowCount()
    source.apply_sort(source.find_sort("EntryNumber", descending=True))
    assert rows.rowCount() == count
    assert rows.is_expanded(1)
    entries = [int(rows.index(row, 0).data()) for row in range(2, 2 + source.rowCount(source.index(1, 0)))]
    assert entries == sorted(entries, reverse=True)

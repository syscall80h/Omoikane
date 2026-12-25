from __future__ import annotations

import csv
from pathlib import Path

import polars as pl
import pytest

from omoikane.core import csv_export
from omoikane.core.csv_export import export_csv
from omoikane.core.data_loader import load_csv

SAMPLE_CSV = Path(__file__).parent.parent / "testdata" / "sample_mftecmd.csv"


def _read(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def test_exporting_everything_reproduces_the_source(tmp_path: Path) -> None:
    out = tmp_path / "out.csv"
    assert export_csv(load_csv(SAMPLE_CSV), None, out) == 300
    assert _read(out) == _read(SAMPLE_CSV)


def test_special_characters_survive(tmp_path: Path) -> None:
    rows = [["Name", "Note"], ["é, “x”", 'say "hi"'], ["two\nlines", ""], ["007", "=1+1"]]
    source = tmp_path / "source.csv"
    with source.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)
    out = tmp_path / "out.csv"
    export_csv(load_csv(source), None, out)
    assert _read(out) == rows
    assert load_csv(out).columns == ["Name", "Note"]


def test_rows_are_written_in_the_requested_order_across_chunks(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(csv_export, "_CHUNK_ROWS", 3)
    monkeypatch.setattr(csv_export, "_SLICE_ROWS", 40)
    wanted = [299, 0, 150, 7, 8, 200, 1]
    out = tmp_path / "out.csv"
    export_csv(load_csv(SAMPLE_CSV), pl.Series(wanted, dtype=pl.UInt32), out)
    source = _read(SAMPLE_CSV)
    assert _read(out) == [source[0], *(source[i + 1] for i in wanted)]


def test_exporting_no_rows_writes_the_header(tmp_path: Path) -> None:
    out = tmp_path / "out.csv"
    assert export_csv(load_csv(SAMPLE_CSV), pl.Series([], dtype=pl.UInt32), out) == 0
    assert _read(out) == _read(SAMPLE_CSV)[:1]


def test_the_source_file_is_never_overwritten(tmp_path: Path) -> None:
    source = tmp_path / "source.csv"
    source.write_bytes(SAMPLE_CSV.read_bytes())
    link = tmp_path / "link.csv"
    link.hardlink_to(source)
    timeline = load_csv(source)
    for path in (source, link):
        with pytest.raises(ValueError, match="being analyzed"):
            export_csv(timeline, None, path)
    assert source.read_bytes() == SAMPLE_CSV.read_bytes()


def test_a_failed_export_leaves_the_previous_file_untouched(tmp_path: Path, monkeypatch) -> None:
    out = tmp_path / "out.csv"
    out.write_text("previous")

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(csv_export, "_read_rows", fail)
    with pytest.raises(OSError, match="disk full"):
        export_csv(load_csv(SAMPLE_CSV), None, out)
    assert [p.name for p in tmp_path.iterdir()] == ["out.csv"]
    assert out.read_text() == "previous"

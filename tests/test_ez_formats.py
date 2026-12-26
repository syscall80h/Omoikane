"""Detection and loading of EvtxECmd, PECmd and MFTECmd $J CSVs."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

import pytest

from omoikane.core.data_loader import load_csv, matching_row_ids
from omoikane.core.filters import ColumnFilter, FilterOperator, FilterSet, build_expression
from omoikane.core.schema_mapping import ToolType, detect_schema, get_date_columns, get_dtype_overrides

# Full header rows, as written by the tools.
HEADERS = {
    ToolType.MFTECMD_J: (
        "Name,Extension,EntryNumber,SequenceNumber,ParentEntryNumber,ParentSequenceNumber,ParentPath,"
        "UpdateSequenceNumber,UpdateTimestamp,UpdateReasons,FileAttributes,OffsetToData,SourceFile"
    ),
    ToolType.EVTXECMD: (
        "RecordNumber,EventRecordId,TimeCreated,EventId,Level,Provider,Channel,ProcessId,ThreadId,Computer,"
        "ChunkNumber,UserId,MapDescription,UserName,RemoteHost,PayloadData1,PayloadData2,PayloadData3,"
        "PayloadData4,PayloadData5,PayloadData6,ExecutableInfo,HiddenRecord,SourceFile,Keywords,"
        "ExtraDataOffset,Payload,RenderingInfo"
    ),
    ToolType.PECMD: (
        "Note,SourceFilename,SourceCreated,SourceModified,SourceAccessed,ExecutableName,FullPath,PathValidated,"
        "Hash,Size,Version,RunCount,LastRun,PreviousRun0,PreviousRun1,PreviousRun2,PreviousRun3,PreviousRun4,"
        "PreviousRun5,PreviousRun6,Volume0Name,Volume0Serial,Volume0Created,Volume1Name,Volume1Serial,"
        "Volume1Created,Directories,FilesLoaded,ParsingError"
    ),
    ToolType.PECMD_TIMELINE: "RunTime,ExecutableName,SourceFilename,PathValidated",
}

# The date column to filter on, and how the tool writes it by default.
DATES = {
    ToolType.MFTECMD_J: ("UpdateTimestamp", "2019-04-08 04:47:06.7095701"),
    ToolType.EVTXECMD: ("TimeCreated", "2019-04-08 04:47:06.7095701"),
    ToolType.PECMD: ("LastRun", "2019-04-08 04:47:06"),
    ToolType.PECMD_TIMELINE: ("RunTime", "2019-04-08 04:47:06"),
}


@pytest.mark.parametrize("tool_type", HEADERS)
def test_load_and_filter_by_date(tmp_path: Path, tool_type: ToolType) -> None:
    headers = HEADERS[tool_type].split(",")
    column, date = DATES[tool_type]
    numeric = get_dtype_overrides(tool_type)
    path = tmp_path / "export.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerow({name: "7" if name in numeric else "x" for name in headers} | {column: date})
        writer.writerow({name: "" for name in headers})

    timeline = load_csv(path)

    assert timeline.tool_type is tool_type
    assert timeline.columns == headers
    assert timeline.row_count() == 2
    assert column in get_date_columns(tool_type)
    date_range = (datetime(2019, 4, 8), datetime(2019, 4, 9))
    filters = FilterSet(column_filters=[ColumnFilter(column, FilterOperator.DATE_RANGE, date_range)])
    matches = matching_row_ids(timeline.lazy_frame, build_expression(filters, timeline.columns))
    assert matches.to_list() == [0]


def test_missing_optional_columns_do_not_prevent_loading(tmp_path: Path) -> None:
    path = tmp_path / "old.csv"
    headers = "RecordNumber,EventRecordId,TimeCreated,EventId,Provider,Channel,PayloadData1"
    path.write_text(f"{headers}\n1,1,2019-04-08 04:47:06,4624,p,c,d\n")
    assert detect_schema(headers.split(",")) is ToolType.EVTXECMD
    assert load_csv(path).row_count() == 1


def test_evtxecmd_payload_is_kept_as_written(tmp_path: Path) -> None:
    payload = '{"EventData": {"Data": "a, \\"b\\""}}\n<x y="1,2"/>'
    headers = HEADERS[ToolType.EVTXECMD].split(",")
    path = tmp_path / "evtx.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers, restval="")
        writer.writeheader()
        writer.writerow({"Payload": payload})

    frame = load_csv(path).lazy_frame.collect()

    assert frame.height == 1
    assert frame["Payload"][0] == payload

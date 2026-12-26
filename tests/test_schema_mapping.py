from __future__ import annotations

from omoikane.core.schema_mapping import MFTECMD_HEADERS, ToolType, detect_schema


def test_detect_schema_recognizes_full_mftecmd_headers() -> None:
    assert detect_schema(MFTECMD_HEADERS) is ToolType.MFTECMD


def test_detect_schema_recognizes_partial_mftecmd_headers() -> None:
    partial = [
        "EntryNumber",
        "SequenceNumber",
        "ParentEntryNumber",
        "ParentPath",
        "FileName",
        "Created0x10",
        "Created0x30",
        "LastModified0x10",
        "SomeNewColumnFromALaterVersion",
    ]
    assert detect_schema(partial) is ToolType.MFTECMD


def test_detect_schema_returns_unknown_for_unrelated_headers() -> None:
    assert detect_schema(["Name", "Age", "City"]) is ToolType.UNKNOWN


def test_detect_schema_recognizes_super_timeline() -> None:
    headers = "datetime,timestamp_desc,source,source_long,message,parser,display_name,tag".split(",")
    assert detect_schema(headers) is ToolType.PLASO
    assert detect_schema(["datetime", "message", "parser"]) is ToolType.UNKNOWN


def test_detect_schema_returns_unknown_for_empty_headers() -> None:
    assert detect_schema([]) is ToolType.UNKNOWN

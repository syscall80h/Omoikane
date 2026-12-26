"""Detection of EZ Tools and super timeline CSV formats by header inspection."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum

import polars as pl


class ToolType(str, Enum):
    MFTECMD = "mftecmd"
    MFTECMD_J = "mftecmd_j"
    EVTXECMD = "evtxecmd"
    PECMD = "pecmd"
    PECMD_TIMELINE = "pecmd_timeline"
    PLASO = "plaso"
    UNKNOWN = "unknown"


# Full column order produced by MFTECmd for $MFT CSV output, taken from
# MFTECmd/MFTRecordOut.cs (EricZimmerman/MFTECmd, property declaration order).
MFTECMD_HEADERS: tuple[str, ...] = (
    "EntryNumber",
    "SequenceNumber",
    "ParentEntryNumber",
    "ParentSequenceNumber",
    "InUse",
    "ParentPath",
    "FileName",
    "Extension",
    "IsDirectory",
    "HasAds",
    "IsAds",
    "FileSize",
    "Created0x10",
    "Created0x30",
    "LastModified0x10",
    "LastModified0x30",
    "LastRecordChange0x10",
    "LastRecordChange0x30",
    "LastAccess0x10",
    "LastAccess0x30",
    "UpdateSequenceNumber",
    "LogfileSequenceNumber",
    "SecurityId",
    "ZoneIdContents",
    "SiFlags",
    "ObjectIdFileDroid",
    "ReparseTarget",
    "ReferenceCount",
    "NameType",
    "LoggedUtilStream",
    "Timestomped",
    "uSecZeros",
    "Copied",
    "FnAttributeId",
    "OtherAttributeId",
    "SourceFile",
    "ResidentDataBase64",
    "ResidentDataHex",
    "ResidentDataASCII",
)

# Subset of headers that reliably identifies an MFTECmd CSV even if the
# EZ Tools version adds/removes trailing columns.
_MFTECMD_SIGNATURE_COLUMNS: frozenset[str] = frozenset(
    {
        "EntryNumber",
        "SequenceNumber",
        "ParentEntryNumber",
        "ParentPath",
        "FileName",
        "Created0x10",
        "Created0x30",
        "LastModified0x10",
    }
)

# Default columns of Plaso's `psort -o dynamic`, which RSTimeline also writes.
_PLASO_SIGNATURE_COLUMNS: frozenset[str] = frozenset(
    {"datetime", "timestamp_desc", "source", "source_long", "message", "parser"}
)

# Timestamp columns (stored as raw Utf8 in the Parquet cache, see
# MFTECMD_DTYPES below), eligible for date-range filtering.
MFTECMD_DATE_COLUMNS: frozenset[str] = frozenset(
    {
        "Created0x10",
        "Created0x30",
        "LastModified0x10",
        "LastModified0x30",
        "LastRecordChange0x10",
        "LastRecordChange0x30",
        "LastAccess0x10",
        "LastAccess0x30",
    }
)

# strptime format for the above columns, e.g. "2019-04-08 04:47:06.709570".
MFTECMD_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S%.f"

# Columns stored as numbers, so that grouping sorts them numerically. Every
# column not listed here is stored as the raw CSV text, including timestamps
# and True/False flags (filters must match what the grid displays).
MFTECMD_DTYPES: dict[str, pl.DataType] = {
    "EntryNumber": pl.UInt32,
    "SequenceNumber": pl.UInt16,
    "ParentEntryNumber": pl.UInt32,
    "ParentSequenceNumber": pl.UInt16,
    "FileSize": pl.UInt64,
    "UpdateSequenceNumber": pl.Int64,
    "LogfileSequenceNumber": pl.Int64,
    "SecurityId": pl.Int64,
    "ReferenceCount": pl.Int64,
    "FnAttributeId": pl.Int64,
    "OtherAttributeId": pl.Int64,
}


# The signatures below only name columns that identify a format; the other
# columns vary more between versions.

# MFTECmd $J CSV (MFTECmd/JEntryOut.cs).
_J_SIGNATURE_COLUMNS: frozenset[str] = frozenset(
    {"EntryNumber", "UpdateSequenceNumber", "UpdateTimestamp", "UpdateReasons"}
)
_J_DTYPES: dict[str, pl.DataType] = {
    "EntryNumber": pl.UInt64,
    "SequenceNumber": pl.UInt32,
    "ParentEntryNumber": pl.UInt64,
    "ParentSequenceNumber": pl.UInt32,
    "UpdateSequenceNumber": pl.UInt64,
    "OffsetToData": pl.Int64,
}

# EvtxECmd CSV (EvtxECmd/EventRecordCsvWriter.cs in EricZimmerman/evtx).
_EVTXECMD_SIGNATURE_COLUMNS: frozenset[str] = frozenset(
    {"RecordNumber", "EventRecordId", "TimeCreated", "EventId", "Provider", "Channel", "PayloadData1"}
)
# EventRecordId is left as text: EvtxECmd does not type it as a number.
_EVTXECMD_DTYPES: dict[str, pl.DataType] = {
    "RecordNumber": pl.Int64,
    "EventId": pl.Int64,
    "ProcessId": pl.Int64,
    "ThreadId": pl.Int64,
    "ChunkNumber": pl.Int64,
    "ExtraDataOffset": pl.Int64,
}

# PECmd main and timeline CSVs (CsvOut and CsvOutTl in PECmd/Program.cs).
_PECMD_SIGNATURE_COLUMNS: frozenset[str] = frozenset(
    {"SourceFilename", "ExecutableName", "RunCount", "LastRun", "PreviousRun0"}
)
_PECMD_DTYPES: dict[str, pl.DataType] = {"Size": pl.Int64, "RunCount": pl.Int64}
_PECMD_DATE_COLUMNS: frozenset[str] = frozenset(
    {"SourceCreated", "SourceModified", "SourceAccessed", "LastRun", "Volume0Created", "Volume1Created"}
    | {f"PreviousRun{i}" for i in range(7)}
)
_PECMD_TIMELINE_SIGNATURE_COLUMNS: frozenset[str] = frozenset({"RunTime", "ExecutableName"})


@dataclass(frozen=True)
class _Schema:
    signature: frozenset[str]
    date_columns: frozenset[str]
    dtypes: dict[str, pl.DataType] = field(default_factory=dict)


# In order of detection.
_SCHEMAS: dict[ToolType, _Schema] = {
    ToolType.MFTECMD: _Schema(_MFTECMD_SIGNATURE_COLUMNS, MFTECMD_DATE_COLUMNS, MFTECMD_DTYPES),
    ToolType.MFTECMD_J: _Schema(_J_SIGNATURE_COLUMNS, frozenset({"UpdateTimestamp"}), _J_DTYPES),
    ToolType.EVTXECMD: _Schema(_EVTXECMD_SIGNATURE_COLUMNS, frozenset({"TimeCreated"}), _EVTXECMD_DTYPES),
    ToolType.PECMD: _Schema(_PECMD_SIGNATURE_COLUMNS, _PECMD_DATE_COLUMNS, _PECMD_DTYPES),
    ToolType.PECMD_TIMELINE: _Schema(_PECMD_TIMELINE_SIGNATURE_COLUMNS, frozenset({"RunTime"})),
    ToolType.PLASO: _Schema(_PLASO_SIGNATURE_COLUMNS, frozenset({"datetime"})),
}


def detect_schema(headers: Iterable[str]) -> ToolType:
    """Identify the format of the tool that produced a CSV from its header row."""
    header_set = set(headers)
    for tool_type, schema in _SCHEMAS.items():
        if schema.signature <= header_set:
            return tool_type
    return ToolType.UNKNOWN


def get_dtype_overrides(tool_type: ToolType) -> dict[str, pl.DataType]:
    """Return the polars dtype overrides to apply for a given tool type."""
    schema = _SCHEMAS.get(tool_type)
    return dict(schema.dtypes) if schema else {}


def get_date_columns(tool_type: ToolType) -> frozenset[str]:
    """Return the columns eligible for date-range filtering for a given tool type."""
    schema = _SCHEMAS.get(tool_type)
    return schema.date_columns if schema else frozenset()

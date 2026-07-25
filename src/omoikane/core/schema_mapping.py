"""Detection of EZ Tools CSV formats by header inspection."""

from __future__ import annotations

from collections.abc import Iterable
from enum import Enum

import polars as pl


class ToolType(str, Enum):
    MFTECMD = "mftecmd"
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

# Timestamp columns (stored as raw Utf8 in the Parquet cache, see
# MFTECMD_DTYPES below), eligible for date-range filtering in phase 2.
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

# Explicit dtype overrides for columns where polars' default type inference
# would be ambiguous or wrong. Columns not listed here (in particular the
# Created0x*/LastModified0x*/... timestamp columns) are left to polars'
# inference, which yields Utf8 since scan_csv does not parse dates by default.
MFTECMD_DTYPES: dict[str, pl.DataType] = {
    "EntryNumber": pl.UInt32,
    "SequenceNumber": pl.UInt16,
    "ParentEntryNumber": pl.UInt32,
    "ParentSequenceNumber": pl.UInt16,
    "InUse": pl.Boolean,
    "IsDirectory": pl.Boolean,
    "HasAds": pl.Boolean,
    "IsAds": pl.Boolean,
    "FileSize": pl.UInt64,
    "Timestomped": pl.Boolean,
    "uSecZeros": pl.Boolean,
    "Copied": pl.Boolean,
}


def detect_schema(headers: Iterable[str]) -> ToolType:
    """Identify the EZ Tools format that produced a CSV from its header row."""
    header_set = set(headers)
    if _MFTECMD_SIGNATURE_COLUMNS.issubset(header_set):
        return ToolType.MFTECMD
    return ToolType.UNKNOWN


def get_dtype_overrides(tool_type: ToolType) -> dict[str, pl.DataType]:
    """Return the polars dtype overrides to apply for a given tool type."""
    if tool_type is ToolType.MFTECMD:
        return dict(MFTECMD_DTYPES)
    return {}


def get_date_columns(tool_type: ToolType) -> frozenset[str]:
    """Return the columns eligible for date-range filtering for a given tool type."""
    if tool_type is ToolType.MFTECMD:
        return MFTECMD_DATE_COLUMNS
    return frozenset()

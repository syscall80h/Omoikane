"""Shared test fixtures: synthetic MFTECmd CSV generation."""

from __future__ import annotations

import csv
import os
import random
from pathlib import Path

import pytest

from omoikane.core.schema_mapping import MFTECMD_HEADERS

_EXTENSIONS = ["txt", "docx", "pdf", "exe", "dll", "jpg", "log", "ini", "db", ""]
_PARENT_PATHS = [
    r".\Users\alice\Documents",
    r".\Users\alice\Desktop",
    r".\Users\alice\Downloads",
    r".\Windows\System32",
    r".\Windows\System32\config",
    r".\ProgramData\Acme",
]
_NAME_TYPES = ["Win32", "Win32 | DOS", "DOS", "POSIX"]
_SI_FLAGS = ["Archive", "Hidden, System", "Archive, ReadOnly", "Normal"]


def _random_timestamp(rng: random.Random) -> str:
    year = rng.randint(2015, 2024)
    month = rng.randint(1, 12)
    day = rng.randint(1, 28)
    hour = rng.randint(0, 23)
    minute = rng.randint(0, 59)
    second = rng.randint(0, 59)
    microsecond = rng.randint(0, 999999)
    return f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{second:02d}.{microsecond:06d}"


def generate_mftecmd_row(row_index: int, rng: random.Random) -> dict[str, str]:
    """Build a single synthetic but structurally realistic MFTECmd CSV row."""
    entry_number = row_index + 5
    extension = rng.choice(_EXTENSIONS)
    file_name = f"file_{row_index:07d}{'.' + extension if extension else ''}"
    is_directory = rng.random() < 0.02
    created_0x10 = _random_timestamp(rng)

    return {
        "EntryNumber": str(entry_number),
        "SequenceNumber": str(rng.randint(1, 5)),
        "ParentEntryNumber": str(rng.randint(5, 20)),
        "ParentSequenceNumber": str(rng.randint(1, 5)),
        "InUse": str(rng.random() > 0.05),
        "ParentPath": rng.choice(_PARENT_PATHS),
        "FileName": file_name,
        "Extension": extension,
        "IsDirectory": str(is_directory),
        "HasAds": str(False),
        "IsAds": str(False),
        "FileSize": str(0 if is_directory else rng.randint(0, 50_000_000)),
        "Created0x10": created_0x10,
        "Created0x30": created_0x10,
        "LastModified0x10": _random_timestamp(rng),
        "LastModified0x30": _random_timestamp(rng),
        "LastRecordChange0x10": _random_timestamp(rng),
        "LastRecordChange0x30": _random_timestamp(rng),
        "LastAccess0x10": _random_timestamp(rng),
        "LastAccess0x30": _random_timestamp(rng),
        "UpdateSequenceNumber": str(rng.randint(0, 2**31)),
        "LogfileSequenceNumber": str(rng.randint(0, 2**31)),
        "SecurityId": str(rng.randint(1, 5000)),
        "ZoneIdContents": "",
        "SiFlags": rng.choice(_SI_FLAGS),
        "ObjectIdFileDroid": "",
        "ReparseTarget": "",
        "ReferenceCount": "1",
        "NameType": rng.choice(_NAME_TYPES),
        "LoggedUtilStream": "",
        "Timestomped": str(False),
        "uSecZeros": str(False),
        "Copied": str(False),
        "FnAttributeId": str(rng.randint(0, 3)),
        "OtherAttributeId": str(rng.randint(-1, 3)),
        "SourceFile": r"C:\evidence\image.raw\$MFT",
        "ResidentDataBase64": "",
        "ResidentDataHex": "",
        "ResidentDataASCII": "",
    }


def write_mftecmd_csv(path: Path, n_rows: int, seed: int = 42) -> Path:
    """Write a synthetic MFTECmd-format CSV with `n_rows` data rows."""
    rng = random.Random(seed)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(MFTECMD_HEADERS))
        writer.writeheader()
        for row_index in range(n_rows):
            writer.writerow(generate_mftecmd_row(row_index, rng))
    return path


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path) -> None:
    """Keep tests away from the user's remembered choices."""
    from PySide6.QtCore import QSettings

    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(tmp_path / "settings"))


@pytest.fixture(scope="session")
def qapp():
    """A QApplication that needs no display."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])

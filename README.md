# Omoikane

A desktop viewer for forensic timelines. Open a CSV exported by
[MFTECmd](https://github.com/EricZimmerman/MFTECmd), then filter it and group it
by any column to find what matters.

Omoikane is inspired by Eric Zimmerman's Timeline Explorer. It is written in
Python with [Qt](https://doc.qt.io/qtforpython-6/) for the interface and
[Polars](https://pola.rs) for the queries, and is meant for files too large to
hold in memory.

## Getting started

You need Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/syscall80h/Omoikane.git
cd Omoikane
uv run omoikane
```

Then open a file with **File → Open CSV...** (`Ctrl+O`). To try it without a real
case, use `testdata/sample_mftecmd.csv`, which contains 300 synthetic rows.

On a minimal Linux install, Qt may fail to start with an error about
`libEGL.so.1`. On Debian and Ubuntu, `sudo apt install libegl1` provides it.

## Using it

### Filter

- **Search all columns** with the top field; press Enter to apply. It can match a
  regex, ignore case, or both.
- **Filter one column** with the row below: *contains*, *equals*, *matches regex*
  or *is between* (dates). These filters are case sensitive.
- Filters add up: a row must match all of them. Each active column filter is shown
  as a chip; click it to remove it.
- `Ctrl+E` clears every filter and keeps the selected row in view, so you can see
  what happened around a match. The selection is not kept while rows are grouped.

Regexes use [Rust's syntax](https://docs.rs/regex/latest/regex/#syntax), which has
no look-around or backreferences.

### Group

Drag a column header to the box above the grid to group by that column. Drag more
headers to nest further levels, for example by extension and then by parent path.
Remove a level with its close button, or double-click the empty part of the box to
remove them all.

## Supported files

| File | Support |
| --- | --- |
| MFTECmd `$MFT` CSV | Recognized from its headers. Numbers sort as numbers, and date ranges are offered on timestamp columns. |
| Any other comma-separated UTF-8 CSV | Every column is treated as text, so groups sort alphabetically. Date ranges work on values like `2019-04-08 04:47:06.709570`. |

## Your evidence

The original CSV is only read, never modified.

The first time you open a file, Omoikane converts it to a Parquet copy, which it
reuses until the CSV is moved or changed. **These copies contain the full data and
are never deleted automatically.** Delete the folder when you close a case:

| System | Location |
| --- | --- |
| Linux, macOS | `~/.cache/omoikane/parquet_cache` (or under `$XDG_CACHE_HOME`, if set) |
| Windows | `%LOCALAPPDATA%\omoikane\parquet_cache` |

## Current limitations

- Rows cannot be sorted by clicking a column header, and results cannot be exported.
- The window freezes briefly while a large file is laid out: about 2 seconds per
  million rows, each time the ungrouped view is loaded or refreshed.

## Development

```sh
uv run pytest
```

The tests do not need a display.

| Path | Contents |
| --- | --- |
| `src/omoikane/core` | CSV loading, Parquet cache, format detection, filter expressions |
| `src/omoikane/models` | Qt model that fetches rows and groups in small windows |
| `src/omoikane/ui` | Main window, filter bar, grouping box, grid and theme |

To support another tool's CSV, add it to `src/omoikane/core/schema_mapping.py`
(signature headers, numeric columns, date columns), then give it a display name in
`_TOOL_LABELS` in `src/omoikane/ui/main_window.py`.

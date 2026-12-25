# Omoikane

A desktop viewer for forensic timelines. Open a CSV exported by
[MFTECmd](https://github.com/EricZimmerman/MFTECmd), then filter it and group it
by any column to find what matters.

Omoikane is inspired by Eric Zimmerman's Timeline Explorer and aims to go further,
starting with file size: a 10-million-row, 4 GB CSV takes about 12 seconds to open
the first time, then opens instantly and scrolls smoothly. It is written in
Python with [Qt](https://doc.qt.io/qtforpython-6/) for the interface and
[Polars](https://pola.rs) for the queries.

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
Click a group's arrow or double-click it to open it, or use the Left and Right keys.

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
reuses until the CSV is moved or changed. **These copies contain the full data.**
They are readable only by your user account on Linux and macOS, and:

- a copy not opened for 7 days is deleted the next time Omoikane starts;
- **File → Delete Cached Copies...** deletes all of them immediately, for example
  when you close a case. This is a normal deletion, not a secure wipe.

They are stored here:

| System | Location |
| --- | --- |
| Linux, macOS | `~/.cache/omoikane/parquet_cache` (or under `$XDG_CACHE_HOME`, if set) |
| Windows | `%LOCALAPPDATA%\omoikane\parquet_cache` |

## Current limitations

- Rows cannot be sorted by clicking a column header, and results cannot be exported.
- Searching all columns reads the whole file: about 6 seconds for 10 million rows.
- Grouping by a column where almost every value is different freezes the window
  while groups are counted: about 4 seconds for 10 million rows.

## Development

```sh
uv run pytest
```

The tests do not need a display.

| Path | Contents |
| --- | --- |
| `src/omoikane/core` | CSV loading, Parquet cache, format detection, filter expressions |
| `src/omoikane/models` | Qt models that fetch rows and groups in small windows |
| `src/omoikane/ui` | Main window, filter bar, grouping box, grid and theme |

To support another tool's CSV, add it to `src/omoikane/core/schema_mapping.py`
(signature headers, numeric columns, date columns), then give it a display name in
`_TOOL_LABELS` in `src/omoikane/ui/main_window.py`.

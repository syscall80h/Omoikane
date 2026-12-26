# Omoikane

A desktop viewer for forensic timelines. Open a CSV exported by
[MFTECmd](https://github.com/EricZimmerman/MFTECmd),
[EvtxECmd](https://github.com/EricZimmerman/evtx) or
[PECmd](https://github.com/EricZimmerman/PECmd), then filter, sort and group
it by any column to find what matters, and export the result.

Omoikane is inspired by Eric Zimmerman's Timeline Explorer and aims to go further,
starting with file size: a 10-million-row, 4 GB CSV takes about 15 seconds to open
the first time, then opens instantly and scrolls smoothly. It is written in
Python with [Qt](https://doc.qt.io/qtforpython-6/) for the interface and
[Polars](https://pola.rs) for the queries.

## Getting started

### Download

Get the archive for your system from the
[releases page](https://github.com/syscall80h/Omoikane/releases) and extract it.
Python is not needed.

| System | Archive | Start |
| --- | --- | --- |
| Windows, 64-bit | `omoikane-windows-x86_64.zip` | `omoikane\omoikane.exe` |
| Linux, 64-bit, with glibc 2.35 or later (Ubuntu 22.04, Debian 12) | `omoikane-linux-x86_64.tar.gz` | `omoikane/omoikane` |

Keep the files of the folder together: the application needs them. It is not signed,
so Windows may ask for a confirmation the first time.

### Run from source

You need Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/syscall80h/Omoikane.git
cd Omoikane
uv run omoikane
```

### Open a file

Open a file with **File → Open CSV...** (`Ctrl+O`). To try it without a real
case, use `testdata/sample_mftecmd.csv`, which contains 300 synthetic rows.

On a minimal Linux install, Qt may fail to start with an error about
`libEGL.so.1`. On Debian and Ubuntu, `sudo apt install libegl1` provides it.

## Using it

### Filter

- **Search all columns** with the top field; press Enter to apply. It can match a
  regex, ignore case, or both.
- **Filter one column** with the row below: *contains*, *equals*, *matches regex*
  or *is between* (dates). These filters are case sensitive.
- **Pick values** with the funnel in a column header: tick the values to keep,
  then *Apply*.
- Filters add up: a row must match all of them. Each active column filter is shown
  as a chip; click it to remove it.
- `Ctrl+E` clears every filter and keeps the selected row in view, so you can see
  what happened around a match. The selection is not kept while rows are grouped.

Regexes use [Rust's syntax](https://docs.rs/regex/latest/regex/#syntax), which has
no look-around or backreferences.

### Sort

Click a column header to sort by it, again to reverse the order, and a third time to
return to the order of the file. The selected row stays selected and in view: find
an event with a filter, clear it with `Ctrl+E`, then sort by date to see what
happened just before and after.

Empty values always come last. Columns that contain only numbers sort as numbers;
other values sort as text, which is chronological for dates written like
`2019-04-08 04:47:06`. While rows are grouped, sorting applies inside each group.

### Group

Drag a column header to the box above the grid to group by that column. Drag more
headers to nest further levels, for example by extension and then by parent path.
Click a group's arrow or double-click it to open it, or use the Left and Right keys.

Remove a level with its close button, or double-click the empty part of the box to
remove them all.

### Theme

*View > Theme* switches between the Omoikane and Catppuccin colors, light, dark or
following the system. The choice is remembered.

### Read a cell

Double-click a cell, or press `Enter`, to open its whole content in a window, where
it can be selected and copied.

`Ctrl+C` copies the selected cell, under the name of its column. Untick *Edit >
Copy Cells with Headers* to copy the value alone.

### Export

**File → Export Rows to CSV...** (`Ctrl+S`) writes the rows matching the current
filters, in the current sort order, with all their columns. Grouping does not affect
the export. The file being analyzed cannot be overwritten.

## Supported files

| File | Support |
| --- | --- |
| MFTECmd `$MFT` CSV | Recognized from its headers. Date ranges are offered on timestamp columns. |
| MFTECmd `$J` CSV | Recognized from its headers. Date ranges are offered on `UpdateTimestamp`. |
| EvtxECmd CSV | Recognized from its headers. Date ranges are offered on `TimeCreated`. |
| PECmd CSV and its `_Timeline` CSV | Recognized from their headers. Date ranges are offered on timestamp columns. |
| Super timeline of [RSTimeline](https://github.com/syscall80h/RSTimeline) or Plaso (`psort -o dynamic`) | Recognized from its headers. Rows are colored by type of artifact. Date ranges are offered on `datetime`. |
| Any other UTF-8 CSV, separated by commas, semicolons, tabs or `\|` | Every column is treated as text, so groups are listed alphabetically. Date ranges work on values like `2019-04-08 04:47:06.709570` or `2019-04-08T04:47:06.709570+00:00`, and ignore the offset from UTC. |

### Colors of a super timeline

The color depends on the `parser` column:

| Color | Artifacts |
| --- | --- |
| Red | Program execution: Prefetch, Amcache, AppCompatCache, BAM, UserAssist, SRUM, Windows Timeline |
| Green | Opened files and folders: LNK files, jump lists, OLE files, shellbags, MRU lists |
| Orange | Web browsers: history, cookies, cache, downloads, typed URLs |
| Blue | Windows event logs |
| Purple | Other registry keys |
| None | File system (`$MFT`, `$J`, file times) and everything else |

The categories are defined in `src/omoikane/core/event_category.py`, their colors in
`src/omoikane/ui/theme.py`.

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

- Only one column can be sorted at a time.
- A sorted export takes about 7 seconds per million rows on a 10-million-row file,
  and cannot be cancelled. Unsorted, it takes about 1 second per million rows.
- Searching all columns reads the whole file: about 6 seconds for 10 million rows.
- Grouping by a column where almost every value is different freezes the window
  while groups are counted: about 4 seconds for 10 million rows.

## Development

```sh
uv run pytest
```

The tests do not need a display.

Every push to `main` publishes a release: GitHub Actions runs the tests, builds the
Windows and Linux applications, and tags them `v2.0.1`, `v2.0.2` and so on
(`.github/workflows/release.yml`). Nothing is published if a test fails.

To build the application for the system you are on, in `dist/omoikane`:

```sh
uv run pyinstaller --noconfirm --windowed --name omoikane --collect-data omoikane --specpath build src/omoikane/main.py
```

| Path | Contents |
| --- | --- |
| `src/omoikane/core` | CSV loading, Parquet cache, format detection, filter expressions, CSV export |
| `src/omoikane/models` | Qt models that fetch rows and groups in small windows |
| `src/omoikane/ui` | Main window, filter bar, grouping box, grid and theme |

To support another tool's CSV, add it to `src/omoikane/core/schema_mapping.py`
(signature headers, numeric columns, date columns), then give it a display name in
`_TOOL_LABELS` in `src/omoikane/ui/main_window.py`.

## License

Omoikane is under the [Apache License 2.0](LICENSE). The applications also contain
[Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html), under the LGPL version 3,
[Polars](https://github.com/pola-rs/polars), under the MIT license, and
[Python](https://www.python.org), under the PSF license. Their texts are in
[`licenses`](licenses).

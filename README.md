# Requirements Management Tool

A web GUI for the requirements of a project's document hierarchy. Import each
requirement document, trace every requirement to its parents, resolve what the
trace cannot close, assess Applicability and Compliance, take in new issues of
a document, and export the results. It runs on your own machine, in the
browser, with a database per installation.

**New here?** [docs/TRAINING.md](docs/TRAINING.md) is a one-hour training on a
realistic document set: bulk import, trace, Resolve, compliance, a new issue,
delivery. [docs/ERRORS.md](docs/ERRORS.md) explains every message the GUI
shows and how to fix it. This README is the reference.

The same engine also runs as a command line, without a database:
see [Command line](#command-line).

**All content in this repository is generic and fictional.** The requirement
documents are invented: `examples/training/` for the training, and the DEMO
set in `examples/` (mission "DEMO", instrument "INS"), whose
[README](examples/README.md) catalogues every case it covers, with the
results the GUI and the command line should produce. `examples/uvie/` adds
UVIE's own software requirements below it and walks through UVIE's workflow.
No real project data is included.

## Install and start

Python 3.10 or newer.

```bash
git clone https://github.com/UVIESPACE/Requirement-Management-Tool.git
cd Requirement-Management-Tool/gui
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py            # http://127.0.0.1:8000
```

On Windows: `.venv\Scripts\pip` and `.venv\Scripts\python run.py`.

`run.py` also takes `--host`, `--port` and `--reload` (restart on code
changes). Everything the GUI stores goes to `gui/data/`; for a separate
folder, for example to follow the training without touching your projects:
`RM_GUI_DATA_DIR=data/training .venv/bin/python run.py`.

## A typical session

1. Create a project.
2. Import each requirement document and give it a hierarchy level
   (0 = most abstract); **Import several files** takes them all at once.
   Create empty documents for requirements you write yourself.
3. Open **Resolve** and work through what the import could not trace.
4. Annotate Applicability and Compliance in the document tables.
5. When a new issue of a document arrives, import it over the old one and
   decide its conflicts on the review page.
6. Export from the **Export** tab.

## Import

- **Several files at once**: **Import several files** takes a whole selection
  and lists it once. Label and revision come from the file name
  (`DEMO-INST-RS-001_i2.0_…` → `DEMO-INST-RS-001`, `2.0`; `_I2R2` reads as
  `2.2`); a file whose document code or label matches a document updates
  it. After one confirmation the files import from the top level down, one
  after another.
  A file stops only where it needs a choice (a PDF's setup, a column without
  a target, a missing ID template, the review of an update), and the queue
  goes on once it is applied or skipped. One summary lists every file.
- **Formats**: xlsx / xls / xlsm, csv, pdf. A `.csv` file may be separated by
  `;`, `,` or tabs, in UTF-8 or cp1252. A `.csv_SEMICOLON` file is read with
  brace-delimited fields, the format LaTeX's `csvsimple` reads. A CSV line
  with more fields than the header stops the import with an error naming the
  line.
- **Sheet**: a workbook opens on the first sheet with an ID column (a
  specification's *Requirements Table*, not its *Introduction*).
- **Header row**: the row holding the column names, numbered as Excel numbers
  rows (for a CSV, its line). The rows above it, such as a title block or a
  row of column groups, are not read. **Re-analyze** after changing the sheet
  or the header row. An update opens on the sheet and header row its document
  was imported with.
- **Preview**: below the mapping, the first requirements as the import reads
  them with the settings on the page, in the fields the file fills. It updates
  as you change the mapping or the ID template, and counts the rows without an
  ID and the IDs on several rows: a wrong header row, ID column or template
  shows there before anything is imported. It writes nothing.
- **Column mapping** happens in the browser. Recognised columns come with a
  suggested field, preselected: change any of them, or set it to *skip*. The
  form asks about the rest. When several columns
  want the same field, the form says so and preselects the column named after
  the field; the others start on *skip*. On an update the form starts from the
  document's stored mapping, the one its last import applied: a column the
  stored mapping sends somewhere other than its automatic field (a re-map) is
  listed under *Columns to map* with its stored target.
- **ID template**: the RequirementID can be built from several source columns,
  e.g. `REQ-{Area}-{Number}`. A template replaces the file's own ID column,
  which it may use: `OIRD-{ID}` puts a prefix on the IDs of column `ID`.
- **PDF**: a setup step comes before the column mapping. You drop pages (title
  page, table of contents), trim the running header and footer, and pick a
  readout scheme: *table* for ruled tables, or *keyword-line* for documents
  that put each field on its own labelled line. A live preview shows what the
  current settings extract.
- **New issue**: importing a new revision diffs the file field by field
  against the database. Requirements that vanished are marked deleted, never
  dropped; one the file also mentions nowhere (outside its ID and ParentID
  columns) is *lost*, an error in the document: always a conflict, and flagged
  until the next issue of the document resolves it. Rows the source itself
  marks as deleted (Title, Definition or Notes starting with "[DELETED]" or
  "deleted") are treated the same way. Only the columns the file carries are
  compared; a field the file has no column for keeps its stored value.
- **Remap**: the sheet, header row, mapping and ID template of each import are stored with
  the document, so a column that landed in the wrong field can be corrected
  under the document's Settings and the import re-run against the stored file.
  The field the column used to fill becomes a conflict on the review page:
  keep it or empty it.
- **Reference column**: a document's Settings also download the stored file
  in its own format (xlsx, csv, `.csv_SEMICOLON`) with one column, by default
  the one mapped to ParentID, rewritten from the current trace: each
  requirement's nearest traced parents (deleted ones marked `[DELETED]`),
  else `Created` when its ParentID says so, else `Untraced`. Nothing else in
  the file changes. [examples/uvie/README.md](examples/uvie/README.md) walks
  through this workflow.
- The **import summary** reports what happened: created, updated and deleted
  rows, resolved and unresolved parent references, duplicate IDs, tidied
  values, and what was decided on the review page (kept, taken from file,
  emptied, kept active, moved, skipped, and the unticked changes).

### The review page

Every update of an existing document shows what it would change before
anything is written. Who owns a field is read from the change log: a field
last written by an import (or never changed) belongs to the file, one edited
by hand or decided on a review page to you.

*Conflicts* come first, highlighted, each with a choice and no default:

| Conflict | Choices |
|---|---|
| a field you own that the file changes | keep current / take the file's |
| a field the previous import filled and this one no longer does | keep / empty |
| a *lost* requirement (absent and mentioned nowhere in the file; flagged in red at the top and on the summary) | keep active / mark deleted |
| a requirement you touched that the file deletes | keep active / mark deleted |
| a requirement you deleted that the file restores | keep deleted / restore |
| an ID another document owns (also for a new document, which otherwise is created at once) | skip / move here |

Below them the *plain changes*, ticked: file-owned fields, new requirements,
deletions and restores of untouched ones. **Apply** stays disabled until every
conflict has a choice.

Keeping a value over the file's, or unticking a change, writes a `review`
entry to the change log with the rejected value: the same value in a later
file is kept without asking ("kept by an earlier decision"), a different one
is a conflict again. Only the moved-ID and lost questions are asked on every
import. When more than half of the active requirements would be deleted (a
wrong file, sheet or ID column looks like that) the page opens with a warning.

The server plans the update again on **Apply**; a conflict without a choice,
or a change the page did not list (the document changed meanwhile), shows the
page again with those rows in red and writes nothing. A move here that also
restores or deletes the requirement shows that as a Status row. **Cancel**
returns to the import form, or to the document's Settings after a re-map.

## Requirement tables

- Requirements are viewed **per document**. There is no all-requirements
  table; the flowdown trace is the cross-document view.
- Filter by status (active / deleted / all), search ID, title and definition,
  sort, and group by applicability. Visible columns and column widths are a
  per-project preference kept in the browser.
- Applicability, Compliance, Compliance Notes, Definition and Notes are edited
  **inline**; every field is available on the edit form. New requirements can
  be created in any document, which is how internal documents are filled; the
  change log records their fields as created. Two saves of the same
  requirement from different pages: the second is refused ("saved elsewhere
  since"), nothing is lost.
- Parent and child IDs expand in place to show the linked requirements.
- **Consistency rule**: a requirement whose Applicability is `N` gets
  Compliance `-`. The rule is applied on every write, including imports.

Every requirement has the same 18 fields, the columns of the CSV export:

| Field | Description |
|-------|-------------|
| `ParentID` | Parent requirement identifier or identifiers |
| `RequirementID` | Unique requirement identifier |
| `Type` | Requirement type |
| `SubType` | Requirement subtype |
| `Title` | Short title |
| `Definition` | Full requirement text |
| `Notes` | Notes |
| `Remarks` | Remarks |
| `Responsibility` | Responsible owner or team |
| `SubSysApplicability` | Sub-system applicability |
| `Applicability` | Applicability scope |
| `Compliance` | Compliance value, usually `C`, `NC`, or `PC` |
| `ComplianceNotes` | Compliance details |
| `Verification` | Verification method |
| `VerificationNotes` | Verification details |
| `ReferenceDocument` | Source document reference |
| `OriginalESAIdentifier` | Original ESA requirement ID |
| `UpdatesMade` | Manual updates or changes |

## Traced Applicability and Compliance

Each table shows a requirement's own values and, in gray, the values traced
through the flowdown. Only the standard Applicability column is traced;
SubSysApplicability never is. A traced value is a button: a click copies it
into the row's own field, and **Save** stores it (`NC?` is copied as `NC`;
`TBD` and mixed values such as `N, Y` are not offered).

**Upward (↑)**, a requirement gets a *suggestion* rolled up from its
*implementers*: its live descendants in the most derived document level. It is
never stored or exported; copy or type it into the requirement's own field to
accept it.

| Implementers' Compliance | Suggested |
|--------------------------|-----------|
| all `C` | `C` |
| only `NC` | `NC` |
| no `C`, `NC` with `PC` or unassessed | `NC?`: most likely NC, review it |
| `C` mixed with `PC` or `NC` | `PC` |
| no `C`, only `PC` | `PC` |
| only not applicable | `-` |
| any other mix with an unassessed one | `TBD` |

Applicability rolls up to `Y` if any implementer applies, to `N` if every one
says it does not, and to `TBD` otherwise. A requirement that does not apply has
Compliance `-`.

**Downward (↓)**, a requirement shows what its ancestors say: worst-case
Compliance (`NC` > `PC` > `C`) and the union of their Applicability values.

Deleted requirements keep their trace links but carry no values, and a chain
stops at them.

## Flowdown trace

Parent references are resolved into links across the document hierarchy. The
trace view shows one row per leaf requirement with its ancestors in one column
per document (headed `L<n> · <label>`: n is the document's hierarchy level;
documents sorted by level, then by creation). The leaf itself is shown in bold
in its own document's column, above its ancestors in that document; the
download (`Level <n> (<label>)`) lists the same ancestors. Parents that do not
resolve within the project appear as external. Deleted requirements stay in
the trace, struck through.

## Resolve

One page for everything the trace could not close on its own:

- **Lost requirements** (red): the latest issue of their document dropped
  them and mentions them nowhere. Flagged, whatever the review page decided,
  until the next issue of the document resolves it. A red `lost` badge marks
  them in the requirement tables too.
- **Parent references to a deeper level** (red): a ParentID naming a
  requirement in a higher-numbered level than the child's. Level 3 takes
  parents in levels 0 to 3, never in 4 or 5, so it is not traced: an error in
  the source document. The same level and the same document trace as written.
- **Unresolved parent references**: decide per referenced ID whether it is a
  legitimate external requirement or belongs to a document still to be
  imported. The decision applies to every requirement naming that ID and
  survives re-imports.
- **Requirements without flowdown**: decide per requirement whether a flowdown
  still has to be established, or none is needed. The deepest level (below
  another one) has no flowdown by nature and is not listed.
- **Requirements without a parent**: below the top level, a requirement whose
  ParentID names nothing and does not say `Created`. For the deepest level
  this is the one check.
- **Check-only lists**, where the fix belongs in the source document: ParentID
  cells holding text that is not an identifier, parent references lost to a
  withdrawn requirement (with candidates for what replaced it), and Compliance
  or Applicability values containing line breaks or control characters.

Both reviews close automatically once the missing link exists.

## Superseded documents

Naming a document's successor under its Settings disables it: its requirements
are withdrawn and stay only as the record of what the old identifiers said. An
import does this automatically when the new document has taken over every
reference into an old one at the same level. The **Superseded** tab puts each
withdrawn requirement beside the one that replaced it, with a word-level diff
of the two texts.

## Glossary and change log

Import acronyms per project from CSV, Excel or LaTeX (`\newacronym`,
`\newglossaryentry`). Acronyms found in requirement text show their definition
on hover.

Every change, from an import or made by hand, is recorded per field with old
value, new value, source, timestamp and an optional note.

## Export

- **CSV** in the 18 fields above, per document or for the whole project. The
  default is semicolon-separated with standard quoting; the csvsimple buttons
  (`?profile=csvsimple`) write brace-delimited fields for LaTeX's `csvsimple`.
- **LaTeX**: by default a snippet of `\print…` macros to `\input` into a master
  document that provides the `pnptable` environment. `?standalone=1` gives a
  self-contained document that compiles on its own: it loads `inputenc` and
  writes symbols such as `Ω` as math commands. CSV and XLSX keep every
  character as it is; a LaTeX document reading such a CSV through `csvsimple`
  needs `inputenc` and `newunicodechar` for characters its font lacks.
- **Table downloads**: every table a page shows (document tables, Overview,
  flowdown trace, each Resolve list, Superseded, glossary, change log) as CSV
  or XLSX under `/projects/<slug>/export/table/<name>.csv|.xlsx`, with the
  page's filter, search and sort. Values are written as the page shows them,
  traced ↑/↓ values included. CSVs start with a byte order mark for Excel and
  write cells as they are (a cell starting with `=` may be read as a formula;
  use the XLSX).
- **Output settings** per project: write Applicability and Compliance in
  `Y`/`N` or `A`/`NA` vocabulary or as stored, with your own replacements on
  top. Exports write the entered values, never the ↑ suggestions.
- Deleted requirements are not exported. An export is **blocked**, not just
  warned about, if a requirement in scope would not appear in the output or a
  value cannot be represented in the chosen format.

## Configuration

Environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `RM_GUI_DATA_DIR` | `gui/data` | SQLite database, uploads, cache; a relative path is relative to the current folder |
| `RM_GUI_DB_URL` | `sqlite:///<data dir>/rm.sqlite3` | Any SQLAlchemy URL, e.g. MariaDB |
| `RM_GUI_RM_PATH` | `..` (repository root) | Location of the engine the GUI imports |

The data folder holds the database and every uploaded document. `gui/data/` is
ignored by git; delete it (with the GUI stopped) to reset everything.

## Known limits

- No user accounts or permissions. Run the GUI on your own machine, or behind
  something that provides login; do not expose it on a network
  (`--host 0.0.0.0`).
- Form posts are refused ("Cross-site request refused", 403) when their Origin
  or Referer names another address than the Host header. A reverse proxy that
  rewrites Host must be configured to keep it.
- A requirement ID exists once per project.
- Changing which column becomes the RequirementID on a remap replaces every
  requirement of the document; trace links and annotations do not follow.
- A document imported from a PDF cannot be re-mapped; import it again.
- A lost requirement is recognised by its ID's absence from the columns the
  mapping reads; a mention in a skipped column does not count.
- The successor candidates for lost parent references (*same text*, *similar
  text*) are a heuristic; read both texts before relying on them.
- The reference-column download keeps a `.csv_SEMICOLON` byte for byte except
  the refreshed column; a plain `.csv` keeps the values but maybe not the
  quoting; an `.xlsx` keeps values, formatting and other sheets, but not
  shapes, images or form controls.
- UTF-16 CSV is not supported; save it as UTF-8.
- Resolve takes several seconds on very large projects.

## Command line

`requirements_cli.py` in the repository root normalizes and traces requirement
files without the GUI: no database, no history, no review page, no table PDFs.
Use it for scripted runs. It has its own environment:

```bash
python3 -m venv rm_env
source rm_env/bin/activate        # Windows: rm_env\Scripts\activate
pip install -r requirements.txt
python requirements_cli.py --help
```

| Command | Purpose |
|---------|---------|
| `manage` | Normalize documents (Excel, CSV, PDF) into the 18 fields |
| `trace` | Trace sources that are already normalized |
| `pipeline` | Normalize the sources a `.cfg` lists, then trace them |
| `matrix` | Split an annotated trace into per-source compliance matrices |

[docs/CLI.md](docs/CLI.md) is its tutorial on the example set and its
reference: every flag, the `.cfg` format, the trace rules and outputs.

## Repository layout

```text
├── gui/                       # the web GUI; gui/README.md: architecture, data model, tests
├── requirements_cli.py        # the command line: manage / trace / pipeline / matrix
├── requirements_processor.py  # normalization (manage)
├── requirements_tracer.py     # tracing (trace)
├── compliance_matrix.py       # compliance matrices (matrix)
├── processors/                # Excel/CSV and PDF readers, used by the GUI and the command line
├── utils/                     # field schema, column aliases, text cleanup, the tracer
├── docs/                      # TRAINING.md, ERRORS.md, CLI.md
├── examples/                  # training/: the training's documents; the DEMO regression set; uvie/
└── tests/                     # engine and command-line tests
```

## License

MIT. See `LICENSE`.

## Author

Christopher Granabetter IfA - UVIE  
April 2026

# RM-SPRINT

Web GUI for the Requirements Management Tool: project-scoped requirements
management in the browser.

It uses the **RM** engine in the repository root as a library (normalization of
requirement documents into the 18-column DOORS-compatible schema) and adds a
database and a web interface on top: per-project requirements, a document
hierarchy, flowdown tracing, compliance annotation, change history and
CSV/LaTeX export.

**New here?** [../docs/TRAINING.md](../docs/TRAINING.md) is a one-hour training
on a realistic document set: bulk import, trace, Resolve, compliance, a new
issue, delivery. [../docs/ERRORS.md](../docs/ERRORS.md) explains every error
and its fix. This README is the reference.

## Quick start

Run everything from this `gui/` folder.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py            # http://127.0.0.1:8000
.venv/bin/python run.py --reload   # development: restart on code changes
```

`run.py` also takes `--host` and `--port`. For a separate data folder (for
example to follow the training course without touching your projects):
`RM_SPRINT_DATA_DIR=data/training .venv/bin/python run.py`.

A typical session:

1. Create a project.
2. Import each requirement document and give it a hierarchy level
   (0 = most abstract). Create empty documents for requirements you write
   yourself.
3. Open **Resolve** and work through what the import could not trace.
4. Annotate Applicability and Compliance in the document tables.
5. Export from the **Export** tab.

## What it does

### Import

- **Several files at once**: **Import several files** takes a whole selection
  and lists it once. Label and revision come from the file name
  (`DEMO-INST-RS-001_i2.0_…` → `DEMO-INST-RS-001`, `2.0`); a file
  whose document code or label matches a document updates it. After one
  confirmation the files import from the top level down, one after another.
  A file stops only where it needs a choice (a PDF's setup, a column without
  a target, a missing ID template, the review of an update), and the queue
  goes on once it is applied or skipped. One summary lists every file.
- **Sheet**: a workbook opens on the first sheet with an ID column (a
  specification's *Requirements Table*, not its *Introduction*).
- **Formats**: xlsx / xls / xlsm, csv, pdf. A `.csv` file may be separated by
  `;`, `,` or tabs, in UTF-8 or cp1252. A `.csv_SEMICOLON` file is read with
  brace-delimited fields, the format LaTeX's `csvsimple` reads. A CSV line
  with more fields than the header stops the import with an error naming the
  line.
- **Sheet and column mapping** happen in the browser. Columns RM recognises
  are mapped automatically, so the form only asks about the rest. The choices
  are passed to RM, which then runs without prompting. When several columns
  want the same field, the form says so and preselects the column named after
  the field; the others start on *skip*. On an update the form starts from the
  document's stored mapping, the one its last import applied: a column the
  stored mapping sends somewhere other than its automatic field (a re-map) is
  listed under *Columns to map* with its stored target.
- **ID template**: the RequirementID can be built from several source columns,
  e.g. `REQ-{Area}-{Number}`.
- **PDF**: a setup step comes before the column mapping. You drop pages (title
  page, table of contents), trim the running header and footer, and pick a
  readout scheme: *table* for ruled tables, or *keyword-line* for documents
  that put each field on its own labelled line. A live preview shows what the
  current settings extract.
- **Re-import** of a new revision diffs the file field by field against the
  database. Requirements that vanished are marked deleted, never dropped; one
  the file also mentions nowhere (outside its ID and ParentID columns) is
  *lost*, an error in the document: always a conflict, and flagged until
  the next issue of the document resolves it. Rows
  the source itself marks as deleted (Title, Definition or Notes starting with
  "[DELETED]" or "deleted") are treated the same way. Only the columns the file
  carries are compared; a field the file has no column for keeps its stored
  value.
- **Review page**: every update of an existing document shows what it would
  change before anything is written. Who owns a field is read from the change
  log: a field last written by an import (or never changed) belongs to the
  file, one edited by hand or decided on a review page to the user.
  *Conflicts* come first, highlighted, each with a choice and no default:
  a field you own that the file changes (keep current / take the file's), a
  field the previous import filled and this one no longer does (keep /
  empty), a *lost* requirement (absent and mentioned nowhere in the file,
  flagged in red at the top and on the summary; keep active / mark deleted,
  asked on every import), a requirement you touched that the file deletes
  (keep active / mark deleted) or one you deleted that it restores (keep
  deleted / restore), and
  an ID another document owns (skip / move here; also for a new document,
  which otherwise is created at once). Below them the *plain changes*, ticked:
  file-owned fields, new requirements, deletions and restores of untouched
  ones. **Apply** stays disabled until every conflict has a choice. Keeping a
  value over the file's, or unticking a change, writes a `review` entry to the
  change log with the rejected value: the same value in a later file is kept
  without asking ("kept by an earlier decision"), a different one is a conflict
  again. Only the moved-ID and lost questions are asked on every import. When more than
  half of the active requirements would be deleted (a wrong file, sheet or ID
  column looks like that) the page opens with a warning. The server plans the
  update again on **Apply**; a conflict without a choice, or a change the page
  did not list (the document changed meanwhile), shows the page again with
  those rows in red and writes nothing. A move here that also restores or
  deletes the requirement shows that as a Status row. **Cancel** returns to
  the import form, or to the document's Settings after a re-map.
- **Remap**: the sheet, mapping and ID template of each import are stored with
  the document, so a column that landed in the wrong field can be corrected
  under the document's Settings and the import re-run against the stored file.
  The field the column used to fill becomes a conflict on the review page:
  keep it or empty it.
- **Reference column**: a document's Settings also download the stored file
  in its own format (xlsx, csv, `.csv_SEMICOLON`) with one column, by default
  the one mapped to ParentID, rewritten from the current trace: each
  requirement's nearest traced parents (deleted ones marked `[DELETED]`),
  else `Created` when its ParentID says so, else `Untraced`. Nothing else in
  the file changes. It is the CLI's `[reference_fill]` by the same rule; see
  `../examples/uvie/README.md` for UVIE's workflow.
- The **import summary** reports what happened: created, updated and deleted
  rows, resolved and unresolved parent references, duplicate IDs, tidied
  values, and what was decided on the review page (kept, taken from file,
  emptied, kept active, moved, skipped, and the unticked changes).

### Requirement tables

- Requirements are viewed **per document**. There is no all-requirements
  table; the flowdown trace is the cross-document view.
- Filter by status (active / deleted / all), search ID, title and definition,
  sort, and group by applicability. Visible columns and column widths are a
  per-project preference kept in the browser.
- Applicability, Compliance, Compliance Notes, Definition and Notes are edited
  **inline**; every field is available on the edit form. New requirements can be created in any
  document, which is how internal documents are filled; the change log records
  their fields as created. Two saves of the same requirement from different
  pages: the second is refused ("saved elsewhere since"), nothing is lost.
- Parent and child IDs expand in place to show the linked requirements.
- **Consistency rule**: a requirement whose Applicability is `N` gets
  Compliance `-`. The rule is applied on every write, including imports.

### Traced Applicability and Compliance

Each table shows a requirement's own values and, in gray, the values traced
through the flowdown. Only the standard Applicability column is traced;
SubSysApplicability never is. A traced value is a button: a click copies it
into the row's own field, and **Save** stores it (`NC?` is copied as `NC`;
`TBD` and mixed values such as `N, Y` are not offered).

**Upward (↑)**, a requirement gets a *suggestion* rolled up from its
*implementers*: its live descendants in the most derived document level. It is
never stored or exported; copy or type it into the requirement's own field to accept it.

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

### Flowdown trace

Parent references are resolved into links across the document hierarchy. The
trace view shows one row per leaf requirement with its ancestors in one column
per document (headed `L<n> · <label>`: n is the document's hierarchy level;
documents sorted by level, then by creation). The leaf itself is shown in bold
in its own document's column, above its ancestors in that document; the
download (`Level <n> (<label>)`) lists the same ancestors.
Parents that do not resolve within the project appear as external. Deleted
requirements stay in the trace, struck through.

### Resolve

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
  cells holding text that is not an identifier, parent references lost to a withdrawn
  requirement (with candidates for what replaced it), and Compliance or
  Applicability values containing line breaks or control characters.

Both reviews close automatically once the missing link exists.

### Superseded documents

Naming a document's successor under its Settings disables it: its requirements
are withdrawn and stay only as the record of what the old identifiers said. An
import does this automatically when the new document has taken over every
reference into an old one at the same level. The **Superseded** tab puts each
withdrawn requirement beside the one that replaced it, with a word-level diff
of the two texts.

### Glossary

Import acronyms per project from CSV, Excel or LaTeX (`\newacronym`,
`\newglossaryentry`). Acronyms found in requirement text show their definition
on hover.

### Change log

Every change, from an import or made by hand, is recorded per field with old
value, new value, source, timestamp and an optional note.

### Export

- **CSV** in the 18-column schema, per document or for the whole project. The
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
| `RM_SPRINT_RM_PATH` | `..` (repository root) | Location of the RM library |
| `RM_SPRINT_DATA_DIR` | `gui/data` | SQLite database, uploads, RM cache; a relative path is relative to the current folder |
| `RM_SPRINT_DB_URL` | `sqlite:///<data dir>/rm_sprint.sqlite3` | Any SQLAlchemy URL, e.g. MariaDB |

The data folder holds the database and every uploaded document. `gui/data/` is
gitignored; delete it (with the GUI stopped) to reset everything.

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/playwright install chromium   # once, for the browser tests

.venv/bin/pytest               # fast suite
.venv/bin/pytest -m browser    # browser tests (Playwright, slower)
.venv/bin/pytest -m ""         # everything
```

[docs/testing.md](docs/testing.md) explains how the suite is built.

## Architecture

```
gui/
├── run.py                   # launcher (uvicorn)
├── rm_sprint/
│   ├── main.py              # FastAPI app, routers, static files, same-origin check on form posts
│   ├── web.py               # shared page helpers: templates, redirects with messages, project lookup
│   ├── config.py            # settings from environment variables
│   ├── rm_bridge.py         # imports RM as a library (incl. its PDF reader); turns RM's CLI prompts into errors
│   ├── database.py          # SQLAlchemy engine and session
│   ├── models.py            # Project, Document, Requirement, RequirementLink, ...
│   ├── routers/
│   │   ├── projects.py      # project list, overview, empty documents
│   │   ├── documents.py     # import flow incl. PDF setup, document settings, remap
│   │   ├── requirements.py  # tables, inline edit, change log, Resolve, Superseded, trace
│   │   ├── exports.py       # export view, output settings, CSV / LaTeX / trace
│   │   └── glossary.py      # glossary import and lookup
│   ├── services/
│   │   ├── importer.py      # upload → inspect → RM processor → database sync with diffing
│   │   ├── tracing.py       # flowdown trace, traced values, review lists for Resolve
│   │   ├── requirements_table.py  # a document's requirements table: columns and rows (page and download)
│   │   ├── table_exports.py # every page table as a CSV / XLSX download
│   │   ├── vocabulary.py    # rollup suggestion rule and output vocabulary
│   │   ├── rules.py         # consistency rules applied on every write
│   │   ├── supersession.py  # superseded documents and lost parent references
│   │   ├── exporter.py      # CSV, LaTeX, trace CSV; export accounting
│   │   ├── render_profiles.py  # quoting contracts of the CSV targets
│   │   ├── glossary.py      # glossary parsers (CSV, Excel, LaTeX)
│   │   └── changes.py       # change record helper
│   ├── templates/           # Jinja2 + Bootstrap 5, server-rendered
│   └── static/              # CSS and the small scripts behind the tables
├── tests/
└── docs/testing.md
```

Relation to SPRINT: the app follows SPRINT's "web frontend + Python engine"
pattern and keeps its schema mappable onto SPRINT's requirement tables, so it
can later run against the SPRINT MariaDB or sync with it. Deployment next to
SPRINT needs `RM_SPRINT_DB_URL` pointed at the shared database and a link in
SPRINT's navigation.

## Data model

- **Project**: top-level scope with a unique code. Holds the output settings.
- **Document**: a requirement source at one hierarchy level, either imported
  or created empty for internal requirements. Stores its import recipe (sheet,
  column mapping, ID template, PDF settings) and, once replaced, the document
  that superseded it.
- **Requirement**: one row per requirement ID with all 18 RM columns, a status
  (active / deleted), a version counter and its flowdown resolution. The ID is
  unique per project.
- **RequirementLink**: child → parent trace edges derived from `ParentID`,
  rebuilt after every import and edit. An edge is flagged when its parent is
  not in the project (external) or is not above the child in the hierarchy.
- **ParentKeyDecision**: the review decision for an unresolved parent ID.
- **ChangeRecord**: field-level history.
- **Glossary**: acronym and definition per project.

## Known limits

- Re-importing a document overwrites manually edited fields with the file's
  values. The import summary lists them and the change log keeps the previous
  values, so nothing is lost, but there is no option yet to protect manual
  annotations.
- A requirement ID can exist only once per project. An import that lists an ID
  belonging to another document reports it as a conflict and skips it.
- Changing which column becomes the RequirementID on a remap replaces every
  requirement of the document; trace links and annotations do not follow.
- There are no user accounts or permissions. Run it locally or behind
  something that provides them.
- Form posts are refused ("Cross-site request refused", 403) when their
  Origin or Referer names another address than the Host header. A reverse
  proxy that rewrites Host must be configured to keep it.
- A document imported from a PDF cannot be re-mapped; import it again.
- The successor candidates for lost parent references ("same text",
  "similar text") are a heuristic; read both texts before relying on them.
- Resolve takes several seconds on very large projects.
- The reference-column download of a plain `.csv` keeps every value but not
  necessarily the original quoting (value-exact, not byte-exact). A
  `.csv_SEMICOLON` keeps everything but the refreshed column; an `.xlsx`
  keeps its values, formatting and other sheets, but openpyxl drops shapes,
  images and form controls.

## License

MIT (same as RM).

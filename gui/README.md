# RM-SPRINT

Web GUI for the Requirements Management Tool: project-scoped requirements
management in the browser.

It uses the **RM** engine in the repository root as a library (normalization of
requirement documents into the 18-column DOORS-compatible schema) and adds a
database and a web interface on top: per-project requirements, a document
hierarchy, flowdown tracing, compliance annotation, change history and
CSV/LaTeX export.

## Quick start

Run everything from this `gui/` folder.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py            # http://127.0.0.1:8000
.venv/bin/python run.py --reload   # development: restart on code changes
```

`run.py` also takes `--host` and `--port`.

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

- **Formats**: xlsx / xls / xlsm, csv, pdf. A `.csv` file may be separated by
  `;`, `,` or tabs, in UTF-8 or cp1252. A `.csv_SEMICOLON` file is read with
  brace-delimited fields, the format LaTeX's `csvsimple` reads.
- **Sheet and column mapping** happen in the browser. Columns RM recognises
  are mapped automatically, so the form only asks about the rest. The choices
  are passed to RM, which then runs without prompting.
- **ID template**: the RequirementID can be built from several source columns,
  e.g. `REQ-{Area}-{Number}`.
- **PDF**: a setup step comes before the column mapping. You drop pages (title
  page, table of contents), trim the running header and footer, and pick a
  readout scheme: *table* for ruled tables, or *keyword-line* for documents
  that put each field on its own labelled line. A live preview shows what the
  current settings extract.
- **Re-import** of a new revision diffs the file field by field against the
  database. Changed fields are versioned, and requirements that vanished are
  marked deleted, never dropped. Rows the source itself marks as deleted
  (Title, Definition or Notes starting with "[DELETED]" or "deleted") are
  treated the same way.
- **Remap**: the sheet, mapping and ID template of each import are stored with
  the document, so a column that landed in the wrong field can be corrected
  under the document's Settings and the import re-run against the stored file.
- **Reference column**: a document's Settings also download the stored file
  in its own format (xlsx, csv, `.csv_SEMICOLON`) with one column, by default
  the one mapped to ParentID, rewritten from the current trace: each
  requirement's nearest traced parents (deleted ones marked `[DELETED]`),
  else `Created` when its ParentID says so, else `Untraced`. Nothing else in
  the file changes. It is the CLI's `[reference_fill]` by the same rule; see
  `../examples/uvie/README.md` for UVIE's workflow.
- The **import summary** reports what happened: created, updated and deleted
  rows, resolved and unresolved parent references, duplicate IDs, tidied
  values, and manual edits the file overwrote.

### Requirement tables

- Requirements are viewed **per document**. There is no all-requirements
  table; the flowdown trace is the cross-document view.
- Filter by status (active / deleted / all), search ID, title and definition,
  sort, and group by applicability. Visible columns and column widths are a
  per-project preference kept in the browser.
- Applicability, Compliance, Compliance Notes, Definition and Notes are edited
  **inline**; every field is available on the edit form. New requirements can be created in any
  document, which is how internal documents are filled.
- Parent and child IDs expand in place to show the linked requirements.
- **Consistency rule**: a requirement whose Applicability is `N` gets
  Compliance `-`. The rule is applied on every write, including imports.

### Traced Applicability and Compliance

Each table shows a requirement's own values and, in gray, the values traced
through the flowdown. Only the standard Applicability column is traced;
SubSysApplicability never is.

**Upward (↑)**, a requirement gets the rollup of its *implementers*: its live
descendants in the most derived document level.

| Implementers' Compliance | Rolled up |
|--------------------------|-----------|
| all `C` | `C` |
| `C` mixed with `PC` or `NC` | `PC` |
| no `C`, some `NC` | `NC` |
| no `C`, only `PC` | `PC` |
| only not applicable | `-` |
| anything unassessed | `TBD` |

Applicability rolls up to `Y` if any implementer applies, to `N` if every one
says it does not, and to `TBD` otherwise. A requirement that does not apply has
Compliance `-`.

**Downward (↓)**, a requirement shows what its ancestors say: worst-case
Compliance (`NC` > `PC` > `C`) and the union of their Applicability values.

Deleted requirements keep their trace links but carry no values, and a chain
stops at them.

### Flowdown trace

Parent references are resolved into links across the document hierarchy. The
trace view shows one row per leaf requirement with its ancestry grouped by
hierarchy level. Parents that do not resolve within the project appear as
external. Deleted requirements stay in the trace, marked.

### Resolve

One page for everything the trace could not close on its own:

- **Unresolved parent references**: decide per referenced ID whether it is a
  legitimate external requirement or belongs to a document still to be
  imported. The decision applies to every requirement naming that ID and
  survives re-imports.
- **Requirements without flowdown**: decide per requirement whether a flowdown
  still has to be established, or none is needed.
- **Check-only lists**, where the fix belongs in the source document: ParentID
  cells holding text that is not an identifier, parent references that do not
  point upward in the hierarchy, parent references lost to a withdrawn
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
  default is semicolon-separated with standard quoting; `?profile=csvsimple`
  writes brace-delimited fields for LaTeX's `csvsimple`.
- **LaTeX**: by default a snippet of `\print…` macros to `\input` into a master
  document that provides the `pnptable` environment. `?standalone=1` gives a
  self-contained document that compiles on its own.
- **Flowdown trace** as CSV.
- **Output settings** per project: write Applicability and Compliance as
  entered or rolled up (the ↑ value), in `Y`/`N` or `A`/`NA` vocabulary or as
  stored, with your own replacements on top.
- Deleted requirements are not exported. An export is **blocked**, not just
  warned about, if a requirement in scope would not appear in the output or a
  value cannot be represented in the chosen format.

## Configuration

Environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `RM_SPRINT_RM_PATH` | `..` (repository root) | Location of the RM library |
| `RM_SPRINT_DATA_DIR` | `./data` | SQLite database, uploads, RM cache |
| `RM_SPRINT_DB_URL` | `sqlite:///data/rm_sprint.sqlite3` | Any SQLAlchemy URL, e.g. MariaDB |

`data/` holds the database and every uploaded document. It is gitignored;
delete it to reset everything.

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
│   ├── main.py              # FastAPI app, routers, static files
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
│   │   ├── vocabulary.py    # rollup rule and output vocabulary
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

## License

MIT (same as RM).

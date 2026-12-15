# RM GUI: developer notes

The web GUI of the Requirements Management Tool. How to use it is in the
[README](../README.md) at the repository root; this file is for working on
the code.

The GUI imports the engine in the repository root as a library
(`rm_gui/rm_bridge.py`: normalization, the PDF reader, the reference fill) and
adds a database and a web interface on top: FastAPI, SQLAlchemy, and
server-rendered Jinja2 templates with Bootstrap 5.

## Run

Run everything from this `gui/` folder.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py --reload   # http://127.0.0.1:8000, restarts on code changes
```

The environment variables are listed under
[Configuration](../README.md#configuration) in the root README.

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

```text
gui/
├── run.py                   # launcher (uvicorn)
├── rm_gui/
│   ├── main.py              # FastAPI app, routers, static files, same-origin check on form posts
│   ├── web.py               # shared page helpers: templates, redirects with messages, project lookup
│   ├── config.py            # settings from environment variables
│   ├── rm_bridge.py         # imports the engine as a library (incl. its PDF reader); turns its CLI prompts into errors
│   ├── database.py          # SQLAlchemy engine and session
│   ├── models.py            # Project, Document, Requirement, RequirementLink, ...
│   ├── routers/
│   │   ├── projects.py      # project list, overview, empty documents
│   │   ├── documents.py     # import flow incl. PDF setup, review page, document settings, remap
│   │   ├── requirements.py  # tables, inline edit, change log, Resolve, Superseded, trace
│   │   ├── exports.py       # export view, output settings, CSV / LaTeX / trace
│   │   └── glossary.py      # glossary import and lookup
│   ├── services/
│   │   ├── importer.py      # upload → inspect → engine → plan → database sync with diffing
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

## Data model

- **Project**: top-level scope with a unique code. Holds the output settings.
- **Document**: a requirement source at one hierarchy level, either imported
  or created empty for internal requirements. Stores its import recipe (sheet,
  header row, column mapping, ID template, PDF settings) and, once replaced, the document
  that superseded it.
- **Requirement**: one row per requirement ID with all 18 fields, a status
  (active / deleted), a version counter and its flowdown resolution. The ID is
  unique per project.
- **RequirementLink**: child → parent trace edges derived from `ParentID`,
  rebuilt after every import and edit. An edge is flagged when its parent is
  not in the project (external) or is not above the child in the hierarchy.
- **ParentKeyDecision**: the review decision for an unresolved parent ID.
- **ChangeRecord**: field-level history. A field's owner on the review page
  (the file or the user) is read from it.
- **Glossary**: acronym and definition per project.

## License

MIT, like the rest of the repository.

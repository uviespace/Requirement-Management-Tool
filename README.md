# Requirements Management Tool

A modular Python project for normalizing requirement documents and tracing parent-child relationships across the normalized outputs. It has a command line (this folder) and a web GUI (`gui/`).

**New here? Start with the one-hour training, [docs/TRAINING.md](docs/TRAINING.md):** the GUI on a realistic document set, from import to delivery. [docs/ERRORS.md](docs/ERRORS.md) explains every error and how to fix it; [docs/CLI.md](docs/CLI.md) covers the command line. This README is the reference.

## Status

**WIP**

## Important Note About Sample Data

**All content in this repository is generic and fictional.** The only requirement documents are the invented DEMO example set in `examples/` (mission "DEMO", instrument "INS"), with the results the CLI and the GUI should produce for it; `examples/README.md` catalogues every case it covers. `examples/uvie/` adds UVIE's own software requirements below it and walks through UVIE's workflow. No real project data is included.

## Features

### Core Functionality
- **Multi-Format Support**: Process Excel (.xlsx, .xls, .xlsm), CSV, and PDF files
- **Intelligent Column Mapping**: Automatic mapping with interactive fallback for unmapped columns
- **Smart Caching**: Remembers user choices (sheet selection, column mappings) across sessions
- **Text Normalization**: Unicode normalization and compliance value standardization (C/NC/PC)
- **Batch Processing**: Process entire directories with file type filtering
- **DOORS Integration**: Export to DOORS-compatible CSV (semicolon delimiter) or Excel
- **Integrated Trace Workflow**: Normalize configured sources first, then run the tracer against the generated normalized files
- **Reference Fill**: Write your own requirements file back in its own format with its reference column refreshed from the trace (see [Reference Fill](#reference-fill))
- **Web GUI**: Browser interface with a project database, compliance annotation, change history, CSV/LaTeX export and CSV/XLSX downloads of every table (see [Web GUI](#web-gui))

## Installation

Python 3.10 or newer.

```bash
# Clone repository
git clone https://github.com/ChristopherGra/Requirement-Management-Tool.git
cd Requirement-Management-Tool

# Create virtual environment
python3 -m venv rm_env
source rm_env/bin/activate  # On Windows: rm_env\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

## Quick Start

`requirements_cli.py` is the one command line; every command takes `--help`.

```bash
# Normalize, then trace, every source of a config
python3 requirements_cli.py pipeline -c examples/demo.cfg

# Normalization only
python3 requirements_cli.py manage input.xlsx
python3 requirements_cli.py manage input.csv -o output.csv
python3 requirements_cli.py manage --batch examples/documents/ --type pdf
python3 requirements_cli.py manage --template requirements_template.xlsx
python3 requirements_cli.py manage --clear-cache          # reset cached choices

# Tracing only, over sources already normalized (here: the config the pipeline generated)
python3 requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg

# Split an annotated trace into per-source compliance matrices
python3 requirements_cli.py matrix -c examples/demo.cfg

# Trace, and write UVIE's file back with its reference column refreshed
python3 requirements_cli.py pipeline -c examples/uvie/uvie.cfg
```

## Repository Layout

```text
RM/
├── requirements_cli.py              # The command line: manage / trace / pipeline / matrix
├── requirements_processor.py        # Normalization (behind manage)
├── requirements_tracer.py           # Tracing (behind trace)
├── compliance_matrix.py             # Splits annotated ancestry back into per-source compliance matrices (behind matrix)
├── docs/                            # TRAINING.md (the GUI in one hour), ERRORS.md (every error and its fix), CLI.md
├── examples/                        # training/: the training's documents; documents/: the regression set (52 cases), demo.cfg, expected results; uvie/
├── tests/                           # Core tests (python -m pytest tests)
├── utils/
│   ├── base_processor.py            # Shared processor base class + template generation
│   ├── cache.py                     # FileCache implementation
│   ├── constants.py                 # column schema, column mapping, compliance mapping
│   ├── io_helpers.py                # Input/output helpers and prompts
│   ├── text_processing.py           # Text normalization helpers
│   └── tracer/
│       ├── config.py                # .cfg parser and tracer config model
│       ├── loader.py                # Requirement loading for trace inputs
│       ├── tracer.py                # Core ancestry tracing engine
│       ├── exporter.py              # Trace export and debug file writing
│       ├── reference_fill.py        # A source written back with its reference column refreshed
│       └── pipeline.py              # Normalize-then-trace orchestration
├── processors/
│   ├── excel_processor.py           # Excel and CSV normalization
│   └── pdf_extract.py               # PDF reader (table and keyword-line schemes), CLI and GUI
├── gui/                             # Web GUI (RM-SPRINT), see gui/README.md
├── requirement_documents/           # Your own input documents (ignored by git)
└── output/                          # Generated outputs (ignored by git)
```

## Commands

`requirements_cli.py` is the one entry point:

| Command | Purpose |
|---------|---------|
| `manage` | Normalizes documents (`requirements_processor.py`) |
| `trace` | Traces sources that are already normalized (`requirements_tracer.py`) |
| `pipeline` | Normalizes configured sources, writes normalized intermediates, then runs the tracer |
| `matrix` | Splits an annotated trace into per-source compliance matrices (`compliance_matrix.py`) |

The three modules no longer run on their own: `python requirements_tracer.py …` exits with a pointer to `requirements_cli.py trace`, and likewise for the others.

Paths given on the command line (`-o`, `--output-dir`, `--normalized-dir`, `--ancestry`) are relative to the folder you run the command from; paths inside a `.cfg` are relative to the `.cfg`. The mapping cache (`.cache/`) also lives in the current folder. Run the CLI from the repository root.

### `pipeline`

Options:

| Flag | Description |
|------|-------------|
| `-c`, `--config` | Required tracer config file |
| `-o`, `--output-dir` | Override the trace output directory |
| `--normalized-dir` | Override where normalized intermediates are written (default `<output dir>/normalized_for_trace/`) |
| `--debug` | Force tracer debug file output |
| `--no-filter` | Export all ancestry rows instead of only leaf rows |
| `-v`, `--verbose` | Enable INFO/DEBUG logging |

Examples:

```bash
python requirements_cli.py manage examples/documents/L2_DPU_subsystem_requirements.csv
python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg --debug
python requirements_cli.py pipeline -c examples/demo.cfg --output-dir output --normalized-dir output/normalized_for_trace -v
```

### `manage`

Normalization only. Use this when you only need to convert source documents into the standardised schema.

Supported modes:

- Process a single file.
- Process all matching files in a directory.
- Process all sources declared in a tracer `.cfg` file.
- Generate a blank template file.
- Clear cached interactive choices.

Examples:

```bash
# Single file
python requirements_cli.py manage examples/documents/L2_DPU_subsystem_requirements.csv

# Custom output path
python requirements_cli.py manage examples/documents/L2_DPU_subsystem_requirements.csv -o output/dpu_normalized.xlsx

# Batch processing
python requirements_cli.py manage --batch examples/documents/
python requirements_cli.py manage --batch examples/documents/ --type pdf

# Normalize all sources declared in a config file
python requirements_cli.py manage -c examples/demo.cfg -o output/normalized_from_cfg

# Generate a template
python requirements_cli.py manage --template requirements_template.csv

# Clear cache
python requirements_cli.py manage --clear-cache
```

Options:

| Flag | Description |
|------|-------------|
| `input` | Optional single input file |
| `-c`, `--config` | Normalize all sources declared in a `.cfg` file |
| `-o`, `--output` | Output file for single-file mode, or output directory for config mode |
| `--batch` | Process all supported files in a directory |
| `--type` | Filter batch mode by `all`, `pdf`, `excel`, or `csv` |
| `--template` | Generate a blank template file |
| `--clear-cache` | Clear `.cache/file_processing_cache.json` |

How normalization behaves:

- Excel and CSV files use the Excel processor. A `.csv` file may be separated by `;`, `,` or tabs, in UTF-8 or cp1252; a `.csv_SEMICOLON` file is read with brace-delimited fields (LaTeX `csvsimple`). A CSV line with more fields than the header stops the read with a one-line error naming the file and the line (`Error: bad.csv: … Expected 3 fields in line 3, saw 4`, exit status 1); nothing is dropped silently.
- PDF files use the PDF processor with the keyword-line scheme (`Label : value` lines, blocks from one `ID` to the next; the lines after `Compliance Comment` stay in ComplianceNotes, a running header or footer at a page break included, since the CLI trims none). A block whose end label is missing is kept, ended by the next start label, and a WARNING names it. Table PDFs give 0 requirements here, with a WARNING; import them in the GUI, which also has the table scheme.
- Unmapped columns trigger an interactive mapping prompt; the answer is cached per file. When two columns map to the same field, the one named after the field fills it (else the first) and the other is asked about; the GUI preselects the same column.
- Multi-sheet Excel files prompt for a sheet if none is given (`file.xlsx :: Sheet` in a `.cfg`); `trace` does not prompt and stops with the list of sheets.
- Text is cleaned and compliance values are normalized to `C`, `NC`, or `PC` when they are spelled out (`Compliant`, `partially compliant`, …); other values are kept as written.
- Special characters (`Ω`, `≤`, `µ`, `±`, …) are kept as they are in every output. A LaTeX document that reads such a file needs `inputenc` and `newunicodechar` for characters its font lacks.
- Outputs preserve the project-standard 18-column order. `-o` picks the format by its extension (`.csv` or `.xlsx`); the default is `output/<file name>_normalized.csv`.

### `trace`

Tracing only. Use this when your requirement sources are already in the 18-column form, such as the files a `pipeline` run normalized (its generated config lists them). On raw documents use `pipeline`: `trace` does not normalize, so it stops (ERROR, exit 1) at a source without the `RequirementID`/`ParentID` columns and at a PDF source; both messages say to run `pipeline`.

Examples:

```bash
python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg
python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg -o output/custom/
python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg --debug
python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg --no-filter -v
```

Options:

| Flag | Description |
|------|-------------|
| `-c`, `--config` | Required tracer configuration file |
| `-o`, `--output-dir` | Override the output directory from config |
| `--debug` | Force debug JSON file output |
| `--no-filter` | Skip redundant-ancestry filtering |
| `-v`, `--verbose` | Enable DEBUG-level logging |

## Tracer Configuration Format

The tracer and the pipeline share the same `.cfg` file format. Source paths and `output_dir` resolve relative to the config file location. Shortened from `examples/demo.cfg`:

```ini
[general]
output_dir = output/examples
debug = false

[sources]
# label = filepath [:: sheet_name]
MRD = documents/L0_MRD_mission_requirements.xlsx
INS = documents/L1_INS_instrument_requirements_revB.xlsx
ASW = documents/L3_ASW_software_requirements_revB.csv_SEMICOLON

[hierarchy]
# Ordered from most abstract to most derived
order = MRD, INS, ASW

[transforms]
# Optional: build RequirementID from raw columns of a source
ASW = SW-{Area}-{Num}

[extra_links]
# Optional non-linear links matched after the main hierarchy is built
OPS = documents/OPS_operations_requirements.xlsx

[export]
ancestry_xlsx = demo_trace.csv

[reference_fill]
# Optional, not in demo.cfg (see examples/uvie/uvie.cfg): write a source
# back with one column refreshed from the trace
source = ASW
column = Parent
output = asw_refreshed.csv_SEMICOLON
```

Config rules:

- Each label in `[hierarchy]` must appear in `[sources]`.
- `:: sheet_name` is optional and only applies to spreadsheet sources.
- `[transforms]`, `[extra_links]` and `[reference_fill]` are optional.
- `[reference_fill]`: `source` is a label of `[sources]` or `[extra_links]`, its file an `.xlsx`, `.csv` or `.csv_SEMICOLON`, `column` a header of it; `output` is written in `output_dir` (default `<file name>_refreshed<suffix>`) and may not be the source file itself.
- The pipeline rewrites these inputs into a generated config that points at normalized intermediate files (without `[reference_fill]`: the fill reads the original source file, so it runs from your config).

## Pipeline Mode

`requirements_cli.py pipeline` exists for raw source documents that are not yet normalized.

What it does:

1. Loads the tracer config.
2. Normalizes every source and extra-link input into `<output_dir>/normalized_for_trace/` by default (for `examples/demo.cfg`: `examples/output/examples/normalized_for_trace/`).
3. Writes `trace_pipeline.generated.cfg`, the trace config over the normalized files (`trace -c` on it repeats the trace, not the reference fill).
4. Runs the same tracing engine against the normalized outputs.

Example:

```bash
python requirements_cli.py pipeline -c examples/demo.cfg --output-dir output
```

Generated artifacts usually include:

- `<output_dir>/normalized_for_trace/<label>_normalized.xlsx` (label in lower case, e.g. `mrd_normalized.xlsx`)
- `<output_dir>/normalized_for_trace/trace_pipeline.generated.cfg`
- The final ancestry export named by `[export].ancestry_xlsx`

## Trace Inputs And Behavior

All trace inputs must follow the 18-column standardised schema. Missing columns are added as empty during loading.

Important behaviors:

- `ParentID` may contain several parent identifiers, separated by spaces, `,`, `;`, line breaks or the word `and` (a word inside an identifier, as in `THM-or-02`, stays). A parent matches a loaded requirement exactly, or ignoring case and separators where that is unambiguous (`dpu-0003` names `DPU-0003`). A reference with a document-part prefix such as `ABC-A` (2 to 6 letters, a hyphen, one letter), a document code in capitals and a digit-led identifier names that identifier: `ABC-A IRD 2001` names `IRD-2001`. A parent that names no loaded requirement is external when it is identifier-shaped: at least one digit, and only letters, digits and `- _ . / :` (`1001`, `L1-SYS-001`). Any other word ("See operations concept") is not traced, and a WARNING shows the requirement and its whole ParentID cell; the cell's identifiers are still traced, so the `5` in "see section 5" becomes an external parent. `Created` (an origin) and `Untraced` name no parent; `[DELETED]`, as the reference fill writes it after a deleted parent, is not a token at all (`T-2 [DELETED]` names `T-2`).
- Compliance and Applicability are trimmed at the edges (`C` + line break is `C`); a line break or control character inside one is kept as written and reported in a WARNING. In xlsx files, which cannot hold control characters, they are written as `_xHHHH_` (as Excel does) and read back.
- `RequirementID` may contain space-separated identifiers and is split into separate logical entries. With an ID template, a row whose placeholders are all blank (a spacer row) has no ID and is skipped.
- A requirement whose Title, Definition or Notes starts with `[DELETED]` or the word `deleted` is tagged as deleted in trace output.
- Tracing builds ancestry upward through `child -> parent` relationships and groups ancestors by hierarchy level.
- Extra-link sources are matched into existing ancestry paths after the main hierarchy is built.
- Default output is filtered to leaf requirements unless `--no-filter` is used.

## Trace Outputs

Primary export:

- One row per leaf requirement by default.
- `Level -1 (External)` captures unmatched external parent IDs.
- `Level 0 (<label>)` through `Level N (<label>)` capture ancestry by configured hierarchy level.
- `TopLevel_Definition` captures the nearest ancestor definition available in the path.
- The leaf requirement row also includes the full 18-column standardised payload.

Debug files are written when `debug = true` in the config or when `--debug` is passed:

| File | Contents |
|------|----------|
| `debug_all_requirements_<stage>.json` | All loaded requirements |
| `debug_file_sources_<stage>.json` | Source label assigned to each requirement ID |
| `debug_parent_to_child_<stage>.json` | Forward relationship map |
| `debug_child_to_parent_<stage>.json` | Reverse relationship map |
| `debug_ancestry_<stage>.json` | Full ancestry mapping before or after filter |
| `debug_missing_as_key_<stage>.txt` | IDs present as ancestors but not exported as leaf rows |

`<stage>` is `after_scrape` or `after_filter`.

## Reference Fill

A team that keeps its own requirements in a file of its own (UVIE: a
`.csv_SEMICOLON` for LaTeX, IDs built by an ID template) names each
requirement's parents in a reference column. With `[reference_fill]` in the
config, `trace` and `pipeline` also write that file back into `output_dir`,
in its own format (xlsx sheet, csv delimiter or csvsimple braces, column and
row order kept), with only that column rewritten:

- the requirement's nearest traced parents, its **leaf ancestors**: of all
  its ancestors, those none of whose children is also one of its ancestors
  (a parent named together with its own ancestor keeps only the parent; if
  that leaves none, a cycle, all of them). Sorted, separated by `, `; a
  deleted one marked ` [DELETED]`; an external parent kept as written.
- `Created` when there is none and the requirement's ParentID says `Created`
  (no parent by design);
- `Untraced` otherwise. A warning lists these requirements.

Rows are matched by their RequirementID, built as the import builds it (the
source's ID template, else its ID column: the header RM's aliases know, or the
one you mapped to RequirementID when the normalize step asked); a row without one keeps its cell.
The source file is never overwritten. An `.xlsx` keeps its values, formatting and other sheets, but openpyxl drops its shapes, images and form controls. If the fill fails (a column the file
lacks, an unsupported format), the command exits non-zero and the error names
the file it did NOT refresh; a file of that name from an earlier run is left
as it was. The GUI offers the same file as a download under a document's
Settings. `examples/uvie/README.md` walks through UVIE's workflow, CLI and GUI.

## 18-Column Standardised Schema

| Column | Description |
|--------|-------------|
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

## Interactive Features And Cache

Interactive normalization choices are cached in `.cache/file_processing_cache.json`.

Cached values include:

- Selected sheets for multi-sheet Excel files.
- Manual column mappings for partially matched inputs.

Cache invalidation is based on file path, modification time, and size. To clear it manually:

```bash
python requirements_cli.py manage --clear-cache
```

## Programmatic Usage

Normalization:

```python
from pathlib import Path

from processors import ExcelProcessor
from utils import FileCache

cache = FileCache()
processor = ExcelProcessor(cache)
requirements = processor.extract_requirements(Path("input.xlsx"))
df = processor.requirements_to_dataframe(requirements)
df = processor.normalize_dataframe(df)
processor.export(df, Path("output.csv"))
```

Tracing, over sources already normalized (here: the config a `pipeline` run generated):

```python
from requirements_tracer import run_trace
from utils.tracer.config import load_config

config = load_config("examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg")
run_trace(config, output_dir="output", debug=True, no_filter=False)
```

Pipeline, for raw documents (normalize, then trace):

```python
from utils.tracer.pipeline import run_normalize_and_trace

run_normalize_and_trace("examples/demo.cfg")
```

## Compliance Matrices (`matrix`)

`requirements_cli.py matrix` dissects an annotated ancestry output back into per-source normalized compliance matrices.

### Workflow

1. Run the pipeline to produce a combined ancestry export (e.g. `examples/output/examples/demo_trace.csv`). To annotate requirements that are not leaves, trace again with `--no-filter`: a requirement's annotation reaches its matrix only through a row of its own; requirements without one are taken unannotated from the normalized file.
2. Manually annotate that file in Excel — filling in `Compliance`, `Applicability`, and related columns.
3. Run `requirements_cli.py matrix` to split the annotated rows back out into one compliance matrix file per configured source.

Output files are written to `<output_dir>/compliance/` and named `<source file name>_normalized_compliance_matrix.csv` (or `.xlsx`), or after the sheet when the `.cfg` names one (`:: Sheet`).

### Usage

```bash
# Basic usage — reads ancestry path and output dir from the .cfg file
python requirements_cli.py matrix -c examples/demo.cfg

# Point at a specific annotated ancestry file
python requirements_cli.py matrix -c examples/demo.cfg --ancestry output/nofilter/demo_trace_annotated.csv

# Override where compliance matrices are written
python requirements_cli.py matrix -c examples/demo.cfg --output-dir output/compliance/

# Override the normalized intermediates directory
python requirements_cli.py matrix -c examples/demo.cfg --normalized-dir output/normalized_for_trace/

# Write .xlsx instead of .csv
python requirements_cli.py matrix -c examples/demo.cfg --fmt xlsx
```

Options:

| Flag | Description |
|------|-------------|
| `-c`, `--config` | Required tracer `.cfg` file |
| `--ancestry` | Path to the annotated ancestry file (overrides config default) |
| `--output-dir` | Override the compliance output directory |
| `--normalized-dir` | Override the normalized intermediates directory |
| `--fmt` | Output format: `csv` (default) or `xlsx` |
| `-v`, `--verbose` | Enable DEBUG-level logging |

## Web GUI

`gui/` contains RM-SPRINT, a web application that uses this repository as a library. It adds a per-project database and a browser interface on top of the normalization engine:

- import of xlsx / csv / pdf documents with sheet selection and column mapping in the browser
- a review page before every update of a document: conflicts with your own edits, and requirements the new file drops without mentioning them, are highlighted and decided by you; the other changes are listed ticked
- per-document requirement tables with inline Applicability and Compliance annotation
- flowdown trace across the document hierarchy, with Applicability and Compliance traced down and suggested up
- review pages for unresolved parent references and superseded documents
- change log, glossary, CSV / LaTeX export, and CSV / XLSX downloads of every table it shows

It has its own dependencies and virtual environment:

```bash
cd gui
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py            # http://127.0.0.1:8000
```

See [gui/README.md](gui/README.md) for the full description and [docs/TRAINING.md](docs/TRAINING.md) for a guided tour.

## License

This project is licensed under the MIT License. See `LICENSE`.

## Author

Christopher Granabetter IfA - UVIE  
April 2026

# RM command line

The command line normalizes and traces requirement files without the GUI and
without a database: no history, no review page, no table PDFs, no ↑
suggestions. Use it for scripted runs; for everything else use the GUI
([TRAINING.md](TRAINING.md)).

It runs on the example set in `examples/documents/`, whose cases are listed
in [examples/README.md](../examples/README.md) ("case 12"). Commands run from
the repository root.

## 1. Set up and trace the example set

**Goal:** the core environment and one traced document set. Cases 1, 2, 13,
19, 20, 31, 37, 38, 41, 45.

1. In a terminal in the repository root:

   ```bash
   python3 -m venv rm_env
   source rm_env/bin/activate        # Windows: rm_env\Scripts\activate
   pip install -r requirements.txt
   ```

   → The last line starts with `Successfully installed`. Every command below
   runs in this terminal, from the repository root.

2. ```bash
   python requirements_cli.py --help
   ```

   →

   ```text
   The RM command line, one entry point for every job:

     python requirements_cli.py manage   ...   normalize requirement documents (Excel, CSV, PDF)
     python requirements_cli.py trace    ...   trace the sources a .cfg lists
     python requirements_cli.py pipeline ...   normalize a .cfg's sources, then trace them
     python requirements_cli.py matrix   ...   split an annotated trace into per-source compliance matrices

   Every command takes --help.
   ```

3. Read `examples/demo.cfg`:

   ```ini
   [general]
   output_dir = output/examples

   [sources]
   MRD = documents/L0_MRD_mission_requirements.xlsx
   INS = documents/L1_INS_instrument_requirements_revB.xlsx
   DPU = documents/L2_DPU_subsystem_requirements.csv
   DET = documents/L2_DET_detector_readout_requirements.pdf
   THM = documents/L2_THM_thermal_requirements.csv
   ASW = documents/L3_ASW_software_requirements_revB.csv_SEMICOLON

   [hierarchy]
   order = MRD, INS, DPU, DET, THM, ASW

   [transforms]
   ASW = SW-{Area}-{Num}

   [extra_links]
   OPS = documents/OPS_operations_requirements.xlsx

   [export]
   ancestry_xlsx = demo_trace.csv
   ```

   Paths are relative to the cfg. `[hierarchy] order` lists the most abstract
   first. `[transforms]` holds ID templates; `[extra_links]` documents are
   matched into the finished hierarchy (case 20). A workbook with several
   sheets needs `file.xlsx :: Sheet`.

4. ```bash
   python requirements_cli.py pipeline -c examples/demo.cfg
   ```

   → Four questions "Enter target column name/number for '…' (or 'skip' to
   ignore):". Type and press Enter:

   | Question for | Answer |
   |---|---|
   | `rationale` (INS) | `Remarks` (case 2) |
   | `area` (ASW) | `skip` (case 13) |
   | `num` (ASW) | `skip` |
   | `1` (OPS) | `skip` (case 45) |

   → Seven WARNING lines: the line break in `INS-0011`'s Compliance (case 41),
   the duplicates `DPU-0005` and `INS-0005` (cases 37, 38; the first is kept),
   and the ParentID findings the GUI's Resolve page lists. Then `Ancestry trace
   exported to '…/examples/output/examples/demo_trace.csv' (39 rows)`, and last
   `Generated pipeline config: …/normalized_for_trace/trace_pipeline.generated.cfg`.

5. ```bash
   python -m pytest tests/test_examples.py
   ```

   → `passed`: every leaf matches `examples/expected/cli_trace.csv`.

The answers are cached in `.cache/` of the current folder; a second run asks
nothing. `python requirements_cli.py manage --clear-cache` forgets them.

**Where the CLI differs from the GUI** (the catalogue's "differs"):

| Case | CLI | Why |
|---|---|---|
| 6 | `INS-0018` absent | one issue per document, no history, so nothing can be lost |
| 8, 9 | `ICU-…` parents are external (`Level -1`) | ICU is not in the cfg |
| 19 | PSU not read | the CLI reads keyword-line PDFs only |
| 16 | DET's page header and footer in `DET-003`'s ComplianceNotes | no trimming |
| 40 | `INS-0013` keeps `N` / `C` | no consistency rule |

The trace's *Level N* is the position in `[hierarchy] order` (ASW is `Level
5`), not the GUI's hierarchy level: every document is its own level. A
parent from a document listed later is at a deeper level and is not traced,
even where the GUI gives both documents the same level. A cell with several IDs puts one per line.

**Other commands**

| Command | Does |
|---|---|
| `manage FILE [-o out.xlsx]` | normalize one file (default `output/<name>_normalized.csv`) |
| `manage --batch DIR [--type pdf]` | normalize every file of a folder |
| `manage --template FILE.xlsx` | an empty sheet with the 18 headers |
| `trace -c CFG` | trace files already normalized, such as the generated cfg |
| `trace … --no-filter` | one row per requirement, not per leaf |
| `trace … --debug -o DIR` | add the intermediate JSON files |

`-o` is relative to the current folder; cfg paths to the cfg.

<details><summary>Check: <code>pipeline</code> or <code>trace</code>?</summary>

`pipeline` for raw documents (normalizes, asking about columns, then traces);
`trace` for normalized files, such as the generated cfg.
</details>

## 2. Compliance matrices and the reference fill

**Goal:** split an annotated trace into one file per document, and produce
UVIE's (a) and (b).

1. ```bash
   python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg --no-filter -o output/nofilter
   ```

   → `output/nofilter/demo_trace.csv`, 68 rows: one per requirement.

2. Open it in a spreadsheet (`;`, UTF-8; in Excel use Data > From Text/CSV).
   Set *Compliance* of `INS-0001` to `NC`, save as
   `output/nofilter/demo_trace_annotated.csv` (CSV, `;`, UTF-8).
3. ```bash
   python requirements_cli.py matrix -c examples/demo.cfg --ancestry output/nofilter/demo_trace_annotated.csv
   ```

   → One line per document, e.g. `[  17 rows] …/compliance/L1_INS_instrument_requirements_revB_normalized_compliance_matrix.csv`.
   Seven files in `examples/output/examples/compliance/`; the INS one has
   `INS-0001` `NC`. `--fmt xlsx` writes `.xlsx`.

   Annotate a `--no-filter` trace: the default one has rows for leaves only,
   and an annotation reaches a matrix only through a row of its own.

4. ```bash
   python requirements_cli.py pipeline -c examples/uvie/uvie.cfg
   ```

   Answer `rationale` → `Remarks`, `cat` → `skip`, `n` → `skip` (a cached
   question is not asked).

   → Four WARNING lines (those of step 1 about MRD, INS, DPU), then
   `Column 'ReferenceId' of 'UVIE' refreshed from the trace: …/examples/output/uvie/UVIE_software_requirements_refreshed.csv_SEMICOLON`,
   `WARNING  1 requirement(s) of 'UVIE' Untraced: R-MON-02/F2`, `Done.` and
   the generated cfg. The new `[reference_fill]` section of `uvie.cfg` names
   the source, the column and the output file.

5. ```bash
   diff examples/output/uvie/UVIE_software_requirements_refreshed.csv_SEMICOLON examples/uvie/expected/UVIE_software_requirements_refreshed.csv_SEMICOLON
   ```

   → Nothing: the same file the GUI writes (document **Settings** → **Download source with refreshed column**). The source
   file is never overwritten. `python -m pytest tests/test_examples_uvie.py`
   checks it.

6. (b), as in steps 1 to 3:

   ```bash
   python requirements_cli.py trace -c examples/output/uvie/normalized_for_trace/trace_pipeline.generated.cfg --no-filter -o output/uvie_nofilter
   ```

   Annotate `output/uvie_nofilter/uvie_trace.csv` (e.g. `INS-0001` `NC`), save
   as `output/uvie_nofilter/uvie_trace_annotated.csv`, then:

   ```bash
   python requirements_cli.py matrix -c examples/uvie/uvie.cfg --ancestry output/uvie_nofilter/uvie_trace_annotated.csv
   ```

   → Four matrices in `examples/output/uvie/compliance/` (MRD, INS, DPU,
   UVIE); the INS one has `INS-0001` `NC`. The customer documents' matrices
   are deliverable (b).

<details><summary>Check: you annotated <code>INS-0001</code> in the default trace and the matrix does not show it. Why?</summary>

`INS-0001` is no leaf, so it has no row there; the matrix took its value from
the normalized file. Annotate a `--no-filter` trace.
</details>

## Troubleshooting

| Symptom | Cause | What to do |
|---|---|---|
| `ModuleNotFoundError: No module named 'pandas'` (or `'pymupdf'`) | core environment not active | `source rm_env/bin/activate` |
| `… was merged into the single command line: run python requirements_cli.py …` | an old script name | the command it names |
| `Unknown command 'x'. Choose one of: manage, trace, pipeline, matrix.` | typo | as it says |
| A question you expected is not asked, or a wrong answer is remembered | the cache in `.cache/` | `manage --clear-cache` |
| `Column 'text' would also map to 'Definition', taken by 'definition'` | two columns for one field | answer for the other column, e.g. `skip` |
| `Please enter the sheet name or number` / `… has several sheets …` (`trace`) | workbook with several sheets | `file.xlsx :: Sheet` in the cfg |
| `Sheet 'X' not found …` | typo in `:: Sheet` | a name from the list |
| `Error tokenizing data. C error: Expected 3 fields in line 3, saw 4` | a CSV line with too many fields | quote the field (`"a; b"`) or brace it in a `.csv_SEMICOLON` |
| `trace` exits with `missing critical columns` or `is a PDF; trace reads normalized files` | `trace` on raw documents | `pipeline -c`, or `trace -c` on the generated cfg |
| WARNING `[sources] label 'X' is missing from [hierarchy] order` | the hierarchy lacks a source | add it to `order =` |
| `Extracted 0 requirements` … `reads keyword-line PDFs only` | a table PDF | the GUI's **Table** scheme |
| WARNING `PDF block … ends without the end label …` | end label wrong or missing | check it; the block is kept |
| WARNING `Duplicate RequirementID X …`, `ParentID of X …`, `ParentID cycle …`, `Compliance of X holds a line break …` | findings in the source documents | fix the source; a cycle within one document may be its own flowdown |
| WARNING `N requirement(s) of 'UVIE' Untraced` | no parent found | add the parent, or `Created` |
| `ERROR Reference fill of 'X' failed … has no column 'Y'` (exit 1) | `[reference_fill] column` is no header of the file | correct the column |
| Outputs not where expected | `-o` is relative to the current folder, cfg paths to the cfg | run from the repository root |
| Excel misreads `ß`, `≤`, `µ` in a trace CSV | no byte order mark | Data > From Text/CSV, UTF-8 |

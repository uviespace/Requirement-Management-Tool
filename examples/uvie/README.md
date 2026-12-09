# UVIE example

UVIE (University of Vienna) writes the instrument software requirements in a
file of its own, `UVIE_software_requirements.csv_SEMICOLON`: csvsimple format
for LaTeX, IDs built from columns by the template `R-{Cat}-{N}/{Type}{Ver}`,
and a `ReferenceId` column naming each requirement's parents. The customer
documents above it are the DEMO set (`../documents/`): MRD → INS → DPU → UVIE.
Everything here is invented, like the DEMO set.

For every baseline UVIE needs

- **(a)** its own file back, in its own columns and format, with `ReferenceId`
  refreshed from the trace;
- **(b)** the compliance matrix for the customer.

| Path | What it is |
|------|------------|
| `UVIE_software_requirements.csv_SEMICOLON` | UVIE's file, the input |
| `uvie.cfg` | CLI config: MRD, INS rev B, DPU, UVIE; the ID template; `[reference_fill]` |
| `expected/UVIE_software_requirements_refreshed.csv_SEMICOLON` | (a), what the CLI writes and the GUI downloads |

## What the refreshed column says

One rule for CLI and GUI:

- **the nearest traced parents** ("leaf ancestors"): of all the requirement's
  ancestors, those none of whose children is also one of its ancestors. A
  parent named together with its own ancestors keeps only the parent. If
  that leaves none (a ParentID cycle), all of them. Sorted and separated by
  `, `; a deleted parent marked ` [DELETED]`; a parent that no document holds
  (external) kept as written.
- **`Created`** when none is found and the cell says `Created` (any case): a
  requirement UVIE derived itself, without a parent by design.
- **`Untraced`** when none is found otherwise.

Only that column changes. Every other cell, the braces, the column order and
the row order stay as written, and the input file is never overwritten.

| Requirement | `ReferenceId` in | Refreshed | Case |
|-------------|------------------|-----------|------|
| R-ACQ-01/F1 | `DPU-0001, INS-0001, 1001` | `DPU-0001` | a parent named with its ancestors: they drop |
| R-STO-01/F1 | `DPU-0002` | `DPU-0002` | already right; the braced Text holding `;` stays as written |
| R-STO-02/F2 | `DPU-0010` | `DPU-0010 [DELETED]` | the parent is deleted (its Definition starts with "Deleted:") |
| R-TIM-01/F1 | `dpu-0003` | `DPU-0003` | written as the trace resolved it |
| R-CMD-01/F1 | `INS-0004, DPU-0004, DPU-0006` | `DPU-0004, DPU-0006` | several leaf parents; their common parent INS-0004 drops |
| R-CMD-02/P1 | `ICD-0007` | `ICD-0007` | external parent: no document holds it, kept |
| R-MON-01/F1 | `created` | `Created` | no parent by design |
| R-MON-02/F2 | (empty) | `Untraced` | nothing found |

UVIE keeps working in the refreshed file and imports it again next time. It
refreshes to itself: `Created` and `Untraced` name no parent, and
`[DELETED]` is no token of its own (`DPU-0010 [DELETED]` names DPU-0010). A
requirement left `Untraced` is reported once: in the CLI's warning, in the GUI
under Resolve (text that is not an identifier). A spacer row (every column of
the ID template blank) has no ID: it is not imported and its cell is left
as it is.

## Workflow in the CLI

From the repository root:

1. List the customer documents and UVIE's file in a config like `uvie.cfg`:
   `[sources]`, `[hierarchy]` from most abstract to UVIE, the ID template
   under `[transforms]`, and `[reference_fill]` with UVIE's label, the column
   to refresh and the file to write (in `output_dir`).
2. Normalize and trace:

   ```bash
   python requirements_cli.py pipeline -c examples/uvie/uvie.cfg
   ```

   It asks how to map three columns: `rationale` (INS) → `Remarks`; `cat` and
   `n` (UVIE's, used by the ID template only) → `skip`. The answers are cached
   for the next run (`manage --clear-cache` forgets them). In
   `examples/output/uvie/` it writes
   - `uvie_trace.csv`, the trace;
   - `UVIE_software_requirements_refreshed.csv_SEMICOLON`, **(a)**. A warning
     lists the requirements left `Untraced`.

   If the fill fails (say the column was renamed), the run exits non-zero and
   the error names the file it did NOT refresh: one of that name from an
   earlier run is not current.
3. Compare the refreshed file with the input (only `ReferenceId` cells
   differ) and take it over as UVIE's file for the LaTeX documents.
4. **(b)** Annotate Compliance and Applicability in `uvie_trace.csv`, then
   split it into one compliance matrix per source:

   ```bash
   python requirements_cli.py matrix -c examples/uvie/uvie.cfg
   ```

   The customer documents' matrices in `examples/output/uvie/compliance/`
   (`<document>_normalized_compliance_matrix.csv`) are the deliverable.

## Workflow in the GUI

From `gui/`, `.venv/bin/python run.py`, then in the browser:

1. Create a project.
2. Import the customer documents, each at its level: MRD (0), INS rev B (1,
   `rationale` → Remarks), DPU (2).
3. Import UVIE's file at level 3 with the ID template
   `R-{Cat}-{N}/{Type}{Ver}`; `cat` and `n` → skip. `ReferenceId` maps to
   ParentID by itself.
4. Work through **Resolve**. A parent corrected in the GUI is what step 5
   writes; a requirement without a parent by design gets the ParentID
   `Created` (edit form).
5. UVIE document → **Settings** → **Reference column**: the column is
   prefilled with the one mapped to ParentID (`ReferenceId`). **Download
   source with refreshed column** gives
   `UVIE_software_requirements_refreshed.csv_SEMICOLON`, **(a)**. The stored
   upload stays as it was.
6. **(b)** Annotate Applicability and Compliance in the customer documents'
   tables and export them from the **Export** tab (CSV or LaTeX).

## Checks

```bash
rm_env/bin/python -m pytest tests/test_examples_uvie.py               # CLI, (a) and (b)
cd gui && .venv/bin/python -m pytest tests/test_examples_uvie_gui.py  # GUI, (a)
```

# DEMO example set

An invented requirements set for a fictional mission **DEMO** and its
instrument **INS**. Every document, identifier and sentence here is made up.
It exercises every case the tool handles, in every input form, and comes with
the results the CLI and the GUI should produce. Many of these cases are edge
cases a real document rarely has: this set is for the tests and
[docs/CLI.md](../docs/CLI.md). The training uses `training/`, a small set laid
out like real customer documents (`training/build_training.py` writes it).

| Path | What it is |
|------|------------|
| `build_examples.py` | Defines all data and writes `documents/` deterministically |
| `documents/` | The generated input documents (committed) |
| `demo.cfg` | CLI config: the current issue of every document the CLI reads |
| `expected/cli_trace.csv` | Expected CLI trace: one row per leaf, level columns, Definition/Applicability/Compliance |
| `expected/cli_findings.json` | Mapping answers for the CLI prompts; requirements a CLI warning must name, with the kind of warning (`duplicate`, `not an identifier`, `line break`); Remarks the `Rationale` mapping must produce |
| `expected/gui_trace.csv` | Expected GUI flowdown trace after all imports (deleted keys marked ` [DELETED]`) |
| `expected/gui_findings.json` | Expected import summaries, requirement status per document, Remarks from the `Rationale` mapping, Resolve lists |
| `uvie/` | UVIE's own software requirements below MRD, INS and DPU: the reference fill and UVIE's workflow, CLI and GUI (its own README) |

Multi-ID cells in the expected CSVs are separated by `, `; the checks compare
them as sets.

## Documents and hierarchy

| Level | Label | File | Form |
|-------|-------|------|------|
| 0 | MRD | `L0_MRD_mission_requirements.xlsx` | xlsx, the 18 standard headers |
| 1 | INS | `L1_INS_instrument_requirements_revA.xlsx`, `…_revB.xlsx` | xlsx, non-standard headers, two revisions |
| 2 | ICU | `L2_ICU_subsystem_requirements.csv` | semicolon CSV, superseded by DPU |
| 2 | DPU | `L2_DPU_subsystem_requirements.csv` | semicolon CSV, renamed successor of ICU |
| 2 | PSU | `L2_PSU_power_requirements.pdf` | PDF, ruled table over two pages |
| 2 | DET | `L2_DET_detector_readout_requirements.pdf` | PDF, keyword-line layout over two pages |
| 2 | THM | `L2_THM_thermal_requirements.csv` | comma-delimited CSV, cp1252 |
| 3 | ASW | `L3_ASW_software_requirements_revA.csv_SEMICOLON`, `…_revB…` | csvsimple brace format, ID template `SW-{Area}-{Num}`, two revisions |
| extra | OPS | `OPS_operations_requirements.xlsx` | extra-links source (links to levels 0–3) |

The CLI has one level per source (`demo.cfg`: MRD, INS, DPU, DET, THM, ASW,
extra OPS) and no notion of revisions or supersession: it reads revision B,
DPU instead of ICU, and leaves out PSU (it has no table-PDF reader).

## Running it

CLI, from the repository root:

```bash
python requirements_cli.py pipeline -c examples/demo.cfg
```

It asks how to map four columns: `rationale` → `Remarks`; `area`, `num` and
`1` → `skip`. Check: `rm_env/bin/python -m pytest tests/test_examples.py`.

GUI: one project, documents imported in this order (`gui/tests/test_examples_gui.py`
does exactly this; run it from `gui/` with `python -m pytest tests/test_examples_gui.py`):

| Step | Document (level) | File | Choices |
|------|------------------|------|---------|
| 1 | MRD (0) | MRD xlsx | — |
| 2 | INS (1) | INS rev A | `rationale` → Remarks |
| 3 | ICU (2) | ICU csv | — |
| 4 | PSU (2) | PSU pdf | scheme table, header 60 pt, footer 40 pt; `ID`, `Parent`, `Text` map automatically |
| 5 | DET (2) | DET pdf | scheme keyword line, header 60 pt, footer 40 pt; review page: `INS-0005` → skip (case 38) |
| 6 | THM (2) | THM csv | — |
| 7 | ASW (3) | ASW rev A | ID template `SW-{Area}-{Num}`; `area`, `num` → skip |
| 8 | OPS (4) | OPS xlsx | `1` → skip |
| 9 | INS, update | INS rev B | as step 2; review page: every change as ticked, `INS-0018` (lost) → mark deleted |
| 10 | DPU (2) | DPU csv | — |
| 11 | ASW, update | ASW rev B | as step 7; review page: every change as ticked |
| 12 | ICU settings | — | superseded by DPU (by hand: ASW still names ICU identifiers) |

To change the data, edit `build_examples.py`, run `python examples/build_examples.py`,
and update `expected/` by hand from the case design — never from a run.
[docs/CLI.md](../docs/CLI.md) quotes the command line's numbers on this set.

## Case catalogue

"differs" marks a difference between CLI and GUI that is inherent to what
each tool is: the CLI converts the current issue of each document and traces
it; the GUI keeps a project database with history, review state and
consistency rules. Everywhere else both tools give the same answer.

| # | File | Row / ID | Tests | CLI should | GUI should |
|---|------|----------|-------|------------|------------|
| 1 | MRD | all | 18 standard headers | map every column automatically | same |
| 2 | INS | headers | aliases `Req ID`, `Parent`, `Text`, `Compliance Status`, `Ver.`, `Comments`; `Rationale` has none | ask once for `rationale` (answer Remarks); INS-0013's Remarks is its rationale | mapping screen, Rationale → Remarks; INS-0001, INS-0013 |
| 3 | INS rev A → B | INS-0001, INS-0014 | changed text | reads rev B only | update, change recorded |
| 4 | INS rev A → B | INS-0007 | ParentID changed 1005 → 1006 | reads rev B only | update, trace follows 1006 |
| 5 | INS rev A → B | INS-0013 | requirement added | reads rev B only | created |
| 6 | INS rev A → B | INS-0018 | requirement removed, mentioned nowhere in rev B | absent (differs: the CLI reads one issue and keeps no history) | *lost*: a red conflict on the review page (keep active / mark deleted); marked deleted, kept in trace as `INS-0018 [DELETED]`; flagged *lost* (red badge, Resolve) until INS's next issue |
| 7 | INS rev B | INS-0009 | Notes "deleted" | deleted; leaf row kept | marked deleted, leaf `INS-0009 [DELETED]` |
| 8 | ICU → DPU | ICU-*, DPU-* | renamed successor: new file, title, ID prefix; UpdatesMade "was ICU-…" | ICU not in cfg; ICU IDs named by ASW are external | not superseded automatically (references left behind); superseded by hand, 6 ICU requirements withdrawn |
| 9 | ASW rev B | SW-TM-004 → ICU-0003 | lost parent, successor named in history | external ICU-0003 | Resolve: lost parent, successor DPU-0003 (named) |
| 10 | ASW rev B | SW-MM-001 → ICU-0005 | lost parent, same text under a new ID | external ICU-0005 | Resolve: lost parent, successor DPU-0007 (text) |
| 11 | ASW rev B | SW-SM-001 → ICU-0006 | lost parent, nothing replaced it | external ICU-0006 | Resolve: lost parent, no successor |
| 12 | ASW rev B | SW-TM-002 → DPU-0002 ICU-0002 | old ID carried over next to the new one | external ICU-0002 | not listed as lost |
| 13 | ASW | all | csvsimple file, RequirementID from `SW-{Area}-{Num}`, leading zeros kept (SW-TM-001) | `[transforms]` template | template field; Area/Num skipped |
| 14 | ASW | SW-TM-005 | `;` inside braces | braces group the field; row kept, text without braces | same |
| 15 | ASW | SW-TC-003 | braced field without `;` | braces removed | same |
| 16 | DET | all | keyword-line PDF with running header/footer | PDF processor reads every block; it trims nothing, so the page-2 header and footer follow DET-003's end label and land in its ComplianceNotes | keyword-line scheme, header and footer trimmed |
| 17 | DET | DET-001, DET-004 | first block on a page | read (no header guess cuts it) | read |
| 18 | DET | DET-005 | "APID : 0x1A3" inside the text | ID stays DET-005, text intact | same |
| 19 | PSU | all | ruled table, two pages, header row repeated, wrapped cells | not in cfg (differs: the CLI's PDF reader knows the keyword layout only; the GUI's table scheme needs the page choices made on screen) | table scheme; ID/Parent/Text mapped through the aliases |
| 20 | OPS | OPS-001…005 | extra links to L0, L1, L2, L3 and two levels at once | `[extra_links]`: each row holds its parents and their ancestors only; SW-TC-001 and SW-TC-002 stop being leaves because OPS-005 and OPS-004 cover them | document at level 4, ordinary links |
| 21 | INS | INS-0002 | ParentID `1002; 1004` | two parents | same |
| 22 | INS, OPS, PSU | INS-0003, OPS-005, PSU-04 | ParentID with `,` (`1005,1008`, `INS-0004, SW-TC-001`) | split | same |
| 23 | INS | INS-0004 | ParentID with a line break | split | same |
| 24 | DPU, ASW | DPU-0008, SW-TM-002, SW-HK-001 | ParentID with a space | split | same |
| 25 | INS | INS-0015 | prefixed reference `ABC-A IRD 2001` | resolves to the requirement whose ID is the trailing identifier `IRD-2001` (separators ignored); the set has no IRD document, so one external parent `IRD-2001` | same; Resolve: unreviewed external `IRD-2001` |
| 26 | MRD, INS, OPS | 1001…1010 | numeric IDs in a column with empty rows; numeric parent cells | IDs stay `1001`, never `1001.0` | same |
| 27 | ASW | SW-TC-002 | ParentID ` DPU-0006 ` with spaces | resolves | same |
| 28 | ASW | SW-HK-004 | ParentID `dpu-0003` (case variant) | resolves to DPU-0003 (one rule for both tools: case and separators ignored where unambiguous) | same |
| 29 | THM, DPU, ASW | THM-or-02, DPU-OR-01 | identifiers containing `or` / `OR` | resolve, `or` is not stripped | same |
| 30 | INS | INS-0016 → SRD-0042 | unresolved external parent | Level -1 (External) | Resolve: unreviewed external |
| 31 | INS | INS-0017 | prose in ParentID ("See operations concept") | no trace edge, no external parent; a warning names INS-0017 (ParentID text that is not an identifier) | same; Resolve: unparsed `See operations concept` |
| 32 | INS | INS-0011 → INS-0010 | parent in the same document (sorts before the child) | traced as written: INS-0010 is no leaf | same |
| 33 | DET | DET-003 → DPU-0004 | parent in another document of the same level | traced | traced |
| 34 | INS | INS-0012 → SW-TM-003 | parent at a deeper level (INS 1 names ASW 3) | never a parent: not traced, INS-0012 has no ancestors and SW-TM-003 is a leaf; a warning names INS-0012 (doesn't point upward, deeper level) | same; red on the import summary and in Resolve (deeper level) |
| 35 | DPU | DPU-0008 | self-reference (plus INS-0007) | leaf row, itself not an ancestor; a warning names DPU-0008 (names itself) | same; not listed as text that is not an identifier |
| 36 | ASW | SW-HK-001 ↔ SW-HK-002 | A↔B cycle | both are leaf rows, each lists the other (assumed); a cycle warning names both | same (assumed) |
| 37 | DPU | DPU-0005 | duplicate ID within a document | one requirement, the first row (Title `Compression`); a duplicate warning names it | same; import reports duplicate key |
| 38 | DET | block `INS-0005` | duplicate ID across documents | first (INS) wins; a duplicate warning names it | a conflict on the review page: **skip** leaves INS-0005 in INS (the tests' choice), **move here** takes it to DET |
| 39 | INS | INS-0015/16/17 | Compliance `N/A`, `NA`, `None` | kept as written | same |
| 40 | INS rev B | INS-0013 | Applicability N with Compliance C | kept as C (differs: the CLI passes values through, it has no rules) | Compliance forced to `-` (the project database's consistency rule; the import summary lists it) |
| 41 | INS | INS-0011 | line break in Compliance (`C⏎C`) | kept as written (no silent rewrite); a warning names INS-0011 | kept as written; Resolve: line breaks/control characters lists it |
| 42 | INS, DPU, DET, THM, ASW | INS-0016, DPU-0009, DET-002, THM-01, THM-04, SW-TM-004 | Unicode: 10⁻⁶, Ω, ±, µs, °C, ß, ≤ | kept as written | same |
| 43 | THM | all | comma-delimited CSV | delimiter detected | same |
| 44 | THM | all | cp1252-encoded CSV | decoded (°, ±, ß) | same |
| 45 | OPS | header `1` | numeric column header | no crash; unmapped column, skipped | same |
| 46 | MRD | 1009 | Title `[DELETED]` | deleted, shown `1009 [DELETED]`; not a leaf | same (marked deleted at import); Resolve: INS-0008 lost its parent 1009, no successor |
| 47 | MRD | — | two empty rows | ignored | ignored (2 rows skipped, no ID) |
| 48 | MRD | 1010 | requirement nothing derives from, at the top | leaf row without ancestors | same |
| 49 | THM | THM-04 | prefixed reference whose trailing identifier exists (`XY-B INS 0006`) | resolves to INS-0006 | same; not listed in Resolve |
| 50 | THM, ASW | THM-and-05, SW-HK-003 | identifier containing `and`, named as `THM-or-02 and THM-and-05` | the word `and` separates; THM-and-05 resolves, `and` is not stripped from it | same |
| 51 | DPU | DPU-0010 | Definition starting with "Deleted:" | deleted, shown `DPU-0010 [DELETED]` under SW-MM-002 | same (marked deleted at import); Resolve: SW-MM-002 lost its parent DPU-0010, no successor |
| 52 | INS | INS-0010 | Notes that mention a deletion mid-text | active (a mention is not a marker) | same |

"(assumed)": what the correct result is for a cycle is a judgement; the
expectation chosen is that neither member disappears.

Two columns for one field (not in these files: `Compliance Status` and
`Compliance` both map to Compliance), one rule for both tools: the column named after the
field fills it, else the first; the CLI asks about the others, the GUI's
mapping screen puts them on skip.

Deleted marker (rows 7, 46, 51, 52), one rule for both tools: a requirement is
deleted when its Title, Definition or Notes, stripped, starts with `[DELETED]`
or with the word "deleted" (any case).

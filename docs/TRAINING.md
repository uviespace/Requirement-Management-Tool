# RM training course

A hands-on course for the RM requirements tool. You work through it from top to
bottom on the invented DEMO example set in `examples/`. Every lesson tells you
what to do, what you must see, and ends with a short check question.

It is written for engineers who manage requirements for space instrument
software: you know spreadsheets and a terminal, and you are new to this tool.
Plan about one day for the whole course. Do the parts in order: Part 4 uses
what Parts 2 and 3 teach.

## Contents

- [How to use this course](#how-to-use-this-course)
- **Part 1 – Getting started**
  - [Lesson 1: Set up both environments](#lesson-1-set-up-both-environments)
  - [Lesson 2: Concepts](#lesson-2-concepts)
- **Part 2 – The web GUI on the DEMO set**
  - [Lesson 3: Start the GUI and create a project](#lesson-3-start-the-gui-and-create-a-project)
  - [Lesson 4: Import a spreadsheet with standard headers (MRD)](#lesson-4-import-a-spreadsheet-with-standard-headers-mrd)
  - [Lesson 5: Map columns the tool does not know (INS revision A)](#lesson-5-map-columns-the-tool-does-not-know-ins-revision-a)
  - [Lesson 6: CSV files, delimiters and encodings (ICU, THM)](#lesson-6-csv-files-delimiters-and-encodings-icu-thm)
  - [Lesson 7: PDF documents (PSU table, DET keyword lines)](#lesson-7-pdf-documents-psu-table-det-keyword-lines)
  - [Lesson 8: A csvsimple file and an ID template (ASW revision A)](#lesson-8-a-csvsimple-file-and-an-id-template-asw-revision-a)
  - [Lesson 9: A document that links across levels (OPS)](#lesson-9-a-document-that-links-across-levels-ops)
  - [Lesson 10: A new revision of a document (INS revision B)](#lesson-10-a-new-revision-of-a-document-ins-revision-b)
  - [Lesson 11: A renamed document (DPU replaces ICU)](#lesson-11-a-renamed-document-dpu-replaces-icu)
  - [Lesson 12: Resolve](#lesson-12-resolve)
  - [Lesson 13: The Superseded tab](#lesson-13-the-superseded-tab)
  - [Lesson 14: The flowdown trace](#lesson-14-the-flowdown-trace)
  - [Lesson 15: Requirement tables and annotation](#lesson-15-requirement-tables-and-annotation)
  - [Lesson 16: Edits by hand, internal documents and the change log](#lesson-16-edits-by-hand-internal-documents-and-the-change-log)
  - [Lesson 17: Glossary](#lesson-17-glossary)
  - [Lesson 18: Every export](#lesson-18-every-export)
  - [Lesson 19: Correcting an import](#lesson-19-correcting-an-import)
- **Part 3 – The command line on the DEMO set**
  - [Lesson 20: Normalize single files (`manage`)](#lesson-20-normalize-single-files-manage)
  - [Lesson 21: The config file and `pipeline`](#lesson-21-the-config-file-and-pipeline)
  - [Lesson 22: Read the CLI trace](#lesson-22-read-the-cli-trace)
  - [Lesson 23: `trace` again, `--no-filter` and `--debug`](#lesson-23-trace-again---no-filter-and---debug)
  - [Lesson 24: Compliance matrices (`matrix`)](#lesson-24-compliance-matrices-matrix)
- **Part 4 – The UVIE workflow**
  - [Lesson 25: UVIE workflow on the command line](#lesson-25-uvie-workflow-on-the-command-line)
  - [Lesson 26: UVIE workflow in the GUI](#lesson-26-uvie-workflow-in-the-gui)
- **Part 5 – Reference**
  - [Troubleshooting](#troubleshooting)
  - [New situations](#new-situations)
  - [Known limits](#known-limits)
  - [Glossary](#glossary)
  - [Index: example cases and lessons](#index-example-cases-and-lessons)

## How to use this course

- Do the lessons in order inside a part. Part 2 builds one GUI project step by
  step; a lesson relies on the ones before it.
- Commands are shown in boxes. Run the CLI commands **from the repository
  root**, the folder that holds `requirements_cli.py`. Run the GUI from `gui/`.
- Paths in this course are relative to the repository root.
- "Click **X**" means a button or link labelled X. Field names are written
  *like this*.
- The example data is described case by case in
  [examples/README.md](../examples/README.md), the **case catalogue**. Lessons
  name the cases they show as "case 12" etc. Open the catalogue next to this
  course; you will need it.
- Each lesson ends with a check question. Answer it before you open the answer.
- If something does not look like the lesson says, see
  [Troubleshooting](#troubleshooting). If it is not listed there, it may be a
  bug: see [When to report a bug](#when-to-report-a-bug).

---

# Part 1 – Getting started

## Lesson 1: Set up both environments

**Goal:** a working command line (the *core*) and a working web GUI. They are
two separate Python environments.

You need Python 3.10 or newer and git.

**Steps**

1. Clone the repository and open a terminal in its folder:

   ```bash
   git clone https://github.com/ChristopherGra/Requirement-Management-Tool.git
   cd Requirement-Management-Tool
   ```
2. Create the core environment and install its packages:

   ```bash
   python3 -m venv rm_env
   source rm_env/bin/activate        # Windows: rm_env\Scripts\activate
   pip install -r requirements.txt
   ```

3. Check the core:

   ```bash
   python requirements_cli.py --help
   ```

4. Create the GUI environment. It lives in `gui/.venv`:

   ```bash
   cd gui
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   cd ..
   ```

5. Optional, to run the automated checks the course mentions:

   ```bash
   gui/.venv/bin/pip install -r gui/requirements-dev.txt
   ```

**Expected result**

Step 3 prints:

```text
The RM command line, one entry point for every job:

  python requirements_cli.py manage   ...   normalize requirement documents (Excel, CSV, PDF)
  python requirements_cli.py trace    ...   trace the sources a .cfg lists
  python requirements_cli.py pipeline ...   normalize a .cfg's sources, then trace them
  python requirements_cli.py matrix   ...   split an annotated trace into per-source compliance matrices

Every command takes --help.
```

In the rest of the course, "the core environment is active" means you ran
`source rm_env/bin/activate` in that terminal. The GUI is always started with
`gui/.venv/bin/python`, so it needs no activation.

Older notes may name the scripts `requirements_tracer.py`,
`requirements_processor.py` or `compliance_matrix.py`. They no longer run on
their own; each prints where its job went, for example:

```text
requirements_tracer.py was merged into the single command line: run `python requirements_cli.py trace -c <cfg>`
```

<details><summary>Check: you run <code>python requirements_cli.py --help</code> and get <code>ModuleNotFoundError: No module named 'pandas'</code>. Why?</summary>

The core environment is not active in this terminal. Run
`source rm_env/bin/activate` first. (If your system Python already has pandas,
the same mistake shows as `No module named 'pymupdf'` instead.)
</details>

## Lesson 2: Concepts

**Goal:** the words the tool uses. Read this once; the
[Glossary](#glossary) repeats them in short.

**Requirement and the 18-column schema.** Every requirement, whatever file it
comes from, is turned into one row with the same 18 columns (the DOORS-style
*schema*): `ParentID`, `RequirementID`, `Type`, `SubType`, `Title`,
`Definition`, `Notes`, `Remarks`, `Responsibility`, `SubSysApplicability`,
`Applicability`, `Compliance`, `ComplianceNotes`, `Verification`,
`VerificationNotes`, `ReferenceDocument`, `OriginalESAIdentifier`,
`UpdatesMade`. Turning a file into this form is called *normalizing*.

**RequirementID** is the requirement's identifier, for example `INS-0004`.
It must be unique in a project.

**Column mapping.** A file's own headers are matched to the 18 columns. Many
common headers are known to the tool (*aliases*): `Req ID` becomes
`RequirementID`, `Text` becomes `Definition`. A header it does not know is
asked about: you choose a column or *skip*.

**ID template.** When a file has no ID column but builds its IDs from several
columns, a template such as `SW-{Area}-{Num}` builds the RequirementID from the
columns `Area` and `Num`.

**ParentID** names the requirements this one is derived from. It may hold
several IDs, separated by spaces, `,`, `;`, a line break or the word `and`.
Parsing rules (one rule for CLI and GUI):

- An ID matches a loaded requirement exactly, or ignoring case and
  separators when that is unambiguous (`dpu-0003` names `DPU-0003`).
- A *prefixed reference* names the requirement by its trailing identifier: a
  document-part prefix such as `ABC-A`, a document code in capitals, and an
  identifier that starts with a digit. `ABC-A IRD 2001` names `IRD-2001`; the
  prefix is dropped.
- A token that names no loaded requirement is an *external parent* if it looks
  like an ID: at least one digit, and only letters, digits and `- _ . / :`.
- Other words (prose such as "See operations concept") are not traced and are
  reported.
- `Created` means "no parent by design". `Untraced` means "nothing found".
  `[DELETED]` after an ID is a marker, not an ID of its own.

**Document and hierarchy level.** Requirements come in documents. Each
document has a *hierarchy level*: 0 is the most abstract (the mission), higher
numbers are more derived (instrument, subsystem, software). A requirement's
*parent* sits above it, its *children* below.

**Trace (flowdown).** Following ParentID upward from every requirement gives
its *ancestors*. A *leaf* is a requirement nothing else derives from. The trace
shows one row per leaf, with its ancestors grouped by document or level.

**Applicability and Compliance.** *Applicability* says whether a requirement
applies (`Y`, also written `A`) or not (`N`, also `NA`). *Compliance* says how
far it is met: `C` compliant, `PC` partly, `NC` not compliant, `-` not
applicable. Empty or anything else counts as unassessed (`TBD`).

**Rollup (↑) and inherited values (↓)** (GUI only). A requirement's
*implementers* are its live descendants in the deepest document level of the
project. Its rolled-up value (↑) combines theirs:

| Implementers' Compliance | Rolled up |
|--------------------------|-----------|
| all `C` | `C` |
| `C` mixed with `PC` or `NC` | `PC` |
| no `C`, some `NC` | `NC` |
| no `C`, only `PC` | `PC` |
| only not applicable | `-` |
| anything unassessed | `TBD` |

Applicability rolls up to `Y` if any implementer applies, to `N` if all say
no, else `TBD`. The inherited value (↓) shows what the ancestors say: the
worst Compliance (`NC` > `PC` > `C`) and all their Applicability values.

**Consistency rule** (GUI only). A requirement whose Applicability is `N` gets
Compliance `-`. The GUI applies it on every write, imports included.

**Deleted marker** (one rule for CLI and GUI). A requirement is *deleted* when
its Title, Definition or Notes, stripped, starts with `[DELETED]` or with the
word "deleted" (any case). A mention later in the text does not count. Deleted
requirements stay in the trace, marked `[DELETED]` or struck through.

**Revision, supersession, lost parent** (GUI only). Importing a new revision
of a document compares it field by field with the stored one; requirements
that vanished are marked deleted, never dropped. Nothing is written before
you have seen the *review page*: what you have a stake in (a field you edited
by hand, a field the mapping no longer fills, a requirement you touched that
the file deletes or restores, an ID another document owns) is a *conflict*
you decide; the other changes are listed ticked. A document replaced by
another one with new IDs is *superseded*: its requirements are *withdrawn*. A
requirement that still names a withdrawn or deleted parent has a *lost
parent*; the GUI's tables mark it with a yellow `orphaned` badge.

**CLI and GUI.** The command line converts the current issue of each document
and traces it; it keeps no history. The GUI keeps a project database with
history, review decisions and the consistency rule, and it also reads table
PDFs (the CLI reads keyword-line PDFs only). Everywhere else both give the
same answer. The case catalogue marks the differences with "differs".

**Reference fill.** A team that keeps its own requirement file (UVIE does)
can get that file back with its parent column rewritten from the trace. Part 4
shows it.

<details><summary>Check: a ParentID cell says <code>INS-0007 DPU-0008, see note 5</code>. Which parents are traced?</summary>

`INS-0007`, `DPU-0008` and `5` (an ID-shaped token: it has a digit; it becomes
an external parent if no requirement is called `5`). The words "see" and
"note" are not identifiers; they are reported, not traced.
</details>

---

# Part 2 – The web GUI on the DEMO set

The GUI keeps everything in one data folder. For this course use a separate
one, so your real projects are never touched.

## Lesson 3: Start the GUI and create a project

**Goal:** a running GUI and an empty project called DEMO.

**Steps**

1. Start the GUI with its own training data folder:

   ```bash
   cd gui
   RM_SPRINT_DATA_DIR=data/training .venv/bin/python run.py
   ```

   On Windows set the variable first (`set RM_SPRINT_DATA_DIR=data\training`)
   and run `.venv\Scripts\python run.py`.

   If port 8000 is taken (`[Errno 98] … address already in use`), add
   `--port 8001` and use that port below.
2. Open <http://127.0.0.1:8000> in a browser. Leave the terminal open; it
   shows the GUI's log, and the GUI runs as long as it does (Ctrl+C stops it).
   For everything else (the `mkdir` of Lesson 17, the command line of Part 3)
   open a second terminal in the repository root.
3. Under **New project** fill in *Code* `DEMO` and *Name* `DEMO training`.
   Click **Create project**.

**Expected result**

- The terminal shows `Uvicorn running on http://127.0.0.1:8000`.
- After step 3 the project page opens with the message
  `Project 'DEMO' created`. The tabs read **Overview**, **Flowdown trace**,
  **Resolve**, **Glossary**, **Change log**, **Export**. The documents table
  says "No documents yet".
- The folder `gui/data/training/` now holds the database (`rm_sprint.sqlite3`),
  an `uploads/` folder and an `rm_cache/` folder: the GUI's own cache of
  mapping choices, which its log reports as "Using cached choice for … [from
  cache]" during an import. It is ignored by git. To start the course over,
  stop the GUI (Ctrl+C) and delete that folder.

*Name* is optional: left empty, the project is named after its code.

<details><summary>Check: where are the uploaded files of this project stored?</summary>

In `gui/data/training/uploads/`, because `RM_SPRINT_DATA_DIR` points to
`gui/data/training`. Without the variable the GUI uses `gui/data/`.
</details>

## Lesson 4: Import a spreadsheet with standard headers (MRD)

**Goal:** the first import, of a file whose headers are the 18 standard ones.
Cases 1, 26, 46, 47, 48.

**Steps**

1. On the DEMO project page click **Import file**.
2. *File*: `examples/documents/L0_MRD_mission_requirements.xlsx`.
3. *Target document*: leave **— create new document —**.
4. *Label* `MRD`, *Hierarchy level* `0`. Leave the rest empty.
5. Click **Analyze file →**. The mapping page opens.
6. Click **Run import**.

**Expected result**

- The mapping page lists 18 **Automatically mapped columns** (`parentid →
  ParentID` … `updatesmade → UpdatesMade`) and says "All columns mapped
  automatically." (case 1).
- The import summary says "Imported into document MRD (12 source rows
  processed)", **10 created**, and:
  - "Rows the source marks deleted … 1", newly marked: `1009` (case 46: its
    Title is `[DELETED]`);
  - "Rows skipped (no RequirementID) 2" (case 47: two empty rows).
- Click **View requirements**: 9 requirements, IDs `1001` to `1010` without
  `1009`. The IDs stay `1001`, never `1001.0` (case 26).
- Back on **Overview**, MRD shows level 0, Active 9, Deleted 1.

<details><summary>Check: 12 rows were processed but only 10 requirements created. Where did the other two go?</summary>

They are the two empty rows (case 47). A row without a RequirementID is
skipped and counted under "Rows skipped (no RequirementID)".
</details>

## Lesson 5: Map columns the tool does not know (INS revision A)

**Goal:** answer the mapping screen for a file with its own headers. Cases 2,
21, 22, 23, 25, 30, 31, 32, 39, 41, 42.

**Steps**

1. **Import file**, *File*
   `examples/documents/L1_INS_instrument_requirements_revA.xlsx`.
2. *Label* `INS`, *Hierarchy level* `1`, *Revision* `A`. **Analyze file →**.
3. Under **Columns to map** the column `rationale` waits. Under its name are
   two sample values, `"Covers all target fields.", "Bridges missed ground
   passes."`. Choose **Remarks**.
4. **Run import**.

**Expected result**

- Automatically mapped: `req id → RequirementID`, `parent → ParentID`,
  `title → Title`, `text → Definition`, `applicability → Applicability`,
  `status → Compliance`, `ver. → Verification`, `comments → Notes` (case 2:
  aliases). Only `rationale` has no alias.
- Summary: **17 created**; "Trace links resolved within project 16";
  "Unresolved (external) parent references 3"; "ParentID entries ignored (not
  an identifier) 3"; "Parent references that don't point upward 1".
- Open the INS table (**View requirements**) and look at the *ParentID* column:
  - `INS-0002` has parents `1002` and `1004` (case 21, written `1002; 1004`);
  - `INS-0003` has `1005` and `1008` (case 22, written `1005,1008`);
  - `INS-0004` has `1004` and `1006` (case 23, a line break in the cell);
  - `INS-0015` shows a yellow badge `IRD-2001` (case 25: the cell says
    `ABC-A IRD 2001`);
  - `INS-0016` shows a yellow badge `SRD-0042` (case 30, external);
  - `INS-0017` shows nothing: "See operations concept" is prose (case 31);
  - `INS-0011` names `INS-0010` in the same document (case 32);
  - `INS-0012` shows a yellow badge `SW-TM-003`: that software requirement is
    not imported yet.
- *Compliance* of `INS-0015`, `INS-0016`, `INS-0017` reads `N/A`, `NA`,
  `None`, as written (case 39). `INS-0011` reads `CC`: the table cell is one
  line, but the stored value is `C`, a line break, `C`, as written (case 41).
  Resolve shows it as `C C` (Lesson 12), and the exports keep the line break.
- `INS-0016`'s Definition keeps `10⁻⁶` (case 42).
- `INS-0008` carries a yellow `orphaned` badge: its only parent, `1009`, is
  deleted in MRD (case 46). This course calls that a *lost parent*; hold the
  mouse over the badge for the rule, and Lesson 12 lists every lost parent.
- Open **Columns** (above the table), tick **Remarks**: `INS-0001` reads "Covers
  all target fields." (the mapped rationale).

<details><summary>Check: why are there 3 unresolved parent references although INS names 4 things that are not in the project yet?</summary>

The three unresolved references are `IRD-2001`, `SRD-0042` and `SW-TM-003`.
"See operations concept" is no reference at all: it is prose, counted under
"ParentID entries ignored" (its three words), and listed in Resolve.
</details>

## Lesson 6: CSV files, delimiters and encodings (ICU, THM)

**Goal:** import CSV files written in different ways. Cases 29, 43, 44, 49.

**Steps**

1. **Import file** `examples/documents/L2_ICU_subsystem_requirements.csv`,
   *Label* `ICU`, *Hierarchy level* `2`. **Analyze file →**, **Run import**.
2. **Import file** `examples/documents/L2_THM_thermal_requirements.csv`,
   *Label* `THM`, *Hierarchy level* `2`. **Analyze file →**, **Run import**.

**Expected result**

- ICU is separated by `;`, THM by `,` and encoded in cp1252 (the older Windows
  encoding). The tool detects both (cases 43, 44): each mapping page says "All
  columns mapped automatically."
- ICU: **6 created**. THM: **5 created**.
- In the THM table, `THM-01` reads "-40 °C ± 0.5 °C" and `THM-04` "…0.1 °C
  (Maßtoleranz)": the special characters arrived intact.
- `THM-04`'s parent is `INS-0006`: its cell says `XY-B INS 0006`, a prefixed
  reference whose trailing identifier exists (case 49).
- `THM-or-02` keeps its `or` (case 29): words inside an ID are not separators.

A `.csv` file may be separated by `;`, `,` or tabs, in UTF-8 or cp1252. A line
with more fields than the header stops the import with an error; see
[Troubleshooting](#troubleshooting).

<details><summary>Check: <code>THM-04</code>'s ParentID cell says <code>XY-B INS 0006</code>. What would happen if no requirement <code>INS-0006</code> existed?</summary>

`INS-0006` would become an external parent (an ID-shaped token that names no
loaded requirement), listed in Resolve under unresolved parent references.
</details>

## Lesson 7: PDF documents (PSU table, DET keyword lines)

**Goal:** the PDF setup step and its two readout schemes. Cases 16, 17, 18,
19, 22, 33, 38.

A PDF has no columns, so a setup page comes before the mapping. You drop pages
you do not want (title page, table of contents), trim the running header and
footer, and choose a *readout scheme*:

- **Table**: the requirements sit in a ruled table.
- **Keyword-line**: each field sits on its own line, "Label : value".

**Steps – PSU, a table**

1. **Import file** `examples/documents/L2_PSU_power_requirements.pdf`,
   *Label* `PSU`, *Hierarchy level* `2`. **Analyze file →**. The page "Trim &
   extract" opens with thumbnails of both pages.
2. *Header trim (pt)* `60`, *Footer trim (pt)* `40`. The shaded bands on the
   preview page show what is cut away.
3. *Readout scheme*: leave **Table**.
4. Wait for the **Preview** to update, then click **Continue to column
   mapping →**, then **Run import**.

**Expected result – PSU**

- The preview reads "5 row(s) in the previewed pages" with columns `ID`,
  `Parent`, `Text`, `Verification`. The header row repeated on page 2 does not
  become a requirement, and wrapped cells are joined (case 19).
- The mapping page says "All columns mapped automatically.": `ID` →
  RequirementID, `Parent` → ParentID and `Text` → Definition through the
  aliases (a PDF header is matched whatever its case), `Verification` by its
  name.
- Summary: **5 created** (`PSU-01` … `PSU-05`). `PSU-04` has two parents,
  `INS-0003` and `INS-0005` (case 22).

**Steps – DET, keyword lines**

1. **Import file** `examples/documents/L2_DET_detector_readout_requirements.pdf`,
   *Label* `DET`, *Hierarchy level* `2`. **Analyze file →**.
2. *Header trim* `60`, *Footer trim* `40`.
3. *Readout scheme*: **Keyword-line**. More fields appear: *Block starts at
   label* `ID`, *Block ends at label* `Compliance Comment`, *Label / value
   delimiter* `:`, and *Field labels → target column (JSON)*, which says which
   label fills which column (`"Source": "ParentID"` and so on). The defaults fit
   this document; leave them.
4. Wait for the preview, **Continue to column mapping →**, **Run import**.
5. A review page opens instead of the summary. In the row `INS-0005` choose
   **skip**, then click **Apply**.

**Expected result – DET**

- The preview reads "6 row(s)" with columns `RequirementID`, `Type`,
  `Definition`, `ParentID`, `Verification`, `Compliance`, `Responsibility`,
  `Notes`, `ComplianceNotes` (case 16).
- The mapping page says "All columns mapped automatically."
- Step 5: "Review the update of DET … 1 conflict(s) to decide; changes from
  the file: 5 new requirement(s) …" (case 38: the DET PDF contains a block
  `INS-0005`, an ID INS already owns). The conflict reads *Document*, now
  `INS`, in the file `DET`, with the fields a move would change side by side
  (*Type*, *Responsibility*, *Verification*). **Apply** stays grey until you
  choose. **move here** would give `INS-0005` to DET with the PDF's values; the
  question is not remembered, so the next import of this file asks again.
- Summary: **5 created**, and under "Your decisions on the review page":
  `INS-0005 Document skipped`.
- `DET-001` and `DET-004`, the first blocks on their pages, are there
  (case 17). `DET-005`'s Definition contains "APID : 0x1A3" and its ID stays
  `DET-005` (case 18: a "label : value" look-alike inside the text).
- `DET-003`'s parent is `DPU-0004`, a document at the same level that is not
  imported yet: a yellow badge for now (case 33).

A block runs from its start label to the next start label. The lines after
its end label stay in the end label's field (ComplianceNotes): a comment over
several lines is kept whole, and anything else between two blocks, such as an
untrimmed running header or a section heading, shows up there. If a block
lacks its end label, it is kept anyway; the terminal running the GUI logs a
WARNING "PDF block … ends without the end label …".

<details><summary>Check: the preview shows "Nothing extracted yet — check the page range, trim and scheme above." What do you try first?</summary>

The scheme. A ruled table needs **Table**; "Label : value" lines need
**Keyword-line**. Then the trims (too large a trim cuts the content away) and
the dropped pages.
</details>

## Lesson 8: A csvsimple file and an ID template (ASW revision A)

**Goal:** a file in LaTeX's csvsimple format whose IDs are built from two
columns. Cases 13, 14, 15, 36, 42, 50.

A `.csv_SEMICOLON` file is separated by `;` and may wrap a field in braces
`{…}` so that it can contain `;` itself. LaTeX's `csvsimple` package reads this
form.

**Steps**

1. Open `examples/documents/L3_ASW_software_requirements_revA.csv_SEMICOLON`
   in a text editor. The header is `Area;Num;Title;Text;Parent;Verification`.
   There is no ID column.
2. **Import file** with this file, *Label* `ASW`, *Hierarchy level* `3`,
   *Revision* `A`.
3. Open **Advanced** and type *RequirementID template* `SW-{Area}-{Num}`.
4. **Analyze file →**. Map `area` → **skip** and `num` → **skip** (they are
   only used for the ID). **Run import**.

**Expected result**

- Automatically mapped: `title`, `text → Definition`, `parent → ParentID`,
  `verification`.
- Summary: **13 created**.
- The ASW table shows `SW-TM-001` with its leading zeros (case 13).
- `SW-TM-005`'s Definition reads "The ASW shall support three compression
  modes: none; lossless; near-lossless." The braces grouped the field; they
  are gone from the text (case 14). `SW-TC-003`'s braces are removed too
  (case 15).
- `SW-HK-001` and `SW-HK-002` name each other (case 36).
- `SW-HK-003` names `THM-or-02 and THM-and-05`: two parents; the word `and`
  separates, the `and` inside `THM-and-05` stays (case 50).
- `SW-TM-004` reads "≤ 10 µs" (case 42).
- In the INS table, `INS-0012`'s parent `SW-TM-003` is now a normal link
  instead of a yellow badge.

<details><summary>Check: you forget the template and run the import. What happens?</summary>

No row has a RequirementID, so nothing is created; every row is counted under
"Rows skipped (no RequirementID)". For an update of an existing document the
import refuses with "No row of … yields a RequirementID — check the ID
template and the RequirementID column. Nothing was changed."
</details>

## Lesson 9: A document that links across levels (OPS)

**Goal:** a document whose requirements name parents on several levels at
once. Cases 20, 22, 26, 45.

**Steps**

1. **Import file** `examples/documents/OPS_operations_requirements.xlsx`,
   *Label* `OPS`, *Hierarchy level* `4`. **Analyze file →**.
2. The column `1` (a numeric header) waits under **Columns to map**. Choose
   **skip**. **Run import**.

**Expected result**

- No crash on the numeric header (case 45). **5 created**.
- `OPS-001` names `1002` (level 0), `OPS-002` `INS-0006` (level 1),
  `OPS-003` `DPU-0002` (level 2, a yellow badge until DPU arrives),
  `OPS-004` `SW-TC-002` (level 3), `OPS-005` `INS-0004, SW-TC-001` (two
  levels at once, case 22). In the GUI these are ordinary links (case 20).

Level 4 makes OPS the deepest level of this project. That matters for the ↑
values: see Lesson 15.

<details><summary>Check: after this import, is <code>SW-TC-001</code> still a leaf?</summary>

No. `OPS-005` names it as parent, so `SW-TC-001` has a child. The leaf is
`OPS-005`.
</details>

## Lesson 10: A new revision of a document (INS revision B)

**Goal:** update a document from a newer file and read the difference.
Cases 3, 4, 5, 6, 7, 34, 40, 52.

**Steps**

1. **Import file** `examples/documents/L1_INS_instrument_requirements_revB.xlsx`.
2. *Target document*: **update existing: INS (rev A)**. Type *Revision* `B`
   (on an update the other new-document fields are ignored; the revision is
   taken over).
3. **Analyze file →**. The mapping screen starts from the document's stored
   mapping: `rationale` → **Remarks** is preselected; leave it. A blue note
   says that a review page lists what the file changes before anything is
   written, and that a field this mapping no longer fills is a conflict there.
   (Set to **skip**, the update would ask whether to keep or empty the Remarks
   that came from revision A; Lesson 19 shows that.)
4. **Run import**. The page "Review the update of INS" opens. Read it, leave
   every box ticked, and click **Apply**.

**Expected result**

- The review page: "Nothing has been written yet. 0 conflict(s) to decide;
  changes from the file: 1 new requirement(s), 4 changed field(s), 2 to mark
  deleted, 0 to restore." One line per change, grouped by requirement, the
  current value next to the file's:
  - `INS-0001` and `INS-0014` *Definition*;
  - `INS-0007` *ParentID* `1005` → `1006`;
  - `INS-0009` *Notes* empty → `deleted`, and *Status* active → deleted,
    "marked deleted in source document";
  - `INS-0013`, new requirement;
  - `INS-0018` *Status* active → deleted, "absent from re-imported document".

  No conflict: nobody has edited INS by hand yet.
- Summary: **1 created**, **4 updated**, **12 unchanged**, **1 marked
  deleted**, 0 restored.
  - created: `INS-0013` (case 5);
  - updated: `INS-0001` and `INS-0014` (changed text, case 3), `INS-0007`
    (parent `1005` → `1006`, case 4), `INS-0009` (its Notes now say "deleted",
    case 7);
  - marked deleted: `INS-0018`, which is missing from revision B (case 6);
  - "Rows the source marks deleted … newly marked: 1 (INS-0009)";
  - "Compliance set to “-” because Applicability is N: 1". `INS-0013` arrives
    with Applicability `N` and Compliance `C`; the consistency rule makes it
    `-` (case 40).
- On **Overview**, INS shows revision B, Active 16, Deleted 2.
- In the INS table choose status **deleted**, **Filter**: `INS-0009` and
  `INS-0018`, struck through.
- `INS-0010` stays active: its Notes mention a deletion in the middle of the
  text, which is no marker (case 52).
- **Change log** tab: the four field changes, with source `import`, and the two
  status changes ("marked deleted in source document", "absent from
  re-imported document").
- `INS-0012 → SW-TM-003` is a parent at a lower level (case 34); Lesson 12
  shows where it is listed.

**Ticking.** Every change from the file is ticked; **Tick all** and **Untick
all** switch the whole list. An unticked change keeps the current state, and
the choice is remembered: the next update that brings the same value keeps it
without asking ("kept by an earlier decision"); a different value is a
conflict, because the field is now yours. A new requirement left unticked is
not created, and nothing is remembered about it. **Cancel** leaves the page
(to the import form, or after a re-map to the document's Settings); nothing
has been written.

If an update would mark more than half of a document's active requirements
deleted, the review page opens with a red warning at the top; Lesson 19 shows
it.

A new revision that drops a column works the same way as a column set to
skip: had revision B no `rationale` column, the review page would list each
non-empty Remarks that revision A filled from it as a conflict, **keep** or
**empty**. Kept, the value stays and the question does not come back (the
mapping no longer fills Remarks); emptied, the change log keeps the old value.
To keep such values coming from the file, map a column of the new file to the
field.

<details><summary>Check: a requirement vanished from the new revision. Is it gone from the database?</summary>

No. It is marked deleted (`INS-0018`), keeps its history in the change log, and
stays in the flowdown trace, struck through (Lesson 14). Should it come back in a later
revision, the review page lists the restore and the import restores it
(counted under "restored"). Had you deleted it by hand, its return would be a
conflict: **keep deleted** or **restore**.
</details>

## Lesson 11: A renamed document (DPU replaces ICU)

**Goal:** a successor document with new IDs, and retiring the old one.
Cases 8, 12, 24, 27, 28, 29, 35, 37, 51.

The DEMO subsystem document ICU was reissued as DPU: new file, new title, new
ID prefix. Its `UpdatesMade` column says "was ICU-…".

**Steps**

1. **Import file** `examples/documents/L2_DPU_subsystem_requirements.csv`,
   *Label* `DPU`, *Hierarchy level* `2`. **Analyze file →**, **Run import**.
2. **Import file**
   `examples/documents/L3_ASW_software_requirements_revB.csv_SEMICOLON`,
   *Target document* **update existing: ASW (rev A)**, *Revision* `B`.
   Choosing the target fills *RequirementID template* under **Advanced** with
   `SW-{Area}-{Num}` by itself; check it is there. **Analyze file →**,
   `area` and `num` → **skip**, **Run import**. Read the review page, then
   **Apply**.
3. On **Overview**, click **Settings** in the ICU row. *Superseded by*: **DPU**.
   **Save settings**.

**Expected result**

- Step 1: **11 created**. A warning: "1 requirement ID(s) occurred on more
  than one source row — only the first row of each was imported … DPU-0005"
  (case 37). `DPU-0005` has the first row's Title, `Compression`, not the
  second row's `Compression (copy)`; the command line keeps the first row
  too. "Rows the source marks deleted … newly marked: 1 (DPU-0010)":
  its Definition starts with "Deleted:" (case 51).
- Step 2: the review page has no conflict and lists "2 new requirement(s),
  8 changed field(s)": the new `SW-HK-004` and `SW-MM-002`, and eight
  *ParentID* cells that moved from ICU to DPU IDs. After **Apply**:
  **2 created**, **8 updated**, **5 unchanged**, 0 marked deleted.
  - `SW-TM-002` names `DPU-0002 ICU-0002` and `SW-HK-001`
    `DPU-0006 SW-HK-002`: space-separated (case 24); `SW-TM-002` carries the
    old ID next to the new one (case 12).
  - `SW-TC-002`'s cell ` DPU-0006 ` has spaces around it and resolves
    (case 27). `SW-HK-004`'s `dpu-0003` resolves to `DPU-0003` (case 28).
  - `SW-MM-002` names `DPU-OR-01` (case 29) and the deleted `DPU-0010`.
- `DPU-0008` names itself next to `INS-0007` (case 35). Its Parents cell
  shows only `INS-0007`; Resolve lists the self-reference (Lesson 12).
- Step 3: the message "Settings of 'ICU' saved — superseded by 'DPU', 6
  requirement(s) withdrawn". A **Superseded** tab appears. The ICU row reads
  "superseded by DPU"; ICU has Active 0, Deleted 6.

Why by hand? An import supersedes an old document by itself only when the new
one took over every reference into the old one at the same level. Here ASW
still names `ICU-0003`, `ICU-0005` and `ICU-0006` (case 8), so you decide.

<details><summary>Check: after step 3, what happens to <code>SW-TM-004</code>, whose parent is <code>ICU-0003</code>?</summary>

Its parent is withdrawn, so it has a lost parent. It stays in the trace with
`ICU-0003` struck through, and Resolve lists it with `DPU-0003` as the likely
successor (Lesson 12).
</details>

## Lesson 12: Resolve

**Goal:** the Resolve page, for everything the trace could not close by itself.
Cases 9, 10, 11, 12, 25, 30, 31, 32, 33, 34, 35, 36, 41, 46, 48, 49,
51.

**Steps**

1. Click the **Resolve** tab.
2. Read the banner and the cards from top to bottom.
3. In **Unresolved parent references**, row `IRD-2001`: type a *note*
   ("interface document, not in this project") and click **Legit external**.
4. Row `SRD-0042`: click **Document missing**.
5. In **Requirements without flowdown**, card MRD, row `1010`: click **Not
   applicable**.

**Expected result**

- Banner: "2 parent reference(s) and 40 requirement(s) without flowdown
  awaiting review."
- **Unresolved parent references (trace up)**: groups `IRD…` with `IRD-2001`
  referenced by `INS-0015` (case 25) and `SRD…` with `SRD-0042` referenced by
  `INS-0016` (case 30). `THM-04`'s `XY-B INS 0006` is not listed: it
  resolved (case 49).
- Two folded lists inside that card (click to open):
  - "1 requirement(s) whose ParentID cell holds text that is not an
    identifier": `See operations concept` → `INS-0017` (case 31);
  - "1 Compliance / Applicability value(s) hold line breaks or control
    characters": Compliance, reads as `C C`, `INS-0011` (case 41).
- **Parent references that don't point upward** (check only), 6 rows:
  `DET-003 → DPU-0004` same level (case 33), `DPU-0008 → DPU-0008` same
  document (case 35), `INS-0011 → INS-0010` same document (case 32),
  `INS-0012 → SW-TM-003` (case 34), `SW-HK-001 ↔ SW-HK-002` (case 36).
- **Parent references lost to a withdrawn requirement** (check only), 5 rows:

  | Requirement | Names as parent | Found in the current document |
  |---|---|---|
  | `INS-0008` | `1009` | nothing (case 46) |
  | `SW-MM-001` | `ICU-0005` | `DPU-0007`, "same text 0.98" (case 10) |
  | `SW-MM-002` | `DPU-0010` | nothing (case 51) |
  | `SW-SM-001` | `ICU-0006` | nothing (case 11) |
  | `SW-TM-004` | `ICU-0003` | `DPU-0003`, "named" (case 9) |

  *named* means the successor's own history gives the old ID (`DPU-0003`
  says "was ICU-0003"). *same text* / *similar text* is a guess from the
  wording: read both before you change anything. `SW-TM-002 → ICU-0002` is not
  listed: it also names `DPU-0002` (case 12).
- **Requirements without flowdown (trace down)**: one card per document with
  the requirements nothing derives from, for example MRD `1010` (case 48).
- Steps 3 and 4 change the page in place, without a message: the row's
  status badge turns to `legit external`, then `document missing`, and the
  banner count drops from `2 parent reference(s)` to `1`, then `0`. On the
  requirement tables the badges change colour: grey (legit external), blue
  (document missing), yellow (still to review).
- After a reload the decided groups (`IRD…`, `SRD…`) load folded (▶), so the
  card looks empty; its counter line reads "0 to review · 1 document missing ·
  1 legit external". Click a group to open it.
- After step 5, `1010` shows "not applicable". The decisions survive
  re-imports; a review closes by itself once the missing link exists.

The check-only lists change nothing: the fix belongs in the source document,
then you re-import it.

<details><summary>Check: Resolve says <code>SW-MM-001</code> lost its parent <code>ICU-0005</code> and suggests <code>DPU-0007</code>. Where do you fix it?</summary>

In the source of ASW: change the Parent of `SW-MM-001` to `DPU-0007` (after
reading both texts) and re-import ASW. You can also edit the ParentID in the
GUI (Lesson 16), but the next import of the old file brings the old value
back, as a conflict on the review page (Lesson 19).
</details>

## Lesson 13: The Superseded tab

**Goal:** see what replaced each withdrawn requirement. Case 8.

**Steps**

1. Click the **Superseded** tab.
2. Click **show all 6**.

**Expected result**

- One pill **ICU → DPU**; the card says "ICU replaced by DPU", "4 of 6
  requirement(s) were traced to".
- Each row puts the old requirement beside its replacement with a word diff:
  `ICU-0002` → `DPU-0002` *named* ("~~64~~ 128 GB"); `ICU-0003` → `DPU-0003`
  *named*; `ICU-0005` → `DPU-0007` *same text 0.98*; `ICU-0006` → "nothing in
  DPU names it…".
- The right column shows who traced to the old requirement and what it traces
  to now: `SW-TM-002` "still names it", now → `DPU-0002`; `SW-TM-004` "still
  names it", now → "no live parent".
- "show all 6" adds `ICU-0001` and `ICU-0004`, which nothing traced to any
  more.

To undo a supersession, set *Superseded by* back to "— not superseded —"
under Settings: the requirements are restored.

<details><summary>Check: why does <code>SW-TM-004</code> have "no live parent" while <code>SW-TM-002</code> has one?</summary>

`SW-TM-002` names `DPU-0002` next to `ICU-0002`; `SW-TM-004` still names only
`ICU-0003`, which is withdrawn.
</details>

## Lesson 14: The flowdown trace

**Goal:** read the cross-document view. Cases 6, 7, 20, 36, 46, 48.

**Steps**

1. Click the **Flowdown trace** tab.
2. Find the rows below; click a key list ("… +1") to expand it.

**Expected result**

- "44 leaf requirement(s)". Columns: *External*, one column per document
  (`L0 · MRD`, `L1 · INS`, `L2 · ICU`, `L2 · THM`, `L2 · PSU`, `L2 · DET`,
  `L2 · DPU`, `L3 · ASW`, `L4 · OPS`), then *Leaf*, *Title*, *Definition*,
  *Applicability*, *Compliance*, *Compliance Notes*.

  The number after **L** is the document's hierarchy level: ICU, THM, PSU,
  DET and DPU are all level 2. Documents of one level appear in the order you
  created them.
- `INS-0018` and `INS-0009` are leaf rows, struck through and shaded red
  (cases 6, 7).
- `INS-0008`: MRD column `1009`, struck through (case 46).
- `1010`: a leaf with no ancestors (case 48).
- `SW-TM-004`: MRD `1005`, `1008`; INS `INS-0003`; ICU `ICU-0003` struck
  through.
- `SW-HK-001` and `SW-HK-002` are both leaf rows (case 36). In each row the
  ASW column shows the leaf itself in bold and below it the other one, its
  ancestor in the same document. The trace download (Lesson 18) lists the
  other one in the column `Level 3 (ASW)`.
- `OPS-005` is a leaf; `SW-TC-001` is not (case 20).
- Gray `↓` values under Applicability and Compliance are inherited from the
  ancestors (Lesson 2), e.g. `SW-HK-001`: ↓ Y, ↓ PC.

The table downloads above the trace are in Lesson 18. The CLI writes the
same trace in its own layout (Lesson 22).

`examples/expected/gui_trace.csv` is the leaf table the automated GUI check
compares against: one row per leaf in the state at the end of this lesson
(Lessons 15 and 16 change values and leaves later). Its layout is not the
trace download's: one column per document, named by label, IDs separated by
`, ` in any order, then Definition, Applicability and Compliance. Compare a
row by its RequirementID, or let the check do it:
`cd gui && .venv/bin/python -m pytest tests/test_examples_gui.py`.

<details><summary>Check: the trace has 44 rows, but the project has many more requirements. Why?</summary>

The trace has one row per leaf. Every requirement that has a child appears
inside the rows of its descendants, not as a row of its own.
</details>

## Lesson 15: Requirement tables and annotation

**Goal:** work in a document's table: filter, look up links, annotate
Applicability and Compliance, and see the consistency rule. Case 40.

**Steps**

1. **Overview** → click **INS**.
2. Type `door` in the search box, **Filter**. Clear it again.
3. Click a parent ID (e.g. `1004` in the row of `INS-0010`): the parent's row
   opens in place, marked ↑. Click it again to close it.
4. Row `INS-0013`: type `C` in *Compliance* and click **Save** in that row.
5. Row `INS-0014`: *Compliance* `PC`, *Compliance Notes*
   `Margin under review`, **Save**.
6. Click into the *Definition* of any row: it opens for editing. Press Esc to
   leave it unchanged.
7. Tick **Group by applicability** and untick it again.

**Expected result**

- Header "16 requirement(s)". The search finds `INS-0011` only.
- After step 4, `INS-0013`'s Compliance is back to `-`: its Applicability is
  `N`, so the consistency rule applies (case 40). The change log shows both
  steps: `-` → `C` and `C` → `-` with the note "Applicability is N". Typing
  `N` into an *Applicability* field also sets *Compliance* to `-` right away.
- After step 5 the row flashes; `INS-0014` keeps `PC` and the note after a
  reload.
- Gray values: ↓ under *Appl. ↓* and *Comp. ↓* (inherited from ancestors) and
  ↑ under *Applicability* and *Compliance* (rolled up from implementers). In
  this project OPS (level 4) is the deepest level, so the OPS requirements are
  the implementers. They carry no Applicability or Compliance, so the ↑ values
  read `TBD` where OPS requirements sit below. Lesson 26 shows the rollup with
  real values.

Two people, or two browser tabs, saving the same requirement: the second save
is refused with "… was saved elsewhere since (now vN) — reload it; nothing was
saved".

<details><summary>Check: you set Applicability <code>N</code> on a requirement that had Compliance <code>C</code>. What is stored?</summary>

Applicability `N`, Compliance `-`. The rule runs on every write, so `C`
cannot be stored next to `N`.
</details>

## Lesson 16: Edits by hand, internal documents and the change log

**Goal:** the edit form, a document you write yourself, and the history.

**Steps**

1. In the INS table click **Edit** in the row `INS-0014`.
2. *Notes*: `Checked against the thermal analysis.`; *Change note*:
   `Training lesson: edit form`. **Save changes**.
3. **Overview** → **New empty document**: *Label* `INT`, *Title*
   `Internal notes`, *Level* `3`, kind **internal**. **Create document**.
4. Click **INT** → **+ New requirement**. *Requirement ID* `INT-001`,
   *Document* INT, *ParentID* `INS-0016`, *Title* `Baffle check`,
   *Definition* `The team shall verify the baffle design against the
   straylight requirement.`, *Applicability* `Y`, *Compliance* `C`.
   **Create requirement**.
5. **Change log** tab. Type `INT-001` in the filter, **Filter**.

**Expected result**

- Step 2: "Saved — now version 4". The **History** panel on the right lists
  Notes (with your change note), ComplianceNotes and Compliance from Lesson 15,
  and the Definition change from the revision B import.
- Step 3: "Document 'INT' created"; INT appears at level 3 as *internal*.
- Step 4: "Requirement 'INT-001' created". In the INS table, `INS-0016` now
  has the child `INT-001`.
- Step 5: five entries for `INT-001` (ParentID, Title, Definition,
  Applicability, Compliance), source `manual`, note `created`: a requirement
  made by hand records its fields.
- The **Status** field of the edit form marks a requirement deleted by hand;
  that is recorded too.

A field you edit by hand is yours from then on. When a later file brings a
different value, the update does not overwrite it: the review page shows a
conflict, your value next to the file's, and you choose **keep current** or
**take the file's**. Lesson 19 does this for the `INS-0014` edits of Lessons 15
and 16. A requirement you touched in any way (a field, its status, its
resolution in Resolve) is protected the same way: when a later file drops it,
you choose **keep active** or **mark deleted**.

<details><summary>Check: where do you find the value a field had before an import changed it?</summary>

In the change log (tab, or the History panel of the requirement): every change
keeps its old value, new value, source, time and note.
</details>

## Lesson 17: Glossary

**Goal:** acronyms explained on hover.

**Steps**

1. In the repository root, create the folder `output/` if it is not there
   (`mkdir output`; git ignores it). Save this text as
   `output/demo_glossary.csv`:

   ```text
   acronym,definition
   DPU,Data Processing Unit
   DET,Detector readout
   PSU,Power Supply Unit
   INS,Instrument
   ```

2. **Glossary** tab → *File* `output/demo_glossary.csv`, keep **Replace
   existing acronyms** ticked, **Import**.
3. Open the DET table and hold the mouse over "DET" in a Definition.

**Expected result**

- "Imported 4 acronym(s) from demo_glossary.csv (replaced the previous
  glossary)". The list shows the four entries.
- In the table, the acronyms are underlined; the tooltip reads "Detector
  readout".
- A LaTeX glossary works as well (`\newacronym{ASW}{ASW}{Application
  Software}`); untick **Replace existing acronyms** to add to the list.

<details><summary>Check: you import a second file with "Replace existing acronyms" ticked. What happens to the first four?</summary>

They are replaced by the new file's entries. Untick the box to add instead.
</details>

## Lesson 18: Every export

**Goal:** every file the GUI writes, and the settings they share. Case 42.

**Steps**

1. **Export** tab. Under **Whole project** click each button:
   **All requirements (CSV, DOORS)**, **All requirements (LaTeX snippet)**,
   **LaTeX standalone preview**.
2. Under **Per document**, INS row: **CSV**, **LaTeX**, and the **Table**
   buttons **CSV** and **XLSX**.
3. Under **Tables**: download each table (CSV or XLSX) once.
4. csvsimple CSV, for LaTeX: under **Whole project** click **All requirements
   (CSV, csvsimple)**, then **csvsimple** in the ASW row under **Per
   document**.
5. **Output settings**: *Vocabulary* **A / NA**, *Compliance replacements*
   `= TBD`, **Save output settings**. Download the INS CSV again.
6. Set *Vocabulary* back to **As stored**, empty the replacements, save.

**Expected result**

| Export | File | Contents |
|---|---|---|
| All requirements (CSV, DOORS) | `DEMO_all_requirements.csv` | 18 columns, `;`-separated, active requirements only |
| All requirements (CSV, csvsimple), per document **csvsimple** | `DEMO_all_requirements.csv`, `DEMO_ASW_requirements.csv` | csvsimple form for LaTeX (`;`; braces only around a field that contains `;`, such as `SW-TM-005`); the whole-project file is blocked in this project (below) |
| All requirements (LaTeX snippet) | `DEMO.tex` | `\printMRDOverview`, `\printMRD` … macros over `pnptable`, to `\input` into a master document |
| LaTeX standalone preview | `DEMO_all_requirements.tex` | a complete document; it compiles with `pdflatex` as it is |
| Per document CSV / LaTeX | `DEMO_INS_requirements.csv`, `INS.tex` | the same, one document |
| Per document Table CSV / XLSX | `DEMO_requirements_INS.csv` / `.xlsx` | the table as the page shows it, ↑/↓ columns included |
| Tables: Documents overview | `DEMO_documents.csv` / `.xlsx` | the Overview table |
| Tables: Flowdown trace | `DEMO_flowdown_trace.csv` / `.xlsx` | the trace, columns `Level 0 (MRD)`, `Level 1 (INS)`, `Level 2 (ICU)` … `Level 4 (OPS)` (the hierarchy level of each document), with ↓ values |
| Tables: Resolve (7 lists) | `DEMO_resolve_parent_references`, `…_top_level_references`, `…_unparsed_parent_text`, `…_special_values`, `…_same_level_references`, `…_lost_parent_references`, `…_without_flowdown` | each Resolve list |
| Tables: Glossary, Change log | `DEMO_glossary`, `DEMO_change_log` | as shown |
| Tables: Superseded: ICU → DPU | `DEMO_superseded_ICU.csv` / `.xlsx` | the Superseded comparison |

- Every page's own **Table CSV / XLSX** buttons honour its filter, search and
  sort: what you see is what you get.
- Step 4, whole project: the export is **blocked** with "INS-0004 / ParentID
  cannot be written as csvsimple: a line break ends the row". An export never
  silently drops or mangles a requirement. The ASW export works:
  `DEMO_ASW_requirements.csv` in csvsimple form.
- Step 5: the INS CSV writes `INS-0013` as `NA`/`NA` and `A` for every `Y`.
  Rows with an empty Compliance would read `TBD`.
- Deleted requirements are not exported (the trace keeps them, marked).
- Table CSVs start with a byte order mark so Excel reads them as UTF-8. A cell
  starting with `=`, `+`, `-` or `@` is written as it is; a spreadsheet program
  may read it as a formula. The XLSX files keep such cells as text.
- **Roll up Applicability/Compliance** (output settings) writes the ↑ values
  instead of the entered ones; Lesson 26 uses it.

Special characters (Ω, ≤, µ, ±, ⁻⁶; case 42) are kept in every CSV and XLSX
output.
The LaTeX exports turn those LaTeX cannot typeset directly into commands
(`\ensuremath{\Omega}`) and the standalone preview loads `inputenc`, so it
compiles as is. A LaTeX document that reads a CSV through `csvsimple` gets the
characters raw: give it `\usepackage[utf8]{inputenc}` and
`\usepackage{newunicodechar}` with a line such as
`\newunicodechar{≤}{\ensuremath{\leq}}` for each character the font lacks.

<details><summary>Check: the whole-project csvsimple export is blocked because of INS-0004. Name two ways out.</summary>

Export per document (the documents without a line break in a cell export
fine), or remove the line break from `INS-0004`'s ParentID (in the source file
and re-import, or with the edit form).
</details>

## Lesson 19: Correcting an import

**Goal:** fix a column mapping after the fact, decide the conflicts it
raises, and see the safety stops.

**Steps – re-map**

1. **Overview** → INS **Settings**. The card **Column mapping** shows the
   mapping the last import applied, each column with its field, among them
   `rationale → Remarks`. Click **Re-map columns**.
2. Every column is listed, prefilled with the stored mapping. Set `rationale`
   to **ComplianceNotes**. Leave the tick box unticked. Click **Re-run import
   with this mapping**. The review page opens.
3. Decide the seven conflicts: **empty** for the four *Remarks*, **keep
   current** for the three fields of `INS-0014`. **Apply** turns active once
   every conflict has a choice; click it.
4. Open **Settings** → **Re-map columns** again, set `rationale` back to
   **Remarks**, re-run. Choose **empty** for the four *ComplianceNotes* that
   hold the rationale and **keep** for `INS-0014`'s, then **Apply**.

**Expected result – re-map**

- Step 2: "7 conflict(s) to decide; changes from the file: 0 new
  requirement(s), 4 changed field(s), 0 to mark deleted, 0 to restore."
  - Four conflicts "the column mapping no longer fills this field": the
    *Remarks* of `INS-0001`, `INS-0002`, `INS-0005`, `INS-0013`, which the old
    mapping filled from `rationale`. **keep** leaves the value (the new mapping
    no longer fills Remarks, so the question does not come back); **empty**
    clears it.
  - Three conflicts "edited by hand, the file says otherwise", your edits from
    Lessons 15 and 16: `INS-0014` *Notes* (`Checked against the thermal
    analysis.`, the file: empty), *Compliance* (`PC`, the file: `C`) and
    *ComplianceNotes* (`Margin under review`, the file: empty, since
    `INS-0014` has no rationale).
  - Ticked: the *ComplianceNotes* of the four requirements, now the rationale.
- Step 3: **0 created, 4 updated, 13 unchanged**. "Your decisions on the review
  page" lists the four Remarks "emptied" and the three `INS-0014` fields
  "kept". The change log keeps the emptied values; each kept field has an entry
  with source `review` whose note names the file's value you rejected.
- Step 4: the review page has five conflicts, the four *ComplianceNotes* and
  `INS-0014`'s (the mapping no longer fills the field); the four *Remarks*
  come back as ticked changes; and "2 value(s) kept by an earlier decision":
  `INS-0014` *Notes* and *Compliance*. The file still says what you rejected
  in step 3, so it does not ask again; a different value would. After
  **Apply**: **0 created, 4 updated, 13 unchanged**; *Remarks* hold the
  rationale again, and `INS-0014` keeps your three values.
- Changing which column becomes the RequirementID (or the ID template) is a
  different thing: it replaces every requirement of the document. The form
  refuses it until you tick "I am changing the identifier mapping and accept
  that … requirement(s) will be replaced"; then the review page lists the
  replacement.
- A document imported from a PDF cannot be re-mapped: "'PSU' was imported from
  a PDF — re-mapping it here isn't supported yet." Import it again as a new
  document.

**Steps – the wrong file**

1. **Import file** `examples/documents/L2_THM_thermal_requirements.csv`,
   *Target document* **update existing: MRD**. **Analyze file →**, **Run
   import**.
2. Read the review page, then click **Cancel**.

**Expected result – the wrong file**

The review page opens with a red warning at the top: "This update would mark 9
of 9 requirements deleted — is this the right file, sheet and RequirementID
column?". Below it, "6 conflict(s) to decide … 8 to mark deleted": `1010`,
which you touched in Lesson 12 (its resolution), with **keep active** or
**mark deleted**, and the five THM IDs, which belong to the document THM, with
**skip** or **move here**. Nothing has been written; after **Cancel**, MRD
still has Active 9.

**Steps – two columns for one field**

1. Save this text as `output/collide.csv` (the folder from Lesson 17):

   ```text
   RequirementID;Text;Definition
   X-1;text one;def one
   X-2;text two;def two
   ```

2. **Import file** with it, *Label* `COL`. **Analyze file →**. Read the
   mapping page, then click **Cancel** (do not import it into DEMO).

**Expected result – two columns for one field**

A yellow box: "Several source columns want the same target — only one can fill
it." with `Definition ← text, definition`. Both columns are listed under
**Columns to map**, marked "same target as another column": `definition` is
preselected for Definition (the column named after the field wins), `text` is
on skip. Point `text` elsewhere if its values matter. The command line follows
the same rule: it maps `definition` and asks about `text`.

Why Cancel: a document at a new, deeper level would become the project's
implementer level and empty every ↑ value (Lesson 15). Try odd files in a
separate scratch project.

**Workbooks with several sheets.** When an xlsx file has more than one sheet,
the mapping page shows a *Sheet* list and **Re-analyze with this sheet**.
Pick the sheet that holds the requirements first. The choice is stored with
the document and reused by **Re-map columns**.

<details><summary>Check: you re-imported a document and your Compliance annotations are gone. Are they lost?</summary>

No. A Compliance you entered changes only by your choice: the file's value is
a conflict on the review page, and only **take the file's** writes it. If you
chose that, the change log holds the old value. A file that has no Compliance
column at all leaves the stored Compliance alone; only columns the file
carries are written. A column an earlier import filled and the new mapping no
longer reads is a conflict as well: **keep** or **empty**.
</details>

---

# Part 3 – The command line on the DEMO set

The command line needs no database. It reads files, asks about unknown
columns in the terminal, and writes files. Use a second terminal: the GUI
keeps running in the first one (Lesson 26 still needs it). Open it in
the repository root, activate the core environment
(`source rm_env/bin/activate`) and stay there.

Answers to the mapping questions are remembered in `.cache/` of the folder you
run the command from (a hidden folder, ignored by git). A question answered
once is not asked again for the same file. To forget all answers:

```bash
python requirements_cli.py manage --clear-cache
```

## Lesson 20: Normalize single files (`manage`)

**Goal:** turn single documents into the 18-column form. Cases 19, 43, 44.

**Steps**

1. ```bash
   python requirements_cli.py manage examples/documents/L2_THM_thermal_requirements.csv
   ```
2. ```bash
   python requirements_cli.py manage examples/documents/L2_DPU_subsystem_requirements.csv -o output/dpu_normalized.xlsx
   ```
3. ```bash
   python requirements_cli.py manage --template output/requirements_template.xlsx
   ```
4. ```bash
   python requirements_cli.py manage --batch examples/documents/ --type pdf
   ```

**Expected result**

- Step 1: the headers are mapped automatically (`Mapping column
  'requirementid' to 'RequirementID'` …), "Extracted 5 requirements", "Saved to
  output/L2_THM_thermal_requirements_normalized.csv". Open it: 18 columns,
  `THM-04` reads "Maßtoleranz" (cases 43, 44). The default output is
  `output/<file name>_normalized.csv`.
- Step 2: "Saved to output/dpu_normalized.xlsx". `-o` is relative to the
  folder you run the command from, and its extension picks the format
  (`.csv` or `.xlsx`).
- Step 3: "Template generated: output/requirements_template.xlsx", an empty
  sheet with the 18 headers.
- Step 4: "Found 2 file(s) to process", then in name order: the DET PDF,
  "Extracted 6 requirements"; the PSU PDF, "Extracted 0 requirements" and
  "WARNING: L2_PSU_power_requirements.pdf yielded 0 requirements (the command
  line reads keyword-line PDFs only)". Both are saved ("BATCH COMPLETE: 2/2
  files processed"). A table PDF needs the GUI's table scheme (case 19,
  "differs"). DET's normalized file shows the CLI's untrimmed page header and
  footer in `DET-003`'s ComplianceNotes (case 16).

Without `--type`, `--batch` also takes the spreadsheets, CSV and
`.csv_SEMICOLON` files of the folder and asks about their unknown columns. If
any file fails, the command ends with exit code 1.

<details><summary>Check: you run <code>manage</code> from inside <code>examples/</code> with <code>-o out.csv</code>. Where is the file?</summary>

`examples/out.csv`: `-o` is relative to the current folder. Run the CLI from
the repository root to keep outputs in `output/`.
</details>

## Lesson 21: The config file and `pipeline`

**Goal:** trace a whole document set in one command. Cases 1, 2, 13, 19, 20,
31, 37, 38, 41, 45.

A *config file* (`.cfg`) lists the documents and their order. Open
`examples/demo.cfg`:

```ini
[general]
output_dir = output/examples        # relative to the cfg file
debug = false

[sources]                           # label = file [:: sheet]
MRD = documents/L0_MRD_mission_requirements.xlsx
INS = documents/L1_INS_instrument_requirements_revB.xlsx
DPU = documents/L2_DPU_subsystem_requirements.csv
DET = documents/L2_DET_detector_readout_requirements.pdf
THM = documents/L2_THM_thermal_requirements.csv
ASW = documents/L3_ASW_software_requirements_revB.csv_SEMICOLON

[hierarchy]
order = MRD, INS, DPU, DET, THM, ASW   # most abstract first

[transforms]                        # ID templates
ASW = SW-{Area}-{Num}

[extra_links]                       # matched after the hierarchy is built
OPS = documents/OPS_operations_requirements.xlsx

[export]
ancestry_xlsx = demo_trace.csv
```

(The comments above are added for this course; in a real `.cfg` put comments
on their own line starting with `#`.) Paths in a cfg are relative to the cfg
file, so `output_dir` here is `examples/output/examples/`. The command line
has one level per source and no revisions: it reads INS and ASW revision B,
DPU instead of ICU, and not PSU (case 19). A workbook with several sheets
needs its sheet named: `INS = file.xlsx :: Requirements`.

**Steps**

1. ```bash
   python requirements_cli.py pipeline -c examples/demo.cfg
   ```
2. It stops four times with "Enter target column name/number for '…' (or
   'skip' to ignore):". Answer by typing and pressing Enter:

   | Question for | Answer | Why |
   |---|---|---|
   | `rationale` (INS) | `Remarks` | case 2 |
   | `area` (ASW) | `skip` | used by the ID template only (case 13) |
   | `num` (ASW) | `skip` | same |
   | `1` (OPS) | `skip` | a numeric header (case 45) |

   You may also type the number shown next to a column name (`8` for
   Remarks). MRD asks nothing: its headers are the 18 standard ones, "All
   columns were successfully mapped automatically." (case 1).

**Expected result**

- Ten WARNING lines, in this order:
  - `Compliance of INS-0011 holds a line break or control character, kept as written: 'C\nC'` (case 41)
  - `Duplicate RequirementID DPU-0005 in 'DPU' ignored; keeping the one from 'DPU'` (case 37)
  - `Duplicate RequirementID INS-0005 in 'DET' ignored; keeping the one from 'INS'` (case 38)
  - `ParentID of SW-HK-001 names SW-HK-002, a parent reference that doesn't point upward (same document); the link is kept` (case 36)
  - `ParentID of SW-HK-002 names SW-HK-001, a parent reference that doesn't point upward (same document); the link is kept` (case 36)
  - `ParentID of DPU-0008 names itself; it traces nowhere` (case 35)
  - `ParentID of INS-0011 names INS-0010, a parent reference that doesn't point upward (same document); the link is kept` (case 32)
  - `ParentID of INS-0012 names SW-TM-003, a parent reference that doesn't point upward (lower level, ASW); the link is kept` (case 34)
  - `ParentID of INS-0017 holds text that is not an identifier, nothing is traced: 'See operations concept'` (case 31)
  - `ParentID cycle through SW-HK-001, SW-HK-002: each is its own ancestor; the links are kept` (case 36)

  The six ParentID warnings are what the GUI's Resolve page lists under
  "Parent references that don't point upward" and "text that is not an
  identifier" (Lesson 12). Each link is kept as written.
- `Ancestry trace exported to '…/examples/output/examples/demo_trace.csv' (38 rows)`
- Last line: `Generated pipeline config: …/examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg`
- `examples/output/examples/normalized_for_trace/` holds one normalized file
  per label (`mrd_normalized.xlsx` … `ops_normalized.xlsx`) and the generated
  cfg, which points at them.
- Run the command again: no questions this time (the cache), same result.

Extra-link sources (`[extra_links]`) are matched into the finished hierarchy:
each OPS row holds its parents and their ancestors (case 20).

<details><summary>Check: the run asks only about <code>area</code>, <code>num</code> and <code>1</code>, not about <code>rationale</code>. Why?</summary>

The answer for `rationale` in that INS file is already in the cache, from an
earlier run in the same folder. Clear the cache to be asked again.
</details>

## Lesson 22: Read the CLI trace

**Goal:** understand `demo_trace.csv` and check it against the expected result.
Cases 6 to 12, 20 to 36, 39 to 42, 46, 48 to 52.

**Steps**

1. Open `examples/output/examples/demo_trace.csv` in a spreadsheet program
   (separator `;`, UTF-8). The file has no byte order mark: in Excel use
   Data > From Text/CSV and choose UTF-8, or `ß`, `≤`, `µ` come out wrong.
2. Find the rows below by their *RequirementID*.
3. Compare with `examples/expected/cli_trace.csv`, the expected result, or run
   the automated check:

   ```bash
   python -m pytest tests/test_examples.py
   ```

**Expected result**

The columns: `Level -1 (External)`, `Level 0 (MRD)` … `Level 6 (OPS)`, then
the 18 schema columns of the leaf and `TopLevel_Definition`. Here *Level N*
is the document's position in the cfg's hierarchy order (ASW is `Level 5`),
while the GUI's trace (Lesson 14) shows each document's hierarchy level (ASW
is `L3`). A cell with several IDs puts one per line. The table covers every
case of this lesson;
`examples/expected/cli_trace.csv` (step 3) holds the expected row of every
leaf, these included.

| RequirementID | What you see | Cases |
|---|---|---|
| `INS-0009` | a leaf row, Notes "deleted" | 7 |
| `INS-0018` | absent: the CLI reads revision B only | 6 (differs) |
| `INS-0008` | Level 0 `1009 [DELETED]` | 46 |
| `1010` | a leaf without ancestors | 48 |
| `INS-0013` | Applicability `N`, Compliance `C` (no consistency rule) | 40 (differs) |
| `INS-0015`, `INS-0016` | Level -1 `IRD-2001`, `SRD-0042` | 25, 30 |
| `INS-0017` | no ancestors at all | 31 |
| `INS-0011` | Level 1 `INS-0010`, without `[DELETED]` (INS-0010's Notes mention a deletion mid-text); Compliance `C` and `C` on two lines | 32, 41, 52 |
| `SW-TM-004` | Level -1 `ICU-0003` (ICU is not in the cfg) | 8, 9 |
| `SW-TM-002` | Level -1 `ICU-0002`, Level 2 `DPU-0002`: its cell `DPU-0002 ICU-0002` is split at the space | 12, 24 |
| `SW-MM-001`, `SW-SM-001` | Level -1 `ICU-0005`, `ICU-0006` | 10, 11 |
| `SW-MM-002` | Level 2 `DPU-0010 [DELETED]` and `DPU-OR-01` | 29, 51 |
| `SW-HK-001`, `SW-HK-002` | each lists the other in Level 5 (ASW); `SW-HK-001`'s cell `DPU-0006 SW-HK-002` is split at the space (Level 2 `DPU-0006`) | 24, 36 |
| `DPU-0008` | Level 1 `INS-0007` and Level 0 its parent `1006`, but not `DPU-0008`: its cell `INS-0007 DPU-0008` names itself too, and a requirement is not its own ancestor | 24, 35 |
| `OPS-004` | Level 5 `SW-TC-002`; Level 2 `DPU-0006`, which `SW-TC-002` writes as ` DPU-0006 ` (spaces around it); Level 0 `1004`, `1006`, INS-0004's parents, written on two lines of one cell | 23, 27 |
| `SW-HK-004` | Level 2 `DPU-0003`, written `dpu-0003` | 28 |
| `DET-003` | Level 2 `DPU-0004`, a parent at the same level | 33 |
| `INS-0012` | Level 5 `SW-TM-003`, a parent at a lower level (`SW-TM-003` has no row of its own); Level 1 `INS-0002` and Level 0 its parents `1002`, `1004`, written `1002; 1004`: numeric IDs stay `1002`, never `1002.0` | 21, 26, 34 |
| `THM-04` | Level 1 `INS-0006`, written `XY-B INS 0006` | 49 |
| `SW-HK-003` | Level 4 `THM-and-05` and `THM-or-02` | 29, 50 |
| `INS-0016`, `DPU-0009`, `DET-002`, `THM-01`, `THM-04`, `SW-TM-004` | Definitions with `10⁻⁶`, `Ω ±`, `µs`, `°C ±`, `ß`, `≤ 10 µs`, as written | 42 |
| `OPS-005` | Level 5 `SW-TC-001`, Level 1 `INS-0004`; `SW-TC-001` has no row of its own | 20, 22 |
| `INS-0015/16/17` | Compliance `N/A`, `NA`, `None`, as written | 39 |

The pytest check ends with "passed". Where CLI and GUI disagree on purpose,
the catalogue's "differs" says why.

<details><summary>Check: why is <code>ICU-0003</code> external in the CLI trace but struck through in the GUI trace?</summary>

The CLI reads only the documents in the cfg, and ICU is not listed, so its IDs
are external. The GUI holds ICU, superseded and withdrawn, so `ICU-0003` is a
known, deleted requirement.
</details>

## Lesson 23: `trace` again, `--no-filter` and `--debug`

**Goal:** repeat a trace without normalizing, and the two diagnostic options.

`trace` reads files that are already in the 18-column form. The generated cfg
of Lesson 21 lists exactly those.

**Steps**

1. ```bash
   python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg
   ```
2. ```bash
   python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg --no-filter -o output/nofilter
   ```
3. ```bash
   python requirements_cli.py trace -c examples/output/examples/normalized_for_trace/trace_pipeline.generated.cfg --debug -o output/debugrun
   ```

**Expected result**

- Step 1: no questions, "… demo_trace.csv' (38 rows)", the same file as
  Lesson 21.
- Step 2: `output/nofilter/demo_trace.csv` with 68 rows: one row per
  requirement, not only per leaf.
- Step 3: `output/debugrun/` holds the trace and the debug files
  `debug_all_requirements_*.json`, `debug_ancestry_*.json`,
  `debug_child_to_parent_*.json`, `debug_parent_to_child_*.json`,
  `debug_file_sources_*.json` and `debug_missing_as_key_after_filter.txt`, for
  the stages `after_scrape` and `after_filter`.
- `-o` overrides `output_dir`; it is relative to the current folder.

The generated cfg has no `[reference_fill]` section: `trace` on it repeats the
trace, not the reference fill of Part 4.

<details><summary>Check: when do you use <code>pipeline</code>, when <code>trace</code>?</summary>

`pipeline` for raw documents: it normalizes (asking about columns) and then
traces. `trace` for files already in the 18-column form, such as the
normalized files the pipeline wrote.
</details>

## Lesson 24: Compliance matrices (`matrix`)

**Goal:** split an annotated trace back into one file per document.

**Steps**

1. Run Step 2 of Lesson 23 if you have not (`output/nofilter/demo_trace.csv`,
   one row per requirement).
2. Open `output/nofilter/demo_trace.csv` in a spreadsheet program. In the row
   `INS-0001` set *Compliance* to `NC`. Save it as
   `output/nofilter/demo_trace_annotated.csv` (CSV, separator `;`, encoding
   UTF-8).
3. ```bash
   python requirements_cli.py matrix -c examples/demo.cfg --ancestry output/nofilter/demo_trace_annotated.csv
   ```

**Expected result**

- It prints the files it reads and one line per document, e.g.
  `[  17 rows] …/examples/output/examples/compliance/L1_INS_instrument_requirements_revB_normalized_compliance_matrix.csv`.
- Seven files in `examples/output/examples/compliance/`, named
  `<source file name>_normalized_compliance_matrix.csv` (with `:: sheet` in
  the cfg, the sheet name instead).
- In the INS matrix, `INS-0001` has Compliance `NC`.
- `--fmt xlsx` writes `.xlsx` instead; `--output-dir` puts the files
  elsewhere.

Why `--no-filter`: the default trace has rows for leaves only. An annotation
reaches a matrix only through a row of its own; requirements that appear only
as ancestors are taken from the normalized file, unannotated. Without
`--ancestry`, `matrix` reads the trace named in the cfg
(`examples/output/examples/demo_trace.csv`).

<details><summary>Check: you annotated <code>INS-0001</code> in the default (filtered) trace and the matrix does not show it. Why?</summary>

`INS-0001` has descendants, so it is no leaf and has no row in the filtered
trace; the matrix took its values from the normalized INS file. Annotate a
`--no-filter` trace instead.
</details>

---

# Part 4 – The UVIE workflow

UVIE writes the instrument software requirements in a file of its own,
`examples/uvie/UVIE_software_requirements.csv_SEMICOLON`: csvsimple format for
LaTeX, IDs built by the template `R-{Cat}-{N}/{Type}{Ver}`, and a
`ReferenceId` column naming each requirement's parents. Above it sit the
customer documents of the DEMO set: MRD → INS → DPU → UVIE. For every
baseline UVIE needs:

- **(a)** its own file back, unchanged except for `ReferenceId`, refreshed
  from the trace (the *reference fill*);
- **(b)** the compliance matrix for the customer.

[examples/uvie/README.md](../examples/uvie/README.md) describes the case
table of this file; read it before the two lessons.

The refreshed column holds, per requirement:

- its nearest traced parents (the *leaf ancestors*: of all its ancestors,
  those none of whose children is also one of its ancestors), sorted and
  separated by `, `; a deleted parent marked ` [DELETED]`; an external parent
  as written. If no ancestor is left that way (its ancestors form a ParentID
  cycle), all of them (Lesson 26, step 9);
- `Created` when none is found and the cell says `Created` (no parent by
  design);
- `Untraced` otherwise.

## Lesson 25: UVIE workflow on the command line

**Goal:** (a) and (b) with `examples/uvie/uvie.cfg`.

**Steps**

1. Read `examples/uvie/uvie.cfg`. New compared with `demo.cfg`: the ID
   template under `[transforms]` and the section

   ```ini
   [reference_fill]
   source = UVIE
   column = ReferenceId
   output = UVIE_software_requirements_refreshed.csv_SEMICOLON
   ```

2. ```bash
   python requirements_cli.py pipeline -c examples/uvie/uvie.cfg
   ```

   Answer the questions by the column they name: `rationale` → `Remarks`,
   `cat` → `skip`, `n` → `skip`. If you did Lesson 21 in this folder, the INS
   question is not asked (cached); read each question before you answer.
3. Compare the refreshed file with the input:

   ```bash
   diff examples/uvie/UVIE_software_requirements.csv_SEMICOLON examples/output/uvie/UVIE_software_requirements_refreshed.csv_SEMICOLON
   diff examples/output/uvie/UVIE_software_requirements_refreshed.csv_SEMICOLON examples/uvie/expected/UVIE_software_requirements_refreshed.csv_SEMICOLON
   ```

4. (b): trace without filter, annotate, split:

   ```bash
   python requirements_cli.py trace -c examples/output/uvie/normalized_for_trace/trace_pipeline.generated.cfg --no-filter -o output/uvie_nofilter
   ```

   Open `output/uvie_nofilter/uvie_trace.csv`, set Compliance of
   `R-ACQ-01/F1` to `PC` and of `INS-0001` to `NC`, save as
   `output/uvie_nofilter/uvie_trace_annotated.csv`, then:

   ```bash
   python requirements_cli.py matrix -c examples/uvie/uvie.cfg --ancestry output/uvie_nofilter/uvie_trace_annotated.csv
   ```

5. Optional, to see a failure: copy `examples/uvie/uvie.cfg` to
   `examples/uvie/uvie_test.cfg`, change `column = ReferenceId` to
   `column = RefId`, run `pipeline -c examples/uvie/uvie_test.cfg`, then
   delete the copy.

**Expected result**

- Step 2 prints the five WARNING lines of Lesson 21 that concern the
  customer documents (the same files):
  - `Compliance of INS-0011 holds a line break or control character, kept as written: 'C\nC'` (case 41)
  - `Duplicate RequirementID DPU-0005 in 'DPU' ignored; keeping the one from 'DPU'` (case 37)
  - `ParentID of DPU-0008 names itself; it traces nowhere` (case 35)
  - `ParentID of INS-0011 names INS-0010, a parent reference that doesn't point upward (same document); the link is kept` (case 32)
  - `ParentID of INS-0017 holds text that is not an identifier, nothing is traced: 'See operations concept'` (case 31)

  INS-0012's parent SW-TM-003 is not loaded here (no ASW), so it is an
  external parent, not a warning.

  It ends with these lines:
  `Column 'ReferenceId' of 'UVIE' refreshed from the trace: …/examples/output/uvie/UVIE_software_requirements_refreshed.csv_SEMICOLON`,
  `WARNING  1 requirement(s) of 'UVIE' Untraced: R-MON-02/F2`, `Done.` and, last,
  `Generated pipeline config: …/examples/output/uvie/normalized_for_trace/trace_pipeline.generated.cfg`.
  The trace is `examples/output/uvie/uvie_trace.csv` (25 rows).
- Step 3, first `diff`: only the `ReferenceId` cells differ:

  | Requirement | in | refreshed |
  |---|---|---|
  | R-ACQ-01/F1 | `DPU-0001, INS-0001, 1001` | `DPU-0001` |
  | R-STO-02/F2 | `DPU-0010` | `DPU-0010 [DELETED]` |
  | R-TIM-01/F1 | `dpu-0003` | `DPU-0003` |
  | R-CMD-01/F1 | `INS-0004, DPU-0004, DPU-0006` | `DPU-0004, DPU-0006` |
  | R-MON-01/F1 | `created` | `Created` |
  | R-MON-02/F2 | (empty) | `Untraced` |

  Two requirements keep their cell: `R-STO-01/F1` (`DPU-0002`, already
  right; the braces of its Text stay as written) and `R-CMD-02/P1`
  (`ICD-0007`, an external parent: no document holds it, so it is kept as
  written). The second `diff` prints nothing: the result equals the expected
  file.
- Step 4: four matrices in `examples/output/uvie/compliance/`. The INS matrix
  shows `INS-0001` with `NC`, the UVIE matrix `R-ACQ-01/F1` with `PC`. The
  customer documents' matrices are deliverable (b).
- Step 5: `ERROR Reference fill of 'UVIE' failed, …refreshed.csv_SEMICOLON was
  NOT refreshed (the file there is from an earlier run): UVIE_software_requirements.csv_SEMICOLON
  has no column 'RefId' (its columns: Cat, N, Type, Ver, ShortText, Text,
  ReferenceId)`, and the command exits with status 1.
- The source file is never overwritten. UVIE takes the refreshed file over as
  its own file and imports it again next time; it refreshes to itself.
- `python -m pytest tests/test_examples_uvie.py` checks this lesson
  automatically.

When LaTeX reads the refreshed file with `csvsimple`, the master document
needs `inputenc` and `newunicodechar` for characters such as `≤` (Lesson 18).

<details><summary>Check: <code>R-ACQ-01/F1</code> named <code>DPU-0001, INS-0001, 1001</code>; the refreshed cell says only <code>DPU-0001</code>. Was something lost?</summary>

No. `INS-0001` and `1001` are ancestors of `DPU-0001`, so they are not
*nearest* parents. The trace still holds the whole chain.
</details>

## Lesson 26: UVIE workflow in the GUI

**Goal:** the same workflow in the GUI, plus compliance rolled up from UVIE's
requirements.

**Steps**

1. Create a new project: *Code* `UVIE`, *Name* `UVIE software`.
2. Import, each as a new document (**Import file**, as in Lessons 4 to 8):
   - `examples/documents/L0_MRD_mission_requirements.xlsx`, *Label* `MRD`,
     *Hierarchy level* `0`;
   - `examples/documents/L1_INS_instrument_requirements_revB.xlsx`, *Label*
     `INS`, *Hierarchy level* `1`, *Revision* `B`; `rationale` → **Remarks**;
   - `examples/documents/L2_DPU_subsystem_requirements.csv`, *Label* `DPU`,
     *Hierarchy level* `2`;
   - `examples/uvie/UVIE_software_requirements.csv_SEMICOLON`, *Label* `UVIE`,
     *Hierarchy level* `3`, **Advanced** → *RequirementID template*
     `R-{Cat}-{N}/{Type}{Ver}`; `cat` and `n` → **skip**. `ReferenceId` maps
     to ParentID by itself.
3. **Resolve**: read it.
4. UVIE table → **Settings** → card **Reference column** → **Download source
   with refreshed column**.
5. UVIE table: annotate *Applicability* / *Compliance* and **Save** each row:
   `R-ACQ-01/F1` Y / C, `R-STO-01/F1` Y / PC, `R-TIM-01/F1` Y / C,
   `R-CMD-01/F1` Y / C.
6. Open the DPU, INS and MRD tables and read the gray ↑ values.
7. **Export** → **Output settings**: tick **Roll up Applicability/Compliance**,
   save. Download the INS **CSV**. Untick it again and download once more.
8. UVIE table → **Edit** `R-MON-02/F2` → *ParentID* `Created`, *Change note*
   `derived by UVIE`, **Save changes**. Download the refreshed source again.
9. Optional, the cycle rule: **Edit** `R-MON-01/F1` → *ParentID*
   `R-MON-02/F2`; `R-MON-02/F2` → `R-MON-01/F1`; `R-TIM-01/F1` →
   `R-MON-01/F1`. Download the refreshed source again. Then set the three back
   (`created`, `Created`, `dpu-0003`).

**Expected result**

- Step 2, UVIE: **8 created**; the summary has the line "ParentID “Created”
  — originates in this document 1". The IDs are `R-ACQ-01/F1` …
  `R-TIM-01/F1`, built by the template.
- Step 3: "4 parent reference(s) …": `ICD-0007` (UVIE's external parent),
  `IRD-2001`, `SRD-0042`, and `SW-TM-003` (no ASW in this project). A line
  says "1 requirement(s) state Created as their ParentID (UVIE 1)".
- Step 4: the file `UVIE_software_requirements_refreshed.csv_SEMICOLON`,
  byte for byte the same as
  `examples/uvie/expected/UVIE_software_requirements_refreshed.csv_SEMICOLON`
  and as the CLI's result. The column field is prefilled with `ReferenceId`
  (the column mapped to ParentID). The stored upload is not changed.
- Step 6 (UVIE at level 3 is the deepest level, so its requirements are the
  implementers):

  | Requirement | own value | ↑ value |
  |---|---|---|
  | `DPU-0001` | empty | Y / C |
  | `DPU-0002` | empty | Y / PC |
  | `INS-0002` | Y / C | Y / PC |
  | `INS-0004` | Y / PC | Y / C |
  | `1002`, `1004` | empty | Y / PC |

  Some ↑ values carry a `+1`, for example `↑ Y +1` and `↑ PC +1` on
  `INS-0002` (also `INS-0003`, `1002`, `1006`): one requirement deeper than
  the Direct Links of that row contributes to the value (hold the mouse over
  it). Expand the Direct Links to see the children; the `+1` is an
  implementer further down.

- Step 7: with rollup, the INS CSV writes `INS-0002` as `PC` and `INS-0004`
  as `C`; without, as entered (`C`, `PC`). A requirement nothing implements
  (`INS-0005`) keeps its own values either way. This CSV, per customer
  document, is deliverable (b) from the GUI; LaTeX works the same way.
- Step 8: "Saved — now version 2"; the refreshed file's last line now ends in
  `Created` instead of `Untraced`, and Resolve counts "UVIE 2".
- Step 9: `R-MON-01/F1` gets `R-MON-02/F2` and `R-MON-02/F2` gets
  `R-MON-01/F1`, each the other's nearest parent. `R-TIM-01/F1` gets
  `R-MON-01/F1, R-MON-02/F2`: its two ancestors name each other, so neither
  is nearer than the other, and the cell lists both. The other cells are as
  in step 4.
- A wrong column name in step 4 gives "Cannot write the source back:
  UVIE_software_requirements.csv_SEMICOLON has no column 'RefId' (its
  columns: …)", naming the file as you uploaded it.
- `cd gui && .venv/bin/python -m pytest tests/test_examples_uvie_gui.py`
  checks step 4 automatically.

<details><summary>Check: a customer requirement shows its own Compliance <code>PC</code> and ↑ <code>C</code>. Which one goes into the export?</summary>

The entered value (`PC`) by default. With **Roll up Applicability/Compliance**
ticked in the output settings, the rolled-up value (`C`).
</details>

---

# Part 5 – Reference

## Troubleshooting

Every message below was seen while writing this course.

| Symptom | Cause | What to do |
|---|---|---|
| `ModuleNotFoundError: No module named 'pandas'` (CLI) | core environment not active | `source rm_env/bin/activate` |
| `ModuleNotFoundError: No module named 'uvicorn'` (starting the GUI) or `No module named 'fastapi'` (running the GUI tests) | GUI started or tested with the core environment | use `gui/.venv/bin/python` |
| `… was merged into the single command line: run python requirements_cli.py …` | old script name | use `requirements_cli.py` with the command it names |
| `Unknown command 'x'. Choose one of: manage, trace, pipeline, matrix.` | typo in the command | as it says |
| CLI stops at `Enter target column name/number for 'x' (or 'skip' to ignore):` | a column without alias | type a column name, its number, or `skip` |
| CLI: `Column 'text' would also map to 'Definition', taken by 'definition'`, then a question for `text` | two columns for one field; the one named after the field fills it (else the first) | answer for the other column, e.g. `skip` (Lesson 19) |
| A question you expected is not asked | the answer is cached in `.cache/` of the current folder | `python requirements_cli.py manage --clear-cache` |
| A wrong answer was given to a mapping question | it is cached | clear the cache, run again |
| `Please enter the sheet name or number (1-2):` | workbook with several sheets, no sheet in the cfg | answer, or write `file.xlsx :: Sheet` in the cfg |
| `… has several sheets ['Reqs', 'Cover']; name the one to load as 'path :: sheet' in the config.` (`trace`) | same, `trace` does not ask | `:: Sheet` in the cfg |
| `Sheet 'X' not found in … Available sheets: [...]` | typo in `:: sheet` | use a name from the list |
| `Error: bad.csv: Error tokenizing data. C error: Expected 3 fields in line 3, saw 4` (CLI `manage`/`pipeline`, exit 1; the pipeline adds `ERROR Failed to normalize source 'X'`) or `Import failed: Error tokenizing data…` (GUI) | a CSV line has more fields than the header, e.g. an unquoted `;` in a text | fix that line: quote the field (`"a; b"`), or brace it in a `.csv_SEMICOLON`; the read stops rather than dropping the line |
| `trace` stops with exit 1 on ERROR `Failed to load source 'INS': 'L1_INS_instrument_requirements_revB.xlsx' missing critical columns: ['RequirementID', 'ParentID'] (a raw document? run `requirements_cli.py pipeline -c <cfg>`, which normalizes the sources first)`, or ERROR `Failed to load source 'DET': L2_DET_detector_readout_requirements.pdf is a PDF; trace reads normalized files: …` | `trace` run on a cfg of raw documents; it does not normalize | `pipeline -c` on that cfg, or `trace -c` on the generated cfg (Lesson 23) |
| WARNING `[sources] label 'X' is missing from [hierarchy] order: …` | a source the hierarchy does not list | add the label to `order =` in `[hierarchy]` |
| CLI: `Extracted 0 requirements` and `WARNING: … yielded 0 requirements (the command line reads keyword-line PDFs only)` | a table PDF; the CLI reads keyword-line PDFs only | import it in the GUI with the **Table** scheme |
| GUI preview: `Nothing extracted yet — check the page range, trim and scheme above.` | wrong scheme, trims too large, pages dropped | Lesson 7 |
| WARNING `PDF block 'ID : X' ends without the end label 'Y'; kept, ended by the next 'ID' label…` | end label wrong or missing in the PDF | check *Block ends at label*; the block is kept |
| WARNING `Duplicate RequirementID X in 'A' ignored; keeping the one from 'B'` (CLI) | same ID twice | fix the source; the CLI keeps the first |
| GUI: `… occurred on more than one source row — only the first row of each was imported` | same ID twice in one file, or an ID template whose columns are not unique | fix the source or the template |
| Review page: conflict "this ID belongs to another document" | an ID of the file is owned by another document of the project | **skip** leaves it there (asked again on every import), **move here** moves it with the file's values; better, fix the source: IDs are unique per project |
| WARNING `ParentID of X holds text that is not an identifier, nothing is traced: '…'` / Resolve "text that is not an identifier" | prose in ParentID | fix the source; identifiers in the same cell are still traced |
| WARNING `ParentID of X names itself; it traces nowhere`, `ParentID of X names Y, a parent reference that doesn't point upward (…); the link is kept` or `ParentID cycle through X, Y: …` (CLI) / Resolve "Parent references that don't point upward" | a requirement naming itself, a parent in the same document or at a lower level, or two requirements naming each other | nothing, if it is the document's own flowdown; otherwise fix the source |
| WARNING `Compliance of X holds a line break or control character, kept as written` / Resolve list | a line break inside a short value | fix the source, or edit the value in the GUI (an edit cleans it) |
| WARNING `N requirement(s) of 'UVIE' Untraced: …` | no parent found | add the parent, or `Created` if it has none by design |
| `ERROR Reference fill of 'X' failed, … was NOT refreshed (the file there is from an earlier run): … has no column 'Y'` (exit 1) | `[reference_fill] column` is not a header of the file | correct the column; the old output is stale until it runs clean |
| GUI: `Cannot write the source back: … has no column 'Y' (its columns: …)` | same, in Settings → Reference column | type the header as the file has it |
| `Document 'X' already exists — pick it under 'update existing' instead` | a new import with a used label | choose **update existing: X**, or another label |
| `Uploaded file is empty` | 0-byte file | check the file |
| Review page: `This update would mark N of M requirements deleted — is this the right file, sheet and RequirementID column?` | an update that removes more than half: often the wrong file, sheet or ID column | **Cancel**; **Apply** only if the document really lost them |
| `No row of FILE yields a RequirementID — check the ID template and the RequirementID column. Nothing was changed.` | update without the ID template (or with a wrong ID column) | open **Advanced**, enter the template |
| `This changes the RequirementID mapping, which replaces the document's requirements — tick the acknowledgement to confirm.` | re-map moved the RequirementID | tick it if you mean it; otherwise restore the ID column |
| `'X' was imported from a PDF — re-mapping it here isn't supported yet.` | re-map of a PDF document | import the PDF again as a new document |
| `Several source columns want the same target — only one can fill it.` | two columns map to one field | choose for each column; the one named after the field is preselected |
| Review page: conflict "the column mapping no longer fills this field" | a field the previous import filled from its file is no longer filled: a re-map moved the column, an update left it on skip, or the new revision has no such column (Lessons 10, 19) | **keep** (the question does not come back) or **empty** (the change log keeps the value); to fill it from the file, map a column to the field |
| Review page: conflict "edited by hand, the file says otherwise" | a field you edited, or kept on an earlier review, that the file changes (Lesson 19) | **keep current** or **take the file's**; the change log keeps both |
| Review page: conflict "touched by hand; absent from re-imported document" (or "marked deleted in source document"), or "deleted by hand, back in the file" | the file deletes a requirement you touched, or brings back one you deleted | **keep active** / **mark deleted**, **keep deleted** / **restore**; a kept state is not asked again while the file says the same |
| Review page: **Apply** stays grey | a conflict has no choice yet | choose in every highlighted row |
| `The document changed since the review — decide the highlighted items.` | the review was applied without a choice for every conflict, or with a change the page did not list: the document changed after the page was shown, or the post came from a script | decide the rows shown in red, check the changes shown in red, **Apply** again; nothing was written |
| Review page: "N value(s) kept by an earlier decision" | the file still says what you rejected before (kept current, or unticked) | nothing; a different file value would be a conflict |
| `X was saved elsewhere since (now vN) — reload it; nothing was saved` | the requirement changed since the page was loaded | reload the page and edit again |
| Export redirects with `X / ParentID cannot be written as csvsimple: a line break ends the row` | the value cannot be written in that format | export per document, or remove the line break |
| Export redirects with `Unknown export profile 'x' — one of rfc4180, csvsimple` | a hand-edited `?profile=` in the CSV export's address | use the buttons on the **Export** tab, or `profile=csvsimple` |
| GUI ↑ values empty or `TBD` everywhere | the deepest document level holds no values (or a test document sits deeper) | annotate the deepest level, or move a stray document's level |
| `Cross-site request refused` (403) | a form posted from another address, or a reverse proxy that rewrites the Host header | open the GUI at its own address; configure the proxy to keep Host |
| `[Errno 98] … address already in use` when starting `run.py` | the port is taken (another GUI running?) | `run.py --port 8001` |
| LaTeX: `Unicode character ≤ (U+2264) not set up for use with LaTeX` | a csvsimple CSV read into LaTeX | `inputenc` + `newunicodechar` in the master document (Lesson 18) |
| Spreadsheet shows a formula or `#NAME?` for a cell starting with `=`, `+`, `-`, `@` in a table CSV | CSV cells are written as they are | use the XLSX download |
| CLI outputs not where you expected | `-o` and `--normalized-dir` are relative to the current folder; cfg paths to the cfg | run from the repository root |

## New situations

Things that will come up with real documents, and how to handle them with what
the tool already offers.

**A new file layout.** Import it in the GUI first: the mapping page shows
which headers are known and samples of the others. Map what fits, skip the
rest. A header that should be known everywhere can become an alias in
`utils/constants.py` (`COLUMN_MAPPING`); that is a code change, so ask the
maintainer. For the CLI, answer the questions once; the cache keeps them. A
workbook with several sheets: choose the sheet (GUI) or write `:: Sheet` (cfg).
A PDF: try **Table** first, then **Keyword-line**; for a keyword layout that
differs from the default, edit the labels and the field JSON; for blocks with
no labels at all, **Advanced** takes a start regex with named groups.

**A new ID scheme.** IDs built from several columns: an ID template
(`R-{Cat}-{N}/{Type}{Ver}`) in the GUI's **Advanced** field or the cfg's
`[transforms]`. Leading zeros are kept. A row whose template columns are all
blank (a spacer row) has no ID and is skipped. References written with a
prefix (`ABC-A IRD 2001`) resolve by their trailing identifier; references in
another case or separator style (`dpu-0003`) resolve when unambiguous. IDs
must be unique per project.

**A renamed document.** Import the successor as a new document at the same
level, then name it under the old document's **Settings** → *Superseded by*
(Lesson 11). Read the lost parents in Resolve and the Superseded tab, then
fix the references in the derived documents' sources.

**A merged document** (two old documents become one). Import the new one,
then supersede each old document by it. Resolve lists every reference that
still points into the old ones.

**A split document** (one old document becomes two). Import both new
documents. A document can name only one successor, so supersede the old one by
the part that took over most; the lost-parent list then shows the references
to fix, and its candidates search only the named successor. Check the rest by
hand.

**Cross-level links.** A requirement may name parents on several levels
(Lesson 9). In the CLI, put such a document under `[extra_links]`. In the GUI
it is an ordinary document; give it a level. Mind that the deepest level of a
GUI project is the implementer level for the ↑ values: a document that links
upward from below everything else (like OPS) takes that role. References that
do not point upward are listed in Resolve for checking; the tool cannot tell a
deliberate same-level flowdown from a stray cross-reference.

**A new hierarchy level.** GUI: import the document with the new level number;
levels need not be consecutive, and an existing document's level can be changed
under **Settings** (the links are rechecked). CLI: add the label in
`[hierarchy] order` at its place, most abstract first.

**A new revision of a document you annotated.** Update it as in Lesson 10.
Every field you edited, or kept on an earlier review, that the new file
changes is a conflict; decide each. Untick a change you do not want yet: the
current value stays, and the same value in a later revision is kept without
asking. To hand a field back to the file, choose **take the file's**.

**An ID that moved to another document.** The review page asks per ID
(**skip** or **move here**). A move takes the file's values and records the
document change in the change log. When the move also restores or deletes the
requirement (deleted in the other document, or marked deleted in this file),
the conflict shows that as a *Status* row and the summary counts it. The question comes back on every import
while two files claim the ID, so correct the source that should not have it.

**A new revision with a changed ID column.** Use **update existing** with the
mapping that yields the same IDs. If the IDs really changed, treat it as a
renamed document instead; the GUI refuses to replace all IDs silently.

### When to report a bug

Report when

- a step of this course does not give the stated result on a clean checkout;
- data is lost or changed without a line in the import summary or the change
  log;
- the CLI and the GUI disagree where the case catalogue does not say
  "differs";
- you see a Python traceback or a raw error text instead of a message;
- a rule from Lesson 2 is not followed.

Include the command or the clicks, the file (or an invented file showing the
same problem, never real data: the repository is public), what you expected
and what you saw. A new case for `examples/` is the best report.

## Known limits

- No user accounts or permissions. Run the GUI on your own machine, or behind
  something that provides login.
- The GUI refuses form posts whose Origin or Referer names another address
  than the Host header. A reverse proxy that rewrites Host needs care.
- The GUI binds to localhost and checks Origin against Host; that does not
  stop a DNS-rebinding attack. Do not expose it on a network (`--host
  0.0.0.0` or a port forward).
- A conflict about an ID another document owns is asked on every import
  while it lasts; the other review choices are remembered per field and file
  value (the change log's `review` entries).
- A requirement ID exists once per project.
- A PDF document cannot be re-mapped.
- The lost-parent successor candidates ("same text", "similar text") are a
  heuristic. Read both texts before relying on them.
- Resolve takes several seconds on very large projects.
- The reference fill writes a plain `.csv` with the same values but possibly
  different quoting (value-exact, not byte-exact). A `.csv_SEMICOLON` keeps
  everything but the refreshed column. An `.xlsx` keeps its values,
  formatting and other sheets, but openpyxl drops shapes, images and form
  controls.
- A keyword-line PDF block without its end label is kept, and the lines up to
  the next start label go into its last field. The warning appears only in
  the log (the GUI's terminal), not on the page.
- A prefixed reference is recognised by its shape: the prefix is 2 to 6
  letters, a hyphen and one letter (any case), at the start of a token,
  followed by a document code in capitals and an identifier that starts with a
  digit (`ABC-A IRD 2001`). A prefix of another shape (`ABCDEFG-A`, `ABC-AB`,
  `ABC_A`), one inside a longer token (`R-STO-A INS 0006`), or followed by a
  lowercase word (`ABC-A section 5.2`) is not one: the cell is read token by
  token. The prefix is dropped, never looked up, and any run of three tokens
  of this shape is taken, whatever the prefix letters are: the cell
  `SYS-A THM 0001` names only `THM-0001`, even when a requirement `SYS-A`
  exists.
- A UTF-16 CSV is not supported (it reads as garbage). Save it as UTF-8.
- The CLI trace and matrix CSV files carry no byte order mark (csvsimple and
  LaTeX read them as they are). To open one in Excel, use Data > From
  Text/CSV and choose UTF-8; a double-click misreads `ß`, `≤`, `µ`.
- The CLI reads keyword-line PDFs only and keeps no history. It trims no
  running header or footer: one at a page break goes into the end label's
  field (ComplianceNotes) of the block before it.

## Glossary

| Term | Meaning |
|---|---|
| 18-column schema | The fixed set of columns every requirement is turned into (Lesson 2). |
| Alias | A header the tool maps by itself, e.g. `Req ID` → RequirementID. |
| Ancestor / descendant | Any requirement above / below, following ParentID over several steps. |
| Applicability | Whether a requirement applies: `Y`/`A` yes, `N`/`NA` no. |
| cfg | The CLI's config file: sources, hierarchy, templates, extra links, export, reference fill. |
| Change log | The GUI's record of every field change: old, new, source, time, note. |
| Column mapping | Which file column fills which schema column. |
| Compliance | How far a requirement is met: `C`, `PC`, `NC`, `-`; anything else is unassessed. |
| Compliance matrix | One file per source document with the annotated values (`matrix`). |
| Conflict | GUI: a difference between a document and its new file that the review page asks you to decide: a field you edited that the file changes, a field the mapping no longer fills, a requirement you touched that the file deletes or restores, an ID another document owns. |
| Consistency rule | GUI: Applicability `N` forces Compliance `-`. |
| `Created` | ParentID value meaning "no parent by design". |
| csvsimple, `.csv_SEMICOLON` | `;`-separated file whose fields may be wrapped in braces; LaTeX's csvsimple reads it. |
| Deleted | A requirement marked by `[DELETED]`/"deleted" at the start of Title, Definition or Notes, or missing from a new revision (GUI). |
| Document | One requirement source, at one hierarchy level. |
| External parent | An ID-shaped ParentID token that names no requirement in the set. |
| Extra links | CLI: a source matched into the finished hierarchy (`[extra_links]`). |
| Generated cfg | `trace_pipeline.generated.cfg`, the pipeline's config over the normalized files. |
| Hierarchy level | 0 = most abstract; higher = more derived. |
| ID template | A pattern that builds RequirementID from columns, e.g. `SW-{Area}-{Num}`. |
| Implementer | GUI: a live descendant in the deepest document level; source of the ↑ values. |
| Inherited value (↓) | GUI: what the ancestors say (worst Compliance, all Applicability values). |
| Leaf | A requirement nothing derives from; one trace row each. |
| Leaf ancestors | Of a requirement's ancestors, those none of whose children is also one; the reference fill's "nearest parents". |
| Lost parent | A parent that is deleted or withdrawn, with nothing traced in its place. The GUI's tables show the yellow badge `orphaned` on a requirement whose every upward path ends at one. |
| Normalize | Turn a file into the 18-column schema. |
| Output settings | GUI: rollup on/off, vocabulary and replacements for all exports. |
| ParentID | The IDs a requirement derives from. |
| Pipeline | CLI: normalize every cfg source, then trace. |
| Plain change | GUI: a change from the file nobody has a stake in (a field only the file wrote, a new requirement, the deletion or restore of an untouched one); listed ticked on the review page. |
| Project | GUI: one database scope with its documents, decisions and settings. |
| Readout scheme | How a PDF is read: Table or Keyword-line. |
| Reference fill | A source file written back with one column refreshed from the trace. |
| RequirementID | A requirement's unique identifier. |
| Resolve | GUI page for unresolved references and requirements without flowdown. |
| Review page | GUI: what an update of an existing document would change, shown before anything is written: conflicts first, then the plain changes. |
| Rollup (↑) | GUI: Applicability/Compliance combined from the implementers. |
| Same-level reference | A parent that is not above its child (same document or level). |
| Superseded / withdrawn | GUI: a document replaced by a successor; its requirements are withdrawn (deleted). |
| Trace / flowdown | The parent-child chains across documents. |
| `Untraced` | Reference fill value when no parent is found. |
| Vocabulary | The tokens exports write: as stored, Y/N, or A/NA. |

## Index: example cases and lessons

Every case of the [case catalogue](../examples/README.md#case-catalogue) and
where you meet it.

| Cases | Lessons |
|---|---|
| 1 | 4, 21 |
| 2 | 5, 21 |
| 3, 4, 5 | 10 |
| 6, 7 | 10, 14, 22 |
| 8 | 11, 13, 22 |
| 9, 10, 11 | 12, 22 |
| 12 | 11, 12, 22 |
| 13 | 8, 21 |
| 14, 15 | 8 |
| 16, 17, 18 | 7 |
| 19 | 7, 20, 21 |
| 20 | 9, 14, 21, 22 |
| 21, 23 | 5, 22 |
| 22 | 5, 7, 9, 22 |
| 24, 27, 28 | 11, 22 |
| 25 | 5, 12, 22 |
| 26 | 4, 9, 22 |
| 29 | 6, 11, 22 |
| 30 | 5, 12, 22 |
| 31 | 5, 12, 21, 22 |
| 32 | 5, 12, 22 |
| 33 | 7, 12, 22 |
| 34 | 10, 12, 22 |
| 35 | 11, 12, 22 |
| 36 | 8, 12, 14, 22 |
| 37 | 11, 21 |
| 38 | 7, 21 |
| 39 | 5, 22 |
| 40 | 10, 15, 22 |
| 41 | 5, 12, 21, 22 |
| 42 | 5, 8, 18, 22 |
| 43, 44 | 6, 20 |
| 45 | 9, 21 |
| 46 | 4, 12, 14, 22 |
| 47 | 4 |
| 48 | 4, 12, 14, 22 |
| 49 | 6, 12, 22 |
| 50 | 8, 22 |
| 51 | 11, 12, 22 |
| 52 | 10, 22 |

The UVIE cases of [examples/uvie/README.md](../examples/uvie/README.md), by
requirement:

| Requirement | Case | Lessons |
|---|---|---|
| `R-ACQ-01/F1` | a parent named with its ancestors: they drop | 25, 26 |
| `R-STO-01/F1` | already right; braced Text holding `;` stays | 25, 26 |
| `R-STO-02/F2` | deleted parent, marked ` [DELETED]` | 25, 26 |
| `R-TIM-01/F1` | written as the trace resolved it (`dpu-0003` → `DPU-0003`) | 25, 26 |
| `R-CMD-01/F1` | several leaf parents; their common parent drops | 25, 26 |
| `R-CMD-02/P1` | external parent `ICD-0007`, kept as written | 25, 26 |
| `R-MON-01/F1` | no parent by design: `Created` | 25, 26 |
| `R-MON-02/F2` | nothing found: `Untraced`; later set to `Created` | 25, 26 |
| (rule) | ancestors that form a cycle: all of them | 26 (step 9) |

# Errors and how to fix them

Look up what a page shows you. Each entry says what it means and what to do.
The [training](TRAINING.md) links here where its documents run into one.

- [Starting the GUI](#starting-the-gui)
- [Importing](#importing): [bulk import](#bulk-import), [messages](#import-messages), [PDF files](#pdf-files), [columns](#columns-the-tool-does-not-know)
- [The review page](#the-review-page): [lost requirement](#lost-requirement)
- [Resolve](#resolve): [unresolved parent reference](#unresolved-parent-reference), [without a parent](#requirement-without-a-parent), [without flowdown](#requirement-without-flowdown), [deeper level](#parent-reference-to-a-deeper-level), [lost parent](#lost-parent)
- [Tables, trace and suggestions](#tables-trace-and-suggestions)
- [Exports](#exports)
- [A document changes shape](#a-document-changes-shape)
- [The rules the tool follows](#the-rules-the-tool-follows)
- [When to report a bug](#when-to-report-a-bug) · [Known limits](#known-limits)

## Starting the GUI

| You see | Do |
|---|---|
| `ModuleNotFoundError: No module named 'uvicorn'` (or `'fastapi'`) | Start with `gui/.venv/bin/python run.py`; the system Python lacks the packages. |
| `[Errno 98] … address already in use` | Another GUI runs. Stop it, or add `--port 8001`. |
| `Cross-site request refused` (403) | Open the GUI at its own address (`http://127.0.0.1:8000`), not through a proxy that rewrites it. |

## Importing

### Bulk import

The list takes *Label* and *Revision* from the file name (`DEMO-INST-RS-001_i2.0_…`
→ `DEMO-INST-RS-001`, `2.0`; `_I2R2` reads as `2.2`); a file whose document code or label matches a
document of the project updates it. Check the *Target document* of each row:
a file named differently from its document (`INS.xlsx`) shows "new document";
pick "update …" instead. "— skip this file —" leaves it out.

The files run from the top level down. A file stops the queue only where it
needs you: a PDF's setup, a column without a target, an ID template, or the
review of an update. **Skip this file** on any of those pages notes it as
"skipped, not imported" and runs the next; **Cancel** stops the queue (files
already imported stay). A file that fails is noted on the final summary with
its message, and the rest still run.

### Import messages

| You see | Means | Do |
|---|---|---|
| `Please choose a file` / `Please choose one or more files` | Nothing selected. | Select the files. |
| `Uploaded file is empty` | A 0-byte file. | Check the file. |
| `Document 'X' already exists — pick it under 'update existing' instead` | A new document with a label in use. | Target **update existing: X**, or another label. |
| `No row of FILE yields a RequirementID … Nothing was changed.` | No column became RequirementID: the wrong sheet, the wrong ID column, or an ID template left empty. | Map the ID column, or type the template. |
| `Import failed: Error tokenizing data…` | A CSV line has more fields than the header: an unquoted `;` inside a value. | Quote the value (`"a; b"`), or brace it in a `.csv_SEMICOLON` (`{a; b}`). |
| `N requirement ID(s) occurred on more than one source row — only the first row of each was imported` | The same ID twice, or ID-template columns that are not unique per row. | Fix the source or the template, re-import. Tell the document's owner. |
| `Rows skipped (no RequirementID)` | Rows without an ID: empty lines, headings inside the table. | Usually nothing. If a requirement is missing, fix its ID in the source. |
| `The import needs a choice the mapping screen did not provide …` | The file needs a sheet or a column the page did not offer. | Check the sheet and the mapping; nothing was changed. |
| `Import failed: The header row is counted from 1, not N` | A header row of 0 or less. | Type the row number as Excel shows it, 1 or more. |
| `Rows the source marks deleted …` | Title, Definition or Notes starts with `[DELETED]` or "deleted". | Nothing: they stay in the trace, struck through. |
| `Compliance set to “-” because Applicability is N` | The [consistency rule](#the-rules-the-tool-follows). | Nothing, or correct the Applicability. |
| `Subsystem lists flattened onto one line` | A multi-line subsystem cell was joined. | Check it on Resolve. |

### PDF files

A PDF opens the *Trim & extract* page first:

1. Drop pages that hold no requirements (cover, contents) under *Excluded
   pages*.
2. Set *Header trim* and *Footer trim* (pt) until the shaded bands cover the
   running header and footer.
3. *Readout scheme*: **Table** for a ruled table, **Keyword-line** for blocks
   of "Label : value" lines. For keyword lines the defaults (block starts at
   `ID`, ends at `Compliance Comment`, delimiter `:`) fit most documents; edit
   the field JSON for other labels. **Advanced** takes a start regex for
   blocks without labels.
4. The **Preview** shows the first pages read; **Continue to column mapping →**.

| You see | Do |
|---|---|
| `Nothing extracted yet — check the page range, trim and scheme above.` | Try the other scheme first, then smaller trims and fewer excluded pages. |
| A page's header or footer text inside a field | Increase the trim. |
| A keyword-line block runs into the next | Its end label is missing or different; the block is kept (a WARNING in the GUI's terminal). Check the end label. |
| `'X' was imported from a PDF — re-mapping it here isn't supported yet.` | Import the PDF again as a new document. |

### Columns the tool does not know

The mapping page preselects a field for each known header under *Suggested by
the column names*; change any of them. For the others it asks: pick a target
or leave *skip*.

| You see | Do |
|---|---|
| `Several source columns want the same target — only one can fill it.` | Two headers mean the same field, e.g. `Compliance` and `Statement of Compliance`. Keep the one that holds the value, skip the other. |
| A `Status` column is asked about | It maps to nothing by itself: in real documents it holds `deleted`, `TBC`, `TBD`, not compliance. Skip it, or map it where its values belong. A row whose Title, Description or Comments starts with "deleted" is marked deleted. |
| A file without an ID column | Type a *RequirementID template* built from its columns: `R-{Cat}-{N}/{Type}{Ver}`. Leading zeros are kept; a row whose template columns are all blank is skipped. |
| The wrong sheet | Pick it under *Sheet*, **Re-analyze**. The tool opens the first sheet with an ID column by itself. |
| Columns named `unnamed: 1`, `unnamed: 2`, or a title as a column name | The column names are not in row 1: a title block or a row of column groups sits above them. Type their row under *Header row*, **Re-analyze**. |
| The file has an ID column, but the IDs need a prefix | A *RequirementID template* replaces the ID column and may use it: `OIRD-{ID}`. |

The **Preview** below the mapping shows the first requirements as the import
reads them, and updates as you change the mapping or the template:

| The preview says | Do |
|---|---|
| `No row yields a RequirementID …` | The header row, the column mapped to RequirementID, or the ID template is wrong. |
| `N ID(s) on several rows, the first row counts` | The ID column or template is not unique per row. Fix the template, or the source. |
| `Some columns have no target on this page — … Re-analyze to map them.` | The sheet or header row changed on the page but its columns were not mapped yet. **Re-analyze**. |
| `columns X, Y all map to FIELD …` | Two columns point at one field. Skip one of them. |
| The same header in every document should map by itself | Ask the maintainer to add it as an alias (`utils/constants.py`, `COLUMN_MAPPING`). |

## The review page

An update shows what the file changes before anything is written. Plain
changes are ticked (untick one to leave it out; the next import that brings
the same value leaves it out too). Conflicts need your choice; **Apply** stays
grey until each has one.

| Conflict | Means | Choose |
|---|---|---|
| "edited by hand, the file says otherwise" | You changed this field; the file has another value (often empty: a customer's file does not carry your assessment). | **keep current**, or **take the file's**. A kept value stays kept on later imports while the file says the same. |
| "the column mapping no longer fills this field" | A re-map moved the column, the update skips it, or the file lacks it. | **keep**, or **empty**. |
| "touched by hand" (the file deletes it) | You annotated a requirement the file deletes. | **keep active**, or **mark deleted**. |
| "deleted by hand, back in the file" | You deleted it; the file restores it. | **keep deleted**, or **restore**. |
| "this ID belongs to another document" | Two documents claim one ID. | **skip** (asked again next time), or **move here**. Fix the source that should not have it. |
| Red: "N requirement(s) lost" | See [lost requirement](#lost-requirement). | |
| `This update would mark N of M requirements deleted …` | Usually the wrong file, sheet or ID column. | **Cancel**. **Apply** only if the document really dropped them. |
| `The document changed since the review — decide the highlighted items.` | Someone changed the document after the page was shown. | Decide the red rows, **Apply** again. |

### Lost requirement

A requirement absent from the new issue and mentioned nowhere in it (not even
as deleted). It is an error in the document, or the wrong file. The review
page shows it in red; choose **keep active** if your project still relies on
it, else **mark deleted**, and report it to the document's owner. Resolve
lists it in red until the next issue of the document settles it: present
again, or marked deleted there.

## Resolve

### Unresolved parent reference

A parent ID that no requirement of the project has. Read it next to the
requirement that names it:

- **A typo** (`R-ICU-0110` where the text matches `R-ICU-0100`): report it to
  the document's owner. Until the corrected issue arrives, correct it in the
  GUI: the requirement's **Edit**, *ParentID*, a *Change note*, **Save
  changes**. If the same uncorrected file is imported again, the review page
  asks ("edited by hand"): **keep current**.
- **A document you have not imported**: import it, or **Document missing**.
- **A requirement outside the project by design** (an interface document):
  **Legit external**, with a note.

The decision survives re-imports; the entry closes by itself once the parent
exists. Folded lists below it need no decision: ParentID words that are no
ID (prose, `see note 5`), and `Created` (a requirement with no parent by
design).

### Requirement without a parent

Below the top level, a requirement whose ParentID names nothing (empty, or
words only) and does not say `Created`. Give it its parent in the source, or
`Created` when it originates in its own document (a requirement the team
derived itself). For the deepest level, which has no flowdown, this is the
only check.

### Requirement without flowdown

An active requirement nothing derives from. The deepest level is never listed:
it has parents only, no flowdown.

- **Not applicable**: nothing is needed below it (hardware only, verified at
  this level).
- **Needs implementation**: a gap to close; it stays listed until a child
  exists.
- **It lost its only child** (the child was deleted in a new issue): decide
  as above, or ask the owner of the lower document what replaces it.

### Parent reference to a deeper level

In red: a requirement names a parent in a document at a deeper level (level
1 naming level 3). That is never a parent and is not traced. An error in the
document: report it to its owner; the next issue fixes it. Same-level and
same-document parents trace as written; a requirement naming itself traces
nowhere.

### Lost parent

A requirement names a parent that was deleted, or withdrawn with a superseded
document. It shows a yellow `orphaned` badge when every path upward is cut,
and Resolve lists it under **Parent references lost to a withdrawn
requirement** with a likely successor: *named* (the successor's own history
gives the old ID), *same text* or *similar text* (a guess: read both). For a
customer document, the fix belongs in its source: report it, re-import the
corrected issue. For your own document, **Edit** the requirement's ParentID to
the successor; the refreshed reference column then writes it into your file
(until then it marks the old parent `[DELETED]`).

## Tables, trace and suggestions

| You see | Means | Do |
|---|---|---|
| ↑ `TBD` almost everywhere | The deepest level's requirements are not assessed yet, or a stray document sits deeper than your software requirements. | Assess the deepest level; correct a stray document's level in its **Settings**. |
| No ↑ value | Nothing at the deepest level implements this requirement. | See [without flowdown](#requirement-without-flowdown). |
| ↑ `NC?` | No implementer complies and one does not. | Review the implementers, then type your value (a click on `NC?` copies `NC`). |
| A ↑ or ↓ value you want to keep | A traced value is never stored. | Click it: it is copied into the field. **Save**. |
| Your `C` turns into `-` | Applicability is `N`: the consistency rule. | Correct the Applicability if it is wrong. |
| `X was saved elsewhere since (now vN) — reload it; nothing was saved` | It changed after your page loaded. | Reload, edit again. |
| A leaf row struck through, shaded red | A deleted requirement; it stays in the trace. | Nothing. |

## Exports

| You see | Do |
|---|---|
| `X / ParentID cannot be written as csvsimple: a line break ends the row` | Export per document, or remove the line break (source and re-import, or **Edit**). An export never drops or mangles a requirement silently. |
| LaTeX: `Unicode character ≤ (U+2264) not set up for use with LaTeX` | In the LaTeX document reading a csvsimple CSV: `\usepackage[utf8]{inputenc}`, `\usepackage{newunicodechar}` and `\newunicodechar{≤}{\ensuremath{\leq}}`. |
| A spreadsheet shows a formula or `#NAME?` | A cell starting with `=`, `+`, `-` or `@`: use the XLSX download. |
| The export holds `Y`/`N` where the customer wants `A`/`NA` | **Export** → **Output settings** → *Vocabulary*. |
| `Cannot write the source back: …` | The *Reference column* is not a header of the document's file. Type the header as the file has it. |

## A document changes shape

| Situation | Do |
|---|---|
| **Renamed** (new title, new ID prefix) | Import the successor as a new document at the same level, then the old document's **Settings** → *Superseded by*. Its requirements are withdrawn; the **Superseded** tab pairs each with its replacement, and Resolve lists the [lost parents](#lost-parent) in documents below. An import supersedes by itself only when the new document took over every reference into the old one. |
| **Merged** | Import the new one; supersede each old one by it. |
| **Split** | Import both; supersede the old one by the part that took over most, check the rest by hand. |
| **A wrong mapping** | The document's **Settings** → **Re-map columns**, **Re-run import with this mapping**. The review page shows what moves. Changing the RequirementID column (or the template) replaces every requirement; the page asks you to confirm. |
| **The wrong file** imported as an update | The review page shows many deletions and lost requirements: **Cancel**. Nothing is written. |
| **A new level** | Import with the new level number; levels need not be consecutive. **Settings** changes a level (the links are rechecked). |

## The rules the tool follows

**Columns.** Every requirement becomes one row with 18 columns: `ParentID`,
`RequirementID`, `Type`, `SubType`, `Title`, `Definition`, `Notes`, `Remarks`,
`Responsibility`, `SubSysApplicability`, `Applicability`, `Compliance`,
`ComplianceNotes`, `Verification`, `VerificationNotes`, `ReferenceDocument`,
`OriginalESAIdentifier`, `UpdatesMade`. A RequirementID exists once per
project.

**ParentID.** IDs separated by spaces, `,`, `;`, line breaks or `and`.

- An ID matches exactly, or ignoring case and separators when unambiguous
  (`dpu-0003` names `DPU-0003`).
- A prefixed reference (`ABC-A IRD 2001`) names `IRD-2001`.
- An unknown token with a digit, made of letters, digits and `- _ . / :`, is
  an external parent; other words are prose, reported, not traced.
- `Created`: no parent by design. `Untraced`: nothing found. `[DELETED]` after
  an ID is a marker.
- A parent sits in the child's level or above (a lower number). One at a
  deeper level is never a parent.

**Values.** Applicability `Y`/`A` applies, `N`/`NA` does not. Compliance `C`,
`PC`, `NC`, `-` (not applicable); anything else is unassessed. Applicability
`N` forces Compliance `-` on every write.

**Suggestions.** ↓ shows what the ancestors say (the worst Compliance, every
Applicability). ↑ combines the *implementers*, a requirement's live
descendants at the deepest level; never stored or exported:

| Implementers' Compliance | ↑ |
|---|---|
| all `C` | `C` |
| only `NC` | `NC` |
| no `C`, at least one `NC` | `NC?` |
| any other mix with an unassessed one | `TBD` |
| `C` with `PC` or `NC` | `PC` |
| only `PC` | `PC` |
| only not applicable | `-` |

Not-applicable implementers count only when all are. Applicability ↑ is `Y`
if any implementer applies, `N` if all say no, else `TBD`.

**Reference fill.** Each requirement's nearest traced parents (sorted,
`, `-separated; a deleted one marked ` [DELETED]`; an external one as
written), else `Created` if the cell says so, else `Untraced`.

## When to report a bug

- A step of the training does not give the stated result on a clean checkout.
- Data is lost or changed without a line in the import summary or the change
  log.
- A Python traceback instead of a message.
- A rule above is not followed.

Include the clicks, the file (or an invented one showing the problem, never
real data: the repository is public), what you expected and what you saw.

## Known limits

- No user accounts. Run the GUI on your own machine, or behind something that
  provides login; do not expose it on a network (`--host 0.0.0.0`).
- A requirement ID exists once per project.
- A PDF document cannot be re-mapped.
- A lost requirement is recognised by its ID's absence from the columns the
  mapping reads; a mention in a skipped column does not count.
- The successor candidates (*same text*, *similar text*) are a heuristic.
- The reference fill keeps a `.csv_SEMICOLON` byte for byte except the
  refreshed column; a plain `.csv` keeps the values but maybe not the
  quoting; an `.xlsx` keeps values, formatting and sheets, not shapes or
  images.
- UTF-16 CSV is not supported; save it as UTF-8.
- Resolve takes several seconds on very large projects.

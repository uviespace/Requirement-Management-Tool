# RM training

One hour, hands on, in the web GUI. You import an instrument's requirement
documents, read the trace, assess compliance, take in a new issue of a
document, and deliver the results. The documents in `examples/training/` are
invented, but laid out like real ones: an xlsx per specification (sheets
*Introduction*, *Change Log*, *Requirements Table*; columns *ID*, *Source ID*,
*Title*, *Description*, …) and the software team's own csvsimple file.

| Level | Document                          | File                                                                 |
| ----- | --------------------------------- | -------------------------------------------------------------------- |
| 0     | Payload requirements              | `DEMO-PL-RS-001_i3.0_Payload_Requirements_Document.xlsx`           |
| 1     | Instrument requirements           | `DEMO-INST-RS-001_i2.0_Instrument_Requirements_Specification.xlsx` |
| 2     | ICU requirements                  | `DEMO-INST-RS-004_i1.1_ICU_Requirements_Specification.xlsx`        |
| 3     | Application software requirements | `DEMO-INST-RS-015_i1.0_ASW_Requirements_Specification.xlsx`        |
| 4     | Your software requirements        | `DEMO-SW-RS-001_v1.2_Flight_Software_Requirements.csv_SEMICOLON`   |

*Source ID* names the parents one or more levels up. Level 0 is the top.
Under each step, **→** is what you must see. When a page reports a problem,
[ERRORS.md](ERRORS.md) explains it and how to fix it.

## 1. Set up and start

You need Python 3.10 or newer and git.

```bash
git clone https://github.com/ChristopherGra/Requirement-Management-Tool.git
cd Requirement-Management-Tool/gui
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
RM_SPRINT_DATA_DIR=data/training .venv/bin/python run.py
```

→ `Uvicorn running on http://127.0.0.1:8000`. Leave the terminal open.

On Windows: `.venv\Scripts\pip`, and `set RM_SPRINT_DATA_DIR=data\training`
then `.venv\Scripts\python run.py`. `data/training` keeps the course apart
from your real projects; delete the folder to start over.

## 2. Create the project

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Under **New project**: *Code* `DEMO`, *Name*
`DEMO training`, **Create project**.

→ `Project 'DEMO' created`, "No documents yet".

## 3. Import the documents

1. **Import file** → **Import several files**: select the five files in
   `examples/training/` (Ctrl+A in the folder; `issue2/` stays out), **List
   the files**.

   → One row per file. *Label* and *Revision* come from the file name
   (`DEMO-INST-RS-001`, `2.0`).
2. Type each document's *Level* from the table above, **Import 5 files**.

   → The four specifications import by themselves, from level 0 down. The
   software file stops on its column page: its ID is built from four
   columns, and `cat`, `n`, `closeout`, `test` and `codetrace` have no
   target. Leave them on *skip*.
3. *RequirementID template* `R-{Cat}-{N}/{Type}{Ver}`, **Run import**.

   → "Imported 5 of 5 file(s)": 6, 10, 10, 13 and 14 created. The ASW line
   reads "Unresolved (external) parent references 1" and "ParentID “Created”
   — originates in its own document 1": `R-ASW-0130`, a requirement the
   software supplier derived at level 3. The software line reads 2: with
   `R-BOOT-01/F1`, derived by the software team (the counts are the
   project's so far). A requirement derived at its own level says `Created`
   instead of a parent, at any level below the top.

## 4. Read the trace

Click **Flowdown trace**.

→ "16 leaf requirement(s)": one row per requirement nothing derives from,
with its ancestors to the left, one column per document. `R-TIM-01/F2` sits
under two ASW requirements; click "… +1" to see both. `R-ICU-0080` and
`R-ICU-0100` end at level 2: no ASW requirement names them.

## 5. Resolve what the trace cannot close

Click **Resolve**.

→ "1 parent reference(s) and 2 requirement(s) without flowdown awaiting
review." Your software requirements are not among them: the deepest level has
no flowdown, only parents, and each of them has one (or says `Created`).

1. **Unresolved parent references**: `R-ICU-0110`, named by `R-ASW-0120`.
   No ICU requirement has that ID; the text ("scrub the whole working
   memory") matches `R-ICU-0100`, so it is a typo in the ASW document
   ([unresolved parent reference](ERRORS.md#unresolved-parent-reference)).
   Open `R-ASW-0120` (**Overview** → `DEMO-INST-RS-015` → **Edit** in its
   row), *ParentID* `R-ICU-0100`, *Change note* `typo in ASW i1.0, reported to its owner`, **Save changes**.

   → "Saved — now version 2". Resolve: "0 parent reference(s) and 1
   requirement(s) without flowdown": `R-ICU-0100` now has its child.
2. **Requirements without flowdown**, card `DEMO-INST-RS-004`, row
   `R-ICU-0080` ("Hardware only."): **Not applicable**
   ([without flowdown](ERRORS.md#requirement-without-flowdown)).

   → "Nothing awaiting review — all parent references and flowdowns are
   resolved."

## 6. Assess compliance

You state compliance on the customer's requirements (levels 1 and 2). Level 3
implements them and level 4 checks them, so the software requirements inherit
(↓) what you stated.

1. **Overview** → `DEMO-INST-RS-001`. Set *Applicability* and *Compliance*,

   | Requirement  | Applicability | Compliance |
   | ------------ | ------------- | ---------- |
   | `R-INS-0050` | `Y`           | `C`        |
   | `R-INS-0070` | `Y`           | `PC`       |

   and **Save** in each row.
2. Open `DEMO-SW-RS-001`.

   → *Appl. ↓* and *Comp. ↓* show what each requirement inherits:

   | Requirement   | Appl. ↓ | Comp. ↓ |
   | ------------- | ------- | ------- |
   | `R-HK-01/F1`  | `Y`     | `C`     |
   | `R-HK-02/F1`  | `Y`     | `C`     |
   | `R-TIM-01/F2` | `Y`     | `PC`    |

3. In each of these rows click the ↓ values: they are copied into
   *Applicability* and *Compliance*. For `R-TIM-01/F2` add *Compliance Notes*
   `Time set within 2 ms; 1 ms needs the PPS line`. **Save** each row.

   An inherited (↓) or suggested (↑) value is never stored or exported until
   you copy or type it and save.

## 7. Take in a new issue

The customer sends issue 2.1 of the instrument specification. It tightens
`R-INS-0040` and replaces `R-INS-0090` by `R-INS-0110`.

1. **Import file** → **Import several files**:
   `examples/training/issue2/DEMO-INST-RS-001_i2.1_Instrument_Requirements_Specification.xlsx`,
   **List the files**.

   → Target "update DEMO-INST-RS-001", *Revision* `2.1`. **Import 1 file**.
2. → The review page; nothing is written yet. "2 conflict(s) to decide": the
   *Compliance* of `R-INS-0050` and `R-INS-0070`, "edited by hand, the file
   says otherwise": the customer's file does not carry your assessment.
   Choose **keep current** for both. The changes from the file are ticked:
   `R-INS-0040` 100 ms → 50 ms, `R-INS-0090` deleted, `R-INS-0110` new.
   **Apply**.

   → "1 created, 2 updated, 8 unchanged", "Rows the source marks deleted …
   1 (R-INS-0090)", and your decisions: both Compliance values kept.
3. **Resolve**.

   → **Parent references lost to a withdrawn requirement**: your
   `R-DET-01/F1` still names the deleted `R-INS-0090`; Resolve found
   `R-INS-0110` (*similar text*) in its place
   ([lost parent](ERRORS.md#lost-parent)). Until you re-point it,
   `R-INS-0110` is listed without flowdown: nothing derives from it yet.
4. Open `R-DET-01/F1` (**Overview** → `DEMO-SW-RS-001` → **Edit**),
   *ParentID* `R-INS-0110`, *Change note* `R-INS-0090 replaced by R-INS-0110
   in INS i2.1`, **Save changes**.

   → Resolve: "Nothing awaiting review", and the lost-parent list is gone.

## 8. Deliver

1. **Export** → **Per document**, `DEMO-INST-RS-001` row, **CSV**.

   → `DEMO_DEMO-INST-RS-001_requirements.csv`: the compliance matrix for the
   customer, with the values you entered (`R-INS-0050` Y / C).
2. **Overview** → `DEMO-SW-RS-001` **Settings** → **Reference column**
   `ReferenceId` → **Download source with refreshed column**.

   → Your own file back, byte for byte, except two `ReferenceId` cells:

   | Requirement   | Before                   | Refreshed                                   |
   | ------------- | ------------------------ | ------------------------------------------- |
   | `R-ACQ-02/F1` | `R-ASW-0020, R-ICU-0020` | `R-ASW-0020` (`R-ICU-0020` is its ancestor) |
   | `R-DET-01/F1` | `R-INS-0090`             | `R-INS-0110`, the new parent                |

That is the whole cycle: import, resolve, assess, update, deliver. Each new
issue of a document is step 7 again.

`cd gui && .venv/bin/python -m pytest tests/test_training.py` checks every
number on this page.

---

- Something went wrong, or a page reports a problem: [ERRORS.md](ERRORS.md).
- Scripted runs without the GUI: [CLI.md](CLI.md).

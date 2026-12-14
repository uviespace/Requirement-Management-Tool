"""Correcting an import on the DEMO regression set (docs/ERRORS.md, "A
document changes shape"): a re-map and back, and the wrong file.

The world: the imports of test_examples_gui.STEPS, ICU superseded by DPU, a
"not applicable" on MRD 1010, and hand edits of INS-0013 and INS-0014.
"""
import pytest
from test_examples_gui import DOCS, STEPS

from rm_sprint.database import Base, SessionLocal
from rm_sprint.models import ChangeRecord, Document, Project, Requirement
from rm_sprint.services import importer, supersession
from rm_sprint.services.changes import record_change, write_fields
from rm_sprint.services.rules import enforce_applicability

pytestmark = pytest.mark.rm

RATIONALE = ["INS-0001", "INS-0002", "INS-0005", "INS-0013"]  # the rows with a rationale
EDITS = {"Notes": "Checked against the thermal analysis.", "Compliance": "PC",
         "ComplianceNotes": "Margin under review"}  # INS-0014, by hand


@pytest.fixture(scope="module")
def course():
    db = SessionLocal()
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    project = Project(code="DEMO", name="DEMO example")
    db.add(project)
    db.flush()
    docs = {}
    for _step, label, level, filename, kwargs in STEPS:
        if label not in docs:
            docs[label] = Document(project_id=project.id, label=label, hierarchy_level=level)
            db.add(docs[label])
            db.flush()
        stored = importer.save_upload(project, filename, (DOCS / filename).read_bytes())
        importer.run_import(db, project, docs[label], stored, original_filename=filename, **kwargs)
        db.commit()
    supersession.set_superseded(db, docs["ICU"], docs["DPU"])

    def req(key):
        return db.query(Requirement).filter_by(req_key=key).one()

    record_change(db, req("1010"), "Resolution", "to review", "not applicable", source="manual")
    req("1010").resolution = "not_applicable"
    write_fields(db, req("INS-0013"), {"Compliance": "C"}, source="manual")
    enforce_applicability(db, req("INS-0013"))
    write_fields(db, req("INS-0014"), {"Compliance": EDITS["Compliance"],
                                       "ComplianceNotes": EDITS["ComplianceNotes"]}, source="manual")
    write_fields(db, req("INS-0014"), {"Notes": EDITS["Notes"]}, source="manual",
                 note="Training lesson: edit form")
    db.commit()
    yield db, project, docs, req
    db.close()


def _remap(db, project, doc, rationale):
    """Settings → Re-map columns: the stored mapping, rationale moved."""
    return importer.plan_import(db, project, doc, importer.validate_stored_path(doc.stored_path),
                                sheet_name=doc.sheet_name or None, original_filename=doc.original_filename,
                                column_mappings={**doc.mapping_dict(), "rationale": rationale})


def _kinds(items):
    return sorted((i.req_key, i.field, i.kind) for i in items)


def test_remap_and_back(course):
    db, project, docs, req = course
    ins = docs["INS"]

    # Step 2: 7 conflicts, 4 changed fields, nothing else
    plan = _remap(db, project, ins, "ComplianceNotes")
    assert _kinds(plan.conflicts) == sorted(
        [(k, "Remarks", "dropped") for k in RATIONALE]
        + [("INS-0014", field, "edited") for field in ("Notes", "Compliance", "ComplianceNotes")])
    assert {(i.field, i.old, i.new) for i in plan.conflicts if i.req_key == "INS-0014"} == {
        ("Notes", EDITS["Notes"], ""), ("Compliance", "PC", "C"), ("ComplianceNotes", EDITS["ComplianceNotes"], "")}
    assert _kinds(plan.changes) == [(k, "ComplianceNotes", "field") for k in RATIONALE]
    assert plan.kept == [] and not plan.mass_deletion

    # Step 3: empty the four Remarks, keep INS-0014's three fields
    decisions = {**{(k, "Remarks"): "empty" for k in RATIONALE},
                 **{("INS-0014", field): "keep" for field in EDITS}}
    summary = importer.apply_plan(db, project, plan, decisions)
    assert (summary.created, summary.updated, summary.unchanged) == (0, 4, 13)
    assert sorted(summary.decided) == sorted([(k, "Remarks", "emptied") for k in RATIONALE]
                                             + [("INS-0014", field, "kept") for field in EDITS])
    rejected = {(c.field, c.note) for c in db.query(ChangeRecord).filter_by(req_key="INS-0014", source="review")}
    assert rejected == {("Notes", ""), ("Compliance", "C"), ("ComplianceNotes", "")}

    # Step 4: back to Remarks: 5 conflicts, the 4 Remarks as changes, 2 kept
    plan = _remap(db, project, ins, "Remarks")
    assert _kinds(plan.conflicts) == [(k, "ComplianceNotes", "dropped") for k in sorted(RATIONALE + ["INS-0014"])]
    assert _kinds(plan.changes) == [(k, "Remarks", "field") for k in RATIONALE]
    assert _kinds(plan.kept) == [("INS-0014", "Compliance", "edited"), ("INS-0014", "Notes", "edited")]
    decisions = {**{(k, "ComplianceNotes"): "empty" for k in RATIONALE}, ("INS-0014", "ComplianceNotes"): "keep"}
    summary = importer.apply_plan(db, project, plan, decisions)
    assert (summary.created, summary.updated, summary.unchanged) == (0, 4, 13)
    assert all(req(k).remarks and not req(k).compliance_notes for k in RATIONALE)
    ins_0014 = req("INS-0014")
    assert (ins_0014.notes, ins_0014.compliance, ins_0014.compliance_notes) == tuple(EDITS.values())


def test_the_wrong_file(course):
    """THM's file as an update of MRD: the review page, then Cancel."""
    db, project, docs, _req = course
    filename = "L2_THM_thermal_requirements.csv"
    stored = importer.save_upload(project, filename, (DOCS / filename).read_bytes())
    plan = importer.plan_import(db, project, docs["MRD"], stored, original_filename=filename)
    assert (plan.doomed, plan.active, plan.mass_deletion) == (9, 9, True)
    thm = sorted(r.req_key for r in db.query(Requirement).filter_by(document_id=docs["THM"].id))
    mrd = sorted(r.req_key for r in db.query(Requirement).filter_by(document_id=docs["MRD"].id, status="active"))
    # every MRD requirement is lost: absent from THM's file and mentioned nowhere in it
    assert _kinds(plan.conflicts) == sorted([(k, "Status", "lost") for k in mrd]
                                            + [(k, "Document", "elsewhere") for k in thm])
    assert (len(mrd), len(thm), plan.changes) == (9, 5, [])
    db.rollback()  # Cancel: nothing was written
    assert db.query(Requirement).filter_by(document_id=docs["MRD"].id, status="active").count() == 9

"""The DEMO example set (../examples/) imported through the GUI importer.

Imports every document in the order a project would receive them — including
the second revisions of INS and ASW and the DPU document that replaces ICU —
then checks the trace, the Resolve lists, supersession and the consistency
rule against examples/expected/ (written from the case design in
examples/README.md, not captured from a run).

One database for the whole module: each import step builds on the previous
ones. A step that fails is recorded and reported by its own test; the others
still run on whatever did import.
"""
import csv
import json
from pathlib import Path

import pytest

from rm_sprint.database import Base, SessionLocal
from rm_sprint.models import Document, Project, Requirement
from rm_sprint.services import importer, supersession, tracing

pytestmark = pytest.mark.rm

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
DOCS = EXAMPLES / "documents"
EXPECTED = json.loads((EXAMPLES / "expected" / "gui_findings.json").read_text(encoding="utf-8"))
with (EXAMPLES / "expected" / "gui_trace.csv").open(encoding="utf-8", newline="") as _fh:
    EXPECTED_TRACE = {row["RequirementID"]: row for row in csv.DictReader(_fh, delimiter=";")}
DOC_COLUMNS = ["MRD", "INS", "ICU", "DPU", "PSU", "DET", "THM", "ASW", "OPS"]

PDF_MARGINS = {"header_pt": 60, "footer_pt": 40}
# (step, document label, hierarchy level, file, run_import keyword arguments):
# the choices a user makes on the import, mapping and review screens.
STEPS = [
    ("01 MRD", "MRD", 0, "L0_MRD_mission_requirements.xlsx", {}),
    ("02 INS rev A", "INS", 1, "L1_INS_instrument_requirements_revA.xlsx",
     {"column_mappings": {"rationale": "Remarks"}}),
    ("03 ICU", "ICU", 2, "L2_ICU_subsystem_requirements.csv", {}),
    ("04 PSU", "PSU", 2, "L2_PSU_power_requirements.pdf",
     {"pdf_settings": json.dumps({"scheme": "table", **PDF_MARGINS})}),  # ID, Parent, Text: aliases
    ("05 DET", "DET", 2, "L2_DET_detector_readout_requirements.pdf",
     {"pdf_settings": json.dumps({"scheme": "keyword_line", **PDF_MARGINS}),
      # the review page's choice for an ID INS already owns: leave it there
      "decisions": {("INS-0005", "Document"): "skip"}}),
    ("06 THM", "THM", 2, "L2_THM_thermal_requirements.csv", {}),
    ("07 ASW rev A", "ASW", 3, "L3_ASW_software_requirements_revA.csv_SEMICOLON",
     {"id_template": "SW-{Area}-{Num}", "column_mappings": {"area": "skip", "num": "skip"}}),
    ("08 OPS", "OPS", 4, "OPS_operations_requirements.xlsx", {"column_mappings": {"1": "skip"}}),
    ("09 INS rev B", "INS", 1, "L1_INS_instrument_requirements_revB.xlsx",
     # INS-0018 is lost (absent, mentioned nowhere): the review page asks
     {"column_mappings": {"rationale": "Remarks"}, "decisions": {("INS-0018", "Status"): "delete"}}),
    ("10 DPU", "DPU", 2, "L2_DPU_subsystem_requirements.csv", {}),
    ("11 ASW rev B", "ASW", 3, "L3_ASW_software_requirements_revB.csv_SEMICOLON",
     {"id_template": "SW-{Area}-{Num}", "column_mappings": {"area": "skip", "num": "skip"}}),
]


@pytest.fixture(scope="module")
def world():
    db = SessionLocal()
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    project = Project(code="DEMO", name="DEMO example")
    db.add(project)
    db.commit()

    docs, summaries, errors = {}, {}, {}
    for step, label, level, filename, kwargs in STEPS:
        try:
            if label not in docs:
                doc = Document(project_id=project.id, label=label, hierarchy_level=level)
                db.add(doc)
                db.flush()
                docs[label] = doc
            stored = importer.save_upload(project, filename, (DOCS / filename).read_bytes())
            summaries[step] = importer.run_import(
                db, project, docs[label], stored, original_filename=filename, **kwargs
            )
            db.commit()
        except Exception as exc:  # reported by test_import_step
            db.rollback()
            docs = {lbl: d for lbl, d in docs.items() if d.id is not None and db.get(Document, d.id)}
            errors[step] = exc

    manual = EXPECTED["manual_supersession"]
    withdrawn = None
    if manual["document"] in docs and manual["successor"] in docs:
        withdrawn = supersession.set_superseded(db, docs[manual["document"]], docs[manual["successor"]])
        db.commit()
    yield {"db": db, "project": project, "docs": docs, "summaries": summaries,
           "errors": errors, "withdrawn": withdrawn}
    db.close()


def _keys(reqs) -> list:
    return [r.req_key for r in reqs]


# ── imports ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("step", [s[0] for s in STEPS])
def test_import_step(world, step):
    assert step not in world["errors"], f"import failed: {world['errors'][step]!r}"
    summary = world["summaries"][step]
    got = {field: getattr(summary, field) for field in EXPECTED["imports"][step]}
    got = {f: [list(v) for v in vals] if f in ("cleaned_values", "decided") else vals for f, vals in got.items()}
    assert got == EXPECTED["imports"][step]


@pytest.mark.parametrize("label", list(EXPECTED["requirements"]))
def test_requirements_of_document(world, label):
    assert label in world["docs"], f"document {label} was not imported"
    reqs = world["db"].query(Requirement).filter_by(document_id=world["docs"][label].id)
    assert {r.req_key: r.status for r in reqs} == EXPECTED["requirements"][label]


@pytest.mark.parametrize("req_key, remarks", list(EXPECTED["remarks"].items()))
def test_rationale_is_mapped_to_remarks(world, req_key, remarks):
    """INS's "Rationale" column, mapped by hand to Remarks on the mapping screen."""
    assert world["db"].query(Requirement).filter_by(req_key=req_key).one().remarks == remarks


# ── trace ────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def trace(world):
    result = tracing.build_flowdown(world["db"], world["project"])

    def marked(key):
        return key + " [DELETED]" if key in result.deleted_keys else key

    labels = {d.id: d.label for d in result.documents}
    rows = {}
    for row in result.rows:
        rows.setdefault(marked(row.leaf.req_key), []).append({
            "Document": labels[row.leaf.document_id],
            "External": set(row.external),
            **{labels[doc_id]: {marked(k) for k in keys} for doc_id, keys in row.ancestors_by_doc.items()},
            "Definition": row.leaf.definition or "",
            "Applicability": row.leaf.applicability or "",
            "Compliance": row.leaf.compliance or "",
        })
    return rows


@pytest.mark.parametrize("req_id", list(EXPECTED_TRACE))
def test_trace_row(trace, req_id):
    rows = trace.get(req_id, [])
    assert len(rows) == 1, f"{req_id}: {len(rows)} trace rows"
    expected, actual = EXPECTED_TRACE[req_id], rows[0]
    diffs = {}
    for column in ["External", *DOC_COLUMNS]:
        want = {p.strip() for p in expected[column].split(",") if p.strip()}
        if actual.get(column, set()) != want:
            diffs[column] = {"got": sorted(actual.get(column, set())), "want": sorted(want)}
    for column in ("Document", "Definition", "Applicability", "Compliance"):
        if actual[column] != expected[column]:
            diffs[column] = {"got": actual[column], "want": expected[column]}
    assert diffs == {}


def test_no_unexpected_leaf_rows(trace):
    assert sorted(set(trace) - set(EXPECTED_TRACE)) == []


# ── Resolve view ─────────────────────────────────────────────────────────────

def test_unreviewed_external_parents(world):
    review = tracing.external_parent_review(world["db"], world["project"])
    got = {ref.parent_key: _keys(ref.children) for ref in review.unreviewed}
    assert got == EXPECTED["resolve"]["unreviewed_external"]


def test_unparsed_parent_references(world):
    got = {ref.text: _keys(ref.children) for ref in tracing.unparsed_parent_refs(world["db"], world["project"])}
    assert got == EXPECTED["resolve"]["unparsed"]


def test_a_parent_at_a_deeper_level_is_listed_and_never_traced(world, trace):
    """Level 1 naming level 3 (case 34): no ancestor, and the one named stays a
    leaf. The same level (DET-003 → DPU-0004) and the same document
    (INS-0011 → INS-0010) trace as written."""
    got = [[ref.child.req_key, ref.parent.req_key]
           for ref in tracing.deeper_level_refs(world["db"], world["project"])]
    assert got == EXPECTED["resolve"]["deeper"]
    assert "ASW" not in trace["INS-0012"][0] and "SW-TM-003" in trace
    assert trace["DET-003"][0]["DPU"] == {"DPU-0004"} and trace["INS-0011"][0]["INS"] == {"INS-0010"}


def test_lost_parent_references(world):
    got = [[lost.child.req_key, lost.parent.req_key,
            [[s.requirement.req_key, s.basis] for s in lost.successors]]
           for lost in supersession.lost_parent_refs(world["db"], world["project"])]
    assert got == EXPECTED["resolve"]["lost_parents"]


def test_line_breaks_in_short_values_are_kept_and_reported(world):
    """The value stays as written (no silent rewrite) and Resolve lists it."""
    dirty = tracing.special_char_values(world["db"], world["project"])
    got = [[d.column, d.raw, _keys(d.requirements)] for d in dirty]
    assert got == EXPECTED["resolve"]["special_chars"]


# ── supersession and the consistency rule ────────────────────────────────────

def test_renamed_successor_supersedes_the_old_document(world):
    """Not automatically: ASW still left references to ICU behind (the lost
    parents above), so the user supersedes ICU by hand."""
    manual = EXPECTED["manual_supersession"]
    docs = world["docs"]
    assert manual["document"] in docs and manual["successor"] in docs
    assert world["withdrawn"] == manual["withdrawn"]
    assert docs[manual["document"]].superseded_by_id == docs[manual["successor"]].id


def test_applicability_n_forces_compliance_dash(world):
    """INS-0013 arrives with Applicability N and Compliance C."""
    req = world["db"].query(Requirement).filter_by(req_key="INS-0013").one()
    assert (req.applicability, req.compliance) == ("N", "-")

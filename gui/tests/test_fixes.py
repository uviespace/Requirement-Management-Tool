"""Regression tests for the GUI rows of the 2026-12-07 review (section 2).

One test (or a small group) per row, named after what broke. Each failed
before its fix.
"""
from pathlib import Path

import pytest

from rm_sprint.models import Document, Project, Requirement
from rm_sprint.services import importer

FIXTURES = Path(__file__).parent / "fixtures"

SW_TEMPLATE = "R-{Cat}-{N}/{Type}{Ver}"
SW_MAPPING = {
    "cat": "skip",
    "n": "skip",
    "closeout": "ComplianceNotes",
    "test": "VerificationNotes",
    "codetrace": "ReferenceDocument",
}


@pytest.fixture
def sw_doc(db):
    """mini_sw.csv_SEMICOLON imported with an ID template — the file has no
    RequirementID column of its own, so the template is its only identifier."""
    project = Project(code="SW", name="Software")
    db.add(project)
    db.flush()
    doc = Document(project_id=project.id, label="SW", hierarchy_level=1)
    db.add(doc)
    db.flush()
    name = "mini_sw.csv_SEMICOLON"
    stored = importer.save_upload(project, name, (FIXTURES / name).read_bytes())
    importer.run_import(db, project, doc, stored, column_mappings=SW_MAPPING,
                        id_template=SW_TEMPLATE, original_filename=name)
    doc.id_template = SW_TEMPLATE
    db.commit()
    return {"project": project, "doc": doc, "path": stored}


# ---------------------------------------------- 2.1 update without the template

def test_import_form_offers_the_stored_id_template(client, sw_doc):
    html = client.get(f"/projects/{sw_doc['project'].slug}/import").text
    assert f'data-id-template="{SW_TEMPLATE}"' in html


@pytest.mark.rm
def test_update_that_yields_no_id_is_refused_and_changes_nothing(client, db, sw_doc):
    """Left blank, the template used to make every row "without ID" and every
    stored requirement "absent from the re-imported document": all deleted."""
    d = sw_doc
    active_before = db.query(Requirement).filter_by(document_id=d["doc"].id, status="active").count()
    assert active_before
    response = client.post(
        f"/projects/{d['project'].slug}/import/run",
        data={
            "stored_path": str(d["path"]), "doc_mode": str(d["doc"].id), "id_template": "",
            "src_cols": list(SW_MAPPING), "target_cols": list(SW_MAPPING.values()),
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "RequirementID" in response.headers["location"]
    db.expire_all()
    assert db.query(Requirement).filter_by(document_id=d["doc"].id, status="active").count() == active_before
    assert db.get(Document, d["doc"].id).id_template == SW_TEMPLATE


# ------------------------------------- 2.2 "skip" on an auto-mapped column

def _project_doc(db, code="P"):
    project = Project(code=code, name="Proj")
    db.add(project)
    db.flush()
    doc = Document(project_id=project.id, label="D", hierarchy_level=0)
    db.add(doc)
    db.flush()
    return project, doc


def _keyword_pdf(tmp_path, lines):
    """A one-page PDF in the keyword-line layout pdf_extract reads by default."""
    import fitz

    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), "\n".join(lines), fontsize=9)
    path = tmp_path / "doc.pdf"
    pdf.save(str(path))
    return path


@pytest.mark.rm
def test_skip_wins_over_the_automatic_mapping_csv(db):
    project, doc = _project_doc(db)
    stored = importer.save_upload(project, "mini.csv", (FIXTURES / "mini.csv").read_bytes())
    importer.run_import(db, project, doc, stored, column_mappings={"notes": "skip"})
    req = db.query(Requirement).filter_by(req_key="M-001").one()
    assert req.notes == ""
    assert req.title == "First"  # the other columns still arrive


@pytest.mark.rm
def test_skip_wins_over_the_automatic_mapping_pdf(db, tmp_path):
    project, doc = _project_doc(db)
    pdf = _keyword_pdf(tmp_path, [
        "ID : P-1", "Object Type : Requirement", "Justification & Comments : a note",
        "Compliance : C", "Compliance Comment : done",
    ])
    stored = importer.save_upload(project, "doc.pdf", pdf.read_bytes())
    importer.run_import(db, project, doc, stored, column_mappings={"Notes": "skip"},
                        pdf_settings='{"scheme": "keyword_line"}')
    req = db.query(Requirement).filter_by(req_key="P-1").one()
    assert req.notes == ""
    assert req.compliance == "C"

"""Regression tests for what the training walkthrough found (Task 7b).

One test (or a small group) per brief item, named after what broke. Each
failed before its fix.
"""
from urllib.parse import unquote

import pytest

from rm_sprint.models import Document, Project
from rm_sprint.services import importer


def _project_doc(db, code="P", label="D", level=0):
    project = Project(code=code, name="Proj")
    db.add(project)
    db.flush()
    doc = Document(project_id=project.id, label=label, hierarchy_level=level)
    db.add(doc)
    db.flush()
    return project, doc


# ------------------------------------------------ 1: a project without a name

def test_a_project_without_a_name_is_named_after_its_code(client, db):
    response = client.post("/projects", data={"code": "DEMO", "name": ""}, follow_redirects=False)
    assert response.status_code == 303
    assert db.query(Project).filter_by(code="DEMO").one().name == "DEMO"


# ------------------------------------------ 6: what an update does with fields

def test_the_import_form_says_an_update_takes_the_revision(client, db):
    project, _ = _project_doc(db)
    db.commit()
    html = client.get(f"/projects/{project.slug}/import").text
    assert "ignored when updating" not in html
    assert "an update takes only the Revision" in html


# ------------------------------------------------- 7: a csvsimple button

def test_the_export_page_offers_the_csvsimple_export(client, db):
    project, doc = _project_doc(db)
    db.commit()
    html = client.get(f"/projects/{project.slug}/export").text
    assert f'href="/projects/{project.slug}/export/csv?profile=csvsimple"' in html
    assert f'href="/projects/{project.slug}/export/csv?document_id={doc.id}&amp;profile=csvsimple"' in html


# ------------------------- 10: the reference fill error names the uploaded file

@pytest.mark.rm
def test_a_reference_fill_error_names_the_uploaded_file(client, db):
    project, doc = _project_doc(db)
    stored = importer.save_upload(project, "own.csv", b"RequirementID;ReferenceId\nO-1;\n")
    importer.run_import(db, project, doc, stored, original_filename="own.csv")
    db.commit()
    response = client.get(f"/projects/{project.slug}/documents/{doc.id}/refreshed-source",
                          params={"column": "Parent"}, follow_redirects=False)
    location = unquote(response.headers["location"])
    assert "own.csv has no column 'Parent'" in location
    assert stored.name not in location


# ------------------------- 2, 5: a re-map moves a field, an update remembers it

RATIONALE_CSV = "RequirementID;ParentID;Rationale\nR-1;;why one\nR-2;R-1;why two\n"


def _run(client, project, doc, stored, mapping):
    return client.post(f"/projects/{project.slug}/import/run", data={
        "stored_path": str(stored), "doc_mode": str(doc.id),
        "src_cols": list(mapping), "target_cols": list(mapping.values()),
    })


@pytest.fixture
def mapped(client, db):
    """RATIONALE_CSV imported through the form with rationale -> Remarks."""
    project, doc = _project_doc(db, code="RM")
    stored = importer.save_upload(project, "rat.csv", RATIONALE_CSV.encode())
    db.commit()
    assert _run(client, project, doc, stored, {"rationale": "Remarks"}).status_code == 200
    return project, doc, stored


def _req(db, key):
    from rm_sprint.models import Requirement

    req = db.query(Requirement).filter_by(req_key=key).one()
    db.refresh(req)
    return req


@pytest.mark.rm
def test_a_remap_empties_the_field_the_old_mapping_filled(client, db, mapped):
    """Re-mapping rationale Remarks -> ComplianceNotes left the rationale in
    Remarks too: the importer wrote only the columns the new mapping carries."""
    from rm_sprint.models import ChangeRecord

    project, doc, stored = mapped
    response = _run(client, project, doc, stored, {"rationale": "ComplianceNotes"})
    assert [(r.remarks, r.compliance_notes) for r in (_req(db, "R-1"), _req(db, "R-2"))] == [
        ("", "why one"), ("", "why two")]
    emptied = db.query(ChangeRecord).filter_by(field="Remarks", new_value="", source="import").count()
    assert emptied == 2
    assert "Fields emptied: the column mapping no longer fills them from the file" in response.text
    # and back: ComplianceNotes is emptied, Remarks filled again
    _run(client, project, doc, stored, {"rationale": "Remarks"})
    assert (_req(db, "R-1").remarks, _req(db, "R-1").compliance_notes) == ("why one", "")


@pytest.mark.rm
def test_a_remap_keeps_a_hand_edited_field_and_lists_it(client, db, mapped):
    from rm_sprint.services.changes import write_fields

    project, doc, stored = mapped
    write_fields(db, _req(db, "R-1"), {"Remarks": "by hand"}, source="manual")
    db.commit()
    response = _run(client, project, doc, stored, {"rationale": "ComplianceNotes"})
    assert (_req(db, "R-1").remarks, _req(db, "R-2").remarks) == ("by hand", "")
    assert "1 manual edit(s) kept" in response.text and "by hand" in response.text


@pytest.mark.rm
def test_an_update_preselects_the_stored_mapping(client, db, mapped):
    """The mapping screen of an update offered rationale on skip again; left
    there, the update empties Remarks (above)."""
    project, doc, stored = mapped
    html = client.post(f"/projects/{project.slug}/import/inspect",
                       data={"stored_path": str(stored), "doc_mode": str(doc.id)}).text
    assert '<option value="Remarks" selected>' in html

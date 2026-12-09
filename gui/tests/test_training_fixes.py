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

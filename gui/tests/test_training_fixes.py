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


def _run(client, project, doc, stored, mapping, decisions=None):
    """The mapping form posted and its review page applied, with ``decisions``
    ((requirement, field) -> choice) for the conflicts it lists."""
    return client.post(f"/projects/{project.slug}/import/run", data={
        "stored_path": str(stored), "doc_mode": str(doc.id), "reviewed": "1",
        "src_cols": list(mapping), "target_cols": list(mapping.values()),
        **{importer.decision_name(*item): choice for item, choice in (decisions or {}).items()},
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


EMPTY_REMARKS = {("R-1", "Remarks"): "empty", ("R-2", "Remarks"): "empty"}


@pytest.mark.rm
def test_a_remap_empties_the_field_the_old_mapping_filled(client, db, mapped):
    """Re-mapping rationale Remarks -> ComplianceNotes left the rationale in
    Remarks too: the importer wrote only the columns the new mapping carries.
    Since Task 9 each such field is a conflict on the review page."""
    from rm_sprint.models import ChangeRecord

    project, doc, stored = mapped
    asked = _run(client, project, doc, stored, {"rationale": "ComplianceNotes"})
    assert asked.text.count("data-conflict") == 2 and "no longer fills this field" in asked.text
    response = _run(client, project, doc, stored, {"rationale": "ComplianceNotes"}, EMPTY_REMARKS)
    assert [(r.remarks, r.compliance_notes) for r in (_req(db, "R-1"), _req(db, "R-2"))] == [
        ("", "why one"), ("", "why two")]
    emptied = db.query(ChangeRecord).filter_by(field="Remarks", new_value="", source="import").count()
    assert emptied == 2
    assert "emptied" in response.text
    # and back: ComplianceNotes is emptied, Remarks filled again
    _run(client, project, doc, stored, {"rationale": "Remarks"},
         {("R-1", "ComplianceNotes"): "empty", ("R-2", "ComplianceNotes"): "empty"})
    assert (_req(db, "R-1").remarks, _req(db, "R-1").compliance_notes) == ("why one", "")


@pytest.mark.rm
def test_a_remap_keeps_a_hand_edited_field_and_lists_it(client, db, mapped):
    from rm_sprint.services.changes import write_fields

    project, doc, stored = mapped
    write_fields(db, _req(db, "R-1"), {"Remarks": "by hand"}, source="manual")
    db.commit()
    response = _run(client, project, doc, stored, {"rationale": "ComplianceNotes"},
                    {("R-1", "Remarks"): "keep", ("R-2", "Remarks"): "empty"})
    assert (_req(db, "R-1").remarks, _req(db, "R-2").remarks) == ("by hand", "")
    assert "kept" in response.text and "emptied" in response.text


@pytest.mark.rm
def test_an_update_preselects_the_stored_mapping(client, db, mapped):
    """The mapping screen of an update offered rationale on skip again; left
    there, the update empties Remarks (above)."""
    project, doc, stored = mapped
    html = client.post(f"/projects/{project.slug}/import/inspect",
                       data={"stored_path": str(stored), "doc_mode": str(doc.id)}).text
    assert '<option value="Remarks" selected>' in html


STATUS_CSV = "RequirementID;ParentID;Status\nR-1;;C\nR-2;R-1;NC\n"


def _form_mapping(html):
    """What the mapping form posts: each src_cols field with its selected target."""
    import re

    rows = re.findall(r'name="src_cols" value="([^"]+)">\s*<select[^>]*name="target_cols"[^>]*>(.*?)</select>',
                      html, re.S)
    return {src: re.search(r'<option value="([^"]+)" selected>', options)[1] for src, options in rows}


@pytest.mark.rm
def test_a_remap_of_an_auto_mapped_column_survives_the_next_update(client, db):
    """Review of 7b: status auto-maps to Compliance. Re-mapped to Remarks, the
    next update showed status -> Compliance as a badge, posted nothing for it
    and so undid the re-map (Remarks emptied); the stored mapping went stale
    because an empty mapping was never saved."""
    project, doc = _project_doc(db, code="ST")
    stored = importer.save_upload(project, "s.csv", STATUS_CSV.encode())
    db.commit()
    _run(client, project, doc, stored, {})
    db.refresh(doc)
    assert doc.mapping_dict() == {"requirementid": "RequirementID", "parentid": "ParentID", "status": "Compliance"}

    _run(client, project, doc, stored, {"requirementid": "RequirementID", "parentid": "ParentID", "status": "Remarks"},
         {("R-1", "Compliance"): "empty", ("R-2", "Compliance"): "empty"})
    assert (_req(db, "R-1").compliance, _req(db, "R-1").remarks) == ("", "C")

    update = importer.save_upload(project, "s.csv", STATUS_CSV.encode())
    db.commit()
    html = client.post(f"/projects/{project.slug}/import/inspect",
                       data={"stored_path": str(update), "doc_mode": str(doc.id)}).text
    assert "status → <strong>Compliance</strong>" not in html
    assert _form_mapping(html) == {"status": "Remarks"}
    assert "review page" in html  # said before it happens
    response = _run(client, project, doc, update, _form_mapping(html))
    assert (_req(db, "R-1").compliance, _req(db, "R-1").remarks) == ("", "C")
    assert "Review the update" not in response.text and "emptied" not in response.text
    db.refresh(doc)
    assert doc.mapping_dict()["status"] == "Remarks"


def test_the_import_form_says_an_update_is_reviewed_first(client, db):
    project, _doc = _project_doc(db, code="UF")
    db.commit()
    html = client.get(f"/projects/{project.slug}/import").text
    assert "review page" in html and "no longer fills is emptied" not in html


# ------------------------- 3, 4: trace headers name levels; page = download

@pytest.fixture
def same_level(db, make_requirement, make_link):
    """TOP at level 0, then A and B both at level 2; in A, A-2 derives from A-1."""
    project, top = _project_doc(db, code="TR", label="TOP", level=0)
    docs = {"TOP": top}
    for label in ("A", "B"):
        docs[label] = Document(project_id=project.id, label=label, hierarchy_level=2)
        db.add(docs[label])
    db.flush()
    t1 = make_requirement(top, "T-1")
    a1, a2 = make_requirement(docs["A"], "A-1"), make_requirement(docs["A"], "A-2")
    b1 = make_requirement(docs["B"], "B-1")
    make_link(t1, a1)
    make_link(a1, a2)
    make_link(t1, b1)
    db.commit()
    return project


def test_trace_headers_show_the_hierarchy_level_on_page_and_download(client, same_level):
    base = f"/projects/{same_level.slug}"
    page = client.get(f"{base}/trace").text
    assert [h for h in ("L0 · TOP", "L2 · A", "L2 · B", "L1 · A") if h in page] == ["L0 · TOP", "L2 · A", "L2 · B"]
    header = client.get(f"{base}/export/table/trace.csv").content.decode("utf-8-sig").splitlines()[0]
    assert "Level 0 (TOP);Level 2 (A);Level 2 (B)" in header


def test_the_trace_page_shows_ancestors_in_the_leafs_own_document(client, same_level):
    """The page put the leaf itself in its document's column and hid A-1 there;
    the download lists A-1."""
    import re

    page = client.get(f"/projects/{same_level.slug}/trace").text
    row = next(r for r in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S) if "/requirements/" in r and ">A-2<" in r)
    a_cell = re.findall(r"<td>(.*?)</td>", row, re.S)[2]  # External, TOP, A
    assert "A-1" in a_cell and "<strong" in a_cell and "A-2" in a_cell


# ------------------------------------- 9: a duplicate ID keeps the first row

@pytest.mark.rm
def test_a_duplicate_id_keeps_the_first_row_as_the_cli_does(client, db):
    project, doc = _project_doc(db, code="DUP")
    stored = importer.save_upload(project, "dup.csv", b"RequirementID;Title\nD-1;first\nD-1;second\n")
    db.commit()
    response = _run(client, project, doc, stored, {})
    assert _req(db, "D-1").title == "first"
    assert "only the first row of each was imported" in response.text

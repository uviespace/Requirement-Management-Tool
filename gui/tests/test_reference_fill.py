"""Download a document's source file with its reference column refreshed
from the trace (the core's reference fill, from the project database)."""
from urllib.parse import unquote

import pytest

from rm_sprint.models import Document, Project, Requirement
from rm_sprint.services import importer, tracing

pytestmark = pytest.mark.rm

# The core test's files (tests/test_reference_fill.py): CLI and GUI give one answer.
FILES = {
    "TOP": ("top.csv", "RequirementID;ParentID;Title\nT-1;;Top\nT-2;;[DELETED] withdrawn\n", {}),
    "MID": ("mid.csv", "RequirementID;ParentID;Title\nM-1;T-1;Mid\nM-2;T-1;Mid\n", {}),
    "OWN": (
        "own.csv_SEMICOLON",
        "Cat;N;Text;ReferenceId\n"
        "A;1;{Text; with a semicolon};M-1, T-1\n"
        "A;2;{Braces kept};T-2\n"
        "\n"
        "B;1;Third;created\n"
        "B;2;Fourth;\n"
        ";;;\n"
        "B;3;Fifth;M-1 m-2\n",
        {"id_template": "R-{Cat}-{N}", "column_mappings": {"cat": "skip", "n": "skip"}},
    ),
}
FILLED = (
    "Cat;N;Text;ReferenceId\n"
    "A;1;{Text; with a semicolon};M-1\n"
    "A;2;{Braces kept};T-2 [DELETED]\n"
    "\n"
    "B;1;Third;Created\n"
    "B;2;Fourth;Untraced\n"
    ";;;\n"
    "B;3;Fifth;M-1, M-2\n"
)


@pytest.fixture
def own(db):
    project = Project(code="RF", name="Reference fill")
    db.add(project)
    db.flush()
    for level, (label, (name, text, recipe)) in enumerate(FILES.items()):
        doc = Document(project_id=project.id, label=label, hierarchy_level=level,
                       id_template=recipe.get("id_template", ""))
        db.add(doc)
        db.flush()
        stored = importer.save_upload(project, name, text.encode())
        importer.run_import(db, project, doc, stored, original_filename=name, **recipe)
    db.commit()
    return project, doc


def _url(project, doc):
    return f"/projects/{project.slug}/documents/{doc.id}"


def test_download_writes_the_source_back_with_the_column_refreshed(client, own):
    project, doc = own
    response = client.get(_url(project, doc) + "/refreshed-source", params={"column": "ReferenceId"})
    assert response.status_code == 200
    assert response.content.decode() == FILLED
    assert 'filename="own_refreshed.csv_SEMICOLON"' in response.headers["content-disposition"]


def test_a_parent_named_with_its_grandparent_keeps_only_the_parent(client, db):
    """The leaf rule is transitive: M-1, which the row does not name, still
    makes T-1 an ancestor of L-1 (the core's test of the same name)."""
    project = Project(code="GP", name="Grandparent")
    db.add(project)
    db.flush()
    files = {"TOP": ("top.csv", "T-1;"), "MID": ("mid.csv", "M-1;T-1"), "LOW": ("low.csv", "L-1;M-1")}
    for level, (label, (name, row)) in enumerate(files.items()):
        doc = Document(project_id=project.id, label=label, hierarchy_level=level)
        db.add(doc)
        db.flush()
        stored = importer.save_upload(project, name, f"RequirementID;ParentID\n{row}\n".encode())
        importer.run_import(db, project, doc, stored, original_filename=name)
    doc = Document(project_id=project.id, label="OWN", hierarchy_level=3)
    db.add(doc)
    db.flush()
    stored = importer.save_upload(project, "own.csv", b"RequirementID;ReferenceId\nO-1;L-1 T-1\n")
    importer.run_import(db, project, doc, stored, original_filename="own.csv")
    db.commit()
    response = client.get(_url(project, doc) + "/refreshed-source", params={"column": "ReferenceId"})
    assert response.content.decode() == "RequirementID;ReferenceId\nO-1;L-1\n"


def test_a_row_with_every_template_placeholder_blank_is_no_requirement(db, own):
    """The ";;;" spacer row used to be imported as the requirement "R--"."""
    project, doc = own
    keys = {r.req_key for r in db.query(Requirement).filter_by(document_id=doc.id)}
    assert keys == {"R-A-1", "R-A-2", "R-B-1", "R-B-2", "R-B-3"}


def test_the_refreshed_file_imported_again_refreshes_to_itself(client, db, own):
    """UVIE keeps working in the refreshed file. "T-2 [DELETED]" names T-2 and
    is no Resolve entry; "Untraced" is listed once, for its requirement."""
    project, doc = own
    name, _text, recipe = FILES["OWN"]
    stored = importer.save_upload(project, name, FILLED.encode())
    importer.run_import(db, project, doc, stored, original_filename=name, **recipe)
    db.commit()
    unparsed = {ref.text: [r.req_key for r in ref.children] for ref in tracing.unparsed_parent_refs(db, project)}
    assert unparsed == {"Untraced": ["R-B-2"]}
    response = client.get(_url(project, doc) + "/refreshed-source", params={"column": "ReferenceId"})
    assert response.content.decode() == FILLED


def test_the_download_follows_the_database_not_the_file(client, db, own):
    """A parent set in the GUI after the import is what the file gets."""
    project, doc = own
    req = db.query(Requirement).filter_by(req_key="R-B-2").one()
    req.parent_refs = "M-2"
    importer.rebuild_links(db, project)
    db.commit()
    response = client.get(_url(project, doc) + "/refreshed-source", params={"column": "referenceid"})
    assert "B;2;Fourth;M-2\n" in response.content.decode()


def test_a_column_the_source_lacks_is_refused(client, own):
    project, doc = own
    response = client.get(
        _url(project, doc) + "/refreshed-source", params={"column": "Parent"}, follow_redirects=False
    )
    assert response.status_code == 303
    location = unquote(response.headers["location"])
    assert location.startswith(_url(project, doc) + "/settings")
    assert "no column 'Parent'" in location


@pytest.mark.parametrize("name", ["spec.pdf", "old.xls"])
def test_a_source_that_cannot_be_written_back_is_refused(client, db, name):
    """Only .xlsx, .csv and .csv_SEMICOLON are written back; the others get the
    message on the settings page, not a download or a 500."""
    project = Project(code="NO", name="No fill")
    db.add(project)
    db.flush()
    doc = Document(project_id=project.id, label="DOC", hierarchy_level=0, original_filename=name,
                   stored_path=str(importer.save_upload(project, name, b"not read: the suffix is refused first")))
    db.add(doc)
    db.commit()
    response = client.get(_url(project, doc) + "/refreshed-source", params={"column": "Ref"}, follow_redirects=False)
    assert response.status_code == 303
    location = unquote(response.headers["location"])
    assert location.startswith(_url(project, doc) + "/settings")
    assert "Cannot write the source back" in location and "can be written back" in location


def test_settings_offer_the_download_for_the_column_mapped_to_parentid(client, own):
    project, doc = own
    html = client.get(_url(project, doc) + "/settings").text
    assert f'action="{_url(project, doc)}/refreshed-source"' in html
    assert 'name="column" value="ReferenceId"' in html

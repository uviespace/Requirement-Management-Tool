"""Regression tests for the GUI rows of the 2026-12-07 review (section 2).

One test (or a small group) per row, named after what broke. Each failed
before its fix.
"""
import html
import json
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

from rm_gui.models import Document, Project, Requirement
from rm_gui.services import importer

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
    import pymupdf

    pdf = pymupdf.open()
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
    # the stored recipe is the mapping applied, automatic columns and skips alike
    stored_mapping = doc.mapping_dict()
    assert stored_mapping["Notes"] == "skip" and stored_mapping["Compliance"] == "Compliance"


# ------------------------------------------------- 2.3 project URL and path

def test_colliding_project_urls_are_refused(client, db):
    """"A_B"+"C" and "A"+"B_C" used to share one URL: Delete hit the wrong one."""
    client.post("/projects", data={"code": "A_B", "name": "C"})
    response = client.post("/projects", data={"code": "A", "name": "B_C"}, follow_redirects=False)
    assert "err=" in response.headers["location"]
    assert db.query(Project).count() == 1


def test_a_slash_in_the_name_keeps_the_project_reachable(client, db):
    client.post("/projects", data={"code": "X", "name": "a/b?c#d"})
    project = db.query(Project).one()
    assert client.get(f"/projects/{project.slug}").status_code == 200


def test_project_code_never_reaches_the_upload_path(db):
    from rm_gui.config import settings

    project = Project(code="..", name="evil")
    db.add(project)
    db.flush()
    stored = importer.save_upload(project, "f.csv", b"x")
    assert stored.resolve().parent.parent == settings.upload_dir.resolve()


# ----------------------------------------- 2.4 user values in inline script

def test_labels_never_land_in_inline_script(client, db, seed_project):
    project, doc = seed_project(code="Q'1", label="x');alert(1);('")
    db.commit()
    html = client.get(f"/projects/{project.slug}").text
    assert "onsubmit" not in html
    assert 'data-confirm="Delete document x&#39;);alert(1);(&#39; and all its requirements?"' in html


def test_glossary_delete_has_no_inline_script(client, db, seed_project):
    from rm_gui.models import Glossary

    project, _ = seed_project()
    db.add(Glossary(project_id=project.id, acronym="GNC", definition="Guidance"))
    db.commit()
    html = client.get(f"/projects/{project.slug}/glossary").text
    assert "onsubmit" not in html
    assert 'data-confirm="Delete GNC?"' in html


# ------------------------------------------------ 2.5 glossary "replace" box

def test_unticked_replace_keeps_the_glossary(client, db, seed_project):
    from rm_gui.models import Glossary

    project, _ = seed_project()
    db.add(Glossary(project_id=project.id, acronym="OLD", definition="kept"))
    db.commit()
    client.post(  # an unticked checkbox is simply absent from the form
        f"/projects/{project.slug}/glossary/import",
        files={"file": ("g.csv", b"NEW;added\n", "text/csv")},
    )
    assert {g.acronym for g in db.query(Glossary).filter_by(project_id=project.id)} == {"OLD", "NEW"}


# ------------------------------------------- 2.13 cross-site state changes

@pytest.mark.parametrize("headers, allowed", [
    ({}, True),  # curl, scripts, the test client
    ({"Origin": "http://testserver"}, True),
    ({"Referer": "http://testserver/projects"}, True),
    ({"Origin": "http://evil.example"}, False),
    ({"Origin": "null"}, False),
    ({"Referer": "http://evil.example/page"}, False),
])
def test_cross_site_posts_are_refused(client, db, headers, allowed):
    response = client.post("/projects", data={"code": "C", "name": "c"}, headers=headers,
                           follow_redirects=False)
    assert (response.status_code == 303) is allowed
    assert db.query(Project).count() == (1 if allowed else 0)
    if not allowed:
        assert response.status_code == 403


# ---------------------------------------- 2.14 search text in the sort links

def test_sort_links_encode_the_search_text(client, db, seed_project):
    project, doc = seed_project()
    db.commit()
    html = client.get(
        f"/projects/{project.slug}/documents/{doc.id}/requirements",
        params={"q": "a&b #c+d"},
    ).text
    import re

    href = re.search(r'class="th-sort" href="([^"]*)"', html).group(1)
    assert href.startswith("?q=a%26b%20%23c%2Bd&status=")


# ----------------------------------------------- 2.11 saves from a stale page

@pytest.fixture
def v2_req(db, seed_project, make_requirement):
    """A requirement someone else already saved once since it was loaded."""
    project, doc = seed_project()
    req = make_requirement(doc, "S-1", title="T", compliance="C", version=2)
    db.commit()
    return project, doc, req


def test_table_rows_carry_the_version_they_show(client, v2_req):
    project, doc, req = v2_req
    html = client.get(f"/projects/{project.slug}/documents/{doc.id}/requirements").text
    assert f'name="version" value="2" form="inline-{req.id}"' in html


def test_stale_inline_save_is_refused(client, db, v2_req):
    project, _, req = v2_req
    response = client.post(
        f"/projects/{project.slug}/requirements/{req.id}/inline",
        data={"version": "1", "compliance": "NC"},
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 409
    assert "v2" in response.json()["error"]
    db.refresh(req)
    assert (req.compliance, req.version) == ("C", 2)


def test_current_inline_save_goes_through(client, db, v2_req):
    project, _, req = v2_req
    response = client.post(
        f"/projects/{project.slug}/requirements/{req.id}/inline",
        data={"version": "2", "compliance": "NC"},
        headers={"Accept": "application/json"},
    )
    assert response.json()["version"] == 3
    db.refresh(req)
    assert req.compliance == "NC"


def test_stale_edit_form_is_refused(client, db, v2_req):
    project, _, req = v2_req
    assert 'name="version" value="2"' in client.get(f"/projects/{project.slug}/requirements/{req.id}").text
    response = client.post(
        f"/projects/{project.slug}/requirements/{req.id}",
        data={"version": "1", "title": "overwritten"},
        follow_redirects=False,
    )
    assert "err=" in response.headers["location"]
    db.refresh(req)
    assert req.title == "T"


# ------------------------------------------- 2.12 concurrent library patches

def test_overlapping_imports_leave_no_patch_behind():
    """Unlocked, B saves A's patch as "the original" and restores it after A
    has cleaned up: the patch stays for the life of the process."""
    import threading

    from rm_gui.rm_bridge import corrected_column_mapping, rm

    rm()
    import utils.constants

    a_in, b_in, release_a, release_b = (threading.Event() for _ in range(4))

    def hold(target, entered, release):
        with corrected_column_mapping({"zz-test-col": target}):
            entered.set()
            release.wait(5)

    a = threading.Thread(target=hold, args=("Notes", a_in, release_a))
    b = threading.Thread(target=hold, args=("Title", b_in, release_b))
    a.start()
    assert a_in.wait(5)
    b.start()
    b_in.wait(0.3)  # unlocked, B is inside now; locked, it waits for A
    release_a.set()
    a.join(5)
    release_b.set()
    b.join(5)
    import processors.excel_processor

    assert processors.excel_processor.auto_target is utils.constants.auto_target


# --------------------------------------- 2.7 a requirement naming itself

def test_a_requirement_naming_itself_stays_in_the_trace(db, seed_project, make_requirement):
    from rm_gui.services.tracing import build_flowdown, compute_traced_values, flowdown_resolution

    project, doc = seed_project()
    req = make_requirement(doc, "R-1", parent_refs="R-1", compliance="NC", applicability="Y")
    importer.rebuild_links(db, project)
    db.commit()
    assert [row.leaf.req_key for row in build_flowdown(db, project).rows] == ["R-1"]
    assert compute_traced_values(db, project)[req.id].up_count == 0  # no rollup from itself
    assert flowdown_resolution(db, project)[0].unreviewed == [req]  # not its own child


def test_a_parent_cycle_keeps_both_in_the_trace(db, seed_project, make_requirement):
    from rm_gui.services.tracing import build_flowdown, compute_traced_values

    project, doc = seed_project()
    a = make_requirement(doc, "A-1", parent_refs="B-1", compliance="NC")
    make_requirement(doc, "B-1", parent_refs="A-1", compliance="C")
    importer.rebuild_links(db, project)
    db.commit()
    rows = {row.leaf.req_key: row for row in build_flowdown(db, project).rows}
    assert set(rows) == {"A-1", "B-1"}
    assert rows["A-1"].ancestors_by_doc == {doc.id: ["B-1"]}
    traced = compute_traced_values(db, project)[a.id]
    assert (traced.up_count, traced.down_compliance) == (1, "C")  # B only, never A itself



def test_a_cycle_with_an_outside_child_has_the_child_as_its_only_leaf(db, seed_project, make_requirement):
    """D names A, A and B name each other: D derives from both, so only D is a
    leaf, as in the CLI (tests/test_core_regressions.py, same shape)."""
    from rm_gui.services.tracing import build_flowdown

    project, doc = seed_project()
    make_requirement(doc, "A-1", parent_refs="B-1")
    make_requirement(doc, "B-1", parent_refs="A-1")
    make_requirement(doc, "D-1", parent_refs="A-1")
    importer.rebuild_links(db, project)
    db.commit()
    assert [row.leaf.req_key for row in build_flowdown(db, project).rows] == ["D-1"]
# ------------------------------------- 2.8 hierarchy level change, stale flags

def test_changing_a_level_rebuilds_which_references_trace(client, db, seed_project, make_requirement):
    from rm_gui.models import RequirementLink

    project, top = seed_project(level=0)
    low = Document(project_id=project.id, label="low", hierarchy_level=1)
    db.add(low)
    db.flush()
    make_requirement(top, "T-1")
    make_requirement(low, "L-1", parent_refs="T-1")
    importer.rebuild_links(db, project)
    db.commit()
    assert db.query(RequirementLink).count() == 1
    client.post(f"/projects/{project.slug}/documents/{top.id}/settings",
                data={"label": top.label, "hierarchy_level": "1"})
    db.expire_all()
    assert db.query(RequirementLink).count() == 1  # the same level: still a parent
    client.post(f"/projects/{project.slug}/documents/{top.id}/settings",
                data={"label": top.label, "hierarchy_level": "2"})
    db.expire_all()
    assert db.query(RequirementLink).count() == 0  # a deeper level: never a parent


def test_a_parent_at_a_deeper_level_is_never_a_parent(db, seed_project, make_requirement):
    """Level 3 takes parents in levels 0 to 3, never in 4: no trace edge (the
    one named stays a leaf), not unparsed text, listed in Resolve."""
    from rm_gui.models import RequirementLink
    from rm_gui.services.tracing import build_flowdown, deeper_level_refs, unparsed_parent_refs

    project, top = seed_project(level=0)
    mid, side, deep = (Document(project_id=project.id, label=label, hierarchy_level=level)
                       for label, level in (("mid", 3), ("side", 3), ("deep", 4)))
    db.add_all([mid, side, deep])
    db.flush()
    make_requirement(top, "T-1")
    m = make_requirement(mid, "M-1", parent_refs="T-1 D-1 S-1")
    d = make_requirement(deep, "D-1", parent_refs="T-1")
    make_requirement(side, "S-1", parent_refs="T-1")
    counts = importer.rebuild_links(db, project)
    db.commit()
    assert (counts.resolved, counts.deeper) == (5, 1)
    assert sorted(link.parent_key for link in db.query(RequirementLink)) == ["S-1", "T-1", "T-1", "T-1"]
    assert [(r.child, r.parent) for r in deeper_level_refs(db, project)] == [(m, d)]
    assert unparsed_parent_refs(db, project) == []
    assert {row.leaf.req_key for row in build_flowdown(db, project).rows} == {"M-1", "D-1"}


# ------------------------------------------------------ 2.9 the 500s

@pytest.fixture
def stored_pdf(db, tmp_path):
    project, _ = _project_doc(db)
    db.commit()
    pdf = _keyword_pdf(tmp_path, ["ID : P-1", "Compliance Comment : done"])
    return project, importer.save_upload(project, "doc.pdf", pdf.read_bytes())


def test_a_broken_pattern_is_reported_not_a_500(client, stored_pdf):
    project, stored = stored_pdf
    response = client.post(f"/projects/{project.slug}/import/pdf-preview", data={
        "stored_path": str(stored), "scheme": "keyword_line", "start_pattern": "(",
    })
    assert response.status_code == 200
    assert "alert-danger" in response.text


def test_the_confirmed_pdf_settings_and_document_fields_reach_the_mapping_form(client, stored_pdf):
    project, stored = stored_pdf
    response = client.post(f"/projects/{project.slug}/import/pdf-confirm", data={
        "stored_path": str(stored), "scheme": "keyword_line", "header_pt": "12",
        "label": "SRS", "revision": "2",
    })
    assert response.status_code == 200
    hidden = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', response.text))
    assert (hidden["label"], hidden["revision"], hidden["doc_mode"]) == ("SRS", "2", "new")
    settings = json.loads(html.unescape(hidden["pdf_settings"]))
    assert (settings["scheme"], settings["header_pt"]) == ("keyword_line", 12.0)
    assert "requirementid" in response.text.lower()


@pytest.mark.parametrize("name, content", [
    ("s.csv", "RequirementID;rationale\nR-1;\nR-2;First reason.\nR-3;Second reason.\nR-4;Third.\n".encode()),
    ("s.xlsx", None),
])
def test_the_mapping_page_shows_two_sample_values_per_column(client, db, tmp_path, name, content):
    """As the PDF mapping page does: a column to map shows what it holds."""
    import pandas as pd

    if content is None:
        pd.DataFrame({"RequirementID": ["R-1", "R-2", "R-3", "R-4"],
                      "rationale": ["", "First reason.", "Second reason.", "Third."]}).to_excel(tmp_path / name, index=False)
        content = (tmp_path / name).read_bytes()
    project, _ = _project_doc(db)
    db.commit()
    response = client.post(f"/projects/{project.slug}/import/inspect", files={"file": (name, content)})
    assert response.status_code == 200
    row = response.text.split("Columns to map")[1]
    assert '"First reason.", "Second reason."' in row and "Third." not in row


def test_a_damaged_pdf_is_reported_not_a_500(client, db):
    project, _ = _project_doc(db)
    db.commit()
    response = client.post(f"/projects/{project.slug}/import/inspect",
                           files={"file": ("x.pdf", b"not a pdf", "application/pdf")},
                           follow_redirects=False)
    assert response.status_code == 303
    assert "err=" in response.headers["location"]


@pytest.mark.parametrize("page, dpi, status", [
    (0, 40, 200),
    (1, 40, 404),  # one page only
    (-1, 40, 422),
    (0, 100000, 422),  # a 100000 dpi render is a memory bomb
])
def test_pdf_page_answers_bad_requests_as_such(client, stored_pdf, page, dpi, status):
    project, stored = stored_pdf
    response = client.get(f"/projects/{project.slug}/import/pdf-page",
                          params={"stored_path": str(stored), "page": page, "dpi": dpi})
    assert response.status_code == status


def test_pdf_page_outside_the_uploads_is_not_found(client, stored_pdf):
    project, _ = stored_pdf
    response = client.get(f"/projects/{project.slug}/import/pdf-page",
                          params={"stored_path": "/etc/passwd", "page": 0})
    assert response.status_code == 404


# ------------------------------------------------- 2.10 query count, 10k scale

def _queries(client, db, url):
    from sqlalchemy import event

    from rm_gui.database import engine

    db.expunge_all()  # a fresh request starts with an empty session
    count = []
    listener = lambda *args, **kwargs: count.append(1)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        assert client.get(url).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    return len(count)


@pytest.mark.parametrize("page", ["", "/resolve"])
def test_page_queries_do_not_grow_with_the_links(client, db, seed_project, make_requirement, page):
    """Every link to a deleted requirement was one more lazy query (112 on a
    10k project page)."""
    project, top = seed_project(level=0)
    low = Document(project_id=project.id, label="low", hierarchy_level=1)
    db.add(low)
    db.flush()
    url = f"/projects/{project.slug}{page}"

    def add(start, n):
        top_req = make_requirement(top, f"T-{start}", status="deleted")
        for i in range(start, start + n):
            make_requirement(low, f"L-{i}", parent_refs=f"EXT-{i} T-{start}", status="deleted")
            make_requirement(low, f"A-{i}", parent_refs=f"L-{i} T-{start}")
        importer.rebuild_links(db, project)
        db.commit()
        return top_req

    add(0, 2)
    few = _queries(client, db, url)
    add(100, 20)
    assert _queries(client, db, url) == few


def test_text_matching_does_not_score_every_text(monkeypatch):
    """lost_parent_refs scored each withdrawn parent against every similar live
    text with difflib: 55 s for /resolve at 10k requirements."""
    import difflib
    from types import SimpleNamespace

    from rm_gui.services import supersession

    def req(n, definition):
        return SimpleNamespace(id=n, status="active", definition=definition,
                               original_esa_identifier="", updates_made="")

    texts = [req(n, f"The unit shall switch heater {n} on and off within one second.") for n in range(200)]
    texts.append(req(999, "The unit shall switch the decontamination heater on and off within one second."))
    calls = []
    real = difflib.SequenceMatcher.ratio
    monkeypatch.setattr(difflib.SequenceMatcher, "ratio", lambda self: calls.append(1) or real(self))
    found = supersession._Scope(texts).resembling(
        "the unit shall switch the decontamination heater on and off within one second")
    assert found[0][0].id == 999
    assert len(calls) <= supersession.MAX_CANDIDATES


def test_edit_form_cleans_short_values(client, db, v2_req):
    """The row "clean_short_value": inline save, create form and importer tidy
    Compliance/Applicability; the edit form stored the raw cell."""
    project, _, req = v2_req
    client.post(f"/projects/{project.slug}/requirements/{req.id}",
                data={"compliance": "N\r\nC​", "subsys_applicability": "GNC\nASW"})
    db.refresh(req)
    assert (req.compliance, req.subsys_applicability) == ("N C", "GNC ASW")


@pytest.mark.parametrize("route", ["documents", "documents/{doc}/settings", "import/run"])
def test_a_non_integer_level_is_a_client_error(client, db, route):
    project, doc = _project_doc(db)
    db.commit()
    stored = importer.save_upload(project, "mini.csv", (FIXTURES / "mini.csv").read_bytes())
    response = client.post(
        f"/projects/{project.slug}/{route.format(doc=doc.id)}",
        data={"label": "L2", "hierarchy_level": "one", "stored_path": str(stored)},
        follow_redirects=False,
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Task 4b: integration of the core and GUI fixes (DEMO example set)
# ---------------------------------------------------------------------------

# ------------------------- D inspect_file reads csv the way the core reads it

def test_inspect_file_reads_a_comma_cp1252_csv(tmp_path):
    """It used to hard-code ';' and utf-8: a comma/cp1252 file raised UnicodeDecodeError."""
    path = tmp_path / "thm.csv"
    path.write_bytes("RequirementID,ParentID,Definition\nT-1,P-1,at 20 °C\n".encode("cp1252"))
    assert importer.inspect_file(path).columns == ["requirementid", "parentid", "definition"]


# ----------------------- 4b-3 a prefixed reference names its trailing identifier

def test_prefixed_reference_resolves_or_is_one_external_parent(db, seed_project, make_requirement):
    from rm_gui.models import RequirementLink
    from rm_gui.services.tracing import unparsed_parent_refs

    project, doc = seed_project()
    make_requirement(doc, "INS-0003")
    make_requirement(doc, "R-1", parent_refs="ABC-A INS 0003")
    make_requirement(doc, "R-2", parent_refs="XY-B IRD 2001")
    importer.rebuild_links(db, project)
    db.commit()
    links = {link.child.req_key: link for link in db.query(RequirementLink)}
    assert links["R-1"].parent.req_key == "INS-0003"
    assert (links["R-2"].resolved, links["R-2"].parent_key) == (False, "IRD-2001")
    assert unparsed_parent_refs(db, project) == []


# ------------- 4b fix 3: a digit makes an ID; a cell with prose is listed whole

def test_numeric_and_digit_first_ids_are_external_parents(db, seed_project, make_requirement):
    from rm_gui.models import RequirementLink
    from rm_gui.services.tracing import unparsed_parent_refs

    project, doc = seed_project()
    make_requirement(doc, "R-1", parent_refs="2001 L1-SYS-001 SRD-7")
    importer.rebuild_links(db, project)
    db.commit()
    assert sorted(l.parent_key for l in db.query(RequirementLink)) == ["2001", "L1-SYS-001", "SRD-7"]
    assert unparsed_parent_refs(db, project) == []


def test_a_cell_with_prose_is_listed_whole_and_its_ids_still_traced(db, seed_project, make_requirement):
    """The accepted cost: "5" in "see section 5" becomes an external parent, and
    the unparsed list shows the whole cell so the user sees where it came from."""
    from rm_gui.models import RequirementLink
    from rm_gui.services.tracing import unparsed_parent_refs

    project, doc = seed_project()
    alpha = make_requirement(doc, "ALPHA")
    make_requirement(doc, "R-1", parent_refs="see section 5 alpha")
    importer.rebuild_links(db, project)
    db.commit()
    links = {l.parent_key: l for l in db.query(RequirementLink)}
    assert sorted(links) == ["5", "alpha"]
    assert links["alpha"].parent is alpha  # a known ID needs no digit
    assert [ref.text for ref in unparsed_parent_refs(db, project)] == ["see section 5 alpha"]


# ---------------------------- 2.7 / 4b: a self-reference is allowed and traces nowhere

def test_a_self_reference_is_neither_a_parent_nor_prose(db, seed_project, make_requirement):
    """DPU-0008 names itself: allowed, it traces nowhere, and is not listed as
    text that is not an identifier."""
    from rm_gui.models import RequirementLink
    from rm_gui.services.tracing import deeper_level_refs, unparsed_parent_refs

    project, doc = seed_project()
    make_requirement(doc, "DPU-0008", parent_refs="P-1 DPU-0008")
    importer.rebuild_links(db, project)
    db.commit()
    assert unparsed_parent_refs(db, project) == []
    assert deeper_level_refs(db, project) == []
    assert [link.parent_key for link in db.query(RequirementLink)] == ["P-1"]


def test_a_self_reference_counts_as_resolved(db, seed_project, make_requirement):
    """The summary's resolved, external, origin and ignored add up to the cell's
    references; a parent in the same document traces like any other."""
    project, doc = seed_project()
    make_requirement(doc, "A-1")
    make_requirement(doc, "A-2", parent_refs="A-1 A-2 X-9 Created see")
    counts = importer.rebuild_links(db, project)
    assert (counts.resolved, counts.deeper, counts.external, counts.origin, counts.ignored) == (2, 0, 1, 1, 1)


# ------------------------------------- 4b-4 one deleted-marker rule (the core's)

def test_a_deleted_title_marks_the_requirement_deleted():
    assert importer.is_marked_deleted({"Title": " [DELETED]"})
    assert importer.is_marked_deleted({"Title": "Deleted"})
    assert not importer.is_marked_deleted({"Title": "Undeleted items", "Remarks": "deleted"})


# --------------- 4b-5 a control character in Compliance is kept and listed

@pytest.mark.rm
def test_a_control_character_in_compliance_is_kept_and_listed(db, tmp_path):
    """A line break or control character inside a verdict reaches the database
    as written, so Resolve can show it; edge whitespace is trimmed silently
    ("C\n" is C). The core keeps verdicts so; rm_bridge.source_text_kept keeps
    every other column as written."""
    from rm_gui.services.tracing import special_char_values

    project, doc = _project_doc(db)
    src = tmp_path / "ctl.csv"
    src.write_text(
        'RequirementID;ParentID;Compliance\nK-1;;C\x07NC\nK-2;;"C\n"\nK-3;;"C\nC"\n', encoding="utf-8"
    )
    stored = importer.save_upload(project, "ctl.csv", src.read_bytes())
    importer.run_import(db, project, doc, stored)
    kept = {r.req_key: r.compliance for r in db.query(Requirement)}
    assert kept == {"K-1": "C\x07NC", "K-2": "C", "K-3": "C\nC"}
    assert sorted(v.raw for v in special_char_values(db, project)) == ["C\x07NC", "C\nC"]


# ----------------------------- 4b item 2: columns that map to the same field

COLLIDING_CSV = (
    "ID;Object Identifier;Compliance Status;Compliance;Parent ID;Source;Text\n"
    "C-1;OBJ-1;C;NC;P-1;doc A;The first.\n"
)


@pytest.fixture
def colliding(db, tmp_path):
    project, doc = _project_doc(db, code="COL")
    stored = importer.save_upload(project, "col.csv", COLLIDING_CSV.encode())
    db.commit()
    return project, doc, stored


def test_colliding_columns_need_a_choice_with_a_default(colliding):
    inspection = importer.inspect_file(colliding[2])
    assert inspection.collisions == [
        ("Compliance", ["compliance status", "compliance"]),
        ("ParentID", ["parent id", "source"]),
        ("RequirementID", ["id", "object identifier"]),
    ]
    for _, sources in inspection.collisions:
        assert all(src in inspection.unmapped and src not in inspection.auto_mapping for src in sources)
    # the column named after the field keeps it (compliance, parent id); with
    # none so named, the first in file order does (id)
    assert inspection.defaults == {
        "compliance status": "skip", "compliance": "Compliance", "parent id": "ParentID",
        "source": "skip", "id": "RequirementID", "object identifier": "skip",
    }


def test_the_mapping_form_preselects_the_default_and_the_import_runs(client, db, colliding, import_through_review):
    project, doc, stored = colliding
    html = client.post(f"/projects/{project.slug}/import/inspect",
                       data={"stored_path": str(stored)}).text
    assert '<option value="RequirementID" selected>' in html
    # the user moves Object Identifier to Notes instead of skipping it
    choices = {"id": "RequirementID", "object identifier": "Notes", "compliance status": "skip",
               "compliance": "Compliance", "parent id": "ParentID", "source": "skip"}
    response = import_through_review(project, {
        "stored_path": str(stored), "doc_mode": str(doc.id),
        "src_cols": list(choices), "target_cols": list(choices.values()),
    })
    assert response.status_code == 200
    req = db.query(Requirement).filter_by(req_key="C-1").one()
    assert (req.notes, req.compliance, req.parent_refs) == ("OBJ-1", "NC", "P-1")


@pytest.mark.rm
def test_an_unresolved_collision_is_refused_without_a_cli_prompt(client, db, colliding):
    project, doc, stored = colliding
    response = client.post(f"/projects/{project.slug}/import/run", data={
        "stored_path": str(stored), "doc_mode": str(doc.id),
        "src_cols": ["id", "object identifier"], "target_cols": ["RequirementID", "RequirementID"],
    }, follow_redirects=False)
    assert response.status_code == 303
    location = response.headers["location"]
    assert "RequirementID" in location and "Enter" not in location and "skip" in location
    assert db.query(Requirement).count() == 0


# ------------------------------- 4b item 8: links from before the slug fix

def test_the_pre_sanitisation_slug_still_opens_the_project(client, db):
    client.post("/projects", data={"code": "X", "name": "a b"})
    project = db.query(Project).one()
    assert project.slug == "X_a-b"
    assert client.get("/projects/X_a b").status_code == 200
    assert client.get("/projects/X_a c").status_code == 404


# ------------------- 4b item 8: an update that would delete most of a document
# (Task 9: the warning is on the review page every update goes through)

@pytest.mark.rm
def test_an_update_deleting_most_requirements_asks_first(client, db, tmp_path, review_form):
    project, doc = _project_doc(db, code="MASS")
    stored = importer.save_upload(project, "mini.csv", (FIXTURES / "mini.csv").read_bytes())
    importer.run_import(db, project, doc, stored)
    db.commit()
    partial = tmp_path / "partial.csv"
    # mini.csv's first row only: the same columns, so the deletions are the only change
    partial.write_text("\n".join((FIXTURES / "mini.csv").read_text(encoding="utf-8").splitlines()[:2]) + "\n",
                       encoding="utf-8")
    form = {"stored_path": str(importer.save_upload(project, "partial.csv", partial.read_bytes())),
            "doc_mode": str(doc.id)}

    asked = client.post(f"/projects/{project.slug}/import/run", data=form)
    assert asked.status_code == 200
    assert "mark 3 of 4 requirements deleted" in asked.text and 'name="reviewed" value="1"' in asked.text
    db.expire_all()
    assert db.query(Requirement).filter_by(document_id=doc.id, status="active").count() == 4

    # the three are lost (mentioned nowhere in the file): each is decided
    lost = [(key, "Status", "delete") for key in re.findall(r'<div class="card-header mono">([^<]+)</div>', asked.text)]
    assert len(lost) == 3
    done = client.post(f"/projects/{project.slug}/import/run", data=review_form(asked.text, lost))
    assert done.status_code == 200
    db.expire_all()
    assert db.query(Requirement).filter_by(document_id=doc.id, status="active").count() == 1


# ------------------------------------------- Task 5: import guards and costs

@pytest.mark.rm
def test_the_id_change_tick_alone_does_not_confirm_a_mass_deletion(client, db, tmp_path):
    """The re-map form's acknowledgement accepts replacing every requirement
    when the RequirementID mapping changes; sent with the mapping unchanged
    (a stale tick, a scripted post) it must not skip the deletion question."""
    project, doc = _project_doc(db, code="ACK")
    importer.run_import(db, project, doc, importer.save_upload(project, "mini.csv", (FIXTURES / "mini.csv").read_bytes()))
    db.commit()
    partial = tmp_path / "partial.csv"
    partial.write_text("RequirementID;ParentID;Title\nM-001;Created;First\n", encoding="utf-8")
    asked = client.post(f"/projects/{project.slug}/import/run", data={
        "stored_path": str(importer.save_upload(project, "partial.csv", partial.read_bytes())),
        "doc_mode": str(doc.id), "orig_id_source": "requirementid", "orig_id_template": "",
        "id_change_ack": "1", "src_cols": ["requirementid"], "target_cols": ["RequirementID"],
    })
    assert asked.status_code == 200 and "3 of 4" in asked.text
    db.expire_all()
    assert db.query(Requirement).filter_by(document_id=doc.id, status="active").count() == 4


@pytest.mark.rm
def test_a_remap_onto_colliding_columns_is_refused_and_changes_nothing(client, db, colliding,
                                                                       import_through_review):
    project, doc, stored = colliding
    choices = {"id": "RequirementID", "object identifier": "skip", "compliance status": "skip",
               "compliance": "Compliance", "parent id": "ParentID", "source": "skip"}
    import_through_review(project, {
        "stored_path": str(stored), "doc_mode": str(doc.id),
        "src_cols": list(choices), "target_cols": list(choices.values()),
    })
    db.expire_all()
    saved = db.get(Document, doc.id).column_mappings
    assert client.get(f"/projects/{project.slug}/documents/{doc.id}/remap").status_code == 200

    remapped = {**choices, "compliance status": "Compliance"}  # two columns onto Compliance
    response = client.post(f"/projects/{project.slug}/import/run", data={
        "stored_path": str(stored), "doc_mode": str(doc.id),
        "orig_id_source": "id", "orig_id_template": "",
        "src_cols": list(remapped), "target_cols": list(remapped.values()),
    }, follow_redirects=False)
    assert response.status_code == 303
    assert "status, compliance all map to Compliance" in unquote(response.headers["location"])
    db.expire_all()
    assert db.get(Document, doc.id).column_mappings == saved
    assert db.query(Requirement).filter_by(req_key="C-1").one().compliance == "NC"


def test_an_interactive_prompt_never_reaches_the_page(client, db, monkeypatch):
    """The library's terminal prompt means nothing in the browser and may quote
    the file's own column names: the message says what to check instead."""
    from rm_gui.rm_bridge import InteractiveInputRequired

    project, doc = _project_doc(db, code="ASK")
    stored = importer.save_upload(project, "mini.csv", (FIXTURES / "mini.csv").read_bytes())
    db.commit()

    def prompt(*args, **kwargs):
        raise InteractiveInputRequired("Enter column number for 'SECRET-PROMPT-TEXT': ")

    monkeypatch.setattr(importer, "plan_import", prompt)
    response = client.post(f"/projects/{project.slug}/import/run",
                           data={"stored_path": str(stored), "doc_mode": str(doc.id)}, follow_redirects=False)
    assert response.status_code == 303
    location = unquote(response.headers["location"])
    assert "column mapping" in location and "SECRET-PROMPT-TEXT" not in location and "Enter" not in location


def test_a_created_requirement_is_written_and_recorded_like_an_edit(client, db):
    from rm_gui.models import ChangeRecord

    project, doc = _project_doc(db, code="NEW")
    db.commit()
    response = client.post(f"/projects/{project.slug}/requirements/new", follow_redirects=False, data={
        "req_key": "N-1", "document_id": str(doc.id), "definition": "  The thing shall work.  ",
        "compliance": "C", "applicability": "N"})
    assert response.status_code == 303 and "err=" not in response.headers["location"]
    req = db.query(Requirement).filter_by(project_id=project.id, req_key="N-1").one()
    assert (req.definition, req.applicability, req.compliance) == ("The thing shall work.", "N", "-")
    records = {(c.field, c.old_value, c.new_value, c.source)
               for c in db.query(ChangeRecord).filter_by(requirement_id=req.id)}
    assert ("Definition", "", "The thing shall work.", "manual") in records
    assert ("Compliance", "C", "-", "manual") in records


@pytest.mark.rm
def test_a_multi_sheet_workbook_without_a_sheet_raises_instead_of_looping(db, tmp_path):
    """RM's sheet prompt becomes InteractiveInputRequired in the import; the
    prompt used to swallow it and ask again, so the request never returned."""
    import pandas as pd
    from rm_gui.rm_bridge import InteractiveInputRequired

    project, doc = _project_doc(db, code="TWO")
    book = tmp_path / "two.xlsx"
    with pd.ExcelWriter(book) as writer:
        for sheet in ("One", "Two"):
            pd.DataFrame({"RequirementID": ["A"]}).to_excel(writer, sheet_name=sheet, index=False)
    stored = importer.save_upload(project, "two.xlsx", book.read_bytes())
    with pytest.raises(InteractiveInputRequired):
        importer.run_import(db, project, doc, stored)


@pytest.mark.rm
def test_an_import_parses_the_csv_once(db, monkeypatch):
    """inspect_file only needs the header; the processor reads the rows."""
    import pandas as pd

    project, doc = _project_doc(db, code="ONE")
    stored = importer.save_upload(project, "mini.csv", (FIXTURES / "mini.csv").read_bytes())
    whole_reads, read_csv = [], pd.read_csv

    def counting(*args, **kwargs):
        if kwargs.get("nrows") is None:
            whole_reads.append(args[0])
        return read_csv(*args, **kwargs)

    monkeypatch.setattr(pd, "read_csv", counting)
    importer.run_import(db, project, doc, stored)
    assert len(whole_reads) == 1
    assert db.query(Requirement).filter_by(document_id=doc.id).count() == 4


def test_every_label_of_the_course_forms_names_its_field(client, db):
    """Project, import, new-document and settings forms: a click on a label
    focuses its field, and a screen reader names the field."""
    import re

    project, doc = _project_doc(db)
    db.commit()
    for url in ("/", f"/projects/{project.slug}/import", f"/projects/{project.slug}",
                f"/projects/{project.slug}/documents/{doc.id}/settings"):
        html = client.get(url).text
        labels = re.findall(r"<label\b[^>]*>", html)
        assert labels, url
        for label in labels:
            target = re.search(r'for="([^"]+)"', label)
            assert target and f'id="{target.group(1)}"' in html, (url, label)


# ------------------------------------------------- header row and preview

def _titled_workbook(tmp_path):
    """A specification sheet as ESA writes them: a title block above the
    header, and a cover sheet first."""
    import pandas as pd

    path = tmp_path / "spec.xlsx"
    with pd.ExcelWriter(path) as writer:
        pd.DataFrame([["Cover page"]]).to_excel(writer, sheet_name="Cover", header=False, index=False)
        pd.DataFrame([["ASW REQUIREMENTS", "", ""], ["PARENT", "ID", "DESCRIPTION"],
                      ["H-1", "ASW-1", "First."], ["H-1", "ASW-2", "Second."]]).to_excel(
            writer, sheet_name="ASW", header=False, index=False)
    return path


@pytest.mark.rm
def test_a_header_row_is_chosen_stored_and_kept_for_the_next_issue(client, db, tmp_path):
    """The header row is part of the recipe: the import reads from it, the
    document keeps it, and the next issue of the workbook opens on the same
    sheet and row instead of the first ones."""
    project, _ = _project_doc(db)
    db.commit()
    stored = importer.save_upload(project, "spec.xlsx", _titled_workbook(tmp_path).read_bytes())
    page = client.post(f"/projects/{project.slug}/import/inspect",
                       data={"stored_path": str(stored), "sheet_name": "ASW", "header_row": "2"}).text
    parent = re.search(r'name="src_cols" value="parent">\s*<select.*?</select>', page, re.S).group()
    assert "Suggested by the column names" in page and '<option value="ParentID" selected>' in parent
    client.post(f"/projects/{project.slug}/import/run",
                data={"stored_path": str(stored), "sheet_name": "ASW", "header_row": "2", "label": "ASW"})
    doc = db.query(Document).filter_by(project_id=project.id, label="ASW").one()
    assert (doc.sheet_name, doc.header_row) == ("ASW", 2)
    assert sorted(r.req_key for r in doc.requirements) == ["ASW-1", "ASW-2"]

    again = importer.save_upload(project, "spec.xlsx", _titled_workbook(tmp_path).read_bytes())
    page = client.post(f"/projects/{project.slug}/import/inspect",
                       data={"stored_path": str(again), "doc_mode": str(doc.id)}).text
    assert 'name="header_row"\n                     value="2"' in page
    assert '<option value="ASW" selected>' in page


@pytest.mark.rm
def test_a_re_map_posts_the_sheet_and_row_it_was_analyzed_with(client, db, tmp_path):
    """The re-map's sheet picker belongs to its own re-analyze form, so its run
    posted no sheet at all: the engine fell back to a cached sheet and the
    document forgot its own."""
    project, _ = _project_doc(db)
    db.commit()
    stored = importer.save_upload(project, "spec.xlsx", _titled_workbook(tmp_path).read_bytes())
    client.post(f"/projects/{project.slug}/import/run",
                data={"stored_path": str(stored), "sheet_name": "ASW", "header_row": "2", "label": "ASW"})
    doc = db.query(Document).filter_by(project_id=project.id, label="ASW").one()
    page = client.get(f"/projects/{project.slug}/documents/{doc.id}/remap").text
    assert '<input type="hidden" name="sheet_name" value="ASW">' in page
    assert '<input type="hidden" name="header_row" value="2">' in page
    # the reference fill writes below the title block, which it keeps
    from openpyxl import load_workbook
    import io

    content = client.get(f"/projects/{project.slug}/documents/{doc.id}/refreshed-source?column=parent").content
    rows = [[c.value for c in row] for row in load_workbook(io.BytesIO(content))["ASW"].iter_rows()]
    assert rows[:2] == [["ASW REQUIREMENTS", None, None], ["PARENT", "ID", "DESCRIPTION"]]
    assert [row[1] for row in rows[2:]] == ["ASW-1", "ASW-2"]


@pytest.mark.rm
def test_the_preview_shows_what_the_settings_read(client, db, tmp_path):
    """The mapping page previews the import with the settings on it: the
    right header row gives requirements, a wrong one says why it gives none,
    and an ID template shows the IDs it builds."""
    project, _ = _project_doc(db)
    db.commit()
    stored = importer.save_upload(project, "spec.xlsx", _titled_workbook(tmp_path).read_bytes())
    url = f"/projects/{project.slug}/import/preview"
    good = client.post(url, data={"stored_path": str(stored), "sheet_name": "ASW", "header_row": "2"}).text
    assert "<strong>2</strong> requirement(s)" in good and "ASW-1" in good and "Second." in good
    assert ">ParentID</th>" in good and ">Title</th>" not in good  # only the fields the file fills

    # header row 1, as the page maps it: the title block's columns, skipped
    wrong = client.post(url, data={"stored_path": str(stored), "sheet_name": "ASW", "header_row": "1",
                                   "src_cols": ["asw requirements", "unnamed: 1", "unnamed: 2"],
                                   "target_cols": ["skip"] * 3}).text
    assert "No row yields a RequirementID" in wrong
    # the row changed on the page but not yet re-analyzed: its columns have no target there
    stale = client.post(url, data={"stored_path": str(stored), "sheet_name": "ASW", "header_row": "1"}).text
    assert "Re-analyze" in stale

    # a template replaces the ID column RM maps by itself, and may use it
    templated = client.post(url, data={"stored_path": str(stored), "sheet_name": "ASW", "header_row": "2",
                                       "id_template": "X-{ID}"}).text
    assert "X-ASW-1" in templated and ">ASW-1<" not in templated

    clash = client.post(url, data={"stored_path": str(stored), "sheet_name": "ASW", "header_row": "2",
                                   "src_cols": ["description"], "target_cols": ["ParentID"]}).text
    assert "all map to ParentID" in clash
    # a preview writes nothing
    assert not db.query(Document).filter_by(project_id=project.id).filter(Document.label != "D").count()


@pytest.mark.rm
def test_a_suggested_target_can_be_changed_on_the_first_import(client, db, tmp_path):
    """A column RM recognises by its name is a suggestion: the first import
    takes another field for it, or skip, as the page posts them."""
    project, _ = _project_doc(db)
    db.commit()
    stored = importer.save_upload(project, "spec.xlsx", _titled_workbook(tmp_path).read_bytes())
    client.post(f"/projects/{project.slug}/import/run", data={
        "stored_path": str(stored), "sheet_name": "ASW", "header_row": "2", "label": "ASW",
        "src_cols": ["parent", "id", "description"], "target_cols": ["skip", "RequirementID", "Notes"]})
    doc = db.query(Document).filter_by(project_id=project.id, label="ASW").one()
    first = next(r for r in doc.requirements if r.req_key == "ASW-1")
    assert (first.notes, first.definition, first.parent_refs) == ("First.", "", "")
    assert doc.mapping_dict() == {"parent": "skip", "id": "RequirementID", "description": "Notes"}


@pytest.mark.parametrize("name, label, revision", [
    ("DEMO-INST-RS-001_I2R2-Instrument_Requirements_Specification.xlsx", "DEMO-INST-RS-001", "2.2"),
    ("DEMO_GRD_I1R1.xlsx", "DEMO_GRD", "1.1"),
    ("DEMO-INST-RS-001_i2.0_Instrument_Requirements_Specification.xlsx", "DEMO-INST-RS-001", "2.0"),
    ("SW Spec Iss 8.0.pdf", "SW Spec", "8.0"),
])
def test_an_issue_and_revision_tag_names_the_revision(name, label, revision):
    from rm_gui.routers.documents import guess_target

    row = guess_target(name, [])
    assert (row["label"], row["revision"]) == (label, revision)

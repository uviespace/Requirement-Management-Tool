"""The handful of behaviours only a real browser can judge.

Everything here depends on layout, CSS or JavaScript — things no amount of
server-side assertion can reach. Three of this session's bugs lived exactly
here and were invisible to reading the code:

  * a selector that matched the toggle button instead of the row it named
  * a script addressing table cells by position after the columns moved
  * <input> silently deleting line breaks

They are marked `browser` and excluded from the default run: each costs a
browser launch, so the fast suite stays fast and this layer is something you
invoke deliberately (see docs/testing.md).

A dedicated server is started on an unused port against the throwaway database
from conftest, so these never touch a running dev server or real project data.
"""
import socket
import threading
import time

import pytest
import uvicorn

from rm_gui.main import app

pytestmark = pytest.mark.browser


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    """The app on a real port, in a background thread.

    Playwright drives a real browser, which needs a real HTTP server —
    TestClient's in-process transport is not reachable from Chromium.
    """
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module")
def page():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.js_errors = errors
        yield page
        browser.close()


@pytest.fixture
def table(page, server, db, seed_project, make_requirement, make_link):
    """A document with enough rows to drag, hide and expand things in."""
    project, doc = seed_project(code="B", label="Browser")
    parent = make_requirement(
        doc, "B-1", title="Parent", definition="A definition long enough to wrap.",
        compliance="C", applicability="Y",
    )
    for n in range(2, 8):
        child = make_requirement(
            doc, f"B-{n}", title=f"Child {n}", definition="Child definition.",
            compliance="PC", applicability="Y",
        )
        make_link(parent, child)
    db.commit()
    page.goto(f"{server}/projects/{project.slug}/documents/{doc.id}/requirements",
              wait_until="networkidle")
    page.evaluate("localStorage.clear()")
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(300)
    page.js_errors.clear()
    return {"project": project, "doc": doc, "parent": parent}


def _widths(page):
    return page.evaluate(
        "Object.fromEntries([...document.querySelectorAll('thead th[data-col]')]"
        ".filter(th => getComputedStyle(th).display !== 'none')"
        ".map(th => [th.dataset.col, Math.round(th.getBoundingClientRect().width)]))"
    )


# --------------------------------------------------------------- layout

def test_resizing_a_column_leaves_the_others_alone(page, table):
    """The headline requirement, and the one that cannot be checked any other
    way: it is a property of the CSS table layout algorithm, not of any code.

    Under the original `table-layout: auto` the table was pinned to its
    container, so every pixel added to one column was taken from the others.
    """
    before = _widths(page)
    handle = page.locator("thead th[data-col='definition'] .col-resize-handle")
    box = handle.bounding_box()
    page.mouse.move(box["x"] + 3, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + 253, box["y"] + box["height"] / 2, steps=10)
    page.mouse.up()
    page.wait_for_timeout(200)
    after = _widths(page)

    assert after["definition"] - before["definition"] > 200
    moved = {k for k in before if k != "definition" and abs(after[k] - before[k]) > 1}
    assert moved == set()


def test_hiding_columns_does_not_break_the_resize_isolation(page, table):
    """The subtle half of the same problem.

    With columns hidden the table no longer fills its container, and a table
    stretched to its container has the fixed layout redistribute that slack
    across the real columns — reintroducing the bug precisely when you have
    tidied the view down to the columns you care about. A trailing spacer column
    absorbs it instead. Measured with slack present, because with the default
    column set there is almost none.
    """
    page.click("button.dropdown-toggle:has-text('Columns')")
    for key in ("title", "notes", "compliance_notes", "subsys_applicability"):
        page.uncheck(f"#colcheck-{key}")
    page.wait_for_timeout(200)
    before = _widths(page)
    page.evaluate(
        "(() => {const th = document.querySelector(\"thead th[data-col='definition']\");"
        " th.style.width = (parseFloat(getComputedStyle(th).width) + 200) + 'px';})()"
    )
    page.wait_for_timeout(200)
    after = _widths(page)
    moved = {k for k in before if k != "definition" and abs(after[k] - before[k]) > 1}
    assert moved == set()


def test_hidden_columns_leave_header_and_body_aligned(page, table):
    """Hiding is a class toggle applied to header and body cells separately;
    if the two ever disagree, every value in the row shifts one heading over."""
    page.click("button.dropdown-toggle:has-text('Columns')")
    page.uncheck("#colcheck-definition")
    page.wait_for_timeout(200)
    headers = page.evaluate("document.querySelectorAll('thead th:not(.hide-me)').length")
    per_row = page.evaluate(
        "(() => {const rows = [...document.querySelectorAll('tbody.req-group tr:not(.link-row)')];"
        " return [...new Set(rows.map(r => r.querySelectorAll('td:not(.hide-me)').length))];})()"
    )
    assert per_row == [headers]


def test_the_id_column_stays_put_when_scrolling_sideways(page, table):
    """The table is deliberately wider than the viewport once resized, and a
    Compliance value is meaningless without the requirement it belongs to.

    The overflow has to be created first: with the default column set the table
    fits, nothing scrolls, and the assertion would pass or fail on where the
    column happens to sit rather than on whether it is sticky.
    """
    page.evaluate(
        "(() => {const th = document.querySelector(\"thead th[data-col='definition']\");"
        " th.style.width = '900px';})()"
    )
    page.evaluate("document.querySelector('.table-responsive').scrollLeft = 400")
    page.wait_for_timeout(200)
    assert page.evaluate("document.querySelector('.table-responsive').scrollLeft") > 0

    offset = page.evaluate(
        "document.querySelector('tbody td.c-req_key').getBoundingClientRect().left"
        " - document.querySelector('.table-responsive').getBoundingClientRect().left"
    )
    assert abs(offset) < 2


# ------------------------------------------------------- Direct Links

def test_expanding_a_link_fetches_the_row(page, table):
    """Rows are not pre-rendered hidden — on the largest real document, that was 2730 rows and
    29% of a 5.4 MB page, nearly all never opened.

    This also pins the bug where the lookup for "already expanded?" matched the
    toggle button (both carried data-row), so the first click silently took the
    collapse branch and no row ever appeared.
    """
    assert page.evaluate("document.querySelectorAll('tr.link-row').length") == 0
    page.locator("tbody .link-toggle").first.click()
    page.wait_for_selector("tr.link-row", timeout=8000)
    assert page.evaluate("document.querySelectorAll('tr.link-row').length") == 1


def test_expanding_twice_collapses_rather_than_refetching(page, table):
    button = page.locator("tbody .link-toggle").first
    button.click()
    page.wait_for_selector("tr.link-row", timeout=8000)
    button.click()
    page.wait_for_timeout(200)
    assert page.evaluate("document.querySelectorAll('tr.link-row:not(.d-none)').length") == 0


# ---------------------------------------------------------- editing

def test_clicking_a_definition_opens_it_for_editing(page, table):
    """Opening the full text and editing it are one state, so the clamped cell
    has to become a textarea holding exactly what was stored."""
    cell = page.locator("td.c-definition .cell-editable").first
    original = cell.inner_text().strip()
    cell.click()
    page.wait_for_timeout(200)
    assert page.locator("td.c-definition textarea").first.input_value().strip() == original


def test_saving_a_row_does_not_reload_the_page(page, table):
    """The whole reason the save is a background fetch: a plain form post
    rebuilds a page that is megabytes on a real document."""
    page.evaluate("window.__stillHere = true")
    cell = page.locator("td.c-definition .cell-editable").first
    cell.click()
    page.wait_for_timeout(200)
    page.locator("td.c-definition textarea").first.fill("Edited in the browser.")
    row = page.locator("tbody.req-group tr:not(.link-row)").filter(
        has=page.locator("td.c-definition textarea")
    ).first
    row.locator("button:has-text('Save')").click()
    page.wait_for_timeout(900)
    assert page.evaluate("window.__stillHere") is True
    assert "Edited in the browser." in page.locator(
        "td.c-definition .cell-editable"
    ).first.inner_text()


def test_typing_N_echoes_the_compliance_rule(page, table):
    """The rule is enforced on the server; the echo exists so you see it happen
    rather than discovering it after a save."""
    row = page.locator("tbody.req-group tr:not(.link-row)").first
    row.locator("input[name='applicability']").fill("N")
    page.wait_for_timeout(200)
    assert row.locator("input[name='compliance']").input_value() == "-"


def test_no_javascript_errors_anywhere(page, table):
    """A blanket check. JS fails silently in a way Python does not — a broken
    handler leaves the page looking fine and simply not working."""
    page.locator("tbody .link-toggle").first.click()
    page.wait_for_timeout(600)
    page.locator("td.c-definition .cell-editable").first.click()
    page.wait_for_timeout(200)
    assert [e for e in page.js_errors if "favicon" not in e.lower()] == []


# ------------------------------------------------ review fixes (2.1, 2.4, 2.11)

def _edit_first_definition(page, text):
    page.locator("td.c-definition .cell-editable").first.click()
    page.wait_for_timeout(200)
    page.locator("td.c-definition textarea").first.fill(text)
    return page.locator("tbody.req-group tr:not(.link-row)").filter(
        has=page.locator("td.c-definition textarea")
    ).first


def test_a_row_saves_twice_in_a_row(page, table):
    """Each save hands the page the new version, so the next one is not stale."""
    for text in ("First edit.", "Second edit."):
        _edit_first_definition(page, text).locator("button:has-text('Save')").click()
        page.wait_for_timeout(900)
    assert "Second edit." in page.locator("td.c-definition .cell-editable").first.inner_text()


def test_a_stale_row_save_is_refused_and_keeps_the_edit(page, table, db):
    """Saved elsewhere since the page loaded: the server answers 409, the page
    says so and keeps what was typed instead of overwriting the newer values."""
    table["parent"].version += 1
    db.commit()
    messages = []
    page.once("dialog", lambda d: (messages.append(d.message), d.accept()))
    _edit_first_definition(page, "Typed on a stale page.").locator("button:has-text('Save')").click()
    page.wait_for_timeout(900)
    assert messages and "saved elsewhere" in messages[0]
    assert page.locator("td.c-definition textarea").first.input_value() == "Typed on a stale page."


def test_dismissing_the_delete_question_keeps_the_document(page, server, db, seed_project):
    """A quote in the label used to end the inline confirm('...') string, so the
    question was never asked and the document deleted."""
    project, doc = seed_project(code="DEL", label="it's here")
    db.commit()
    page.goto(f"{server}/projects/{project.slug}", wait_until="networkidle")
    asked = []
    page.once("dialog", lambda d: (asked.append(d.message), d.dismiss()))
    page.locator("form[action$='/delete'] button:has-text('Delete')").first.click()
    page.wait_for_timeout(500)
    assert asked == ["Delete document it's here and all its requirements?"]
    db.expire_all()
    assert db.get(type(doc), doc.id) is not None


def test_updating_a_document_prefills_its_id_template(page, server, db, seed_project):
    project, doc = seed_project(code="TPL", label="templated")
    doc.id_template = "R-{Cat}-{N}"
    db.commit()
    page.goto(f"{server}/projects/{project.slug}/import", wait_until="networkidle")
    page.select_option("select[name=doc_mode]", str(doc.id))
    assert page.input_value("input[name=id_template]") == "R-{Cat}-{N}"


def test_choosing_a_document_keeps_a_typed_id_template(page, server, db, seed_project):
    """The selector only prefills: a template the user typed is never overwritten."""
    from rm_gui.models import Document

    project, doc = seed_project(code="TP2", label="templated")
    doc.id_template = "R-{Cat}-{N}"
    other = Document(project_id=project.id, label="other", hierarchy_level=1, id_template="O-{N}")
    db.add(other)
    db.commit()
    page.goto(f"{server}/projects/{project.slug}/import", wait_until="networkidle")
    page.select_option("select[name=doc_mode]", str(doc.id))
    page.select_option("select[name=doc_mode]", str(other.id))
    assert page.input_value("input[name=id_template]") == "O-{N}"  # a prefill follows the choice
    page.fill("input[name=id_template]", "MY-{N}")
    page.select_option("select[name=doc_mode]", str(doc.id))
    assert page.input_value("input[name=id_template]") == "MY-{N}"


def test_apply_waits_until_every_conflict_is_decided(page, server, db, tmp_path):
    """The review page before an update (Task 9): no conflict has a default,
    so Apply stays disabled until each one has a choice."""
    from rm_gui.models import Document, Project, Requirement
    from rm_gui.services import importer
    from rm_gui.services.changes import write_fields

    project = Project(code="REV", name="Review")
    db.add(project)
    db.flush()
    doc = Document(project_id=project.id, label="D", hierarchy_level=0)
    db.add(doc)
    db.flush()
    importer.run_import(db, project, doc, importer.save_upload(project, "d.csv", b"RequirementID;Title\nR-1;one\nR-2;two\n"))
    for req in db.query(Requirement).filter_by(document_id=doc.id):
        write_fields(db, req, {"Title": req.title + " by hand"}, source="manual")
    db.commit()
    update = tmp_path / "d.csv"
    update.write_text("RequirementID;Title\nR-1;ONE\nR-2;TWO\nR-3;three\n", encoding="utf-8")

    page.goto(f"{server}/projects/{project.slug}/import", wait_until="networkidle")
    page.set_input_files("#import-file", str(update))
    page.select_option("select[name=doc_mode]", str(doc.id))
    page.click("button:has-text('Analyze file')")
    page.wait_for_load_state("networkidle")
    page.click("button:has-text('Run import')")
    page.wait_for_load_state("networkidle")

    apply = page.locator("button[data-apply]")
    conflicts = page.locator("tr[data-conflict]")
    assert conflicts.count() == 2 and apply.is_disabled()
    conflicts.nth(0).locator("input[value=keep]").check()
    assert apply.is_disabled()
    conflicts.nth(1).locator("input[value=take]").check()
    assert apply.is_enabled()

    page.click("button[data-tick-all='0']")
    assert page.locator("input[name=take]:checked").count() == 0
    page.click("button[data-tick-all='1']")
    assert page.locator("input[name=take]:checked").count() == 1
    apply.click()
    page.wait_for_load_state("networkidle")
    assert "Imported into document" in page.content()
    db.expire_all()
    titles = {r.req_key: r.title for r in db.query(Requirement).filter_by(project_id=project.id)}
    assert titles == {"R-1": "one by hand", "R-2": "TWO", "R-3": "three"}


# ------------------------------------------------ import: header row and live preview

def test_the_mapping_page_previews_the_settings_live(page, server, db, seed_project, tmp_path):
    """The preview answers the settings as they stand: a title block read as
    the header yields no ID, the header row re-analyzed yields the rows, and a
    mapping changed on the page shows at once."""
    import pandas as pd

    project, _ = seed_project(code="PRV", label="other")
    db.commit()
    book = tmp_path / "titled.xlsx"
    pd.DataFrame([["ASW REQUIREMENTS", "", ""], ["PARENT", "ID", "DESCRIPTION"],
                  ["H-1", "ASW-1", "First."]]).to_excel(book, header=False, index=False)
    page.goto(f"{server}/projects/{project.slug}/import", wait_until="networkidle")
    page.js_errors.clear()
    page.set_input_files("#import-file", str(book))
    page.locator("form[action$='/import/inspect'] button[type=submit], form[action$='/import/inspect'] button").last.click()
    preview = page.locator("#import-preview")
    preview.locator("text=No row yields a RequirementID").wait_for(timeout=8000)

    page.fill("#mapping-header-row", "2")
    page.click("button:has-text('Re-analyze')")
    preview.locator("td:has-text('ASW-1')").wait_for(timeout=8000)
    assert preview.locator("th:has-text('Definition')").count() == 1

    # a suggested target is a choice like any other
    page.select_option("select[aria-label='Target of description']", "Notes")
    preview.locator("th:has-text('Notes')").wait_for(timeout=8000)
    assert preview.locator("th:has-text('Definition')").count() == 0

    page.fill("#mapping-id-template", "X-{ID}")
    preview.locator("td:has-text('X-ASW-1')").wait_for(timeout=8000)
    assert [e for e in page.js_errors if "favicon" not in e.lower()] == []

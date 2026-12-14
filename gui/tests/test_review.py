"""Task 9: every update of an existing document is reviewed before anything is
written (the owner: "All updates that contradict or are merge conflicts shall
be highlighted and resolved by the user").

The plan says what an update would do; nothing is written until it is applied
with a decision for every conflict. Who owns a field is read from the change
log: the latest record of a field decides (import or none: the file; manual or
review: the user). A ``review`` record is a decision kept over the file's
value; its note holds the rejected value, so the same value later is kept
silently and a different one is a conflict again.
"""
import pytest

from rm_sprint.models import ChangeRecord, Document, Project, Requirement
from rm_sprint.services import importer
from rm_sprint.services.changes import record_change, write_fields
from rm_sprint.services.tracing import lost_requirements

pytestmark = pytest.mark.rm

BASE = "RequirementID;Title;Notes\nR-1;one;n1\nR-2;two;n2\nR-3;three;n3\nR-4;four;n4\n"


def _upload(project, text, name="doc.csv"):
    return importer.save_upload(project, name, text.encode())


def _project_doc(db, code="RV", label="D"):
    project = Project(code=code, name="Review")
    db.add(project)
    db.flush()
    doc = Document(project_id=project.id, label=label, hierarchy_level=0)
    db.add(doc)
    db.flush()
    return project, doc


@pytest.fixture
def base(db):
    """BASE imported into document D: four requirements, nobody touched them."""
    project, doc = _project_doc(db)
    importer.run_import(db, project, doc, _upload(project, BASE))
    db.commit()
    return project, doc


def _plan(db, project, doc, text, **kwargs):
    return importer.plan_import(db, project, doc, _upload(project, text), **kwargs)


def _kinds(items):
    return {(i.req_key, i.field, i.kind) for i in items}


def _req(db, key):
    req = db.query(Requirement).filter_by(req_key=key).one()
    db.refresh(req)
    return req


def _edit(db, key, **values):
    write_fields(db, _req(db, key), values, source="manual")
    db.commit()


def _written(db):
    """What a write would change: change records and requirement versions."""
    return (db.query(ChangeRecord).count(),
            sorted((r.req_key, r.version, r.status, r.document_id) for r in db.query(Requirement)))


# ── the plan writes nothing ──────────────────────────────────────────────────

def test_a_plan_writes_nothing(db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    before = _written(db)
    plan = _plan(db, project, doc, BASE.replace("two", "TWO").replace("R-4;four;n4\n", "R-5;five;n5\n"))
    assert plan.conflicts and plan.changes
    assert not (db.new or db.dirty or db.deleted)
    db.rollback()
    assert _written(db) == before


def test_an_unchanged_file_plans_nothing(db, base):
    project, doc = base
    plan = _plan(db, project, doc, BASE)
    assert (plan.conflicts, plan.changes, plan.kept) == ([], [], [])


# ── plain changes ────────────────────────────────────────────────────────────

def test_plain_changes_of_every_kind(db, base):
    project, doc = base
    importer.run_import(db, project, doc, _upload(project, BASE.replace("R-3;three;n3\n", "")),
                        decisions={("R-3", "Status"): "delete"})
    db.commit()  # R-3 deleted by an import
    assert _req(db, "R-3").status == "deleted"
    text = BASE.replace("two", "TWO").replace("R-4;four;n4\n", "R-5;five;replaces R-4\n")
    plan = _plan(db, project, doc, text)
    assert plan.conflicts == []
    assert _kinds(plan.changes) == {
        ("R-2", "Title", "field"),   # a file-owned field whose value changes
        ("R-5", "", "new"),          # a new requirement
        ("R-4", "Status", "delete"),  # an untouched requirement, absent from the file, mentioned in it
        ("R-3", "Status", "restore"),  # deleted by an import, back in the file
    }


def test_a_lost_requirement_is_asked_about_on_every_import(db, base):
    """Absent and mentioned nowhere: a conflict even untouched, and asked again
    after it was kept active — the document still has the error. It stays
    flagged, whatever was decided, until an issue of the document resolves it."""
    project, doc = base
    text = BASE.replace("R-4;four;n4\n", "")
    plan = _plan(db, project, doc, text)
    assert (_kinds(plan.conflicts), plan.lost) == ({("R-4", "Status", "lost")}, ["R-4"])
    summary = importer.apply_plan(db, project, plan, {("R-4", "Status"): "keep"})
    assert (_req(db, "R-4").status, _req(db, "R-4").lost, summary.lost) == ("active", True, ["R-4"])
    assert [r.req_key for r in lost_requirements(db, project)] == ["R-4"]
    plan = _plan(db, project, doc, text)
    assert _kinds(plan.conflicts) == {("R-4", "Status", "lost")}
    importer.apply_plan(db, project, plan, {("R-4", "Status"): "keep"})
    assert _req(db, "R-4").lost
    # an issue that says what became of it resolves it (the earlier "keep" is remembered)
    importer.apply_plan(db, project, _plan(db, project, doc, text + "R-5;five;R-4 withdrawn\n"))
    assert (_req(db, "R-4").status, _req(db, "R-4").lost, lost_requirements(db, project)) == ("active", False, [])


def test_applying_a_plan_takes_every_ticked_change(db, base):
    project, doc = base
    text = BASE.replace("two", "TWO").replace("R-4;four;n4\n", "R-5;five;replaces R-4\n")
    summary = importer.apply_plan(db, project, _plan(db, project, doc, text))
    assert (summary.created, summary.updated, summary.unchanged, summary.removed) == (1, 1, 2, 1)
    assert (_req(db, "R-2").title, _req(db, "R-4").status, _req(db, "R-5").title) == ("TWO", "deleted", "five")


def test_an_unticked_change_is_kept_and_remembered(db, base):
    project, doc = base
    plan = _plan(db, project, doc, BASE.replace("two", "TWO"))
    (item,) = plan.changes
    summary = importer.apply_plan(db, project, plan, unticked={item.token})
    assert _req(db, "R-2").title == "two"
    assert summary.unticked == [("R-2", "Title", "TWO")]
    record = db.query(ChangeRecord).filter_by(req_key="R-2", field="Title").one()
    assert (record.source, record.old_value, record.new_value, record.note) == ("review", "two", "two", "TWO")
    # the same file value again: kept silently
    again = _plan(db, project, doc, BASE.replace("two", "TWO"))
    assert (again.conflicts, again.changes, _kinds(again.kept)) == ([], [], {("R-2", "Title", "edited")})
    # a different one: the user owns the field now, so it is a conflict
    other = _plan(db, project, doc, BASE.replace("two", "2"))
    assert _kinds(other.conflicts) == {("R-2", "Title", "edited")}


def test_an_unticked_new_requirement_is_not_created_and_not_remembered(db, base):
    project, doc = base
    text = BASE + "R-5;five;n5\n"
    plan = _plan(db, project, doc, text)
    (item,) = plan.changes
    importer.apply_plan(db, project, plan, unticked={item.token})
    assert db.query(Requirement).filter_by(req_key="R-5").count() == 0
    assert _kinds(_plan(db, project, doc, text).changes) == {("R-5", "", "new")}


def test_a_stale_untick_does_not_reject_a_different_value(db, base):
    project, doc = base
    stale = _plan(db, project, doc, BASE.replace("two", "TWO")).changes[0].token
    importer.apply_plan(db, project, _plan(db, project, doc, BASE.replace("two", "2")), unticked={stale})
    assert _req(db, "R-2").title == "2"


def test_a_cleaned_or_ruled_value_shows_the_raw_value(db):
    project, doc = _project_doc(db, code="RAW")
    text = "RequirementID;Applicability;Compliance;SubSysApplicability\nR-1;Y;C;A\n"
    importer.run_import(db, project, doc, _upload(project, text))
    db.commit()
    plan = _plan(db, project, doc, 'RequirementID;Applicability;Compliance;SubSysApplicability\nR-1;N;C;"A\nB"\n')
    by_field = {i.field: i for i in plan.changes}
    assert (by_field["Compliance"].new, by_field["Compliance"].raw) == ("-", "C")
    assert (by_field["SubSysApplicability"].new, by_field["SubSysApplicability"].raw) == ("A B", "A\nB")
    assert by_field["Applicability"].raw == ""  # nothing cleaned: no raw value shown


# ── conflict 1: a hand edit against the file ────────────────────────────────

def test_a_hand_edit_the_file_changes_is_a_conflict(db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    plan = _plan(db, project, doc, BASE.replace("one", "ONE"))
    assert _kinds(plan.conflicts) == {("R-1", "Title", "edited")}
    assert (plan.conflicts[0].old, plan.conflicts[0].new) == ("by hand", "ONE")
    assert plan.changes == []


def test_a_hand_edit_the_file_agrees_with_is_no_conflict(db, base):
    project, doc = base
    _edit(db, "R-1", Title="ONE")
    plan = _plan(db, project, doc, BASE.replace("one", "ONE"))
    assert (plan.conflicts, plan.changes) == ([], [])


def test_a_conflict_without_a_decision_is_refused_and_writes_nothing(db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    before = _written(db)
    with pytest.raises(importer.ReviewRequired):
        importer.apply_plan(db, project, _plan(db, project, doc, BASE.replace("one", "ONE")))
    db.rollback()
    assert _written(db) == before


def test_keep_current_rejects_the_file_value_and_remembers_it(db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    text = BASE.replace("one", "ONE")
    summary = importer.apply_plan(db, project, _plan(db, project, doc, text), {("R-1", "Title"): "keep"})
    assert _req(db, "R-1").title == "by hand"
    assert summary.decided == [("R-1", "Title", "kept")]
    latest = db.query(ChangeRecord).filter_by(req_key="R-1", field="Title").order_by(ChangeRecord.id.desc()).first()
    assert (latest.source, latest.old_value, latest.new_value, latest.note) == ("review", "by hand", "by hand", "ONE")
    # the same file again: kept silently, under "kept by an earlier decision"
    again = _plan(db, project, doc, text)
    assert (again.conflicts, _kinds(again.kept)) == ([], {("R-1", "Title", "edited")})
    assert importer.apply_plan(db, project, again).kept == [("R-1", "Title", "by hand")]
    # the file changes again: a conflict again
    assert _kinds(_plan(db, project, doc, BASE.replace("one", "uno")).conflicts) == {("R-1", "Title", "edited")}


def test_take_file_hands_the_field_back_to_the_file(db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    summary = importer.apply_plan(db, project, _plan(db, project, doc, BASE.replace("one", "ONE")),
                                  {("R-1", "Title"): "take"})
    assert _req(db, "R-1").title == "ONE"
    assert summary.decided == [("R-1", "Title", "taken from file")]
    plan = _plan(db, project, doc, BASE.replace("one", "uno"))
    assert (_kinds(plan.changes), plan.conflicts) == ({("R-1", "Title", "field")}, [])


# ── conflict 2: a field the update would empty ───────────────────────────────

def test_a_field_the_mapping_no_longer_fills_is_a_conflict_whoever_owns_it(db, base):
    project, doc = base
    _edit(db, "R-1", Notes="by hand")
    plan = _plan(db, project, doc, BASE, column_mappings={"notes": "skip"})
    assert _kinds(plan.conflicts) == {(f"R-{n}", "Notes", "dropped") for n in range(1, 5)}
    decisions = {("R-1", "Notes"): "keep", ("R-2", "Notes"): "keep",
                 ("R-3", "Notes"): "empty", ("R-4", "Notes"): "empty"}
    summary = importer.apply_plan(db, project, plan, decisions)
    assert [_req(db, f"R-{n}").notes for n in range(1, 5)] == ["by hand", "n2", "", ""]
    assert ("R-3", "Notes", "emptied") in summary.decided and ("R-2", "Notes", "kept") in summary.decided
    assert db.query(ChangeRecord).filter_by(req_key="R-2", field="Notes").count() == 0  # keep writes nothing
    # the recipe no longer carries the column: it does not come up again
    assert _plan(db, project, doc, BASE, column_mappings={"notes": "skip"}).conflicts == []


# ── conflict 3: a touched requirement deleted or restored ────────────────────

def test_deleting_a_touched_requirement_is_a_conflict(db, base):
    project, doc = base
    _edit(db, "R-4", Notes="by hand")
    text = BASE.replace("R-4;four;n4\n", "R-5;five;replaces R-4\n")
    plan = _plan(db, project, doc, text)
    assert _kinds(plan.conflicts) == {("R-4", "Status", "delete")}
    summary = importer.apply_plan(db, project, plan, {("R-4", "Status"): "keep"})
    assert _req(db, "R-4").status == "active"
    assert summary.decided == [("R-4", "Status", "kept active")]
    record = db.query(ChangeRecord).filter_by(req_key="R-4", field="Status").one()
    assert (record.source, record.note) == ("review", "deleted")
    # still absent next time: kept silently
    again = _plan(db, project, doc, text)
    assert (again.conflicts, again.changes, _kinds(again.kept)) == ([], [], {("R-4", "Status", "delete")})


def test_mark_deleted_deletes_a_touched_requirement(db, base):
    project, doc = base
    _edit(db, "R-4", Notes="by hand")
    plan = _plan(db, project, doc, BASE.replace("R-4;four;n4\n", ""))
    summary = importer.apply_plan(db, project, plan, {("R-4", "Status"): "delete"})
    assert (_req(db, "R-4").status, summary.removed) == ("deleted", 1)


def test_a_source_deletion_of_a_touched_requirement_is_a_conflict(db, base):
    project, doc = base
    _edit(db, "R-4", Notes="by hand")
    plan = _plan(db, project, doc, BASE.replace("R-4;four;n4", "R-4;[DELETED] four;by hand"))
    assert ("R-4", "Status", "delete") in _kinds(plan.conflicts)


def test_restoring_a_requirement_deleted_by_hand_is_a_conflict(db, base):
    project, doc = base
    req = _req(db, "R-4")
    record_change(db, req, "Status", "active", "deleted", source="manual")
    req.status = "deleted"
    db.commit()
    plan = _plan(db, project, doc, BASE)
    assert _kinds(plan.conflicts) == {("R-4", "Status", "restore")}
    summary = importer.apply_plan(db, project, plan, {("R-4", "Status"): "keep"})
    assert (_req(db, "R-4").status, summary.decided) == ("deleted", [("R-4", "Status", "kept deleted")])
    assert _plan(db, project, doc, BASE).conflicts == []  # remembered
    req = _req(db, "R-4")
    record_change(db, req, "Status", "deleted", "deleted", source="manual")  # set by hand again
    db.commit()
    plan = _plan(db, project, doc, BASE)
    importer.apply_plan(db, project, plan, {("R-4", "Status"): "restore"})
    assert _req(db, "R-4").status == "active"


# ── conflict 4: an ID another document owns ─────────────────────────────────

@pytest.fixture
def owned(db, base):
    """R-9 belongs to document OTHER; D's next file has it too."""
    project, doc = base
    other = Document(project_id=project.id, label="OTHER", hierarchy_level=1)
    db.add(other)
    db.flush()
    db.add(Requirement(project_id=project.id, document_id=other.id, req_key="R-9", title="theirs"))
    db.commit()
    return project, doc, other, BASE + "R-9;mine;n9\n"


def test_an_id_another_document_owns_is_a_conflict(db, owned):
    project, doc, other, text = owned
    plan = _plan(db, project, doc, text)
    assert _kinds(plan.conflicts) == {("R-9", "Document", "elsewhere")}
    assert (plan.conflicts[0].old, plan.conflicts[0].new) == ("OTHER", "D")
    summary = importer.apply_plan(db, project, plan, {("R-9", "Document"): "skip"})
    assert (_req(db, "R-9").document_id, _req(db, "R-9").title) == (other.id, "theirs")
    assert summary.decided == [("R-9", "Document", "skipped")]
    # not remembered: asked again on the next import
    assert _kinds(_plan(db, project, doc, text).conflicts) == {("R-9", "Document", "elsewhere")}


def test_move_here_takes_the_requirement_and_the_files_values(db, owned):
    project, doc, other, text = owned
    summary = importer.apply_plan(db, project, _plan(db, project, doc, text), {("R-9", "Document"): "move"})
    req = _req(db, "R-9")
    assert (req.document_id, req.title, req.notes) == (doc.id, "mine", "n9")
    assert summary.decided == [("R-9", "Document", "moved")]
    moved = db.query(ChangeRecord).filter_by(req_key="R-9", field="Document").one()
    assert (moved.old_value, moved.new_value, moved.source, moved.note) == ("OTHER", "D", "import", "moved by import")
    assert _plan(db, project, doc, text).conflicts == []


@pytest.mark.parametrize("before, row, after", [
    ("deleted", "R-9;mine;n9", "active"),            # deleted in OTHER, the file has it: restored
    ("active", "R-9;[DELETED] mine;n9", "deleted"),  # the file marks it deleted
])
def test_a_move_shows_and_counts_the_status_it_changes(review_form, client, db, owned, before, row, after):
    project, doc, other, _text = owned
    _req(db, "R-9").status = before
    db.commit()
    text = BASE + row + "\n"
    (item,) = _plan(db, project, doc, text).conflicts
    assert ("Status", before, after) in item.details
    page = _post(client, project, _update(project, doc, text)).text
    assert f'<span class="text-muted">Status:</span> <span class="review-value">{after}</span>' in page
    done = _post(client, project, review_form(page, [("R-9", "Document", "move")]))
    assert _req(db, "R-9").status == after
    counted = ('<div class="fs-3">1</div><div class="text-muted small">restored</div>' if after == "active"
               else "newly marked by this import: 1\n          (R-9)")
    assert counted in done.text
    summary = importer.apply_plan(db, project, _plan(db, project, doc, text))  # nothing left to do
    assert (summary.restored, summary.marked_deleted) == (0, [])


def test_a_new_document_with_an_id_another_owns(db, owned):
    project, doc, other, _text = owned
    new = Document(project_id=project.id, label="NEW", hierarchy_level=2)  # not added: nothing written yet
    plan = importer.plan_import(db, project, new, _upload(project, "RequirementID;Title\nR-9;new\nN-1;n\n"))
    assert _kinds(plan.conflicts) == {("R-9", "Document", "elsewhere")}
    assert not (db.new or db.dirty)


# ── the mass-deletion warning ────────────────────────────────────────────────

def test_more_than_half_deleted_is_flagged(db, base):
    project, doc = base
    plan = _plan(db, project, doc, "RequirementID;Title;Notes\nR-1;one;n1\n")
    assert (plan.doomed, plan.active, plan.mass_deletion) == (3, 4, True)
    assert _plan(db, project, doc, BASE.replace("R-4;four;n4\n", "")).mass_deletion is False


# ── the route ────────────────────────────────────────────────────────────────

def _post(client, project, data):
    return client.post(f"/projects/{project.slug}/import/run", data=data)


def _update(project, doc, text, **extra):
    return {"stored_path": str(_upload(project, text)), "doc_mode": str(doc.id), **extra}


def test_phase_one_shows_the_review_page_and_writes_nothing(client, db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    before = _written(db)
    page = _post(client, project, _update(project, doc, BASE.replace("one", "ONE").replace("two", "TWO")))
    assert page.status_code == 200
    assert "Review the update" in page.text and "Nothing has been written yet" in page.text
    assert 'data-conflict' in page.text and 'value="keep"' in page.text and 'checked' in page.text
    db.expire_all()
    assert _written(db) == before


def test_apply_without_decisions_is_refused_and_writes_nothing(client, db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    before = _written(db)
    page = _post(client, project, _update(project, doc, BASE.replace("one", "ONE"), reviewed="1"))
    assert "The document changed since the review — decide the highlighted items." in page.text
    db.expire_all()
    assert _written(db) == before


def test_the_decisions_and_unticks_are_applied(review_form, client, db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    page = _post(client, project, _update(project, doc, BASE.replace("one", "ONE").replace("two", "TWO"))).text
    untick = importer.untick_token("R-2", "Title", "TWO")
    done = _post(client, project, review_form(page, [("R-1", "Title", "keep")], {untick}))
    assert "Imported into document" in done.text
    assert "kept" in done.text and "unticked" in done.text.lower()
    assert (_req(db, "R-1").title, _req(db, "R-2").title) == ("by hand", "two")
    # both remembered: the same file again goes straight to the summary
    again = _post(client, project, _update(project, doc, BASE.replace("one", "ONE").replace("two", "TWO")))
    assert "Imported into document" in again.text and "kept by an earlier decision" in again.text


def test_a_stale_review_is_shown_again(review_form, client, db, base):
    project, doc = base
    _edit(db, "R-1", Title="by hand")
    page = _post(client, project, _update(project, doc, BASE.replace("one", "ONE"))).text
    _edit(db, "R-2", Title="also by hand")  # meanwhile, in another tab
    before = _written(db)
    again = _post(client, project, review_form(page, [("R-1", "Title", "take")]))
    assert "The document changed since the review — decide the highlighted items." in again.text
    db.expire_all()
    assert _written(db) == before


def test_a_change_the_review_page_did_not_list_is_not_applied(review_form, client, db, base):
    """A plain change applies only if the page listed it: one that came up
    since (here R-1's Title, changed in another tab) is shown first."""
    project, doc = base
    page = _post(client, project, _update(project, doc, BASE.replace("two", "TWO"))).text
    # meanwhile, in another tab, an update changes a title this file has otherwise
    importer.run_import(db, project, doc, _upload(project, BASE.replace("one", "uno"), name="other.csv"))
    db.commit()
    before = _written(db)
    again = _post(client, project, review_form(page))
    assert "The document changed since the review — decide the highlighted items." in again.text
    assert again.text.count("table-danger") == 1
    db.expire_all()
    assert _written(db) == before
    done = _post(client, project, review_form(again.text))
    assert "Imported into document" in done.text and _req(db, "R-1").title == "one"


def test_every_choice_on_the_review_page_names_its_requirement_and_field(client, db, base):
    """A click on a label focuses its field; a screen reader names each radio
    group and each checkbox by requirement and field."""
    import re

    project, doc = base
    _edit(db, "R-1", Title="by hand")
    page = _post(client, project, _update(project, doc, BASE.replace("one", "ONE").replace("two", "TWO")
                                          .replace("R-4;four;n4\n", "R-5;five;n5\n"))).text
    for label in re.findall(r"<label\b[^>]*>", page):
        target = re.search(r'for="([^"]+)"', label)
        assert target and f'id="{target.group(1)}"' in page, label
    for group in ("R-1 Title", "R-4 Status"):  # R-4 is lost: decided, never ticked
        assert re.search(r'<fieldset[^>]*>\s*<legend class="visually-hidden">' + group + '</legend>', page)
    boxes = re.findall(r'<input class="form-check-input" type="checkbox"[^>]*>', page)
    assert sorted(re.search(r'aria-label="([^"]+)"', box)[1] for box in boxes) == [
        "Apply: R-2 Title", "Apply: R-5 new requirement"]


def test_cancel_returns_to_where_the_update_started(client, db, base):
    project, doc = base
    update = _post(client, project, _update(project, doc, BASE.replace("two", "TWO"))).text
    assert f'href="/projects/{project.slug}/import">Cancel</a>' in update
    remap = _post(client, project, {"stored_path": doc.stored_path, "doc_mode": str(doc.id),
                                    "orig_id_source": "requirementid", "orig_id_template": "",
                                    "src_cols": ["requirementid", "title", "notes"],
                                    "target_cols": ["RequirementID", "Title", "skip"]}).text
    assert f'href="/projects/{project.slug}/documents/{doc.id}/settings">Cancel</a>' in remap


def test_an_empty_plan_goes_straight_to_the_summary(client, db, base):
    project, doc = base
    page = _post(client, project, _update(project, doc, BASE))
    assert "Imported into document" in page.text and "Review the update" not in page.text


def test_a_new_document_without_conflicts_is_created_at_once(client, db, base):
    project, _doc = base
    page = _post(client, project, {"stored_path": str(_upload(project, "RequirementID\nN-1\n")), "label": "NEW"})
    assert "Imported into document" in page.text
    assert db.query(Document).filter_by(label="NEW").count() == 1


@pytest.mark.parametrize("choice, owner", [("skip", "OTHER"), ("move", "NEW")])
def test_a_new_document_with_an_id_another_owns_is_reviewed(review_form, client, db, owned, choice, owner):
    project, _doc, _other, _text = owned
    form = {"stored_path": str(_upload(project, "RequirementID;Title\nR-9;new\nN-1;n\n")),
            "label": "NEW", "hierarchy_level": "2"}
    page = _post(client, project, form)
    assert "Review the update" in page.text and "R-9" in page.text
    assert db.query(Document).filter_by(label="NEW").count() == 0
    done = _post(client, project, review_form(page.text, [("R-9", "Document", choice)]))
    assert "Imported into document" in done.text
    new = db.query(Document).filter_by(label="NEW").one()
    assert new.hierarchy_level == 2
    assert _req(db, "R-9").document.label == owner
    assert _req(db, "N-1").document_id == new.id


def test_the_mass_deletion_warning_is_on_the_review_page(client, db, base):
    project, doc = base
    page = _post(client, project, _update(project, doc, "RequirementID;Title;Notes\nR-1;one;n1\n"))
    assert ("This update would mark 3 of 4 requirements deleted — is this the right file, sheet "
            "and RequirementID column?") in page.text


def test_a_remap_goes_through_the_review(review_form, client, db, base):
    project, doc = base
    data = {"stored_path": doc.stored_path, "doc_mode": str(doc.id), "orig_id_source": "requirementid",
            "orig_id_template": "", "src_cols": ["requirementid", "title", "notes"],
            "target_cols": ["RequirementID", "Title", "skip"]}
    before = _written(db)
    page = _post(client, project, data)
    assert "Review the update" in page.text and page.text.count("data-conflict") == 4
    db.expire_all()
    assert _written(db) == before
    decisions = [(f"R-{n}", "Notes", "empty") for n in range(1, 5)]
    done = _post(client, project, review_form(page.text, decisions))
    assert "Imported into document" in done.text and "emptied" in done.text
    assert _req(db, "R-1").notes == ""


def test_a_pdf_update_goes_through_the_review(review_form, client, db, tmp_path):
    import json

    import pymupdf

    def pdf(lines):
        document = pymupdf.open()
        document.new_page().insert_text((72, 72), "\n".join(lines), fontsize=9)
        path = tmp_path / "doc.pdf"
        document.save(str(path))
        return importer.save_upload(project, "doc.pdf", path.read_bytes())

    project, doc = _project_doc(db, code="PDF")
    settings = json.dumps({"scheme": "keyword_line"})
    importer.run_import(db, project, doc, pdf(["ID : P-1", "Compliance Comment : first",
                                               "ID : P-2", "Compliance Comment : second"]),
                        pdf_settings=settings)
    db.commit()
    stored = pdf(["ID : P-1", "Compliance Comment : FIRST", "ID : P-2", "Compliance Comment : second"])
    page = _post(client, project, {"stored_path": str(stored), "doc_mode": str(doc.id), "pdf_settings": settings})
    assert "Review the update" in page.text and "FIRST" in page.text
    done = _post(client, project, review_form(page.text))
    assert "Imported into document" in done.text and _req(db, "P-1").compliance_notes == "FIRST"


def test_a_review_of_many_items_fits_in_one_post(review_form, client, db):
    """Starlette stops a form at 1000 fields by default; a revision of a large
    document has more changes than that."""
    project, doc = _project_doc(db, code="BIG")
    rows = "".join(f"B-{n};t{n}\n" for n in range(1200))
    importer.run_import(db, project, doc, _upload(project, "RequirementID;Title\n" + rows))
    db.commit()
    page = _post(client, project, _update(project, doc, "RequirementID;Title\n" + rows.replace(";t", ";T")))
    done = _post(client, project, review_form(page.text))
    assert done.status_code == 200 and "Imported into document" in done.text
    assert _req(db, "B-7").title == "T7"


def test_two_uploads_of_one_name_in_one_second_are_two_files(db):
    """A review page round-trips its stored file's path. A second upload of the
    same name in the same second overwrote that file (the name was stamped to
    the second), so the page could be applied against content it never showed."""
    project, _ = _project_doc(db)
    first = _upload(project, BASE)
    second = _upload(project, BASE.replace("one", "uno"))
    assert first != second
    assert "one" in first.read_text() and "uno" in second.read_text()

"""docs/TRAINING.md on examples/training/, through the web pages: the bulk
import, its one stop (the software file's columns), the new issue's review,
and the numbers the course quotes. If one of them changes, the course is wrong.
"""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from rm_gui.models import Document, Requirement
from rm_gui.services import tracing

pytestmark = pytest.mark.rm

TRAINING = Path(__file__).resolve().parents[2] / "examples" / "training"
FILES = sorted(p.name for p in TRAINING.iterdir() if p.is_file() and p.suffix != ".py")
LEVELS = {"DEMO-PL-RS-001": "0", "DEMO-INST-RS-001": "1", "DEMO-INST-RS-004": "2",
          "DEMO-INST-RS-015": "3", "DEMO-SW-RS-001": "4"}


class _Forms(HTMLParser):
    """Each <form>'s action and the fields a browser would post, as they stand."""

    def __init__(self, html):
        super().__init__()
        self.forms, self._select = [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.forms.append({"action": a.get("action"), "fields": []})
        elif not self.forms:
            return
        elif tag == "input" and a.get("name") and (a.get("type") not in ("checkbox", "radio") or "checked" in a):
            self.forms[-1]["fields"].append([a["name"], a.get("value", "")])
        elif tag == "select":
            self._select = [a.get("name"), None]
            self.forms[-1]["fields"].append(self._select)
        elif tag == "option" and self._select is not None:
            if self._select[1] is None or "selected" in a:
                self._select[1] = a.get("value", "")


def _form(response, action_part):
    return next(f for f in _Forms(response.text).forms if action_part in (f["action"] or ""))


def _post(client, form, change=lambda name, value: value):
    data = {}
    for name, value in form["fields"]:
        if name:
            data.setdefault(name, []).append(change(name, value))
    return client.post(form["action"], data=data)


def _upload(client, slug, names, folder=TRAINING):
    files = [("files", (n, (folder / n).read_bytes())) for n in names]
    return client.post(f"/projects/{slug}/import/batch", files=files)


@pytest.fixture
def course(client, db):
    client.post("/projects", data={"code": "DEMO", "name": "DEMO training"})
    listing = _upload(client, "DEMO_DEMO-training", FILES)
    assert listing.status_code == 200, listing.text
    form = _form(listing, "/import/batch/run")
    labels = iter([v for n, v in form["fields"] if n == "label"])
    level_of = {}

    def fill(name, value):  # the course's one choice on the list: each document's level
        if name == "label":
            level_of["current"] = LEVELS[next(labels)]
        return level_of["current"] if name == "hierarchy_level" else value

    stop = _post(client, form, fill)
    return client, db, listing, stop


def test_the_list_guesses_label_and_revision_from_the_file_name(course):
    _client, _db, listing, _stop = course
    form = _form(listing, "/import/batch/run")
    labels = [v for n, v in form["fields"] if n == "label"]
    revisions = [v for n, v in form["fields"] if n == "revision"]
    assert labels == ["DEMO-INST-RS-001", "DEMO-INST-RS-004", "DEMO-INST-RS-015", "DEMO-PL-RS-001", "DEMO-SW-RS-001"]
    assert revisions == ["2.0", "1.1", "1.0", "3.0", "1.2"]
    assert all(v == "new" for n, v in form["fields"] if n == "doc_mode")


def _text(response):
    """The page as a reader sees it: no tags, no scripts, single spaces."""
    # (the client shares the test's session: a page renders what it last loaded)
    page = re.sub(r"<script.*?</script>|<style.*?</style>", "", response.text, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)).replace("&#39;", "'")


def _clear(client):
    """Resolve shows "Nothing awaiting review", and no check-only list of the trace up."""
    html = client.get(f"/projects/{SLUG}/resolve").text
    return 'data-banner="clear" >' in html and 'data-review="parentless"' not in html


def _id(db, key):
    return db.query(Requirement).filter_by(req_key=key).one().id


SLUG = "DEMO_DEMO-training"


def test_every_number_the_course_states(course):
    client, db, _listing, stop = course

    # 3. the four specifications went in by themselves; the software file needs its columns
    assert "DEMO-SW-RS-001_v1.2_Flight_Software_Requirements.csv_SEMICOLON" in stop.text
    assert [d.label for d in db.query(Document).order_by(Document.hierarchy_level)] == [
        "DEMO-PL-RS-001", "DEMO-INST-RS-001", "DEMO-INST-RS-004", "DEMO-INST-RS-015"]
    to_map = stop.text.split("Columns to map")[1]
    assert re.findall(r'name="src_cols" value="([^"]+)"', to_map) == ["cat", "n", "closeout", "test", "codetrace"]
    mapping = _form(stop, "/import/run")
    done = _post(client, mapping, lambda n, v: "R-{Cat}-{N}/{Type}{Ver}" if n == "id_template" else v)
    page = _text(done)
    assert "Imported 5 of 5 file(s)" in page
    assert re.findall(r"(\S+) — (\d+) created", page) == [
        ("DEMO-PL-RS-001", "6"), ("DEMO-INST-RS-001", "10"), ("DEMO-INST-RS-004", "10"),
        ("DEMO-INST-RS-015", "13"), ("DEMO-SW-RS-001", "14")]
    asw, fsw = page.split("DEMO-INST-RS-015 —")[1].split("DEMO-SW-RS-001 —")
    assert "Unresolved (external) parent references 1" in asw
    assert "originates in its own document 1" in asw  # R-ASW-0130
    assert "originates in its own document 2" in fsw  # and R-BOOT-01/F1: the counts are the project's
    assert db.query(Requirement).filter_by(req_key="R-BOOT-01/F1").one().parent_refs == "Created"

    # 4. the trace
    db.expire_all()
    trace = _text(client.get(f"/projects/{SLUG}/trace"))
    assert "16 leaf requirement(s)" in trace

    # 5. Resolve: the typo, then a hardware requirement
    resolve = _text(client.get(f"/projects/{SLUG}/resolve"))
    assert "1 parent reference(s) and 2 requirement(s) without flowdown" in resolve  # R-ICU-0080, R-ICU-0100
    assert "R-ICU-0110 R-ASW-0120 Memory scrub task" in resolve
    saved = client.post(f"/projects/{SLUG}/requirements/{_id(db, 'R-ASW-0120')}",
                        data={"parent_refs": "R-ICU-0100", "change_note": "typo in ASW i1.0, reported to its owner"})
    assert "Saved — now version 2" in _text(saved)
    resolve = _text(client.get(f"/projects/{SLUG}/resolve"))
    assert "0 parent reference(s) and 1 requirement(s) without flowdown" in resolve  # R-ICU-0080
    client.post(f"/projects/{SLUG}/requirements/{_id(db, 'R-ICU-0080')}/resolution",
                data={"resolution": "not_applicable"})
    assert _clear(client)  # the software level has no flowdown by nature, and each of its requirements a parent
    assert "2 requirement(s) state Created as their ParentID (DEMO-INST-RS-015 1 · DEMO-SW-RS-001 1)" in _text(
        client.get(f"/projects/{SLUG}/resolve"))  # one in between, one at the deepest level

    # 6. compliance stated on level 1, inherited (↓) by the software that implements and checks it
    for key, comp in [("R-INS-0050", "C"), ("R-INS-0070", "PC")]:
        client.post(f"/projects/{SLUG}/requirements/{_id(db, key)}/inline",
                    data={"applicability": "Y", "compliance": comp})
    db.expire_all()
    project = db.query(Document).first().project
    down = tracing.compute_traced_values(db, project)
    inherited = {k: (down[_id(db, k)].down_applicability, down[_id(db, k)].down_compliance)
                 for k in ("R-HK-01/F1", "R-HK-02/F1", "R-TIM-01/F2")}
    assert inherited == {"R-HK-01/F1": ("Y", "C"), "R-HK-02/F1": ("Y", "C"), "R-TIM-01/F2": ("Y", "PC")}
    fsw = db.query(Document).filter_by(label="DEMO-SW-RS-001").one()
    table = client.get(f"/projects/{SLUG}/documents/{fsw.id}/requirements").text
    row = table[table.index(f'data-req-id="{_id(db, "R-TIM-01/F2")}"'):][:20000]
    assert 'data-field="compliance" data-value="PC"' in row  # the ↓ value, a button that copies it
    for key, comp, note in [("R-HK-01/F1", "C", ""), ("R-HK-02/F1", "C", ""),
                            ("R-TIM-01/F2", "PC", "Time set within 2 ms; 1 ms needs the PPS line")]:
        client.post(f"/projects/{SLUG}/requirements/{_id(db, key)}/inline",
                    data={"applicability": "Y", "compliance": comp, "compliance_notes": note})
    ins = db.query(Document).filter_by(label="DEMO-INST-RS-001").one()

    # 7. issue 2.1: an update, one conflict; R-INS-0110 replaces R-INS-0090
    listing = _upload(client, SLUG, ["DEMO-INST-RS-001_i2.1_Instrument_Requirements_Specification.xlsx"],
                      TRAINING / "issue2")
    form = _form(listing, "/import/batch/run")
    assert dict((n, v) for n, v in form["fields"] if n in ("doc_mode", "revision")) == {
        "doc_mode": str(ins.id), "revision": "2.1"}
    review = _post(client, form)
    page = _text(review)
    assert "2 conflict(s) to decide" in page
    assert "R-INS-0050 Field Now In the file Choice Compliance edited by hand, the file says otherwise C empty" in page
    assert "R-INS-0070 Field Now In the file Choice Compliance edited by hand, the file says otherwise PC empty" in page
    assert "1 new requirement(s), 2 changed field(s), 1 to mark deleted" in page
    form = _form(review, "/import/run")
    form["fields"] += [[name, "keep"] for name in re.findall(r'type="radio" name="([^"]+)" value="keep"', review.text)]
    page = _text(_post(client, form))
    assert "1 created, 2 updated, 8 unchanged" in page
    assert "newly marked by this import: 1 (R-INS-0090)" in page
    assert "R-INS-0050 Compliance kept" in page and "R-INS-0070 Compliance kept" in page
    db.expire_all()
    assert ins.revision == "2.1"
    resolve = _text(client.get(f"/projects/{SLUG}/resolve"))
    lost = resolve.split("Parent references lost to a withdrawn requirement")[1].split("Requirements without flowdown")[0]
    assert "R-DET-01/F1" in lost and "R-INS-0090" in lost and "R-INS-0110 similar text" in lost
    assert tracing.compute_orphaned(db, project).get(_id(db, "R-DET-01/F1"))
    open_now = [r.req_key for g in tracing.flowdown_resolution(db, project) for r in g.unreviewed]
    assert open_now == ["R-INS-0110"]  # PRD-0060 has it

    # your requirement follows the replacement: nothing left but the deepest level
    client.post(f"/projects/{SLUG}/requirements/{_id(db, 'R-DET-01/F1')}",
                data={"parent_refs": "R-INS-0110", "change_note": "R-INS-0090 replaced by R-INS-0110 in INS i2.1"})
    assert _clear(client)
    assert "Parent references lost to a withdrawn requirement" not in _text(client.get(f"/projects/{SLUG}/resolve"))
    db.expire_all()
    assert not tracing.compute_orphaned(db, project).get(_id(db, "R-DET-01/F1"))

    # 8. deliver: the compliance matrix and the refreshed reference column
    matrix = client.get(f"/projects/{SLUG}/export/csv", params={"document_id": ins.id})
    assert 'filename="DEMO_DEMO-INST-RS-001_requirements.csv"' in matrix.headers["content-disposition"]
    row = next(line for line in matrix.text.splitlines() if "R-INS-0050" in line)
    assert ";Y;C;" in row
    refreshed = client.get(f"/projects/{SLUG}/documents/{fsw.id}/refreshed-source", params={"column": "ReferenceId"})
    source = (TRAINING / "DEMO-SW-RS-001_v1.2_Flight_Software_Requirements.csv_SEMICOLON").read_text().splitlines()
    changed = [(a.split(";")[-1], b.split(";")[-1])
               for a, b in zip(source, refreshed.content.decode().splitlines()) if a != b]
    assert changed == [("R-ASW-0020, R-ICU-0020", "R-ASW-0020"), ("R-INS-0090", "R-INS-0110")]


def test_the_training_files_are_what_the_script_builds(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_training", TRAINING / "build_training.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in module.build(tmp_path):
        assert (tmp_path / name).read_bytes() == (TRAINING / name).read_bytes(), name


def _course_imported(course):
    """The course after step 3: the five documents in."""
    client, db, _listing, stop = course
    _post(client, _form(stop, "/import/run"), lambda n, v: "R-{Cat}-{N}/{Type}{Ver}" if n == "id_template" else v)
    db.expire_all()
    return client, db


def _hand_edit_then_queue(client, db, tmp_path):
    """A queue whose first file (issue 2.1) stops on its review, then a new document."""
    client.post(f"/projects/{SLUG}/requirements/{_id(db, 'R-INS-0050')}/inline", data={"compliance": "C"})
    (tmp_path / "issue2").mkdir()
    (tmp_path / "issue2" / "INS.xlsx").write_bytes(
        (TRAINING / "issue2" / "DEMO-INST-RS-001_i2.1_Instrument_Requirements_Specification.xlsx").read_bytes())
    (tmp_path / "issue2" / "GSE-RS-001_i1.0_Test_Equipment.csv").write_text(
        "ID;Source ID;Title\nR-GSE-0010;R-INS-0050;Housekeeping simulator\n", encoding="utf-8")
    listing = _upload(client, SLUG, ["INS.xlsx", "GSE-RS-001_i1.0_Test_Equipment.csv"], tmp_path / "issue2")
    form = _form(listing, "/import/batch/run")
    ins = db.query(Document).filter_by(label="DEMO-INST-RS-001").one()
    targets = iter([str(ins.id), "new"])  # "INS.xlsx" names no document: the user points it at INS
    return _post(client, form, lambda n, v: next(targets) if n == "doc_mode" else v)


def test_a_file_stopped_on_its_review_continues_the_queue(course, tmp_path):
    client, db = _course_imported(course)
    review = _hand_edit_then_queue(client, db, tmp_path)
    assert "1 conflict(s) to decide" in _text(review)
    form = _form(review, "/import/run")
    form["fields"].append([re.search(r'type="radio" name="([^"]+)" value="keep"', review.text).group(1), "keep"])
    page = _text(_post(client, form))
    assert "Imported 2 of 2 file(s)" in page
    assert re.findall(r"(\S+) — (\d+) created", page) == [("DEMO-INST-RS-001", "1"), ("GSE-RS-001", "1")]


def test_skip_this_file_notes_it_and_runs_the_next(course, tmp_path):
    client, db = _course_imported(course)
    review = _hand_edit_then_queue(client, db, tmp_path)
    form = _form(review, "/import/run")
    form["action"] = form["action"].replace("/import/run", "/import/batch/skip")
    page = _text(_post(client, form))
    assert "Imported 1 of 2 file(s)" in page
    assert "DEMO-INST-RS-001 : skipped, not imported" in page
    db.expire_all()
    assert db.query(Document).filter_by(label="DEMO-INST-RS-001").one().revision == "2.0"


def test_the_deepest_level_needs_a_parent_not_a_flowdown(course):
    client, db = _course_imported(course)
    project = db.query(Document).first().project
    assert "DEMO-SW-RS-001" not in [g.document.label for g in tracing.flowdown_resolution(db, project)]
    assert tracing.parentless(db, project) == []  # R-BOOT-01/F1 says Created
    client.post(f"/projects/{SLUG}/requirements/{_id(db, 'R-BOOT-01/F1')}", data={"parent_refs": ""})
    db.expire_all()
    assert [r.req_key for r in tracing.parentless(db, project)] == ["R-BOOT-01/F1"]
    html = client.get(f"/projects/{SLUG}/resolve").text
    assert 'data-review="parentless"' in html and "R-BOOT-01/F1" in html

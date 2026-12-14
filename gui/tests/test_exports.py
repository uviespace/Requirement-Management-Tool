"""The export layer: the destination's contract, and the gate before publish.

Both tests here exist because of the same defect — half a 9,700-row appendix
missing from a delivered PDF, with no warning anywhere in the build log. One
half checks that a target's quoting contract is a tested property rather than an
assumption; the other that no row can leave the scope without being somewhere.
"""
import codecs
import io
import shutil
import subprocess

import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from rm_sprint.models import ChangeRecord, Document, Glossary, Project, Requirement
from rm_sprint.rm_bridge import rm
from rm_sprint.services import importer, table_exports
from rm_sprint.services.exporter import ExportBlocked, account_export, escape_latex, export_csv
from rm_sprint.services.supersession import set_superseded
from rm_sprint.services.tracing import compute_traced_values
from rm_sprint.services.render_profiles import (
    CSVSIMPLE,
    PROFILES,
    RFC4180,
    UnrepresentableValue,
)

# Values chosen to break each convention in a different place: the separator,
# the other convention's quoting character, the grouping characters, whitespace
# that a naive strip would eat, and the empty field.
ADVERSARIAL = [
    "",
    "plain",
    "a, b",
    "a;b",
    'has "quotes" inside',
    "{grouped}",
    "nested {a; b} inside",
    " leading space",
    "trailing space ",
    "back\\slash",
    "unicode — em dash",
    "-",
]


@pytest.mark.parametrize("profile", list(PROFILES.values()), ids=list(PROFILES))
@pytest.mark.parametrize("value", ADVERSARIAL)
def test_every_profile_round_trips_every_value(profile, value):
    """read(render(row)) == row, for every value the target claims to carry.

    This is the check that was missing. The old export used RFC 4180 quoting for
    a destination that reads brace grouping, and nothing anywhere compared what
    was written with what would be read back — so a field like "a, b" took its
    whole row with it, silently, about half the time.
    """
    row = [value, "next", value]
    assert profile.read_rows(profile.render_rows([row])) == [row]


def test_a_value_the_target_cannot_carry_is_refused_not_mangled():
    """csvsimple has no way to express either of these. Emitting them anyway is
    what produces a PDF that is missing rows nobody asked about."""
    assert CSVSIMPLE.unrepresentable("two\nlines")
    assert CSVSIMPLE.unrepresentable("unbalanced {brace")
    assert not CSVSIMPLE.unrepresentable("balanced {brace}")
    with pytest.raises(UnrepresentableValue):
        CSVSIMPLE.render_rows([["two\nlines"]])


def test_rfc4180_carries_what_csvsimple_cannot():
    """The two profiles differ in what they can express, which is the reason
    they are separate profiles and not one function with a flag."""
    assert not RFC4180.unrepresentable("two\nlines")
    assert RFC4180.read_rows(RFC4180.render_rows([["two\nlines", "x"]])) == [
        ["two\nlines", "x"]
    ]


@pytest.mark.rm
def test_csv_export_refuses_a_row_the_profile_cannot_write(db, chain):
    """The refusal has to name the requirement — "which row" is the only part a
    person can act on."""
    chain["mid"].definition = "first line\nsecond line"
    db.commit()
    with pytest.raises(ExportBlocked) as blocked:
        export_csv([chain["mid"]], CSVSIMPLE)
    assert "mid-1" in str(blocked.value)
    assert "Definition" in str(blocked.value)
    # ...and the same row is fine for the destination that can carry it.
    assert export_csv([chain["mid"]], RFC4180)


# ------------------------------------------------------ the verification gate


def test_a_requirement_in_no_bucket_blocks_the_export(db, chain):
    """Rendered, folded, or excluded with a reason. A fourth possibility is a
    hole, and a hole must stop the build rather than be logged."""
    scope = [chain["top"], chain["mid"], chain["leaf"]]
    accounting = account_export(scope, rendered=[chain["top"]])
    assert len(accounting.unaccounted) == 2
    with pytest.raises(ExportBlocked) as blocked:
        accounting.check()
    assert "mid-1" in str(blocked.value)


def test_folded_and_excluded_rows_are_accounted_for(db, chain):
    """Not everything has to be rendered — a section may summarise rows, and a
    row may be deliberately left out. Both are answers; silence is not."""
    accounting = account_export(
        [chain["top"], chain["mid"], chain["leaf"]],
        rendered=[chain["top"]],
        folded=[chain["mid"]],
        excluded=[(chain["leaf"], "covered by the summary above")],
    )
    assert accounting.unaccounted == []
    assert accounting.total == 3
    assert accounting.check() is accounting


# ------------------------------------------------------ output settings


@pytest.mark.rm
def test_csv_export_writes_the_entered_values_never_the_rollup(db, chain):
    """A/NA vocabulary: top-1 has nothing of its own and exports nothing — its
    rolled-up value is a suggestion, not an answer; the leaf exports its own."""
    from rm_sprint.services.render_profiles import RFC4180 as profile
    from rm_sprint.services.vocabulary import OutputValues, OutputVocabulary

    project = chain["project"]
    project.output_rollup = True  # a database that still holds the old setting
    project.output_vocabulary = OutputVocabulary(preset="ana").to_json()
    chain["leaf"].applicability, chain["leaf"].compliance = "N", "-"
    db.commit()

    output = OutputValues.for_project(db, project)
    rows = profile.read_rows(export_csv([chain["top"], chain["leaf"]], profile, output).decode())
    header, top, leaf = rows
    appl, comp = header.index("Applicability"), header.index("Compliance")
    assert (top[appl], top[comp]) == ("", "")
    assert (leaf[appl], leaf[comp]) == ("NA", "NA")


def test_output_settings_are_saved_from_the_form(client, db, chain):
    project = chain["project"]
    response = client.post(
        f"/projects/{project.slug}/output-settings",
        data={"preset": "yn", "compliance": "= TBD\nY = C"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "/export?msg=" in response.headers["location"]
    db.refresh(project)
    from rm_sprint.services.vocabulary import OutputVocabulary

    vocabulary = OutputVocabulary.from_json(project.output_vocabulary)
    assert vocabulary.preset == "yn"
    assert vocabulary.custom["compliance"] == {"": "TBD", "Y": "C"}
    assert "Output settings" in client.get(f"/projects/{project.slug}/export").text


def test_exports_live_on_their_own_view_not_the_overview(client, chain):
    """The Overview lists documents; everything that produces a file is on Export."""
    slug = chain["project"].slug
    overview = client.get(f"/projects/{slug}").text
    export = client.get(f"/projects/{slug}/export").text
    assert "Output settings" not in overview
    assert "/export/csv" not in overview
    assert f'href="/projects/{slug}/export"' in overview  # the tab
    for doc in chain["docs"].values():
        assert f"/export/csv?document_id={doc.id}" in export
        assert f"/export/tex?document_id={doc.id}" in export
    for name in table_exports.PROJECT_WIDE:
        assert export.count(f"/export/table/{name}.csv") == 1  # the trace among them, once
        assert export.count(f"/export/table/{name}.xlsx") == 1


# ------------------------------------------------------ LaTeX escaping


def test_escape_latex_does_not_escape_its_own_output():
    """The backslash became a macro that itself contains braces, and the brace
    pass then escaped those: ``C:\\data`` came out as ``C:\\textbackslash\\{\\}data``,
    which typesets as "C:\\{}data"."""
    assert escape_latex("C:\\data") == r"C:\textbackslash{}data"
    assert escape_latex(r"\{") == r"\textbackslash{}\{"
    assert escape_latex("a & b % c $ d # e _ f ^ g ~ h") == (
        r"a \& b \% c \$ d \# e \_ f \textasciicircum{} g \textasciitilde{} h"
    )
    assert escape_latex("two\nlines") == r"two\newline lines"
    assert escape_latex(None) == ""


@pytest.mark.parametrize(
    "char, latex",
    [
        ("Ω", r"\ensuremath{\Omega}"),
        ("μ", r"\ensuremath{\mu}"),
        ("⁻", r"\textsuperscript{-}"),
        ("₂", r"\textsubscript{2}"),
        ("≤", r"\ensuremath{\leq}"),
        ("−", r"\ensuremath{-}"),
    ],
)
def test_escape_latex_maps_characters_pdflatex_has_no_setup_for(char, latex):
    assert escape_latex(f"1{char}2") == f"1{latex}2"


@pytest.mark.skipif(shutil.which("pdflatex") is None, reason="pdflatex is not installed")
def test_standalone_latex_compiles_with_units_and_a_backslash(db, chain, tmp_path):
    """The preview is only useful if it compiles: ⁻ Ω µ ° and a path with a
    backslash all used to stop pdflatex."""
    from rm_sprint.services.exporter import export_latex_standalone

    chain["mid"].definition = "Input 50 Ω, 3 µA, 10⁻³ K⁻¹, 85 °C, ≤ 5 %, path C:\\data\\{x}_y & z"
    chain["mid"].title = "Ω µ ⁻ ° ± × ≥"
    db.commit()
    documents = list(chain["docs"].values())
    reqs = (chain["top"], chain["mid"], chain["leaf"])
    by_doc = {d.id: [r for r in reqs if r.document_id == d.id] for d in documents}
    source = tmp_path / "standalone.tex"
    source.write_text(export_latex_standalone(chain["project"], documents, by_doc), encoding="utf-8")

    done = subprocess.run(
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", source.name],
        cwd=tmp_path, capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stdout[-2000:]
    assert (tmp_path / "standalone.pdf").exists()


# ------------------------------------------------------ table downloads
#
# Every table a project page shows can be downloaded as CSV and XLSX. The
# tests compare each download with the data its own page was rendered from
# (response.context), so a table cannot drift from the page unnoticed.


@pytest.fixture
def world(db, make_requirement):
    """A project in which every table has rows:

        mission  M-1 (names CUST-1: external by definition)
        sys      S-1, S-2 (also names UNKNOWN-7), S-3 deleted, S-4 (was O-1; names W-2,
                 a deeper level)
        old      O-1, superseded by sys
        sw       W-1 (applicability "Y\\n"), W-2 (prose as ParentID), W-3 (names its
                 sibling W-1), W-4 (parent S-3 deleted), W-5 (parent O-1), W-6 deleted

    S-4 and W-2 have no parent; sw, the deepest level, has no flowdown to resolve.
    """
    project = Project(code="X", name="Exports")
    db.add(project)
    db.flush()
    docs = {}
    for label, level in (("mission", 0), ("sys", 1), ("old", 1), ("sw", 2)):
        docs[label] = Document(project_id=project.id, label=label, hierarchy_level=level)
        db.add(docs[label])
    db.flush()

    def req(label, key, parents="", **fields):
        return make_requirement(docs[label], key, parent_refs=parents, **fields)

    req("mission", "M-1", "CUST-1", applicability="Y", definition="Mission shall work.")
    req("sys", "S-1", "M-1", applicability="Y", compliance="C", title="First",
        definition="System one; with ; semicolons.")
    req("sys", "S-2", "M-1 UNKNOWN-7", applicability="Y", compliance="PC", definition='Quote " and\nnewline')
    req("sys", "S-3", "M-1", status="deleted", definition="Withdrawn.")
    req("sys", "S-4", "W-2", updates_made="was O-1", definition="Replaces the old one.")
    req("old", "O-1", definition="Replaced thing.")
    req("sw", "W-1", "S-1", applicability="Y\n", compliance="NC", definition="Software one.")
    req("sw", "W-2", "see section three", applicability="Y", definition="Prose in the ParentID cell.")
    req("sw", "W-3", "S-1 W-1", definition="Names a sibling.")
    req("sw", "W-4", "S-3", definition="Lost its parent.")
    req("sw", "W-5", "O-1", definition="Traced to the old document.")
    req("sw", "W-6", "S-1", status="deleted", definition="Deleted leaf.")
    set_superseded(db, docs["old"], docs["sys"])
    db.flush()
    importer.rebuild_links(db, project)
    db.add(Glossary(project_id=project.id, acronym="ICU", definition="Instrument control unit"))
    db.add(Glossary(project_id=project.id, acronym="ASW", definition="Application software"))
    db.commit()
    return {"project": project, "docs": docs, "base": f"/projects/{project.slug}"}


def _parents_listed(ctx):
    review = ctx["parents"]
    return len(review.unreviewed) + len(review.missing_doc) + len(review.external)


def _expected_rows(world):
    """name -> (page path, download query, rows the page holds, given its context)."""
    sys_id = world["docs"]["sys"].id
    return {
        "documents": ("", "", lambda c: len(c["documents"])),
        "requirements": (f"/documents/{sys_id}/requirements", f"document_id={sys_id}",
                         lambda c: len(c["requirements"])),
        "trace": ("/trace", "", lambda c: len(c["trace"].rows)),
        "resolve-parents": ("/resolve", "", _parents_listed),
        "resolve-top-parents": ("/resolve", "", lambda c: len(c["parents"].top_refs)),
        "resolve-unparsed": ("/resolve", "", lambda c: len(c["parents"].unparsed)),
        "resolve-special-values": ("/resolve", "", lambda c: len(c["special_values"])),
        "resolve-deeper": ("/resolve", "", lambda c: len(c["deeper"])),
        "resolve-lost": ("/resolve", "", lambda c: len(c["lost"])),
        "resolve-parentless": ("/resolve", "", lambda c: len(c["parentless"])),
        "resolve-flowdown": ("/resolve", "", lambda c: sum(
            len(g.unreviewed) + len(g.implement) + len(g.not_applicable) for g in c["groups"])),
        "superseded": ("/superseded", "", lambda c: len(c["view"].rows)),
        "glossary": ("/glossary", "", lambda c: len(c["glossary"])),
        "changes": ("/changes", "", lambda c: len(c["changes"])),
    }


def _read(response, fmt):
    """The downloaded table as a list of rows of strings, header first."""
    if fmt == "csv":
        assert response.content.startswith(codecs.BOM_UTF8)  # so Excel reads it as UTF-8
        return RFC4180.read_rows(response.content.decode("utf-8-sig"))
    sheet = load_workbook(io.BytesIO(response.content)).active
    return [["" if cell is None else str(cell) for cell in row] for row in sheet.iter_rows(values_only=True)]


def _download(client, world, name, fmt="csv", query=""):
    response = client.get(f"{world['base']}/export/table/{name}.{fmt}" + (f"?{query}" if query else ""))
    assert response.status_code == 200, response.text[:300]
    return response


def _as_dicts(rows):
    header, *body = rows
    return [dict(zip(header, row)) for row in body]


@pytest.mark.parametrize("name", list(table_exports.TABLES))
def test_every_table_downloads_as_csv_and_xlsx_with_the_rows_of_its_page(client, world, name):
    path, query, expected = _expected_rows(world)[name]  # a new table needs an entry here
    page = client.get(world["base"] + path)
    wanted = expected(page.context)
    assert wanted > 0, "the fixture should give every table something to export"
    # The page offers both downloads (the requirements one with its document).
    assert f"/export/table/{name}.csv" in page.text and f"/export/table/{name}.xlsx" in page.text

    tables = {}
    for fmt in ("csv", "xlsx"):
        response = _download(client, world, name, fmt, query)
        assert response.headers["content-type"].startswith(table_exports.FORMATS[fmt])
        disposition = response.headers["content-disposition"]
        assert disposition.startswith('attachment; filename="X_') and disposition.endswith(f'.{fmt}"')
        tables[fmt] = _read(response, fmt)

    assert len(tables["csv"]) == wanted + 1  # the header and one row per row the page shows
    assert tables["csv"] == tables["xlsx"]
    assert all(len(row) == len(tables["csv"][0]) for row in tables["csv"])


def test_the_requirements_download_follows_the_pages_filters_and_sort(client, world):
    sys_id = world["docs"]["sys"].id
    page_url = f"{world['base']}/documents/{sys_id}/requirements"
    queries = [
        "", "status=all", "status=deleted", "q=System", "q=S-&sort=compliance&dir=desc",
        "status=all&sort=title&dir=asc", "status=all&group=applicability",
    ]
    for query in queries:
        context = client.get(f"{page_url}?{query}").context
        shown = [r for _, group in context["req_groups"] for r in group] if context["grouped"] \
            else context["requirements"]
        rows = _as_dicts(_read(_download(client, world, "requirements", "csv", f"document_id={sys_id}&{query}"), "csv"))
        assert [row["ID"] for row in rows] == [r.req_key for r in shown], query
    # The superseded default ("all") and the filters are not the same table:
    assert len(client.get(f"{page_url}?status=all").context["requirements"]) > len(
        client.get(page_url).context["requirements"]
    )


def test_the_requirements_download_carries_links_and_traced_values(db, client, world):
    rows = {}
    for label in ("sys", "sw"):
        document_id = world["docs"][label].id
        rows.update({r["ID"]: r for r in _as_dicts(_read(
            _download(client, world, "requirements", "csv", f"document_id={document_id}&status=all"), "csv"))})
    assert (rows["S-1"]["ParentID"], rows["S-1"]["Children"]) == ("M-1", "W-1 W-3 W-6")
    assert rows["S-2"]["ParentID"] == "M-1 UNKNOWN-7"  # resolved parents, then external ones
    assert (rows["S-3"]["Status"], rows["S-1"]["Status"]) == ("deleted", "active")

    traced = compute_traced_values(db, world["project"])
    by_key = {r.req_key: r for r in db.query(Requirement).filter_by(project_id=world["project"].id)}
    seen = set()
    for key, row in rows.items():
        t = traced.get(by_key[key].id)
        expected = ("", "", "", "") if t is None else (
            t.up_applicability, t.up_compliance, t.down_applicability, t.down_compliance)
        got = (row["Appl. ↑"], row["Comp. ↑"], row["Appl. ↓"], row["Comp. ↓"])
        assert got == expected, key
        seen.update(i for i, v in enumerate(got) if v)
    assert seen == {0, 1, 2, 3}, "the fixture should exercise all four traced columns"


def test_the_documents_download_counts_what_the_overview_counts(client, world):
    rows = {r["Label"]: r for r in _as_dicts(_read(_download(client, world, "documents"), "csv"))}
    assert (rows["sys"]["Active"], rows["sys"]["Deleted"]) == ("3", "1")
    assert (rows["old"]["Superseded by"], rows["mission"]["Level"]) == ("sys", "0")


def test_the_trace_matrix_carries_the_markers_the_page_shows(client, world):
    rows = {r["RequirementID"]: r for r in _as_dicts(_read(_download(client, world, "trace"), "csv"))}
    assert rows["S-2"]["External"].split() == ["CUST-1", "UNKNOWN-7"]  # unresolved parents on the path
    assert rows["W-4"]["Level 1 (sys)"] == "S-3 [DELETED]"  # a deleted ancestor
    assert "W-6 [DELETED]" in rows  # a deleted leaf keeps its row
    assert (rows["W-3"]["Compliance ↓"], rows["W-3"]["Applicability ↓"]) == ("NC", "Y")  # grey values on the page
    assert rows["W-3"]["Leaf Document"] == "sw"
    # The address the trace CSV had before every table got one still works.
    old = client.get(f"{world['base']}/export/trace.csv")
    assert old.content == _download(client, world, "trace").content


def test_the_trace_matrix_follows_the_output_settings(db, client, world):
    world["project"].output_vocabulary = '{"preset": "ana"}'
    db.commit()
    rows = {r["RequirementID"]: r for r in _as_dicts(_read(_download(client, world, "trace"), "csv"))}
    assert rows["W-2"]["Applicability"] == "A"  # written in the A/NA vocabulary...
    assert rows["W-3"]["Applicability ↓"] == "Y"  # ...traced values as the page shows them


def test_xlsx_has_a_bold_frozen_header_and_sensible_widths(client, world):
    sys_id = world["docs"]["sys"].id
    sheet = load_workbook(io.BytesIO(_download(client, world, "requirements", "xlsx", f"document_id={sys_id}").content)).active
    assert sheet.freeze_panes == "A2"
    assert sheet.title == "requirements_sys"
    assert all(cell.font.bold for cell in sheet[1]) and not any(cell.font.bold for cell in sheet[2])
    widths = [sheet.column_dimensions[get_column_letter(i)].width for i in range(1, sheet.max_column + 1)]
    assert all(8 <= w <= 60 for w in widths)
    assert widths[sheet[1].index(next(c for c in sheet[1] if c.value == "Definition"))] > widths[0]


def test_formula_looking_text_stays_as_written_and_control_characters_survive(db, client, world, tmp_path):
    sys_id = world["docs"]["sys"].id
    reqs = {r.req_key: r for r in db.query(Requirement).filter_by(project_id=world["project"].id)}
    reqs["S-1"].definition = "=1+1"
    reqs["S-2"].definition = "bell\x07 and vertical\x0btab"
    db.commit()
    xlsx = _download(client, world, "requirements", "xlsx", f"document_id={sys_id}").content
    sheet = load_workbook(io.BytesIO(xlsx)).active
    definitions = {row[1].value: row[4] for row in sheet.iter_rows(min_row=2)}  # ID -> Definition cell
    assert (definitions["S-1"].value, definitions["S-1"].data_type) == ("=1+1", "s")
    # Written as the CLI writes them (_xHHHH_), so the CLI reads them back.
    assert definitions["S-2"].value == "bell_x0007_ and vertical_x000B_tab"
    (tmp_path / "t.xlsx").write_bytes(xlsx)
    read_back = dict(zip(*(rm().read_table(tmp_path / "t.xlsx")[c] for c in ("ID", "Definition"))))
    assert read_back["S-2"] == "bell\x07 and vertical\x0btab"
    rows = _as_dicts(_read(_download(client, world, "requirements", "csv", f"document_id={sys_id}"), "csv"))
    assert {r["ID"]: r["Definition"] for r in rows}["S-1"] == "=1+1"  # the Export page says so
    assert "may read one starting with =, +, - or @ as a formula" in client.get(world["base"] + "/export").text


def test_the_change_log_download_is_not_cut_off_where_the_page_is(db, client, world):
    req = db.query(Requirement).filter_by(project_id=world["project"].id, req_key="S-1").one()
    db.add_all(
        ChangeRecord(project_id=world["project"].id, requirement_id=req.id, req_key=req.req_key,
                     field="Notes", old_value=str(i), new_value=str(i + 1))
        for i in range(520)
    )
    db.commit()
    total = db.query(ChangeRecord).count()
    assert len(client.get(f"{world['base']}/changes").context["changes"]) == 500
    assert len(_read(_download(client, world, "changes"), "csv")) == total + 1
    # ...and it filters like the page does.
    filtered = _read(_download(client, world, "changes", "csv", "q=S-1"), "csv")
    assert len(filtered) == db.query(ChangeRecord).filter(ChangeRecord.req_key.like("%S-1%")).count() + 1


def test_a_flowdown_download_can_be_limited_to_one_document(client, world):
    groups = client.get(f"{world['base']}/resolve").context["groups"]
    for group in groups:
        rows = _as_dicts(_read(_download(
            client, world, "resolve-flowdown", "csv", f"document_id={group.document.id}"), "csv"))
        assert len(rows) == len(group.unreviewed) + len(group.implement) + len(group.not_applicable)
        assert {r["Document"] for r in rows} <= {group.document.label}


def test_a_legacy_decision_or_resolution_value_downloads_as_written(client, db, world):
    """A value from before the label set changed is shown raw, not a 500."""
    from rm_sprint.models import ParentKeyDecision

    db.add(ParentKeyDecision(project_id=world["project"].id, parent_key="UNKNOWN-7", decision="legacy"))
    db.query(Requirement).filter_by(project_id=world["project"].id, req_key="S-2").one().resolution = "retired"
    db.commit()
    parents = _as_dicts(_read(_download(client, world, "resolve-parents"), "csv"))
    assert [r["Status"] for r in parents if r["Parent key"] == "UNKNOWN-7"] == ["legacy"]
    flowdown = _as_dicts(_read(_download(client, world, "resolve-flowdown"), "csv"))
    assert [r["Status"] for r in flowdown if r["ID"] == "S-2"] == ["retired"]
    s2 = db.query(Requirement).filter_by(project_id=world["project"].id, req_key="S-2").one()
    response = client.post(f"{world['base']}/requirements/{s2.id}/resolution", data={"resolution": "implement"},
                           follow_redirects=False)  # changing a legacy value records it as it was
    assert response.status_code == 303 and "err=" not in response.headers["location"]


def test_the_download_links_carry_the_pages_own_query_but_not_its_flash(client, world):
    sys_id = world["docs"]["sys"].id
    html = client.get(f"{world['base']}/documents/{sys_id}/requirements?status=all&q=S&msg=Saved").text
    assert f"/export/table/requirements.csv?document_id={sys_id}&amp;q=S&amp;status=all\"" in html
    assert "export/table/requirements.xlsx?document_id" in html


def test_unknown_tables_formats_and_documents_are_refused(client, chain):
    base = f"/projects/{chain['project'].slug}/export/table"
    assert client.get(f"{base}/nope.csv").status_code == 404
    assert client.get(f"{base}/glossary.pdf").status_code == 404
    for url in (f"{base}/requirements.csv", f"{base}/requirements.csv?document_id=99999",
                f"{base}/superseded.csv",  # no document / no such document / nothing superseded
                f"{base}/requirements.csv?document_id=%C2%B2",  # "²".isdigit() is True
                f"{base}/resolve-flowdown.csv?document_id={10 ** 30}",  # too large for SQLite
                f"/projects/{chain['project'].slug}/export/csv?document_id={10 ** 30}"):
        refused = client.get(url, follow_redirects=False)
        assert refused.status_code == 303 and "err=" in refused.headers["location"], url

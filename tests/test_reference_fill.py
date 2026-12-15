"""The reference fill: a source file written back in its own format with one
column refreshed from the trace (cfg section [reference_fill]). Inputs are
built in tmp_path."""

import logging

import pytest
from openpyxl import Workbook, load_workbook

import requirements_cli
from requirements_tracer import run_trace
from utils.tracer.config import load_config
from utils.tracer.loader import load_requirements, parent_ids
from utils.tracer.reference_fill import reference_cell, refill_source

OWN = (
    "Cat;N;Text;ReferenceId\n"
    "A;1;{Text; with a semicolon};M-1, T-1\n"   # a parent and its ancestor
    "A;2;{Braces kept};T-2\n"                   # a deleted parent
    "\n"
    "B;1;Third;created\n"                       # no parent by design
    "B;2;Fourth;\n"                             # nothing found
    ";;;\n"                                     # every template placeholder blank: no ID
    "B;3;Fifth;M-1 m-2\n"                       # two leaf parents, one a case variant
)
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


def _project(tmp_path, output="own_refreshed.csv_SEMICOLON", output_dir="out", column="ReferenceId"):
    (tmp_path / "top.csv").write_text("RequirementID;ParentID;Title\nT-1;;Top\nT-2;;[DELETED] withdrawn\n")
    (tmp_path / "mid.csv").write_text("RequirementID;ParentID;Title\nM-1;T-1;Mid\nM-2;T-1;Mid\n")
    (tmp_path / "own.csv_SEMICOLON").write_text(OWN)
    cfg = tmp_path / "c.cfg"
    cfg.write_text(
        f"[general]\noutput_dir = {output_dir}\n"
        "[sources]\nTOP = top.csv\nMID = mid.csv\nOWN = own.csv_SEMICOLON\n"
        "[hierarchy]\norder = TOP, MID, OWN\n[transforms]\nOWN = R-{Cat}-{N}\n"
        f"[reference_fill]\nsource = OWN\ncolumn = {column}\noutput = {output}\n"
    )
    return load_config(str(cfg))


def test_trace_writes_the_source_back_with_the_reference_column_refreshed(tmp_path):
    assert run_trace(_project(tmp_path)) == 0
    assert (tmp_path / "out" / "own_refreshed.csv_SEMICOLON").read_text() == FILLED
    assert (tmp_path / "own.csv_SEMICOLON").read_text() == OWN


def test_the_refreshed_file_refreshes_to_itself(tmp_path, caplog):
    """Read back, "T-2 [DELETED]" names T-2 and nothing else (no warning about
    "[DELETED]"); the Untraced requirement is reported once, not also as text
    that is not an identifier."""
    config = _project(tmp_path)
    (tmp_path / "own.csv_SEMICOLON").write_text(FILLED)
    with caplog.at_level(logging.WARNING):
        assert run_trace(config) == 0
    assert (tmp_path / "out" / "own_refreshed.csv_SEMICOLON").read_text() == FILLED
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert [w for w in warnings if "not an identifier" in w] == []
    assert len([w for w in warnings if "R-B-2" in w]) == 1


def test_a_deleted_mark_in_a_parent_cell_is_not_a_token():
    assert parent_ids("T-2 [DELETED], M-1 [deleted]") == ["T-2", "M-1"]


def test_a_row_with_every_template_placeholder_blank_has_no_id(tmp_path):
    """A spacer row used to become the requirement "R--"."""
    (tmp_path / "own.csv_SEMICOLON").write_text(OWN)
    entries = load_requirements(str(tmp_path / "own.csv_SEMICOLON"), None, "OWN", "R-{Cat}-{N}")
    assert [e["requirement"].requirement_id for e in entries] == ["R-A-1", "R-A-2", "R-B-1", "R-B-2", "R-B-3"]


def test_a_failed_fill_fails_the_pipeline_and_names_the_file_not_refreshed(tmp_path, monkeypatch, caplog):
    """A previous round's file must not pass for this round's."""
    monkeypatch.setattr("processors.excel_processor.debug_input", lambda *a: "skip")
    monkeypatch.chdir(tmp_path)  # FileCache writes .cache/ into the working directory
    _project(tmp_path, column="Parent")
    earlier = tmp_path / "out" / "own_refreshed.csv_SEMICOLON"
    earlier.parent.mkdir()
    earlier.write_text("an earlier round\n")
    with caplog.at_level(logging.ERROR):
        assert requirements_cli.main(["pipeline", "-c", str(tmp_path / "c.cfg")]) != 0
    assert earlier.read_text() == "an earlier round\n"
    [error] = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert "own_refreshed.csv_SEMICOLON was NOT refreshed" in error
    assert "no column 'Parent'" in error


def test_the_fill_finds_the_id_column_the_normalize_step_was_told_about(tmp_path, monkeypatch):
    """No ID template, and a header RM's aliases do not know: the answer given for
    it at the normalize step (cached) names the ID column the fill must use."""
    from utils import FileCache

    def refuse(*args):
        raise AssertionError("the cached answers cover every column")

    monkeypatch.setattr("processors.excel_processor.debug_input", refuse)
    monkeypatch.chdir(tmp_path)  # FileCache writes .cache/ into the working directory
    (tmp_path / "top.csv").write_text("RequirementID;ParentID;Title\nT-1;;Top\n")
    (tmp_path / "own.csv").write_text("Item Code;ParentID;Title;Refs\nO-1;T-1;One;old\n")
    (tmp_path / "c.cfg").write_text(
        "[general]\noutput_dir = out\n[sources]\nTOP = top.csv\nOWN = own.csv\n"
        "[hierarchy]\norder = TOP, OWN\n[reference_fill]\nsource = OWN\ncolumn = Refs\noutput = own_refreshed.csv\n"
    )
    FileCache().save_choices(str(tmp_path / "own.csv"), column_mappings={"item code": "RequirementID", "refs": "skip"})
    assert requirements_cli.main(["pipeline", "-c", str(tmp_path / "c.cfg")]) == 0
    assert (tmp_path / "out" / "own_refreshed.csv").read_text() == "Item Code;ParentID;Title;Refs\nO-1;T-1;One;T-1\n"


def test_a_parent_named_with_its_grandparent_keeps_only_the_parent(tmp_path):
    """The leaf rule is transitive: M-1, which the row does not name, still
    makes T-1 an ancestor of L-1."""
    for name, rows in {"top": "T-1;", "mid": "M-1;T-1", "low": "L-1;M-1"}.items():
        (tmp_path / f"{name}.csv").write_text(f"RequirementID;ParentID\n{rows}\n")
    (tmp_path / "own.csv").write_text("RequirementID;ReferenceId\nO-1;L-1 T-1\n")
    (tmp_path / "c.cfg").write_text(
        "[sources]\nTOP = top.csv\nMID = mid.csv\nLOW = low.csv\nOWN = own.csv\n"
        "[hierarchy]\norder = TOP, MID, LOW, OWN\n[reference_fill]\nsource = OWN\ncolumn = ReferenceId\n"
        "output = own_refreshed.csv\n"
    )
    assert run_trace(load_config(str(tmp_path / "c.cfg"))) == 0
    assert (tmp_path / "output" / "own_refreshed.csv").read_text() == "RequirementID;ReferenceId\nO-1;L-1\n"


def test_the_source_is_never_overwritten(tmp_path):
    assert run_trace(_project(tmp_path, output="own.csv_SEMICOLON", output_dir=".")) == 1
    assert (tmp_path / "own.csv_SEMICOLON").read_text() == OWN


def test_a_column_the_source_does_not_have_is_refused(tmp_path):
    (tmp_path / "own.csv_SEMICOLON").write_text(OWN)
    with pytest.raises(ValueError, match="Parent.*ReferenceId"):
        refill_source(tmp_path / "own.csv_SEMICOLON", "Parent", lambda ids: "", id_template="R-{Cat}-{N}")


def test_xlsx_keeps_its_sheets_and_every_other_cell(tmp_path):
    wb = Workbook()
    wb.active.title = "Cover"
    wb.active["A1"] = "not requirements"
    ws = wb.create_sheet("Reqs")
    for row in (["ID", "Text", "Ref"], [1001, "one", "old"], [], ["X-2", "two", None]):
        ws.append(row)
    wb.save(tmp_path / "s.xlsx")

    content = refill_source(tmp_path / "s.xlsx", "Ref", lambda ids: "+".join(ids) + "!", sheet="Reqs")
    (tmp_path / "out.xlsx").write_bytes(content)
    out = load_workbook(tmp_path / "out.xlsx")
    assert out.sheetnames == ["Cover", "Reqs"]
    assert out["Cover"]["A1"].value == "not requirements"
    assert [[c.value for c in row] for row in out["Reqs"].iter_rows()] == [
        ["ID", "Text", "Ref"], [1001, "one", "1001!"], [None, None, None], ["X-2", "two", "X-2!"],
    ]


def test_csv_keeps_its_delimiter_and_quoting(tmp_path):
    (tmp_path / "s.csv").write_text('ID,Text,Ref\nA-1,"one, two",x\nA-2,three,\n')
    content = refill_source(tmp_path / "s.csv", "ref", lambda ids: ids[0] + "!")
    assert content.decode() == 'ID,Text,Ref\nA-1,"one, two",A-1!\nA-2,three,A-2!\n'


def test_a_cycle_among_the_ancestors_keeps_them_all():
    children = {"A": {"B"}, "B": {"A"}}
    assert reference_cell({"B", "A"}, lambda a: children.get(a, ()), lambda a: False, False) == "A, B"


def test_rows_above_the_header_are_kept_and_skipped(tmp_path):
    """A specification sheet opens with a title block: the table starts at its
    header row, and the rows above it are written back untouched."""
    wb = Workbook()
    for row in (["ASW REQUIREMENTS", None, None], ["ID", "Text", "Ref"], ["A-1", "one", "old"]):
        wb.active.append(row)
    wb.save(tmp_path / "s.xlsx")
    content = refill_source(tmp_path / "s.xlsx", "Ref", lambda ids: ids[0] + "!", header_row=2)
    (tmp_path / "out.xlsx").write_bytes(content)
    assert [[c.value for c in row] for row in load_workbook(tmp_path / "out.xlsx").active.iter_rows()] == [
        ["ASW REQUIREMENTS", None, None], ["ID", "Text", "Ref"], ["A-1", "one", "A-1!"],
    ]

    (tmp_path / "s.csv").write_text("Exported 2026-12-15\nID,Text,Ref\nA-1,one,x\n")
    assert refill_source(tmp_path / "s.csv", "Ref", lambda ids: ids[0] + "!", header_row=2).decode() == (
        "Exported 2026-12-15\nID,Text,Ref\nA-1,one,A-1!\n"
    )
    (tmp_path / "own.csv_SEMICOLON").write_text("% typeset by csvsimple\n" + OWN)
    content = refill_source(tmp_path / "own.csv_SEMICOLON", "ReferenceId", lambda ids: "R", id_template="R-{Cat}-{N}",
                            header_row=2).decode()
    assert content.startswith("% typeset by csvsimple\nCat;N;Text;ReferenceId\nA;1;{Text; with a semicolon};R\n")

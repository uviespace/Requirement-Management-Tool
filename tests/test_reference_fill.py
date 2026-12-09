"""The reference fill: a source file written back in its own format with one
column refreshed from the trace (cfg section [reference_fill]). Inputs are
built in tmp_path."""

import pytest
from openpyxl import Workbook, load_workbook

from requirements_tracer import run_trace
from utils.tracer.config import load_config
from utils.tracer.reference_fill import reference_cell, refill_source

OWN = (
    "Cat;N;Text;ReferenceId\n"
    "A;1;{Text; with a semicolon};M-1, T-1\n"   # a parent and its ancestor
    "A;2;{Braces kept};T-2\n"                   # a deleted parent
    "\n"
    "B;1;Third;created\n"                       # no parent by design
    "B;2;Fourth;\n"                             # nothing found
    "B;3;Fifth;M-1 m-2\n"                       # two leaf parents, one a case variant
)
FILLED = (
    "Cat;N;Text;ReferenceId\n"
    "A;1;{Text; with a semicolon};M-1\n"
    "A;2;{Braces kept};T-2 [DELETED]\n"
    "\n"
    "B;1;Third;Created\n"
    "B;2;Fourth;Untraced\n"
    "B;3;Fifth;M-1, M-2\n"
)


def _project(tmp_path, output="own_refreshed.csv_SEMICOLON", output_dir="out"):
    (tmp_path / "top.csv").write_text("RequirementID;ParentID;Title\nT-1;;Top\nT-2;;[DELETED] withdrawn\n")
    (tmp_path / "mid.csv").write_text("RequirementID;ParentID;Title\nM-1;T-1;Mid\nM-2;T-1;Mid\n")
    (tmp_path / "own.csv_SEMICOLON").write_text(OWN)
    cfg = tmp_path / "c.cfg"
    cfg.write_text(
        f"[general]\noutput_dir = {output_dir}\n"
        "[sources]\nTOP = top.csv\nMID = mid.csv\nOWN = own.csv_SEMICOLON\n"
        "[hierarchy]\norder = TOP, MID, OWN\n[transforms]\nOWN = R-{Cat}-{N}\n"
        f"[reference_fill]\nsource = OWN\ncolumn = ReferenceId\noutput = {output}\n"
    )
    return load_config(str(cfg))


def test_trace_writes_the_source_back_with_the_reference_column_refreshed(tmp_path):
    assert run_trace(_project(tmp_path)) == 0
    assert (tmp_path / "out" / "own_refreshed.csv_SEMICOLON").read_text() == FILLED
    assert (tmp_path / "own.csv_SEMICOLON").read_text() == OWN


def test_the_refreshed_file_refreshes_to_itself(tmp_path):
    config = _project(tmp_path)
    (tmp_path / "own.csv_SEMICOLON").write_text(FILLED)
    assert run_trace(config) == 0
    assert (tmp_path / "out" / "own_refreshed.csv_SEMICOLON").read_text() == FILLED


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

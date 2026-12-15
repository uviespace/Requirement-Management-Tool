"""One regression test per fixed core bug, named after its row in the
2026-12-07 review (section 1). Inputs are built in tmp_path."""

import logging
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from processors.excel_processor import ExcelProcessor
from processors.pdf_extract import PDFProcessor
from utils.base_processor import Requirement
from utils.cache import FileCache
from utils.text_processing import clean_cell_value
from utils.tracer.loader import load_requirements
from utils.tracer.tracer import RequirementsTracer
import compliance_matrix
from requirements_processor import process_from_config
from requirements_tracer import run_trace
from utils.io_helpers import read_table
from utils.tracer.pipeline import run_normalize_and_trace, write_generated_trace_config
from utils.tracer.config import load_config


@pytest.fixture
def skip_prompts(monkeypatch):
    """Answer every column-mapping prompt with 'skip'."""
    monkeypatch.setattr("processors.excel_processor.debug_input", lambda *a: "skip")


def _csv(path, text, encoding="utf-8"):
    path.write_bytes(text.encode(encoding))
    return path


def _entries(label, rows, deleted=()):
    """Loader-style entries from (RequirementID, ParentID) pairs."""
    return [
        {
            "requirement": Requirement(requirement_id=rid, parent_id=pid),
            "deleted": "Notes" if rid in deleted else "",
            "label": label,
        }
        for rid, pid in rows
    ]


def _tracer(levels, extra=None):
    tracer = RequirementsTracer()
    for label, rows in levels.items():
        tracer.add_source(_entries(label, rows))
    tracer.set_hierarchy(list(levels))
    if extra:
        tracer.link_extra(extra)
    return tracer


def test_1_1_extra_link_takes_only_its_parents_ancestry():
    tracer = _tracer(
        {
            "L0": [("TOP-1", "")],
            "L1": [("MID-1", "TOP-1"), ("MID-2", "TOP-1")],
            "L2": [("LEAF-1", "MID-1"), ("LEAF-2", "MID-2")],
        },
        extra=_entries("X", [("X-1", "MID-1")]),
    )
    ancestry = tracer.trace()
    assert ancestry["X"] == {"X-1 [via MID-1]": {1: "MID-1", 0: "TOP-1"}}
    assert set(tracer.filter_redundant(ancestry)[2]) == {"LEAF-1", "LEAF-2"}


def test_1_2_unicode_is_kept_and_only_control_characters_dropped():
    text = "10 µs at -20 °C, 5 Ω, ß ≈ α ≤ 4.2 × 10⁻⁶"
    assert clean_cell_value(text) == text
    assert clean_cell_value("e\u0301") == "\u00e9"  # NFC: e + combining acute -> é
    assert clean_cell_value("a\x00b\x07c\x1b") == "abc"
    assert clean_cell_value("one\r\ntwo\rthree\nfour") == "one\ntwo\nthree\nfour"


def test_1_3_numeric_cells_stay_text(tmp_path, skip_prompts):
    xlsx = tmp_path / "num.xlsx"
    pd.DataFrame(
        {"RequirementID": ["A", "B"], "ParentID": [1001, None], "Cat": ["GEN", None]}
    ).to_excel(xlsx, index=False)

    reqs = ExcelProcessor(cache=None).extract_requirements(
        xlsx, id_template="R-{Cat}-{RequirementID}"
    )
    assert [r.parent_id for r in reqs] == ["1001", ""]
    assert [r.requirement_id for r in reqs] == ["R-GEN-A", "R--B"]

    entries = load_requirements(str(xlsx), None, "L")
    assert [e["requirement"].parent_id for e in entries] == ["1001", ""]


def test_1_4_na_like_strings_are_values_not_blanks(tmp_path):
    text = "RequirementID;ParentID;Compliance\nA;P;N/A\nB;P;NA\nC;P;None\nD;P;null\n"
    src = _csv(tmp_path / "na.csv", text)
    expected = ["N/A", "NA", "None", "null"]

    assert [r.compliance for r in ExcelProcessor(cache=None).extract_requirements(src)] == expected
    assert [e["requirement"].compliance for e in load_requirements(str(src), None, "L")] == expected
    assert compliance_matrix._load_df(src)["Compliance"].tolist() == expected

    xlsx = tmp_path / "na.xlsx"
    pd.read_csv(src, sep=";", dtype=str, keep_default_na=False).to_excel(xlsx, index=False)
    assert compliance_matrix._load_df(xlsx)["Compliance"].tolist() == expected


def test_1_5_later_alias_does_not_overwrite_an_earlier_column(tmp_path, monkeypatch):
    src = _csv(tmp_path / "dup.csv", "Parent ID;Source;ID\nP-1;DOC-7;A\n")
    asked = []

    def answer(prompt):
        asked.append(prompt)
        return "Notes"

    monkeypatch.setattr("processors.excel_processor.debug_input", answer)
    [req] = ExcelProcessor(cache=None).extract_requirements(src)
    assert (req.parent_id, req.notes, req.requirement_id) == ("P-1", "DOC-7", "A")
    assert len(asked) == 1 and "'source'" in asked[0]


def test_1_6_csv_delimiter_is_sniffed_and_cp1252_is_read(tmp_path):
    comma = _csv(tmp_path / "comma.csv", "RequirementID,ParentID,Definition\nA,P,at 20 °C\n")
    reqs = ExcelProcessor(cache=None).extract_requirements(comma)
    assert [(r.requirement_id, r.definition) for r in reqs] == [("A", "at 20 °C")]

    legacy = _csv(
        tmp_path / "legacy.csv", "RequirementID;ParentID;Definition\nA;P;at 20 °C\n", "cp1252"
    )
    reqs = ExcelProcessor(cache=None).extract_requirements(legacy)
    assert [(r.requirement_id, r.definition) for r in reqs] == [("A", "at 20 °C")]


@pytest.mark.parametrize("interrupt", [EOFError, KeyboardInterrupt])
def test_1_7_eof_or_ctrl_c_at_a_prompt_aborts_and_is_not_cached(tmp_path, monkeypatch, interrupt):
    src = _csv(tmp_path / "eof.csv", "RequirementID;Odd\nA;x\n")
    cache = FileCache(cache_dir=tmp_path / "cache")

    def no_answer(prompt):
        raise interrupt

    monkeypatch.setattr("builtins.input", no_answer)
    with pytest.raises(KeyboardInterrupt):
        ExcelProcessor(cache).extract_requirements(src)
    assert "column_mappings" not in cache.get_choices(str(src))


def _keyword_pdf(path, pages):
    """A PDF in the keyword-line layout, one page per text."""
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((72, 72), text)
    doc.save(path)
    doc.close()
    return path


def test_1_8_pdf_page_start_is_not_cut(tmp_path):
    pdf = _keyword_pdf(tmp_path / "spec.pdf", [
        f"ID : APP-00{n}\nObject Type : Requirement\n"
        f"The software shall do thing {n}.\nCompliance Comment : none"
        for n in (1, 2)
    ])
    reqs = PDFProcessor(cache=None).extract_requirements(pdf)
    assert [r.requirement_id for r in reqs] == ["APP-001", "APP-002"]


def test_1_9_pdf_keyword_inside_a_line_is_not_a_field(tmp_path):
    pdf = _keyword_pdf(tmp_path / "spec.pdf", [
        "ID : APP-001\nObject Type : Requirement\n"
        "The APID : 0x1A3 shall be used.\nCompliance Comment : none"
    ])
    [req] = PDFProcessor(cache=None).extract_requirements(pdf)
    assert req.requirement_id == "APP-001"
    assert req.definition == "The APID : 0x1A3 shall be used."


def test_6b_pdf_block_with_a_mangled_end_label_is_kept_and_warned(tmp_path, caplog):
    pdf = _keyword_pdf(tmp_path / "spec.pdf", [
        "ID : APP-001\nObject Type : Requirement\nThe software shall do one.\n"
        "Compliance Coment : none\n"
        "ID : APP-002\nObject Type : Requirement\nThe software shall do two.\n"
        "Compliance Comment : none"
    ])
    with caplog.at_level(logging.WARNING):
        reqs = PDFProcessor(cache=None).extract_requirements(pdf)
    assert [r.requirement_id for r in reqs] == ["APP-001", "APP-002"]
    assert reqs[0].definition.startswith("The software shall do one.")
    assert [m for m in caplog.messages if "APP-001" in m and "end label" in m]
    assert not [m for m in caplog.messages if "APP-002" in m]


def test_6b_pdf_last_block_without_an_end_label_is_kept_and_warned(tmp_path, caplog):
    pdf = _keyword_pdf(tmp_path / "spec.pdf", [
        "ID : APP-001\nObject Type : Requirement\nThe software shall do one."
    ])
    with caplog.at_level(logging.WARNING):
        [req] = PDFProcessor(cache=None).extract_requirements(pdf)
    assert req.requirement_id == "APP-001"
    assert [m for m in caplog.messages if "APP-001" in m and "end label" in m]


def test_6b_pdf_end_label_mentioned_in_a_line_does_not_end_the_block(tmp_path):
    pdf = _keyword_pdf(tmp_path / "spec.pdf", [
        "ID : APP-001\nObject Type : Requirement\n"
        "See the Compliance Comment : field\nfor the rest of this text.\n"
        "Compliance Comment : none"
    ])
    [req] = PDFProcessor(cache=None).extract_requirements(pdf)
    assert req.definition == "See the Compliance Comment : field for the rest of this text."


def test_final_pdf_lines_after_the_end_label_stay_in_its_field(tmp_path):
    """A multi-line Compliance Comment is kept whole, up to the next ID, even
    when a line looks like a label: over-capture shows, a silent drop does not."""
    pdf = _keyword_pdf(tmp_path / "spec.pdf", [
        "ID : APP-001\nObject Type : Requirement\nThe software shall do one.\nCompliance : C\n"
        "Compliance Comment : Compliant by design,\nsee analysis AN-12 section 4.\nCompliance : PC\n"
        "ID : APP-002\nObject Type : Requirement\nThe software shall do two.\n"
        "Compliance Comment : none"
    ])
    reqs = PDFProcessor(cache=None).extract_requirements(pdf)
    assert [(r.requirement_id, r.compliance) for r in reqs] == [("APP-001", "C"), ("APP-002", "")]
    assert reqs[0].compliance_notes == "Compliant by design, see analysis AN-12 section 4. Compliance : PC"
    assert reqs[1].compliance_notes == "none"


def test_1_10_filter_redundant_covers_deleted_and_same_level_parents():
    tracer = RequirementsTracer()
    tracer.add_source(
        _entries("L0", [("A-1", ""), ("B-1", "A-1"), ("OLD-1", "")], deleted={"OLD-1"})
    )
    tracer.add_source(_entries("L1", [("C-1", "OLD-1")]))
    tracer.set_hierarchy(["L0", "L1"])
    kept = tracer.filter_redundant(tracer.trace())
    assert set(kept[0]) == {"B-1"}
    assert set(kept[1]) == {"C-1"}


def test_1_11_duplicate_requirement_id_keeps_the_first_and_warns(caplog):
    tracer = RequirementsTracer()
    tracer.add_source(_entries("L0", [("R-1", "")]))
    with caplog.at_level(logging.WARNING):
        added = tracer.add_source(_entries("L1", [("R-1", "X-9")]))
    assert added == 0
    assert tracer.all_requirements["R-1"]["file_label"] == "L0"
    assert tracer.all_requirements["R-1"]["Requirement"].parent_id == ""
    assert "R-1" in caplog.text

    # An extra-link duplicate does not lend its parents to the kept requirement
    tracer = _tracer({"L0": [("R-1", "")]}, extra=_entries("X", [("R-1", "P-9")]))
    assert tracer.trace()["L0"]["R-1"] == {}


_HASH_SEED_SCRIPT = """
import sys
from utils.base_processor import Requirement
from utils.tracer.tracer import RequirementsTracer
from utils.tracer.exporter import build_ancestry_dataframe

def entries(label, rows):
    return [{"requirement": Requirement(requirement_id=r, parent_id=p), "deleted": "",
             "label": label} for r, p in rows]

tracer = RequirementsTracer()
tracer.add_source(entries("L0", [("P-" + c, "") for c in "ABCDEFGH"]))
tracer.add_source(entries("L1", [("C-1", " ".join("P-" + c for c in "HGFEDCBA"))]))
tracer.set_hierarchy(["L0", "L1"])
tracer.link_extra(entries("X", [("X-1", "P-A P-B P-C P-D EXT-1 EXT-2 EXT-3")]))
ancestry = tracer.filter_redundant(tracer.trace())
sys.stdout.write(build_ancestry_dataframe(tracer, ancestry).to_csv(index=False))
"""


def _trace_then_split(tmp_path, sources, extra=None):
    """Trace CSV sources ({label: csv text}, most abstract first), split the
    ancestry back into compliance matrices and return {label: DataFrame}."""
    files = {**sources, **(extra or {})}
    for label, text in files.items():
        _csv(tmp_path / f"{label}.csv", text)
    lines = ["[sources]"] + [f"{label} = {label}.csv" for label in sources]
    lines += ["[hierarchy]", "order = " + ", ".join(sources)]
    lines += ["[extra_links]"] + [f"{label} = {label}.csv" for label in extra or {}]
    lines += ["[export]", "ancestry_xlsx = ancestry.csv"]
    cfg = tmp_path / "trace.cfg"
    cfg.write_text("\n".join(lines) + "\n")
    out = tmp_path / "out"
    assert run_trace(load_config(str(cfg)), output_dir=str(out)) == 0
    compliance_matrix.run(
        str(cfg), str(out / "ancestry.csv"), str(out / "cm"), str(tmp_path / "none"), "csv"
    )
    return {
        label: compliance_matrix._load_df(out / "cm" / f"{label}_normalized_compliance_matrix.csv")
        for label in files
    }


def test_1_12_extra_link_parent_id_is_its_own_parents(tmp_path):
    matrices = _trace_then_split(
        tmp_path,
        {
            "L0": "RequirementID;ParentID\nTOP-1;\nTOP-2;\n",
            "L1": "RequirementID;ParentID;Notes\nMID-1;TOP-1;\nMID-2;TOP-1;Deleted\n",
        },
        extra={
            "X": "RequirementID;ParentID\n"
                 "X-1;MID-1 TOP-2\nX-2;MID-2\nX-3;Created\nX-4;MID-1 EXT-9\n"
        },
    )
    parents = dict(zip(matrices["X"]["RequirementID"], matrices["X"]["ParentID"]))
    assert parents == {
        "X-1": "MID-1\nTOP-2", "X-2": "MID-2", "X-3": "Created", "X-4": "MID-1\nEXT-9",
    }


def test_1_13_split_back_matches_the_tracers_ids(tmp_path):
    matrices = _trace_then_split(
        tmp_path,
        {
            "L0": "RequirementID;ParentID\nTOP-1;\n",
            "L1": "RequirementID;ParentID;Definition\n"
                  "ABC-A IRD 1234;TOP-1;first\nR-1 R-2;TOP-1;shared\n",
        },
    )
    rows = dict(zip(matrices["L1"]["RequirementID"], matrices["L1"]["Definition"]))
    # keyed by the trailing identifier, as a reference "ABC-A IRD 1234" names it (4b ruling)
    assert rows == {"IRD-1234": "first", "R-1": "shared", "R-2": "shared"}
    assert matrices["L0"]["RequirementID"].tolist() == ["TOP-1"]


def test_1_14_manage_config_applies_the_id_template(tmp_path, skip_prompts):
    _csv(tmp_path / "raw.csv", "Cat;N;ParentID;Title\nGEN;1;;First\n")
    cfg = tmp_path / "m.cfg"
    cfg.write_text(
        "[general]\noutput_dir = out\n[sources]\nRaw = raw.csv\n"
        "[hierarchy]\norder = Raw\n[transforms]\nRaw = R-{Cat}-{N}\n"
    )
    assert process_from_config(cfg, cache=FileCache(cache_dir=tmp_path / "cache")) == 0
    out = read_table(tmp_path / "out" / "raw_normalized.xlsx")
    assert out["RequirementID"].tolist() == ["R-GEN-1"]


def test_1_15_trace_output_does_not_depend_on_the_hash_seed():
    root = Path(__file__).resolve().parents[1]
    outputs = {
        subprocess.run(
            [sys.executable, "-c", _HASH_SEED_SCRIPT],
            cwd=root,
            env={**os.environ, "PYTHONHASHSEED": str(seed)},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in range(4)
    }
    assert len(outputs) == 1
    tracer = _tracer({"L0": [("P-B", ""), ("P-A", "")], "L1": [("C-1", "P-B P-A")]})
    assert tracer.trace()["L1"]["C-1"] == {0: "P-A\nP-B"}


def test_1_16_parent_ids_split_on_semicolons_and_keep_words_inside_ids(tmp_path):
    src = _csv(
        tmp_path / "p.csv",
        'RequirementID,ParentID\nR-1,"SYS-or-02; SYS-01 and SYS-03, the-SYS-04 (PRD TBD)"\n',
    )
    [entry] = load_requirements(str(src), None, "L")
    assert entry["requirement"].parent_id == "SYS-or-02\nSYS-01\nSYS-03\nthe-SYS-04"


def test_1_17_percent_signs_in_config_values(tmp_path):
    src_dir = tmp_path / "with%20space"
    src_dir.mkdir()
    src = _csv(src_dir / "a.csv", "RequirementID;ParentID\nA;\n").resolve()
    cfg = tmp_path / "p.cfg"
    cfg.write_text("[sources]\nA = with%20space/a.csv\n[hierarchy]\norder = A\n")
    config = load_config(str(cfg))
    assert config.sources[0].filepath == str(src)

    generated = tmp_path / "gen" / "g.cfg"
    write_generated_trace_config(generated, config)
    assert load_config(str(generated)).sources[0].filepath == str(src)


def test_1_18_numeric_header_does_not_crash(tmp_path, skip_prompts):
    xlsx = tmp_path / "hdr.xlsx"
    pd.DataFrame({"RequirementID": ["A"], 2024: ["x"]}).to_excel(xlsx, index=False)
    reqs = ExcelProcessor(cache=None).extract_requirements(xlsx)
    assert [r.requirement_id for r in reqs] == ["A"]


def test_1_20_multi_sheet_workbook_needs_a_sheet_name(tmp_path):
    xlsx = tmp_path / "two.xlsx"
    with pd.ExcelWriter(xlsx) as writer:
        for sheet, rid in (("One", "A"), ("Two", "B")):
            pd.DataFrame({"RequirementID": [rid], "ParentID": [""]}).to_excel(
                writer, sheet_name=sheet, index=False
            )
    with pytest.raises(ValueError, match="One.*Two"):
        load_requirements(str(xlsx), None, "L")
    entries = load_requirements(str(xlsx), "Two", "L")
    assert [e["requirement"].requirement_id for e in entries] == ["B"]



def _two_sheet_xlsx(path):
    with pd.ExcelWriter(path) as writer:
        for sheet in ("One", "Two"):
            pd.DataFrame({"RequirementID": ["A"]}).to_excel(writer, sheet_name=sheet, index=False)
    return path


def test_6b_a_sheet_prompt_that_raises_propagates_instead_of_looping(tmp_path, monkeypatch):
    """The GUI replaces the prompt with one that raises; the sheet prompt used to
    swallow that and ask again, forever."""
    class Asked(RuntimeError):
        pass

    def ask(prompt):
        raise Asked(prompt)

    monkeypatch.setattr("processors.excel_processor.debug_input", ask)
    with pytest.raises(Asked):
        ExcelProcessor(cache=None).extract_requirements(_two_sheet_xlsx(tmp_path / "two.xlsx"))


def test_6b_an_unanswered_sheet_prompt_aborts_the_run(tmp_path, monkeypatch):
    def eof(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    with pytest.raises(KeyboardInterrupt):
        ExcelProcessor(cache=None).extract_requirements(_two_sheet_xlsx(tmp_path / "two.xlsx"))


def test_1_21a_output_dir_is_relative_to_the_config_file(tmp_path, monkeypatch):
    sub = tmp_path / "cfgdir"
    sub.mkdir()
    _csv(sub / "a.csv", "RequirementID;ParentID\nA;\n")
    cfg = sub / "c.cfg"
    cfg.write_text("[general]\noutput_dir = out\n[sources]\nA = a.csv\n[hierarchy]\norder = A\n")
    monkeypatch.chdir(tmp_path)
    assert run_trace(load_config(str(cfg))) == 0
    assert (sub / "out" / "ancestry_trace.xlsx").exists()
    assert not (tmp_path / "out").exists()


def test_1_21b_labels_that_share_a_file_name_are_rejected(tmp_path):
    cfg = tmp_path / "c.cfg"
    cfg.write_text(
        "[sources]\nLevel 1 = a.csv\nLevel-1 = b.csv\n[hierarchy]\norder = Level 1, Level-1\n"
    )
    with pytest.raises(ValueError, match="Level 1.*Level-1"):
        load_config(str(cfg))


def test_1_21c_pipeline_normalizes_each_source_with_its_own_template(
    tmp_path, monkeypatch, skip_prompts
):
    _csv(tmp_path / "raw.csv", "Cat;N;ParentID\nGEN;1;\n")
    cfg = tmp_path / "p.cfg"
    cfg.write_text(
        "[general]\noutput_dir = out\n[sources]\nA = raw.csv\nB = raw.csv\n"
        "[hierarchy]\norder = A, B\n[transforms]\nA = A-{N}\nB = B-{N}\n"
    )
    monkeypatch.chdir(tmp_path)  # FileCache() writes .cache/ into the cwd
    run_normalize_and_trace(cfg)
    normalized = tmp_path / "out" / "normalized_for_trace"
    assert read_table(normalized / "a_normalized.xlsx")["RequirementID"].tolist() == ["A-1"]
    assert read_table(normalized / "b_normalized.xlsx")["RequirementID"].tolist() == ["B-1"]


# ── Task 4b: integration bugs found by the DEMO example set ─────────────────

def test_4b_A_csvsimple_braces_group_a_field(tmp_path):
    """A .csv_SEMICOLON file is csvsimple's format: braces group a field that
    holds the separator. Read as RFC 4180, the row was dropped (ParserError)."""
    src = _csv(
        tmp_path / "sw.csv_SEMICOLON",
        "RequirementID;ParentID;Definition\n"
        "A;P;{one; two}\n"
        'B;P;{Count the "squash count"}\n'
        "C;;plain\n",
    )
    df = read_table(src)
    assert df["Definition"].tolist() == ["one; two", 'Count the "squash count"', "plain"]
    assert df["ParentID"].tolist() == ["P", "P", ""]


def test_4b_B_a_case_variant_of_an_id_resolves():
    """ParentID "dpu-0003" names DPU-0003 (the GUI's matching: case and separators ignored)."""
    tracer = _tracer({"L0": [("DPU-0003", "")], "L1": [("SW-1", "dpu-0003"), ("SW-2", "DPU_0003")]})
    ancestry = tracer.trace()
    assert ancestry["L1"]["SW-1"] == {0: "DPU-0003"}
    assert ancestry["L1"]["SW-2"] == {0: "DPU-0003"}


def test_4b_C_self_reference_and_cycle_members_stay_leaves():
    """DPU-8 names itself, A and B name each other: all three used to vanish
    (each was in its own ancestry, so filter_redundant counted it covered)."""
    tracer = _tracer({
        "L0": [("P-1", "")],
        "L1": [("DPU-8", "DPU-8 P-1"), ("A", "P-1 B"), ("B", "A")],
    })
    ancestry = tracer.trace()
    assert ancestry["L1"]["DPU-8"] == {0: "P-1"}
    assert ancestry["L1"]["A"] == {1: "B", 0: "P-1"}
    assert ancestry["L1"]["B"] == {1: "A", 0: "P-1"}
    assert set(tracer.filter_redundant(ancestry)[1]) == {"DPU-8", "A", "B"}



def test_final_a_cycle_with_an_outside_child_has_the_child_as_its_only_leaf():
    """D names A, A and B name each other: only D is a leaf (the GUI agrees,
    gui/tests/test_fixes.py, same shape)."""
    tracer = _tracer({"L0": [("A-1", "B-1"), ("B-1", "A-1"), ("D-1", "A-1")]})
    assert list(tracer.filter_redundant(tracer.trace())[0]) == ["D-1"]


def test_final_a_parent_in_a_deeper_document_is_not_traced():
    """B-1 names C-1, a level below it: never a parent, so no cycle either."""
    ancestry = _tracer({"L0": [("A-1", "")], "L1": [("B-1", "A-1 C-1")], "L2": [("C-1", "B-1")]}).trace()
    assert ancestry["L1"]["B-1"] == {0: "A-1"}
    assert ancestry["L2"]["C-1"] == {1: "B-1", 0: "A-1"}


def test_4b_1_prose_in_parent_id_is_reported_not_traced(caplog):
    tracer = _tracer({"L0": [("1001", "")], "L1": [("R-1", "See operations concept 1001 SRD-7")]})
    with caplog.at_level(logging.WARNING):
        ancestry = tracer.trace()
    assert ancestry["L1"]["R-1"] == {0: "1001", -1: "SRD-7"}
    [record] = [r for r in caplog.records if "R-1" in r.getMessage()]
    assert "not an identifier" in record.getMessage()
    assert "See operations concept" in record.getMessage()


def test_4b_2_prefixed_reference_is_its_trailing_identifier(tmp_path):
    from utils.tracer.loader import parent_ids

    assert parent_ids("ABC-A IRD 2001; SRD-1") == ["IRD-2001", "SRD-1"]
    # resolves when the set has it (separators ignored), else one external parent
    assert _tracer({"L0": [("IRD_2001", "")], "L1": [("R-1", "IRD-2001")]}).trace()["L1"]["R-1"] == {0: "IRD_2001"}
    assert _tracer({"L1": [("R-1", "IRD-2001")]}).trace()["L1"]["R-1"] == {-1: "IRD-2001"}


def test_4b_7_one_deleted_marker_rule(tmp_path):
    """Deleted when Title, Definition or Notes, stripped, starts with "[DELETED]"
    or the word "deleted" (any case). The loader used to match "deleted"
    anywhere in any column except Definition."""
    src = _csv(
        tmp_path / "d.csv",
        "RequirementID;ParentID;Title;Definition;Notes;Remarks\n"
        "T;;[DELETED];text;;\n"
        "D;;t;Deleted, moved to R-9;;\n"
        "N;;t;text; deleted;\n"
        "MID;;t;text;to be deleted later;\n"
        "REM;;t;text;;deleted\n"
        "WORD;;t;text;deletedness;\n",
    )
    deleted = {e["requirement"].requirement_id: e["deleted"] for e in load_requirements(str(src), None, "L")}
    assert deleted == {"T": True, "D": True, "N": True, "MID": False, "REM": False, "WORD": False}


def test_4b_6_line_break_in_a_short_value_is_kept_and_reported(tmp_path, caplog):
    src = _csv(
        tmp_path / "c.csv",
        'RequirementID;ParentID;Applicability;Compliance\nR-1;;Y;"C\nC"\nR-2;;"Y\x0b";C\nR-3;;Y;C\n',
    )
    with caplog.at_level(logging.WARNING):
        entries = load_requirements(str(src), None, "L")
    assert entries[0]["requirement"].compliance == "C\nC"
    messages = [r.getMessage() for r in caplog.records]
    assert any("R-1" in m and "line break" in m and "Compliance" in m for m in messages)
    assert any("R-2" in m and "Applicability" in m for m in messages)
    assert not any("R-3" in m for m in messages)


# ── Task 4b fix round 1 ──────────────────────────────────────────────────────

def test_4b_6_the_pipeline_keeps_and_reports_control_characters_in_verdicts(
    tmp_path, monkeypatch, skip_prompts, caplog
):
    """The normalizer stripped C\x07 to C before the tracer could report it, and
    xlsx (the pipeline's intermediate and trace format) cannot hold \x07 at all:
    the value now travels as OOXML's _x0007_ and is read back as written. Edge
    whitespace is trimmed as before, silently: "C\n" is C."""
    _csv(
        tmp_path / "raw.csv",
        "RequirementID;ParentID;Applicability;Compliance;Definition\n"
        "R-1;;Y;C\x07NC;one\x07\n"
        'R-2;;"Y\nN";C;two\n'
        'R-3;;" Y\t";"C\n";three\n',
    )
    cfg = tmp_path / "p.cfg"
    cfg.write_text(
        "[general]\noutput_dir = out\n[sources]\nA = raw.csv\n"
        "[hierarchy]\norder = A\n[export]\nancestry_xlsx = trace.xlsx\n"
    )
    monkeypatch.chdir(tmp_path)  # FileCache() writes .cache/ into the cwd
    with caplog.at_level(logging.WARNING):
        run_normalize_and_trace(cfg)

    normalized = read_table(tmp_path / "out" / "normalized_for_trace" / "a_normalized.xlsx")
    assert normalized["Compliance"].tolist() == ["C\x07NC", "C", "C"]
    assert normalized["Applicability"].tolist() == ["Y", "Y\nN", "Y"]
    assert normalized["Definition"].tolist() == ["one", "two", "three"]  # free text: still cleaned
    trace = read_table(tmp_path / "out" / "trace.xlsx").set_index("RequirementID")
    assert trace.loc["R-1", "Compliance"] == "C\x07NC"
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("R-1" in m and "Compliance" in m and "control character" in m for m in messages)
    assert any("R-2" in m and "Applicability" in m for m in messages)
    assert not any("R-3" in m for m in messages)


@pytest.mark.parametrize("token", ["1001", "2001", "L1-SYS-001", "S1-REQ-1", "R-XYZ-1.0/A",
                                   "R_XYZ_0100", "RABC00002", "SYS:12", "5.2"])
def test_4b_id_shape_is_a_digit_and_id_characters(token):
    from utils.tracer.loader import looks_like_id

    assert looks_like_id(token)


@pytest.mark.parametrize("token", ["TBD", "R-ABC-", "Figure", "ABC-A", "(see", "1)", "N/A", "see"])
def test_4b_a_token_without_a_digit_or_with_other_characters_is_prose(token):
    from utils.tracer.loader import looks_like_id

    assert not looks_like_id(token)


def test_4b_unresolved_numeric_ids_are_external_parents_not_prose(caplog):
    with caplog.at_level(logging.WARNING):
        ancestry = _tracer({"L1": [("R-1", "2001 L1-SYS-001 SRD-7")]}).trace()
    assert set(ancestry["L1"]["R-1"][-1].split("\n")) == {"2001", "L1-SYS-001", "SRD-7"}
    assert not any("R-1" in r.getMessage() for r in caplog.records)


def test_4b_a_cell_with_prose_is_reported_whole_and_its_ids_still_traced(caplog):
    """Accepted cost of the ruling: the bare number in "see section 5" becomes an
    external parent, and the warning shows the whole cell so the user sees why."""
    with caplog.at_level(logging.WARNING):
        ancestry = _tracer({"L0": [("ALPHA", "")], "L1": [("R-1", "see section 5 alpha")]}).trace()
    assert ancestry["L1"]["R-1"] == {0: "ALPHA", -1: "5"}  # a known ID needs no digit
    [record] = [r for r in caplog.records if "R-1" in r.getMessage()]
    assert "not an identifier" in record.getMessage()
    assert "see section 5 alpha" in record.getMessage()


def test_4b_only_an_id_shaped_trailing_identifier_strips_the_prefix():
    from utils.tracer.loader import parent_ids, requirement_ids

    assert parent_ids("ABC-A IRD 2001") == ["IRD-2001"]
    assert parent_ids("ABC-A section 5.2") == ["ABC-A", "section", "5.2"]
    assert parent_ids("XY-B Section 5") == ["XY-B", "Section", "5"]
    assert requirement_ids("DOCS-C IRD 2001") == ["IRD-2001"]


def test_8_a_prefix_is_a_document_part_not_a_fixed_word():
    """The prefix is 2-6 letters, a hyphen and one letter, in any case, and it
    starts a token: the tail of a longer token is not a prefix."""
    from utils.tracer.loader import parent_ids, requirement_ids

    assert parent_ids("XY-B INS 0006") == ["INS-0006"]
    assert parent_ids("DOCS-C IRD 2001") == ["IRD-2001"]
    assert parent_ids("abc-a IRD 2001") == ["IRD-2001"]            # lowercase prefix
    assert requirement_ids("Abc-A IRD 2001 R-1") == ["IRD-2001", "R-1"]
    assert parent_ids("R-STO-A INS 0006") == ["R-STO-A", "INS", "0006"]  # mid-token
    assert parent_ids("_ABC-A IRD 2001") == ["_ABC-A", "IRD", "2001"]
    assert parent_ids("ABC-AB IRD 2001") == ["ABC-AB", "IRD", "2001"]    # two letters after the hyphen
    assert parent_ids("A-B IRD 2001") == ["A-B", "IRD", "2001"]          # a one-letter first part
    assert parent_ids("ABC-A ird 2001") == ["ABC-A", "ird", "2001"]      # prose: lowercase word
    assert parent_ids("ABCDEF-A INS 0006") == ["INS-0006"]               # six letters: the longest
    assert parent_ids("ABCDEFG-A INS 0006") == ["ABCDEFG-A", "INS", "0006"]  # seven: too long
    assert parent_ids("ABC_A IRD 2001") == ["ABC_A", "IRD", "2001"]      # underscore is no hyphen
    # after an ID character (. / :) it is the tail of a longer token too
    assert parent_ids("PRE/ABC-A IRD 2001") == ["PRE/ABC-A", "IRD", "2001"]
    assert parent_ids("X.ABC-A IRD 2001") == ["X.ABC-A", "IRD", "2001"]
    assert parent_ids("SYS:AB-C IRD 2001") == ["SYS:AB-C", "IRD", "2001"]


# ── Task 5 ───────────────────────────────────────────────────────────────────

def test_5_cli_hands_leading_options_to_the_command(tmp_path):
    """'requirements_cli.py trace -c x.cfg' failed in argparse ("unrecognized
    arguments: -c"): REMAINDER does not take a leading option."""
    import requirements_cli

    assert requirements_cli.main(["trace", "-c", str(tmp_path / "missing.cfg")]) == 1


def test_6b_an_unknown_command_is_named_in_the_error(capsys):
    import requirements_cli

    assert requirements_cli.main(["frobnicate", "-c", "x.cfg"]) == 2
    assert "Unknown command 'frobnicate'" in capsys.readouterr().err
    assert requirements_cli.main(["--help"]) == 0


@pytest.mark.parametrize("script, command", [
    ("requirements_tracer.py", "trace"),
    ("requirements_processor.py", "manage"),
    ("compliance_matrix.py", "matrix"),
])
def test_5_an_old_script_points_to_the_command_line(script, command):
    """Run as before, a merged script must not exit 0 having done nothing: an
    older trace left in output/ would pass for a current one."""
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([sys.executable, script, "-c", "x.cfg"], cwd=root, capture_output=True, text=True)
    assert run.returncode != 0
    assert f"python requirements_cli.py {command}" in run.stderr


def test_5_id_template_with_a_numeric_header(tmp_path, skip_prompts):
    """The normalizer's copy of the ID template called .lower() on every header
    and crashed on a numeric one (the loader's copy did not); one function now."""
    src = tmp_path / "num.xlsx"
    pd.DataFrame({"Cat": ["GEN"], "N": ["1"], 1: ["x"], "ParentID": [""]}).to_excel(src, index=False)
    reqs = ExcelProcessor(FileCache(cache_dir=tmp_path / "cache")).extract_requirements(
        src, id_template="R-{Cat}-{N}"
    )
    assert [r.requirement_id for r in reqs] == ["R-GEN-1"]


def test_5_prefixed_reference_takes_an_id_shaped_identifier():
    """As before the 4b narrowing: a trailing identifier such as 2001-A, and a
    sentence's closing period that is not part of it. Prose stays prose."""
    from utils.tracer.loader import parent_ids

    assert parent_ids("ABC-A IRD 2001-A") == ["IRD-2001-A"]
    assert parent_ids("see XY-B IRD 2001.") == ["see", "IRD-2001"]
    assert parent_ids("DOCS-C IRD 2001.5, SRD-1") == ["IRD-2001.5", "SRD-1"]
    assert parent_ids("ABC-A section 5.2") == ["ABC-A", "section", "5.2"]


def test_5_id_shape_needs_an_ascii_digit():
    from utils.tracer.loader import looks_like_id

    assert not looks_like_id("m²")
    assert looks_like_id("R-2")


def test_5_prose_only_cell_says_nothing_is_traced(caplog):
    with caplog.at_level(logging.WARNING):
        _tracer({"L1": [("R-1", "See operations concept")]}).trace()
    [record] = [r for r in caplog.records if "R-1" in r.getMessage()]
    assert "nothing is traced" in record.getMessage()


# ── Task 7b ──────────────────────────────────────────────────────────────────

def test_7b_9_a_column_named_after_the_field_wins_a_collision(tmp_path, monkeypatch):
    """CLI and GUI agree: of two columns for one field the one named after it
    fills it (else the first); the CLI gave it to the first and asked about
    the other."""
    src = _csv(tmp_path / "col.csv", "Compliance Status;Compliance;ID;Object ID;Text\nC;NC;C-1;OBJ-1;The first.\n")
    asked = []
    monkeypatch.setattr("processors.excel_processor.debug_input", lambda p: asked.append(p) or "skip")
    [req] = ExcelProcessor(cache=None).extract_requirements(src)
    assert (req.compliance, req.requirement_id) == ("NC", "C-1")
    assert len(asked) == 2 and "'compliance status'" in asked[0] and "'object id'" in asked[1]


MALFORMED = "Req ID,Text,Parent\nA-1,first,\nA-2,second,x,extra\n"


def test_7b_8_a_malformed_csv_line_is_a_one_line_error(tmp_path, capsys):
    """manage ended in a pandas traceback (ParserError ... line 3)."""
    import requirements_cli

    src = _csv(tmp_path / "bad.csv", MALFORMED)
    assert requirements_cli.main(["manage", str(src), "-o", str(tmp_path / "out.csv")]) == 1
    [error] = [line for line in capsys.readouterr().out.splitlines() if "rror" in line]
    assert "bad.csv" in error and "line 3" in error


def test_7b_8_the_pipeline_stops_on_a_malformed_csv_without_a_traceback(tmp_path, caplog):
    import requirements_cli

    _csv(tmp_path / "bad.csv", MALFORMED)
    cfg = _csv(tmp_path / "t.cfg", "[general]\noutput_dir = out\n[sources]\nBAD = bad.csv\n"
                                   "[hierarchy]\norder = BAD\n[export]\nancestry_xlsx = t.csv\n")
    with caplog.at_level(logging.ERROR):
        assert requirements_cli.main(["pipeline", "-c", str(cfg)]) == 1
    assert any("BAD" in r.getMessage() for r in caplog.records if r.levelno == logging.ERROR)


def test_7b_12_trace_on_a_raw_document_says_to_run_the_pipeline(tmp_path, caplog):
    """A raw file lacks the critical columns, a PDF cannot be read at all: both
    are what `pipeline` normalizes first. Either stops `trace` with exit 1 and
    one ERROR line naming the file, never a trace with the document missing."""
    import requirements_cli

    raw = _csv(tmp_path / "raw.csv", "Req ID;Text\nA-1;first\n")
    with pytest.raises(ValueError, match="pipeline"):
        load_requirements(str(raw), None, "RAW")
    cfg = _csv(tmp_path / "t.cfg", "[general]\noutput_dir = out\n[sources]\nRAW = raw.csv\n"
                                   "[hierarchy]\norder = RAW\n[export]\nancestry_xlsx = t.csv\n")
    with caplog.at_level(logging.ERROR):
        assert requirements_cli.main(["trace", "-c", str(cfg)]) == 1
    [error] = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert "raw.csv" in error and "['ParentID']" in error and "\n" not in error
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4 not read")
    with pytest.raises(ValueError, match="pipeline"):
        load_requirements(str(pdf), None, "PDF")


def test_7b_11_the_pdf_reader_imports_pymupdf_not_the_deprecated_fitz():
    """PyMuPDF 1.28 prints a deprecation warning on `import fitz`; the alias
    will go."""
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([sys.executable, "-c", "import sys, processors.pdf_extract; print('fitz' in sys.modules)"],
                         cwd=root, capture_output=True, text=True)
    assert run.stdout.strip() == "False" and "fitz" not in run.stderr


def test_final_columns_named_after_a_field_map_without_a_question(tmp_path, monkeypatch):
    """One exact-field-name rule for both tools (utils.constants.auto_target):
    the GUI maps these by itself, so the CLI must not ask about them."""
    src = _csv(tmp_path / "f.csv", "RequirementID;sub_type;compliance_notes;verification_notes;"
                                    "reference_document;updates_made\nR-1;a;b;c;d;e\n")

    def no_question(prompt=""):
        raise AssertionError(f"asked: {prompt}")

    monkeypatch.setattr("processors.excel_processor.debug_input", no_question)
    [req] = ExcelProcessor(FileCache(cache_dir=tmp_path / "cache")).extract_requirements(src)
    assert (req.sub_type, req.compliance_notes, req.verification_notes,
            req.reference_document, req.updates_made) == ("a", "b", "c", "d", "e")


def test_final_a_source_missing_from_the_hierarchy_is_warned(tmp_path, caplog):
    cfg = _csv(tmp_path / "t.cfg", "[sources]\nA = a.csv\nB = b.csv\n[hierarchy]\norder = A\n")
    with caplog.at_level(logging.WARNING):
        load_config(str(cfg))
    [warning] = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert "'B'" in warning and "[hierarchy]" in warning


def test_final_manage_batch_fails_when_a_file_fails_and_reads_csvsimple(tmp_path, monkeypatch, capsys):
    import requirements_cli

    docs = tmp_path / "docs"
    docs.mkdir()
    _csv(docs / "a.csv", "RequirementID;ParentID\nA-1;\n")
    _csv(docs / "b.csv_SEMICOLON", "RequirementID;ParentID\nB-1;\n")
    monkeypatch.chdir(tmp_path)  # outputs go to output/, the cache to .cache/
    assert requirements_cli.main(["manage", "--batch", str(docs)]) == 0
    assert (tmp_path / "output" / "b_normalized.csv").exists()
    _csv(docs / "c.csv", MALFORMED)
    assert requirements_cli.main(["manage", "--batch", str(docs)]) == 1
    assert "BATCH COMPLETE: 2/3" in capsys.readouterr().out


def test_final_a_file_with_no_requirements_is_warned(tmp_path, monkeypatch, capsys):
    import requirements_cli

    src = _csv(tmp_path / "empty.csv", "RequirementID;ParentID\n")
    monkeypatch.chdir(tmp_path)
    requirements_cli.main(["manage", str(src)])
    assert "WARNING: empty.csv yielded 0 requirements" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["matrix", "manage"])
def test_final_a_bad_cfg_is_one_error_line_not_a_traceback(tmp_path, capsys, command):
    import requirements_cli

    cfg = _csv(tmp_path / "bad.cfg", "output_dir = out\n")  # no section header
    assert requirements_cli.main([command, "-c", str(cfg)]) == 1
    out = capsys.readouterr()
    [line] = [l for l in (out.out + out.err).splitlines() if "Error" in l]
    assert "bad.cfg" in line and "Traceback" not in out.err


@pytest.mark.parametrize("name", ["t.xlsx", "t.csv", "t.csv_SEMICOLON"])
def test_a_header_below_a_title_block_is_read_from_its_row(tmp_path, name):
    """ESA specifications put a title or a column group above the header: the
    import reads the table from the header row the user names, counted from 1."""
    import pandas as pd
    from utils.base_processor import apply_id_template

    path = tmp_path / name
    if name.endswith(".xlsx"):
        pd.DataFrame([["HIGHER LEVEL", ""], ["ID\n", "Text"], ["GEN-001", "one"]]).to_excel(
            path, header=False, index=False)
    else:
        sep = ";" if name.endswith("SEMICOLON") else ","
        path.write_text(f"HIGHER LEVEL{sep}\nID{sep}Text\nGEN-001{sep}one\n")
    df = read_table(path, header_row=2)
    assert df.iloc[:, 1].tolist() == ["one"]
    # a template names a header as it reads, line breaks and spaces around it aside
    assert apply_id_template(df, "OIRD-{ID}")["RequirementID"].tolist() == ["OIRD-GEN-001"]
    with pytest.raises(ValueError, match="counted from 1"):
        read_table(path, header_row=0)

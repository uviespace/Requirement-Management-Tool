"""One regression test per fixed core bug, named after its row in the
2026-12-07 review (section 1). Inputs are built in tmp_path."""

import pandas as pd
import pytest

from processors.excel_processor import ExcelProcessor
from utils.text_processing import clean_cell_value
from utils.tracer.loader import load_requirements
import compliance_matrix


@pytest.fixture
def skip_prompts(monkeypatch):
    """Answer every column-mapping prompt with 'skip'."""
    monkeypatch.setattr("processors.excel_processor.debug_input", lambda *a: "skip")


def _csv(path, text, encoding="utf-8"):
    path.write_bytes(text.encode(encoding))
    return path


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


def test_1_6_csv_delimiter_is_sniffed_and_cp1252_is_read(tmp_path):
    comma = _csv(tmp_path / "comma.csv", "RequirementID,ParentID,Definition\nA,P,at 20 °C\n")
    reqs = ExcelProcessor(cache=None).extract_requirements(comma)
    assert [(r.requirement_id, r.definition) for r in reqs] == [("A", "at 20 °C")]

    legacy = _csv(
        tmp_path / "legacy.csv", "RequirementID;ParentID;Definition\nA;P;at 20 °C\n", "cp1252"
    )
    reqs = ExcelProcessor(cache=None).extract_requirements(legacy)
    assert [(r.requirement_id, r.definition) for r in reqs] == [("A", "at 20 °C")]


def test_1_18_numeric_header_does_not_crash(tmp_path, skip_prompts):
    xlsx = tmp_path / "hdr.xlsx"
    pd.DataFrame({"RequirementID": ["A"], 2024: ["x"]}).to_excel(xlsx, index=False)
    reqs = ExcelProcessor(cache=None).extract_requirements(xlsx)
    assert [r.requirement_id for r in reqs] == ["A"]

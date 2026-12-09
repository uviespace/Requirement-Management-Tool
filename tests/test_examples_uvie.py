"""The UVIE example (examples/uvie/) run through the CLI, as its README says:
the pipeline traces UVIE's software requirements under the DEMO hierarchy and
writes UVIE's file back with its ReferenceId column refreshed; the compliance
matrix then splits the trace per source. Run from the repository root:

    rm_env/bin/python -m pytest tests/test_examples_uvie.py
"""
import re
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import pytest

import compliance_matrix
from utils.io_helpers import read_table
from utils.tracer.pipeline import run_normalize_and_trace

UVIE = Path(__file__).resolve().parents[1] / "examples" / "uvie"
REFRESHED = "UVIE_software_requirements_refreshed.csv_SEMICOLON"
ANSWERS = {"rationale": "Remarks", "cat": "skip", "n": "skip"}  # examples/uvie/README.md
UVIE_IDS = [
    "R-ACQ-01/F1", "R-STO-01/F1", "R-STO-02/F2", "R-TIM-01/F1",
    "R-CMD-01/F1", "R-CMD-02/P1", "R-MON-01/F1", "R-MON-02/F2",
]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    out = tmp_path_factory.mktemp("uvie")
    asked = []

    def answer(prompt=""):
        column = re.search(r"for '([^']*)'", str(prompt)).group(1)
        asked.append(column)
        return ANSWERS.get(column, "skip")

    mp = pytest.MonkeyPatch()
    mp.setattr("builtins.input", answer)
    mp.chdir(out)  # FileCache writes .cache/ into the working directory
    try:
        with redirect_stdout(StringIO()):
            *_, status = run_normalize_and_trace(UVIE / "uvie.cfg", output_dir=out)
    finally:
        mp.undo()
    return {"out": out, "asked": asked, "status": status}


def test_pipeline_succeeds(run):
    assert run["status"] == 0


def test_only_the_documented_mapping_questions_are_asked(run):
    assert sorted(run["asked"]) == sorted(ANSWERS)


def test_uvie_file_comes_back_with_its_reference_column_refreshed(run):
    assert (run["out"] / REFRESHED).read_bytes() == (UVIE / "expected" / REFRESHED).read_bytes()


def test_compliance_matrix_for_the_customer(run):
    out = run["out"]
    with redirect_stdout(StringIO()):
        compliance_matrix.run(
            str(UVIE / "uvie.cfg"), str(out / "uvie_trace.csv"), str(out / "compliance"),
            str(out / "normalized_for_trace"), "csv",
        )
    matrices = sorted(p.name for p in (out / "compliance").iterdir())
    assert matrices == sorted(
        f"{stem}_normalized_compliance_matrix.csv" for stem in (
            "L0_MRD_mission_requirements", "L1_INS_instrument_requirements_revB",
            "L2_DPU_subsystem_requirements", "UVIE_software_requirements",
        )
    )
    uvie = read_table(out / "compliance" / "UVIE_software_requirements_normalized_compliance_matrix.csv")
    assert sorted(uvie["RequirementID"]) == sorted(UVIE_IDS)

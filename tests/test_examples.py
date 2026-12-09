"""The DEMO example set (examples/) run through the CLI pipeline.

Expected results are in examples/expected/, written from the case design in
examples/README.md — what the tool should produce, not a snapshot of what it
produces today. Run from the repository root:

    rm_env/bin/python -m pytest tests/test_examples.py
"""
import csv
import importlib.util
import json
import logging
import re
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"
EXPECTED = EXAMPLES / "expected"
sys.path.insert(0, str(REPO))

FINDINGS = json.loads((EXPECTED / "cli_findings.json").read_text(encoding="utf-8"))
with (EXPECTED / "cli_trace.csv").open(encoding="utf-8", newline="") as _fh:
    EXPECTED_TRACE = {row["RequirementID"]: row for row in csv.DictReader(_fh, delimiter=";")}
LEVEL_COLUMNS = [c for c in next(iter(EXPECTED_TRACE.values())) if c.startswith("Level ")]


# ── the generator ────────────────────────────────────────────────────────────

def _content(path: Path):
    """What a file says: cell values for xlsx, text and ruling for pdf, else bytes."""
    if path.suffix == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(path)
        return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb}
    if path.suffix == ".pdf":
        import pymupdf

        with pymupdf.open(path) as doc:
            return [(p.get_text(), [tuple(d["rect"]) for d in p.get_drawings()]) for p in doc]
    return path.read_bytes()


def test_generator_reproduces_the_committed_documents(tmp_path):
    spec = importlib.util.spec_from_file_location("build_examples", EXAMPLES / "build_examples.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = module.build(tmp_path)
    committed = sorted(p.name for p in (EXAMPLES / "documents").iterdir())
    assert names == committed
    for name in names:
        assert _content(tmp_path / name) == _content(EXAMPLES / "documents" / name), name


# ── the pipeline run ─────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """Run the pipeline once on examples/demo.cfg, answering the mapping prompts
    the way the README says. Unexpected prompts are answered "skip" and recorded."""
    from utils.tracer.pipeline import run_normalize_and_trace

    out = tmp_path_factory.mktemp("cli")
    asked = []

    def fake_input(prompt=""):
        match = re.search(r"for '([^']*)'", str(prompt))
        column = match.group(1) if match else str(prompt).strip()
        asked.append(column)
        return FINDINGS["mapping_answers"].get(column, "skip")

    records = []

    class Keep(logging.Handler):
        def emit(self, record):
            records.append(record)

    handler = Keep(level=logging.WARNING)
    logging.getLogger().addHandler(handler)
    mp = pytest.MonkeyPatch()
    mp.setattr("builtins.input", fake_input)
    mp.chdir(out)  # FileCache writes .cache/ into the working directory
    error = None
    try:
        with redirect_stdout(StringIO()):
            run_normalize_and_trace(
                EXAMPLES / "demo.cfg", normalized_dir=out / "normalized", output_dir=out / "trace"
            )
    except Exception as exc:  # reported by every test below rather than hiding them
        error = exc
    finally:
        mp.undo()
        logging.getLogger().removeHandler(handler)

    trace = {}
    path = out / "trace" / "demo_trace.csv"
    if path.exists():
        with path.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh, delimiter=";"):
                trace.setdefault(row["RequirementID"], []).append(row)
    return {"error": error, "asked": asked, "records": records, "trace": trace}


def _ids(cell: str, sep: str) -> set:
    return {part.strip() for part in cell.split(sep) if part.strip()}


def test_pipeline_runs(run):
    assert run["error"] is None, f"pipeline failed: {run['error']!r}"


def test_only_the_documented_mapping_questions_are_asked(run):
    assert run["error"] is None, f"pipeline failed: {run['error']!r}"
    assert sorted(run["asked"]) == sorted(FINDINGS["mapping_answers"])


@pytest.mark.parametrize("req_id", list(EXPECTED_TRACE))
def test_trace_row(run, req_id):
    assert run["error"] is None, f"pipeline failed: {run['error']!r}"
    rows = run["trace"].get(req_id, [])
    assert len(rows) == 1, f"{req_id}: {len(rows)} trace rows"
    expected, actual = EXPECTED_TRACE[req_id], rows[0]
    diffs = {}
    for column in LEVEL_COLUMNS:
        got, want = _ids(actual.get(column, ""), "\n"), _ids(expected[column], ",")
        if got != want:
            diffs[column] = {"got": sorted(got), "want": sorted(want)}
    for column in ("Definition", "Applicability", "Compliance"):
        if actual[column] != expected[column]:
            diffs[column] = {"got": actual[column], "want": expected[column]}
    assert diffs == {}


def test_no_unexpected_leaf_rows(run):
    assert run["error"] is None, f"pipeline failed: {run['error']!r}"
    assert sorted(set(run["trace"]) - set(EXPECTED_TRACE)) == []


@pytest.mark.parametrize(
    "req_id, kind", [(req_id, kind) for req_id, kinds in FINDINGS["warnings"].items() for kind in kinds]
)
def test_warning_names_the_requirement(run, req_id, kind):
    """Duplicates, ParentID prose, line breaks in short values, a self-reference,
    a parent that is not above its child and a ParentID cycle are reported,
    never silently resolved: a WARNING log record names the requirement and
    says which it is."""
    assert run["error"] is None, f"pipeline failed: {run['error']!r}"
    assert any(
        req_id in record.getMessage() and kind in record.getMessage().lower()
        for record in run["records"]
    ), f"no '{kind}' warning names {req_id}"


@pytest.mark.parametrize("req_id, remarks", list(FINDINGS["remarks"].items()))
def test_rationale_is_mapped_to_remarks(run, req_id, remarks):
    """INS's "Rationale" column has no alias; the mapping answer sends it to Remarks."""
    assert run["error"] is None, f"pipeline failed: {run['error']!r}"
    assert [row["Remarks"] for row in run["trace"].get(req_id, [])] == [remarks]

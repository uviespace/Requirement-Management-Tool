import logging
import re
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from utils.constants import COLUMNS, COLUMN_MAPPING
from utils.base_processor import Requirement, apply_id_template
from utils.io_helpers import EXCEL_EXTS, read_table

log = logging.getLogger(__name__)

# "ABC-A IRD 2001": a reference prefixed by the document part that holds it
# (2-6 letters, a hyphen, one letter, any case; it starts a token: no letter,
# digit or ID character (_ - . / :) before it, so the tail of "R-STO-A INS 0006"
# is not one). The requirement is the trailing identifier, its separator a
# space: IRD-2001. The prefix has no digit, so under the ID-token rule
# (looks_like_id) it is an ID only if a loaded requirement carries exactly that
# name; such a requirement in this position is consumed with the prefix (Known
# limits). The document code is capitals, so prose such as "ABC-A section 5.2"
# is left alone; the identifier starts with a digit and may go on in ID
# characters ("2001-A"); a sentence's closing period is not part of it.
_PREFIXED = re.compile(
    r"(?<![\w./:-])(?i:[A-Z]{2,6}-[A-Z])\s+([A-Z]+)\s+([0-9][A-Za-z0-9_./:-]*?)\.?(?![\w./:-])"
)
_PRD_TBD = re.compile(r"\(PRD\s+TBD\)")
_FILLER_WORDS = {"a", "an", "and", "or", "the"}


def requirement_ids(cell: str) -> List[str]:
    """The RequirementIDs in one cell, as both the CLI and the GUI key them.

    "ABC-A IRD 1234" is one ID (IRD-1234); otherwise whitespace separates
    several IDs sharing one row ("R-1,R-2" is one). A token without a letter
    or digit ("-", "---") is a table artifact, not an ID.
    """
    return [t for t in _PREFIXED.sub(r"\1-\2", cell).split() if re.search(r"[A-Za-z0-9]", t)]


def parent_ids(cell: str) -> List[str]:
    """The tokens of one ParentID cell, as both the CLI and the GUI read it.

    Like requirement_ids, but ',' and ';' also separate IDs, and the filler
    words between them ("A and B", "A or B"), "(PRD TBD)" and tokens without
    a letter or digit ("-") are dropped as whole tokens only, so an ID such as
    "SYS-or-02" stays intact. So is "[DELETED]", the mark the reference fill
    puts after a deleted parent ("T-2 [DELETED]" names T-2). What is left may
    still be prose: see looks_like_id.
    """
    cell = _PRD_TBD.sub(" ", _PREFIXED.sub(r"\1-\2", cell))
    return [
        t for t in re.split(r"[\s,;]+", cell)
        if t and t not in _FILLER_WORDS and t.lower() != "[deleted]" and re.search(r"[A-Za-z0-9]", t)
    ]


def norm_id(token: str) -> str:
    """The form two IDs are compared in when they do not match exactly: case and
    separators ignored, so "dpu-0003" and a line-wrapped "DPU0003" find DPU-0003.
    Callers use it only where the normalized form is unambiguous."""
    return re.sub(r"[^A-Za-z0-9]", "", token).upper()


def looks_like_id(token: str) -> bool:
    """Does an unresolved ParentID token have the shape of a requirement identifier?

    One rule for CLI and GUI: at least one digit 0-9 ("m²" is prose), and
    nothing but letters, digits and the ID punctuation - _ . / : (1001,
    L1-SYS-001, R-XYZ-1.0/A).
    Anything else is prose: commentary ("See operations concept"), placeholders
    ("TBD"), truncated identifiers ("R-ABC-"). A word without a digit is a
    reference only when it names a loaded requirement, which the caller checks
    first. A bare number inside prose ("see section 5") passes: the cell is
    reported as prose too, so the user sees it.
    """
    return bool(re.fullmatch(r"[\w./:-]+", token) and re.search(r"[0-9]", token))


# A source withdraws a requirement in the row itself rather than removing it.
DELETED_MARKER_COLUMNS = ("Title", "Definition", "Notes")
_DELETED_MARKER = re.compile(r"(?i)\s*(\[deleted\]|deleted\b)")


def is_marked_deleted(values) -> bool:
    """Does the row say the requirement is withdrawn? One rule for CLI and GUI:
    its Title, Definition or Notes, stripped, starts with "[DELETED]" or the
    word "deleted" (any case). A mention anywhere else is prose."""
    return any(_DELETED_MARKER.match(values.get(col) or "") for col in DELETED_MARKER_COLUMNS)


# Whitespace other than a plain space, control and zero-width characters: in a
# one-token value (C, PC, Y) a sign of a wrapped or damaged source cell.
_SPECIAL_CHARS = re.compile(r"[^\S ]|[\x00-\x1f\x7f-\x9f\u200b-\u200f\ufeff]")


def has_special_chars(value: str) -> bool:
    """Does a Compliance/Applicability value hold a line break, control or
    zero-width character? One rule: the CLI warns, the GUI lists it in Resolve."""
    return bool(_SPECIAL_CHARS.search(value or ""))


_RUN_PIPELINE = "run `requirements_cli.py pipeline -c <cfg>`, which normalizes the sources first"


def load_requirements(
    filepath: str,
    sheet: Optional[str],
    label: str,
    id_template: Optional[str] = None,
) -> List[Dict]:
    """Load requirements from an xlsx or CSV file.

    Args:
        filepath:    Path to the source file.
        sheet:       Sheet name for xlsx (ignored for CSV). Required when the
                     workbook has more than one sheet.
        label:       Label to tag every loaded requirement with.
        id_template: Optional template to synthesise RequirementID from raw
                     columns, e.g. ``R-{Cat}-{N}/{Type}``.

    Returns:
        List of dicts, each with keys 'requirement', 'deleted', 'label'.
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {filepath}")

    log.info("Loading '%s' from %s (sheet: %s)", label, filepath, sheet or "-")
    if path.suffix.lower() == ".pdf":
        raise ValueError(f"{path.name} is a PDF; trace reads normalized files: {_RUN_PIPELINE}")

    is_excel = path.suffix.lower() in EXCEL_EXTS
    if is_excel:
        with pd.ExcelFile(filepath) as excel_file:
            sheet_names = excel_file.sheet_names
        if sheet and sheet not in sheet_names:
            raise ValueError(
                f"Sheet '{sheet}' not found in {filepath}. "
                f"Available sheets: {sheet_names}"
            )
        if not sheet and len(sheet_names) > 1:
            # Merging every sheet (or guessing one) would disagree with the
            # normalizer, which reads exactly one sheet.
            raise ValueError(
                f"{filepath} has several sheets {sheet_names}; "
                "name the one to load as 'path :: sheet' in the config."
            )
    df = read_table(filepath, sheet)

    # Synthesise RequirementID *before* aliasing: the template refers to raw
    # column names, some of which are themselves aliases (e.g. Ver -> Verification).
    if id_template:
        df = apply_id_template(df, id_template, path.name)
        log.info("  Synthesised RequirementID using template: %s", id_template)

    if is_excel:
        df.columns = [str(c).replace(" ", "") for c in df.columns]
    else:
        # Apply column aliases (case-insensitive) so DOORS names are used downstream
        df = df.rename(columns={c: COLUMN_MAPPING[c.lower()] for c in df.columns if c.lower() in COLUMN_MAPPING})
    entries = _entries_from_df(df, label, source_name=path.name)
    log.info("  Loaded %d requirements as '%s'", len(entries), label)
    return entries


def _entries_from_df(df: pd.DataFrame, label: str, source_name: str) -> List[Dict]:
    """Shared: validate, normalise and convert a DataFrame to requirement dicts."""
    missing = [col for col in ("RequirementID", "ParentID") if col not in df.columns]
    if missing:
        raise ValueError(f"'{source_name}' missing critical columns: {missing} (a raw document? {_RUN_PIPELINE})")

    # Ensure all 18 schema columns exist
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = ""

    # Normalize values
    df[COLUMNS] = df[COLUMNS].fillna("").astype(str)

    df["_req_ids"] = df["RequirementID"].map(requirement_ids)
    df["ParentID"] = df["ParentID"].map(lambda cell: "\n".join(parent_ids(cell)))

    df["_deleted"] = [is_marked_deleted(row) for row in df[COLUMNS].to_dict("records")]

    # One row per ID (a multi-ID cell shares its row); rows without an ID go
    req_df = df.explode("_req_ids").dropna(subset=["_req_ids"]).set_index("_req_ids")

    entries: List[Dict] = []
    for req_id, row in req_df.iterrows():
        for col in ("Compliance", "Applicability"):
            if has_special_chars(row[col]):
                log.warning(
                    "%s of %s holds a line break or control character, kept as written: %r",
                    col, req_id, row[col],
                )
        entries.append({
            "requirement": Requirement.from_row({**row, "RequirementID": req_id}),
            "deleted": bool(row["_deleted"]),
            "label": label,
        })

    return entries

import logging
import re
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from utils.constants import COLUMNS, COLUMN_MAPPING
from utils.base_processor import Requirement
from utils.io_helpers import EXCEL_EXTS, read_table

log = logging.getLogger(__name__)

# Column aliases used when raw CSV columns don't match the DOORS schema names.
_CSV_ALIASES = {k: v for k, v in COLUMN_MAPPING.items()}

# "EID-A IRD 2001": a reference prefixed by the document that holds it. The
# requirement is the trailing identifier, its separator a space: IRD-2001.
# Only a document code (capitals) and a whole number count, so prose such as
# "EID-A section 5.2" is left alone.
_PREFIXED = re.compile(r"\b(?i:EID-A)\s+([A-Z]+)\s+(\d+)(?![\w./:-])")
_PRD_TBD = re.compile(r"\(PRD\s+TBD\)")
_FILLER_WORDS = {"a", "an", "and", "or", "the"}


def requirement_ids(cell: str) -> List[str]:
    """The RequirementIDs in one cell, as the tracer keys them.

    "EID-A IRD 1234" is one ID (IRD-1234); otherwise whitespace separates
    several IDs sharing one row.
    """
    return _PREFIXED.sub(r"\1-\2", cell).split()


def parent_ids(cell: str) -> List[str]:
    """The tokens of one ParentID cell, as both the CLI and the GUI read it.

    Like requirement_ids, but ',' and ';' also separate IDs, and the filler
    words between them ("A and B", "A or B"), "(PRD TBD)" and tokens without
    a letter or digit ("-") are dropped as whole tokens only, so an ID such as
    "SYS-or-02" stays intact. What is left may still be prose: see looks_like_id.
    """
    cell = _PRD_TBD.sub(" ", _PREFIXED.sub(r"\1-\2", cell))
    return [
        t for t in re.split(r"[\s,;]+", cell)
        if t and t not in _FILLER_WORDS and re.search(r"[A-Za-z0-9]", t)
    ]


def norm_id(token: str) -> str:
    """The form two IDs are compared in when they do not match exactly: case and
    separators ignored, so "dpu-0003" and a line-wrapped "DPU0003" find DPU-0003.
    Callers use it only where the normalized form is unambiguous."""
    return re.sub(r"[^A-Za-z0-9]", "", token).upper()


def looks_like_id(token: str) -> bool:
    """Does an unresolved ParentID token have the shape of a requirement identifier?

    One rule for CLI and GUI: at least one digit, and nothing but letters,
    digits and the ID punctuation - _ . / : (1001, L1-SYS-001, R-XYZ-1.0/A).
    Anything else is prose: commentary ("See operations concept"), placeholders
    ("TBD"), truncated identifiers ("R-GNC-"). A word without a digit is a
    reference only when it names a loaded requirement, which the caller checks
    first. A bare number inside prose ("see section 5") passes: the cell is
    reported as prose too, so the user sees it.
    """
    return bool(re.fullmatch(r"[\w./:-]+", token)) and any(c.isdigit() for c in token)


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
        col_lk = {str(c).lower(): c for c in df.columns}
        parts = re.split(r"\{[^}]+\}", id_template)
        phs = re.findall(r"\{([^}]+)\}", id_template)
        ids = pd.Series([parts[0]] * len(df), index=df.index)
        for i, ph in enumerate(phs):
            col = col_lk.get(ph.lower())
            if col is None:
                log.warning(
                    "  Template placeholder '{%s}' matches no column in %s — "
                    "IDs will be missing that part", ph, path.name
                )
            ids = ids + (df[col].astype(str).str.strip() if col else "") + parts[i + 1]
        df["RequirementID"] = ids
        log.info("  Synthesised RequirementID using template: %s", id_template)

    if is_excel:
        df.columns = [str(c).replace(" ", "") for c in df.columns]
    else:
        # Apply column aliases (case-insensitive) so DOORS names are used downstream
        df = df.rename(columns={c: _CSV_ALIASES[c.lower()] for c in df.columns if c.lower() in _CSV_ALIASES})
    entries = _entries_from_df(df, label, source_name=path.name)
    log.info("  Loaded %d requirements as '%s'", len(entries), label)
    return entries


def _entries_from_df(df: pd.DataFrame, label: str, source_name: str) -> List[Dict]:
    """Shared: validate, normalise and convert a DataFrame to requirement dicts."""
    missing = [col for col in ("RequirementID", "ParentID") if col not in df.columns]
    if missing:
        log.warning("'%s' missing critical columns: %s — skipping", source_name, missing)
        return []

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
            if _SPECIAL_CHARS.search(row[col]):
                log.warning(
                    "%s of %s holds a line break or control character, kept as written: %r",
                    col, req_id, row[col],
                )
        req = Requirement(
            requirement_id=req_id,
            parent_id=row["ParentID"],
            type=row["Type"],
            sub_type=row["SubType"],
            title=row["Title"],
            definition=row["Definition"],
            notes=row["Notes"],
            remarks=row["Remarks"],
            responsibility=row["Responsibility"],
            subsystem_applicability=row["SubSysApplicability"],
            applicability=row["Applicability"],
            compliance=row["Compliance"],
            compliance_notes=row["ComplianceNotes"],
            verification=row["Verification"],
            verification_notes=row["VerificationNotes"],
            reference_document=row["ReferenceDocument"],
            original_esa_identifier=row["OriginalESAIdentifier"],
            updates_made=row["UpdatesMade"],
        )
        entries.append({
            "requirement": req,
            "deleted": bool(row["_deleted"]),
            "label": label,
        })

    return entries

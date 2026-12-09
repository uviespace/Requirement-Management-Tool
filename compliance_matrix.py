"""
compliance_matrix.py — Dissect an annotated ancestry output back into per-source
normalized compliance matrices.

Workflow:
  1. The ancestry xlsx/csv was manually annotated in Excel (Compliance, Applicability, etc.)
  2. This script reads the annotated ancestry file and the original .cfg
  3. For each source in the cfg it extracts the rows that belong to that source
     by matching RequirementIDs against the per-source normalized files produced
     by the pipeline (output/normalized_for_trace/<slug>_normalized.xlsx)
  4. Writes one output file per source named:
       <sheet_or_label>_normalized_compliance_matrix.csv  (or .xlsx)
     placed in <output_dir>/compliance/

Usage:
  python requirements_cli.py matrix -c examples/demo.cfg
  python requirements_cli.py matrix -c examples/demo.cfg --ancestry output/ancestry_trace_new.xlsx
  python requirements_cli.py matrix -c examples/demo.cfg --output-dir output/compliance/
  python requirements_cli.py matrix -c examples/demo.cfg --normalized-dir output/normalized_for_trace/
  python requirements_cli.py matrix -c examples/demo.cfg --fmt xlsx
"""

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

from utils.constants import COLUMNS
from utils.io_helpers import read_table, write_xlsx
from utils.tracer.config import load_config, SourceEntry, slugify_label
from utils.tracer.loader import requirement_ids

log = logging.getLogger(__name__)

def _load_df(path: Path, sheet: str | None = None) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix not in (".xlsx", ".xls", ".xlsm", ".csv"):
        raise ValueError(f"Unsupported format: {suffix}")
    return read_table(path, sheet)


def _find_normalized_file(label: str, normalized_dir: Path) -> Path | None:
    """Locate the per-source normalized file produced by the pipeline."""
    slug = slugify_label(label)
    for ext in ("xlsx", "csv"):
        candidate = normalized_dir / f"{slug}_normalized.{ext}"
        if candidate.exists():
            return candidate
    return None


def _one_row_per_id(df: pd.DataFrame) -> pd.DataFrame:
    """Split RequirementID cells the way the tracer does, so they match its IDs
    ("EID-A IRD 1234" -> "IRD-1234"; "R-1 R-2" -> two rows)."""
    df = df.assign(RequirementID=df["RequirementID"].map(requirement_ids))
    return df.explode("RequirementID").dropna(subset=["RequirementID"])


def _load_source_df(entry: SourceEntry, normalized_dir: Path) -> pd.DataFrame | None:
    """Load the normalized (or original) source dataframe for this entry."""
    norm_file = _find_normalized_file(entry.label, normalized_dir)
    if norm_file:
        log.debug("Loading source data for %r from %s", entry.label, norm_file)
        df = _load_df(norm_file)
        if "RequirementID" in df.columns:
            return _one_row_per_id(df)

    # Fallback: original source file
    src_path = Path(entry.filepath)
    if src_path.exists():
        log.debug("Falling back to source file %s (sheet=%s)", src_path, entry.sheet)
        df = _load_df(src_path, entry.sheet)
        col_map = {c.lower(): c for c in df.columns}
        req_col = col_map.get("requirementid")
        if req_col:
            df = df.rename(columns={req_col: "RequirementID"})
            return _one_row_per_id(df)

    log.warning("Could not resolve source data for %r", entry.label)
    return None


def _output_stem(entry: SourceEntry) -> str:
    """Build a unique, readable stem for the output file."""
    if entry.sheet:
        # Use the sheet name (sanitised) since multiple sources share one file
        stem = entry.sheet.strip().replace(" ", "_").replace("/", "_")
    else:
        stem = Path(entry.filepath).stem
        if stem.endswith("_normalized"):
            stem = stem[: -len("_normalized")]
    return stem


def _extract_rows(
    ancestry: pd.DataFrame,
    req_ids: set[str],
    source_df: pd.DataFrame | None,
    level_col: str | None = None,
) -> pd.DataFrame:
    """
    Extract and assemble rows for one source.

    ParentID stays the row's own (for extra_links too): a level column holds
    every ID traced at that level, not just this row's parents.
    level_col: the ancestry column that stores IDs for this source (e.g.
               "Level 3 (ASW Req)").  When a requirement is an ancestor of a
               more-derived leaf it won't appear in RequirementID; this column
               lets us find and include it anyway.
    """
    rows = ancestry[ancestry["RequirementID"].str.strip().isin(req_ids)].copy()
    missing = [c for c in COLUMNS if c not in ancestry.columns]
    for m in missing:
        rows[m] = ""
        log.warning("Column %r missing from ancestry — blanked in output", m)

    # Restore Definition from the original source document
    if source_df is not None and "Definition" in source_df.columns:
        orig = (
            source_df[["RequirementID", "Definition"]]
            .drop_duplicates("RequirementID")
            .rename(columns={"Definition": "_orig_def"})
        )
        orig["RequirementID"] = orig["RequirementID"].str.strip()
        rows["RequirementID"] = rows["RequirementID"].str.strip()
        rows = rows.merge(orig, on="RequirementID", how="left")
        rows["Definition"] = rows["_orig_def"].where(
            rows["_orig_def"].notna() & (rows["_orig_def"].str.strip() != ""),
            rows["Definition"],
        )
        rows = rows.drop(columns=["_orig_def"])

    # Drop rows with no RequirementID and no ParentID (blank spacer rows)
    rows = rows[~((rows["RequirementID"].str.strip() == "") & (rows["ParentID"].str.strip() == ""))]

    # Some requirements only appear as ancestors (values inside level_col) rather
    # than as leaf rows.  Find any such IDs and pull them straight from source_df.
    if level_col and level_col in ancestry.columns and source_df is not None:
        already_found = set(rows["RequirementID"].str.strip())
        remaining = req_ids - already_found
        if remaining:
            found_in_level: set[str] = set()
            for cell in ancestry[level_col].fillna(""):
                for rid in str(cell).split("\n"):
                    rid = rid.strip()
                    if rid in remaining:
                        found_in_level.add(rid)
            if found_in_level:
                extra = source_df[
                    source_df["RequirementID"].str.strip().isin(found_in_level)
                ].copy()
                for m in [c for c in COLUMNS if c not in extra.columns]:
                    extra[m] = ""
                extra = extra[
                    ~(
                        (extra["RequirementID"].str.strip() == "")
                        & (extra["ParentID"].str.strip() == "")
                    )
                ]
                rows = pd.concat([rows, extra[COLUMNS]], ignore_index=True)
                log.debug(
                    "Added %d ancestor-only rows via %s", len(extra), level_col
                )

    return rows[COLUMNS].reset_index(drop=True)


def _write(df: pd.DataFrame, path: Path, fmt: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "xlsx":
        write_xlsx(df, path, index=False)
    else:
        df.to_csv(path, sep=";", index=False, quotechar='"')
    print(f"  [{len(df):>4} rows] {path}")


def run(
    cfg_path: str,
    ancestry_path: str | None,
    output_dir: str | None,
    normalized_dir: str | None,
    fmt: str,
) -> None:
    config = load_config(cfg_path)  # output_dir resolved against the cfg's folder

    # Resolve ancestry path: CLI arg > [export] section > default
    if ancestry_path:
        anc_path = Path(ancestry_path)
    else:
        anc_path = Path(config.output_dir) / config.export_xlsx
    if not anc_path.exists():
        sys.exit(f"Ancestry file not found: {anc_path}")

    # Resolve normalized_for_trace dir
    norm_dir = (
        Path(normalized_dir)
        if normalized_dir
        else Path(config.output_dir) / "normalized_for_trace"
    )

    # Resolve output dir
    out_dir = (
        Path(output_dir)
        if output_dir
        else Path(config.output_dir) / "compliance"
    )

    print(f"Ancestry       : {anc_path}")
    print(f"Normalized dir : {norm_dir}")
    print(f"Output         : {out_dir}")
    print()

    ancestry = _load_df(anc_path)

    # All sources: hierarchy + extra_links (deduplicated by label)
    all_sources: dict[str, SourceEntry] = {s.label: s for s in config.sources}
    for s in config.extra_links:
        if s.label not in all_sources:
            all_sources[s.label] = s

    hierarchy_list = list(config.hierarchy)

    for label, entry in all_sources.items():
        source_df = _load_source_df(entry, norm_dir)
        if source_df is None or "RequirementID" not in source_df.columns:
            print(f"  [   0 rows] {label!r} — could not resolve source IDs (check normalized_dir)")
            continue

        # Determine the level column for this source so we can also pick up
        # requirements that appear only as ancestors (not as leaf RequirementID).
        if label in hierarchy_list:
            lvl_idx = hierarchy_list.index(label)
            level_col: str | None = f"Level {lvl_idx} ({label})"
        else:
            level_col = None

        req_ids = set(source_df["RequirementID"].str.strip().dropna())
        rows = _extract_rows(ancestry, req_ids, source_df, level_col)
        stem = _output_stem(entry)
        dest = out_dir / f"{stem}_normalized_compliance_matrix.{fmt}"
        _write(rows, dest, fmt)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="requirements_cli.py matrix",
        description="Dissect annotated ancestry back into per-source compliance matrices."
    )
    parser.add_argument("-c", "--config", required=True, help="Path to .cfg file")
    parser.add_argument(
        "--ancestry",
        default=None,
        help="Path to annotated ancestry file (overrides cfg export path)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory for output files (default: <output_dir>/compliance/)",
    )
    parser.add_argument(
        "--normalized-dir",
        default=None,
        help="Directory containing per-source normalized files (default: <output_dir>/normalized_for_trace/)",
    )
    parser.add_argument(
        "--fmt",
        choices=["csv", "xlsx"],
        default="csv",
        help="Output format (default: csv)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(message)s",
    )
    try:
        run(args.config, args.ancestry, args.output_dir, args.normalized_dir, args.fmt)
    except (FileNotFoundError, ValueError) as exc:  # a config error
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit("compliance_matrix.py was merged into the single command line: run `python requirements_cli.py matrix -c <cfg>`")

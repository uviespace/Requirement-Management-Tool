"""File import: inspect uploads, run RM processors, sync into the database.

Flow:
1. ``save_upload`` stores the uploaded file under data/uploads/<project id>/.
2. ``inspect_file`` reads sheet names + headers and applies RM's automatic
   column mapping so the web form only has to ask about unmapped columns.
3. ``run_import`` seeds RM's FileCache with the user's choices, runs the
   matching RM processor non-interactively, then syncs the normalized rows
   into the project database: new rows are created, existing rows are diffed
   field-by-field (recording ChangeRecords and bumping versions), and rows
   that disappeared from a re-imported document are marked deleted. So are
   rows the source itself marks deleted (see ``is_marked_deleted``), which
   are kept in the trace like every other deleted requirement.
"""
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import settings
from ..models import (
    RM_COLUMN_TO_ATTR,
    ChangeRecord,
    Document,
    Project,
    Requirement,
    RequirementLink,
    utcnow,
)
from ..rm_bridge import corrected_column_mapping, non_interactive, rm, source_text_kept
from .changes import record_change, write_fields

# Compliance / Applicability values are single tokens by convention, but source
# documents deliver them with line breaks from wrapped spreadsheet cells. The
# vocabulary itself is left alone — a project using "Y"/"-"/"???" instead of
# C/PC/NC is not an error and aggregate_compliance concatenates it as-is.
# Manual edits clean these columns (clean_short_value).
SHORT_VALUE_COLUMNS = ("Compliance", "Applicability", "SubSysApplicability")
# Of those, the ones whose special characters indicate a defect worth listing.
# An import keeps them as written and Resolve lists them (tracing.special_char_values):
# no silent rewrite, the fix belongs in the source document. SubSysApplicability
# is cleaned on import instead, and not flagged: it holds a *list* of subsystem
# abbreviations ("PDU\nXCU\nHAR"), where a line break is the separator rather
# than damage, so flagging it would bury the real cases under the whole column.
FLAGGED_VALUE_COLUMNS = ("Compliance", "Applicability")
# Tab/newline/CR are deliberately absent here — they carry word separation, so
# they are collapsed into a space below rather than dropped.
_CONTROL_RE = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f-\\x9f\\u200b-\\u200f\\ufeff]")
_WHITESPACE_RUN_RE = re.compile(r"\s+")

def is_marked_deleted(values: dict) -> bool:
    """Does the source row itself say this requirement is withdrawn? The
    core's rule (utils/tracer/loader.is_marked_deleted), shared with the CLI:
    Title, Definition or Notes starts with "[DELETED]" or the word "deleted"."""
    return rm().is_marked_deleted(values)


def has_special_chars(value: str) -> bool:
    """Does a Compliance/Applicability value hold a line break, control or
    zero-width character? The core's rule (utils/tracer/loader.has_special_chars),
    the one the CLI warns by."""
    return rm().has_special_chars(value)


def clean_short_value(value: str) -> str:
    """Line breaks and tabs become a single space, runs of whitespace collapse,
    zero-width and control characters are dropped."""
    if not value:
        return value
    return _WHITESPACE_RUN_RE.sub(" ", _CONTROL_RE.sub("", value)).strip()


# A ParentID cell that says "Created" is not naming a parent: it states that
# the requirement originates in the document it sits in. There is nothing to
# trace up and nothing to review.
ORIGIN_MARKERS = {"created"}


def is_origin_marker(token: str) -> bool:
    return token.strip().lower() in ORIGIN_MARKERS


def has_origin_marker(cell: str) -> bool:
    return any(is_origin_marker(token) for token in rm().parent_ids(cell or ""))


def looks_like_id(token: str) -> bool:
    """Does the token have the shape of a requirement identifier? The core's
    rule (utils/tracer/loader.looks_like_id), shared with the CLI."""
    return rm().looks_like_id(token)


EXCEL_EXTS = {".xlsx", ".xls", ".xlsm"}
# ``.csv_SEMICOLON`` is csvsimple's brace format; the core reads it (utils/io_helpers.read_table).
CSV_EXTS = {".csv", ".csv_semicolon"}


def detect_kind(path: Path) -> str:
    ext = Path(path).suffix.lower()
    if ext in EXCEL_EXTS:
        return "excel"
    if ext in CSV_EXTS:
        return "csv"
    if ext == ".pdf":
        return "pdf"
    raise ValueError(
        f"Unsupported file type: {ext} (use xlsx/xls/xlsm, csv/csv_SEMICOLON or pdf)"
    )


def _clean(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    return "" if text.lower() == "nan" else text


def save_upload(project: Project, filename: str, content: bytes) -> Path:
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name)
    dest_dir = settings.upload_dir / str(project.id)  # never the code: ".." would escape
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{utcnow():%Y%m%d_%H%M%S}_{safe_name}"
    dest.write_bytes(content)
    return dest


def validate_stored_path(raw_path: str) -> Path:
    """Only accept paths inside the upload directory (form round-trips them)."""
    path = Path(raw_path).resolve()
    upload_root = settings.upload_dir.resolve()
    if upload_root not in path.parents:
        raise ValueError("Invalid stored file path")
    if not path.is_file():
        raise ValueError("Stored upload no longer exists")
    return path


@dataclass
class Inspection:
    stored_path: str
    filename: str
    file_kind: str  # excel | csv | pdf
    sheet_names: list
    sheet_name: str | None
    columns: list  # standardized source headers
    auto_mapping: dict  # source -> target (RM automatic)
    unmapped: list  # source columns needing a user decision
    targets: list  # the 18 RM target columns
    collisions: list = field(default_factory=list)  # (target, [source columns]) — only one can fill it
    samples: dict = field(default_factory=dict)  # source column -> up to two real values
    defaults: dict = field(default_factory=dict)  # colliding column -> preselected target or "skip"


def _recipe(document: Document) -> dict:
    """The stored file's headers and the RM column the document's import recipe
    sends each to, by the import's own rule: the stored mapping, else RM's
    automatic one ("skip" or "" for none). Empty if nothing is stored or the
    file is unreadable."""
    lib, mapping = rm(), document.mapping_dict()
    try:
        path = validate_stored_path(document.stored_path)
        if detect_kind(path) == "pdf":  # raw column names, as inspect_pdf names them
            columns = lib.pdf_extract.extract(path, json.loads(document.pdf_settings or "{}"))[0]
            return {c: mapping.get(c) or lib.auto_target(c) for c in columns}
        headers = lib.read_table(path, document.sheet_name or None, nrows=0).columns
    except (ValueError, OSError):
        return {}
    standard = {str(h): str(h).strip().lower().replace('"', "") for h in headers}  # as inspect_file names them
    return {h: mapping.get(c) or lib.auto_target(c) for h, c in standard.items()}


def recipe_column(document: Document, target: str) -> str:
    """The header of the stored file's column that the document's import
    recipe sends to ``target`` (an RM column). "" if none or unreadable."""
    return next((h for h, t in _recipe(document).items() if t == target), "")


def _squashed(column: str) -> str:
    """A column name compared with an RM field name: "Parent ID" -> "parentid"."""
    return column.strip().lower().replace(" ", "").replace("_", "")


def _mapping_collisions(mapping: dict) -> list:
    """Target columns that more than one source column maps to.

    Only one of them can survive the import, so this is reported rather than
    silently resolved — it is how the real subsystem data was lost.
    """
    by_target: dict[str, list] = {}
    for src, target in mapping.items():
        if target and target != "skip":
            by_target.setdefault(target, []).append(src)
    return [(target, sources) for target, sources in sorted(by_target.items()) if len(sources) > 1]


def _split_mapping(lib, columns: list) -> dict:
    """auto_mapping / unmapped / collisions / defaults for the mapping screen.

    Columns that map automatically to the same target (``ID`` and ``Object
    Identifier``, ``Status`` and ``Compliance``) leave the automatic mapping
    and need a choice. The column named after the target keeps it by default
    (``Compliance``, not ``Status``), else the first in file order; the others
    default to skip — the user can change any of them before the import runs.
    """
    auto_mapping = {col: lib.auto_target(col) for col in columns}
    collisions = _mapping_collisions(auto_mapping)
    defaults = {}
    for target, sources in collisions:
        keeper = next((src for src in sources if _squashed(src) == target.lower()), sources[0])
        for src in sources:
            defaults[src] = target if src == keeper else "skip"
    return {
        "auto_mapping": {c: t for c, t in auto_mapping.items() if t and c not in defaults},
        "unmapped": [c for c, t in auto_mapping.items() if not t or c in defaults],
        "collisions": collisions,
        "defaults": defaults,
    }


SAMPLE_ROWS = 20  # rows read for the mapping screen's sample values


def _two_values(values) -> list:
    """The first two non-empty values of a column, for the mapping screen."""
    return [v for v in (str(v).strip() for v in values) if v][:2]


def inspect_file(path: Path, sheet_name: str | None = None) -> Inspection:
    import pandas as pd

    lib = rm()
    kind = detect_kind(path)

    if kind == "pdf":
        return Inspection(str(path), path.name, "pdf", [], None, [], {}, [], lib.COLUMNS)

    # The header and the first rows, enough for two sample values per column
    # (the mapping screen shows them, as it does for a PDF).
    if kind == "excel":
        with pd.ExcelFile(path) as xls:
            sheets = [str(s) for s in xls.sheet_names]
            selected = sheet_name if sheet_name in sheets else sheets[0]
            df = pd.read_excel(xls, sheet_name=selected, nrows=SAMPLE_ROWS, dtype=str, keep_default_na=False)
    else:  # csv / csv_SEMICOLON: the core's reader (delimiter, encoding, braces)
        sheets, selected = [], None
        df = lib.read_table(path, nrows=SAMPLE_ROWS)

    # mirror RM's _standardize_columns
    columns = [str(c).strip().lower().replace('"', "") for c in df.columns]
    return Inspection(
        stored_path=str(path),
        filename=path.name,
        file_kind=kind,
        sheet_names=sheets,
        sheet_name=selected,
        columns=columns,
        samples={col: _two_values(df.iloc[:, i]) for i, col in enumerate(columns)},
        targets=lib.COLUMNS,
        **_split_mapping(lib, columns),
    )


def inspect_pdf(path: Path, pdf_settings: dict) -> Inspection:
    """Run the chosen extraction scheme and build an Inspection from its columns.

    Mirrors inspect_file's excel/csv path so a PDF, once its page range/crop/scheme
    are confirmed, reaches the same column-mapping screen the same way.
    """
    lib = rm()
    columns, rows = lib.pdf_extract.extract(path, pdf_settings)

    # A PDF's raw column "name" is really just whatever the table's cell
    # detector split off — see processors/pdf_extract.py's _join_wrapped for one
    # way a header can come out cosmetically mangled ("n Justification") while
    # every actual value in the column is fine. The mapping screen can't ask
    # someone to trust a label like that, so it gets a few real values instead.
    samples = {col: _two_values(row.get(col, "") for row in rows) for col in columns}

    return Inspection(
        stored_path=str(path),
        filename=path.name,
        file_kind="pdf",
        sheet_names=[],
        sheet_name=None,
        columns=columns,
        samples=samples,
        targets=lib.COLUMNS,
        **_split_mapping(lib, columns),
    )


def _manually_edited_fields(db: Session, requirements: list) -> set:
    """(requirement id, RM column) pairs whose most recent change was made by hand.

    A field edited manually and then re-imported unchanged is not listed: the
    import's own ChangeRecord is the later one, so the field has already been
    handed back to the source document.
    """
    ids = [r.id for r in requirements]
    if not ids:
        return set()
    latest: dict[tuple, tuple] = {}
    records = (
        db.query(ChangeRecord)
        .filter(ChangeRecord.requirement_id.in_(ids))
        .order_by(ChangeRecord.changed_at, ChangeRecord.id)
    )
    for change in records:
        latest[(change.requirement_id, change.field)] = change.source
    return {key for key, source in latest.items() if source == "manual"}


@dataclass
class ImportSummary:
    total_rows: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    restored: int = 0
    skipped_no_id: int = 0
    conflicts: list = field(default_factory=list)  # keys already owned by another document
    duplicate_keys: list = field(default_factory=list)  # same key on several source rows
    links_resolved: int = 0
    links_external: int = 0
    links_origin: int = 0  # ParentID marked "Created" — originates in this document
    links_ignored: int = 0  # ParentID content that is not an identifier at all
    cleaned_values: list = field(default_factory=list)  # (req_key, column, raw) subsystem lists flattened
    overwritten_edits: list = field(default_factory=list)  # (req_key, column, manual, imported)
    emptied: list = field(default_factory=list)  # (req_key, column, old): the mapping no longer fills it
    kept_edits: list = field(default_factory=list)  # (req_key, column, manual): same, but edited by hand
    applicability_forced: list = field(default_factory=list)  # req_keys whose Compliance became "-"
    links_same_level: int = 0  # parent references that resolve to a sibling, not an ancestor
    deleted_in_source: int = 0  # rows the file itself marks deleted (see is_marked_deleted)
    marked_deleted: list = field(default_factory=list)  # req_keys newly marked deleted by this import
    superseded: list = field(default_factory=list)  # labels of documents this import took over completely


class RemovalsNeedConfirmation(Exception):
    """An update would mark most of a document's requirements deleted."""

    def __init__(self, count: int, total: int):
        super().__init__(f"this update would mark {count} of {total} requirements deleted")
        self.count, self.total = count, total


def _refuse_collisions(mapping: dict) -> None:
    clashes = _mapping_collisions(mapping)
    if clashes:
        raise ValueError(
            "; ".join(f"columns {', '.join(srcs)} all map to {target}" for target, srcs in clashes)
            + " — map one of them there and skip or re-map the others. Nothing was changed."
        )


def run_import(
    db: Session,
    project: Project,
    document: Document,
    path: Path,
    *,
    sheet_name: str | None = None,
    column_mappings: dict | None = None,
    id_template: str | None = None,
    original_filename: str = "",
    pdf_settings: str | None = None,
    confirm_removals: bool = False,
) -> ImportSummary:
    kind = detect_kind(path)
    # What the recipe that produced the stored rows filled from its file; read
    # before this import replaces the recipe (see "dropped" below).
    previously_carried = {t for t in _recipe(document).values() if t and t != "skip"}

    if kind == "pdf":
        # The core's PDF reader with the scheme, crop and labels chosen on
        # screen. The chosen column mapping is applied by hand here since
        # nothing downstream of this (normalize_dataframe etc.) runs for PDFs.
        lib = rm()
        settings_dict = json.loads(pdf_settings) if pdf_settings else {}
        columns, extracted = lib.pdf_extract.extract(path, settings_dict)

        # Mirrors the non-pdf branch below: an explicit choice wins, otherwise
        # fall back to RM's alias table — import_mapping.html only emits a
        # src_cols/target_cols pair for columns the user actually had to
        # choose, so an auto-mapped column (shown as a read-only badge) has to
        # be re-derived here or it silently contributes nothing.
        chosen = column_mappings or {}
        applied = {c: chosen.get(c) or lib.auto_target(c) for c in columns}
        applied = {c: t for c, t in applied.items() if t}
        mapping = {c: t for c, t in applied.items() if t != "skip"}

        _refuse_collisions(mapping)
        rows = [
            {target: row.get(src, "") for src, target in mapping.items()}
            for row in extracted
        ]
        carried = set(mapping.values())
    else:
        lib = rm()
        cache = lib.FileCache(cache_dir=str(settings.rm_cache_dir))
        if column_mappings:
            cache.save_choices(str(path), column_mappings=column_mappings)
        if sheet_name:
            cache.save_choices(str(path), sheet_name=sheet_name)

        # RM's automatic first pass is dictated here: the cache only reaches
        # columns RM considers unmapped, so the user's own choice for an
        # automatic column has to go in through that pass. A "skip" goes in
        # too: it has to win over RM's own rule.
        overrides = {}
        for column in inspect_file(path, sheet_name=sheet_name).columns:
            target = (column_mappings or {}).get(column) or lib.auto_target(column)
            if target:
                overrides[column] = target
        # Left to RM, a second column for one target would be a terminal prompt.
        _refuse_collisions(overrides)

        with corrected_column_mapping(overrides), non_interactive(), source_text_kept():
            processor = lib.ExcelProcessor(cache)
            requirements = processor.extract_requirements(
                path, sheet_name=sheet_name, id_template=id_template or None
            )
            df = processor.requirements_to_dataframe(requirements)
            df = processor.normalize_dataframe(df)
        rows = df.to_dict(orient="records")
        applied = overrides
        carried = set(overrides.values()) - {"skip"}
    # The RM columns this file actually supplies. RM hands back all eighteen
    # whatever the file held, so a column the file never had arrives as blanks —
    # and writing those over an existing requirement would erase values that
    # came from somewhere else (the UVIE csv has no Applicability/Compliance,
    # so every re-import would wipe the verdicts recorded for it). A column the
    # file does not carry makes no claim about the requirement, and is left alone.
    carried.add("RequirementID")
    # A column the previous recipe filled from its file and this one does not
    # (a re-map moved it, or the update skips it): its stored values came from
    # the file and go with it — unless edited by hand since, then they stay.
    dropped = previously_carried - carried

    summary = ImportSummary(total_rows=len(rows))

    # A multi-ID cell ("ID1 ID2") is several requirements, split as the CLI
    # tracer splits it (the core's requirement_ids: "ABC-A IRD 2001" is one ID)
    incoming: dict[str, dict] = {}
    for row in rows:
        keys = lib.requirement_ids(_clean(row.get("RequirementID")))
        if not keys:
            summary.skipped_no_id += 1
            continue
        for key in keys:
            # A key seen twice collapses into one requirement: the first row,
            # as the CLI tracer keeps it. Synthesized ids in particular can
            # collide when the template's columns are not unique per row, so
            # report it instead of dropping the row silently.
            if key in incoming and key not in summary.duplicate_keys:
                summary.duplicate_keys.append(key)
            incoming.setdefault(key, row)

    existing_in_doc = {
        r.req_key: r
        for r in db.query(Requirement).filter_by(document_id=document.id).all()
    }
    existing_elsewhere = {
        r.req_key: r
        for r in db.query(Requirement)
        .filter(Requirement.project_id == project.id, Requirement.document_id != document.id)
        .all()
    }
    # Not one row identifiable: the sync below would mark every stored
    # requirement absent, i.e. delete the whole document. That is a missing ID
    # template or a wrong RequirementID column, never a real update.
    if existing_in_doc and not incoming:
        raise ValueError(
            f"No row of {original_filename or path.name} yields a RequirementID — check the "
            "ID template and the RequirementID column. Nothing was changed."
        )

    # Most of a document deleted by one update is more often a wrong file, sheet
    # or ID column than a real revision: ask before applying anything.
    active = [key for key, req in existing_in_doc.items() if req.status == "active"]
    doomed = [key for key in active if key not in incoming or is_marked_deleted(incoming[key])]
    if not confirm_removals and len(doomed) * 2 > len(active):
        raise RemovalsNeedConfirmation(len(doomed), len(active))

    # Which fields were last written by hand: a re-import is about to overwrite
    # them from the file, and that loss should be reported rather than silent.
    # The change log is the provenance — no extra bookkeeping to keep in sync.
    manual_fields = _manually_edited_fields(db, list(existing_in_doc.values()))

    def incoming_values(req_key: str, row: dict, existing: Requirement | None) -> dict:
        """The row as it should be stored: cleaned, and with the cross-field
        rules already applied.

        Rules are applied here rather than to the saved Requirement afterwards
        so that a value the rule corrects is simply never written — which is
        what makes re-running an import a no-op instead of a fresh pair of
        change records on every run.

        For an existing requirement, columns the file does not carry keep their
        stored value (see ``carried`` above), except those the previous recipe
        filled from its file (``dropped``): emptied, or kept and listed when
        edited by hand since.
        """
        from .rules import applicable_compliance

        values = {}
        for col, attr in RM_COLUMN_TO_ATTR.items():
            if col == "RequirementID":
                continue
            if existing is not None and col not in carried:
                values[col] = getattr(existing, attr) or ""
                if col in dropped and values[col]:
                    if (existing.id, col) in manual_fields:
                        summary.kept_edits.append((req_key, col, values[col]))
                    else:
                        summary.emptied.append((req_key, col, values[col]))
                        values[col] = ""
                continue
            value = _clean(row.get(col))
            if col in SHORT_VALUE_COLUMNS and col not in FLAGGED_VALUE_COLUMNS:
                cleaned = clean_short_value(value)
                if cleaned != value:
                    summary.cleaned_values.append((req_key, col, value))
                value = cleaned
            values[col] = value

        # Only when the file says something about the pair: a stored pair the
        # file never touched is the Resolve view's business, not this import's.
        if existing is None or {"Applicability", "Compliance"} & carried:
            ruled = applicable_compliance(values["Applicability"], values["Compliance"])
            if ruled != values["Compliance"]:
                summary.applicability_forced.append(req_key)
                values["Compliance"] = ruled
        return values

    for key, row in incoming.items():
        values = incoming_values(key, row, existing_in_doc.get(key))
        in_source = is_marked_deleted(values)
        summary.deleted_in_source += in_source
        # Every requirement of a superseded document is withdrawn with it.
        marked = in_source or document.superseded_by_id is not None
        if key in existing_in_doc:
            req = existing_in_doc[key]
            written = write_fields(db, req, values, source="import")
            summary.overwritten_edits += [(key, *w) for w in written if (req.id, w[0]) in manual_fields]
            changed = bool(written)
            if marked and req.status == "active":
                record_change(db, req, "Status", "active", "deleted", source="import",
                              note="marked deleted in source document")
                req.status = "deleted"
                if in_source:
                    summary.marked_deleted.append(key)
                changed = True
            elif not marked and req.status == "deleted":
                record_change(db, req, "Status", "deleted", "active", source="import",
                              note="present, and not marked deleted, in re-imported document")
                req.status = "active"
                summary.restored += 1
                changed = True
            if changed:
                req.version += 1
                summary.updated += 1
            else:
                summary.unchanged += 1
        elif key in existing_elsewhere:
            summary.conflicts.append(key)
        else:
            req = Requirement(project_id=project.id, document_id=document.id, req_key=key,
                              **{RM_COLUMN_TO_ATTR[col]: value for col, value in values.items()})
            if marked:
                req.status = "deleted"
                if in_source:
                    summary.marked_deleted.append(key)
            db.add(req)
            summary.created += 1

    # Requirements that vanished from a re-imported document are marked, not dropped
    for key, req in existing_in_doc.items():
        if key not in incoming and req.status == "active":
            record_change(db, req, "Status", "active", "deleted", source="import",
                          note="absent from re-imported document")
            req.status = "deleted"
            req.version += 1
            summary.removed += 1

    document.original_filename = original_filename or path.name
    document.stored_path = str(path)
    document.imported_at = utcnow()
    # The recipe goes with the rows it produced, so it can be corrected later
    # against the stored file instead of being reconstructed from memory: the
    # mapping applied (automatic columns and skips too), not only what was posted.
    document.sheet_name = sheet_name or ""
    document.id_template = id_template or ""
    document.column_mappings = json.dumps(applied)
    if pdf_settings:
        document.pdf_settings = pdf_settings

    db.flush()
    counts = rebuild_links(db, project)
    summary.links_resolved = counts.resolved
    summary.links_external = counts.external
    summary.links_origin = counts.origin
    summary.links_ignored = counts.ignored
    summary.links_same_level = counts.same_level

    from .supersession import auto_supersede

    summary.superseded = [doc.label for doc in auto_supersede(db, project, document)]

    db.commit()
    return summary


@dataclass
class LinkCounts:
    resolved: int = 0  # parent key matched a requirement of this project
    external: int = 0  # identifier-shaped, but no such requirement here
    origin: int = 0  # "Created" — the requirement originates in its own document
    ignored: int = 0  # not an identifier — no trace edge, see unparsed_parent_refs
    same_level: int = 0  # resolved, but to a sibling rather than an ancestor


def _is_same_level(child, parent, levels: dict) -> bool:
    """Is this resolved parent reference not actually pointing upward?

    A parent should be more abstract than its child, i.e. at a lower hierarchy
    level. Same document is the common case: a requirement citing its own
    neighbour in the ParentID cell. Unranked documents (level None) are not
    judged — there is no order to compare against.
    """
    if child.document_id == parent.document_id:
        return True
    child_level, parent_level = levels.get(child.document_id), levels.get(parent.document_id)
    if child_level is None or parent_level is None:
        return False
    return parent_level >= child_level


def rebuild_links(db: Session, project: Project) -> LinkCounts:
    """Recompute all child->parent trace edges from parent_refs.

    Deleted requirements keep their edges, in both directions: a withdrawn
    requirement is still part of how its children came about, and dropping the
    edge would turn every child of a deleted parent into an unresolved external
    reference. What deletion changes is what the edge carries — deleted
    requirements contribute no Compliance/Applicability (tracing.py) and a
    requirement whose only parents are deleted is flagged orphaned.
    """
    lib = rm()
    db.query(RequirementLink).filter_by(project_id=project.id).delete()
    everything = db.query(Requirement).filter_by(project_id=project.id).all()
    by_key = {r.req_key: r for r in everything}
    # Case- and separator-insensitive fallback (the core's norm_id, which the
    # CLI uses too), only where the normalized form is unambiguous.
    norms: dict[str, list] = {}
    for r in everything:
        norms.setdefault(lib.norm_id(r.req_key), []).append(r)
    by_norm = {n: reqs[0] for n, reqs in norms.items() if len(reqs) == 1}

    levels = {
        doc.id: doc.hierarchy_level
        for doc in db.query(Document).filter_by(project_id=project.id)
    }

    counts = LinkCounts()
    for req in everything:
        for parent_key in lib.parent_ids(req.parent_refs or ""):
            if is_origin_marker(parent_key):
                # Origin, not a reference: the requirement starts here.
                counts.origin += 1
                continue
            parent = by_key.get(parent_key) or by_norm.get(lib.norm_id(parent_key))
            if parent is req:
                # Naming itself resolves, to the same document, but traces
                # nowhere: no edge. Counted like any same-level reference;
                # Resolve lists it with them (tracing.same_level_parent_refs).
                counts.resolved += 1
                counts.same_level += 1
                continue
            if parent is None and not looks_like_id(parent_key):
                # Prose, placeholders and truncated ids in the source cell —
                # tracked by tracing.unparsed_parent_refs, never a trace edge.
                counts.ignored += 1
                continue
            same_level = parent is not None and _is_same_level(req, parent, levels)
            db.add(
                RequirementLink(
                    project_id=project.id,
                    child_id=req.id,
                    parent_id=parent.id if parent else None,
                    parent_key=parent_key,
                    resolved=parent is not None,
                    same_level=same_level,
                )
            )
            if parent:
                counts.resolved += 1
                counts.same_level += same_level
            else:
                counts.external += 1
    return counts

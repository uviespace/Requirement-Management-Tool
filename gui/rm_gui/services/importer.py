"""File import: inspect uploads, run RM processors, sync into the database.

Flow:
1. ``save_upload`` stores the uploaded file under data/uploads/<project id>/.
2. ``inspect_file`` reads sheet names + headers and applies RM's automatic
   column mapping so the web form only has to ask about unmapped columns.
3. ``plan_import`` seeds RM's FileCache with the user's choices, runs the
   matching RM processor non-interactively and compares the normalized rows
   with the project database, writing nothing: new rows, field changes, rows
   that disappeared from a re-imported document or that the source itself
   marks deleted (see ``is_marked_deleted``; kept in the trace like every
   other deleted requirement). A difference the user has a stake in (a field
   edited by hand, a field the mapping no longer fills, a touched requirement
   deleted or restored, an ID another document owns) is a conflict, and so is
   a *lost* requirement: absent from the file and mentioned nowhere in it.
4. The review page shows the plan; ``apply_plan`` writes it with the user's
   decisions, recording ChangeRecords and bumping versions.
"""
import hashlib
import json
import math
import re
import tempfile
from uuid import uuid4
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
from .changes import record_change, record_rejection, write_fields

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
    # the random part: a same-second upload of the same name must not overwrite
    # a file an open review page still points at
    dest = dest_dir / f"{utcnow():%Y%m%d_%H%M%S}_{uuid4().hex[:8]}_{safe_name}"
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
    header_row: int = 1  # the row holding the column names, counted from 1


def _recipe(document: Document) -> dict:
    """The stored file's headers and the RM column the document's import recipe
    sends each to, by the import's own rule: the stored mapping, else RM's
    automatic one ("skip" or "" for none). Empty if nothing is stored or the
    file is unreadable."""
    lib, mapping = rm(), document.mapping_dict()
    try:
        path = validate_stored_path(document.stored_path or "")  # a new document has none
        if detect_kind(path) == "pdf":  # raw column names, as inspect_pdf names them
            columns = lib.pdf_extract.extract(path, json.loads(document.pdf_settings or "{}"))[0]
            return {c: mapping.get(c) or lib.auto_target(c) for c in columns}
        headers = lib.read_table(path, document.sheet_name or None, nrows=0, header_row=document.header_row or 1).columns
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


def inspect_file(path: Path, sheet_name: str | None = None, header_row: int = 1) -> Inspection:
    """Sheet names, headers and sample values of a spreadsheet or CSV, the
    headers read from ``header_row`` (counted from 1)."""
    import pandas as pd

    lib = rm()
    kind = detect_kind(path)

    if kind == "pdf":
        return Inspection(str(path), path.name, "pdf", [], None, [], {}, [], lib.COLUMNS)
    if header_row < 1:
        raise ValueError(f"The header row is counted from 1, not {header_row}")

    # The header and the first rows, enough for two sample values per column
    # (the mapping screen shows them, as it does for a PDF).
    if kind == "excel":
        with pd.ExcelFile(path) as xls:
            sheets = [str(s) for s in xls.sheet_names]

            def read(name):
                return pd.read_excel(xls, sheet_name=name, nrows=SAMPLE_ROWS, dtype=str, keep_default_na=False,
                                     skiprows=header_row - 1)

            if sheet_name in sheets:
                selected, df = sheet_name, read(sheet_name)
            else:  # the first sheet with an ID column: a real document opens on "Introduction"
                for selected in sheets:
                    df = read(selected)
                    if any(lib.auto_target(c) == "RequirementID" for c in df.columns):
                        break
                else:
                    selected, df = sheets[0], read(sheets[0])
    else:  # csv / csv_SEMICOLON: the core's reader (delimiter, encoding, braces)
        sheets, selected = [], None
        df = lib.read_table(path, nrows=SAMPLE_ROWS, header_row=header_row)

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
        header_row=header_row,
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


# Who owns a field is read from the change log, the only provenance: the
# latest record of the field decides. An import, or no record at all (the value
# came with the requirement), leaves the field to the file; a hand edit
# ("manual") or a decision on the review page ("review") gives it to the user.
USER_SOURCES = ("manual", "review")


def _latest_changes(db: Session, requirements: list) -> dict:
    """(requirement id, field) -> the most recent ChangeRecord of that field."""
    ids = [r.id for r in requirements]
    if not ids:
        return {}
    records = (
        db.query(ChangeRecord)
        .filter(ChangeRecord.requirement_id.in_(ids))
        .order_by(ChangeRecord.changed_at, ChangeRecord.id)
    )
    return {(change.requirement_id, change.field): change for change in records}


def _digest(*parts) -> str:
    return hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:16]


def decision_name(req_key: str, field: str) -> str:
    """The form field a conflict's choice is posted in. Keyed by requirement and
    field, so a decision cannot land on another item of a plan that changed."""
    return "decide-" + _digest(req_key, field)


def untick_token(req_key: str, field: str, value: str) -> str:
    """A plain change as the review page posts it. Keyed by the incoming value
    too, so a stale untick cannot reject a value the user never saw."""
    return _digest(req_key, field, value)


# What each kind of conflict offers, and how the summary reports the choice.
CHOICES = {
    "edited": {"keep": ("keep current", "kept"), "take": ("take the file's", "taken from file")},
    "dropped": {"keep": ("keep", "kept"), "empty": ("empty", "emptied")},
    "delete": {"keep": ("keep active", "kept active"), "delete": ("mark deleted", "marked deleted")},
    "lost": {"keep": ("keep active", "kept active"), "delete": ("mark deleted", "marked deleted")},
    "restore": {"keep": ("keep deleted", "kept deleted"), "restore": ("restore", "restored")},
    "elsewhere": {"skip": ("skip", "skipped"), "move": ("move here", "moved")},
}


@dataclass
class Item:
    """One difference between the stored document and its file: a conflict, a
    plain change, or a value kept by an earlier decision."""

    req_key: str
    field: str  # an RM column, "Status", "Document" (another document owns the ID), "" (a new requirement)
    # conflicts: edited | dropped | delete | lost | restore | elsewhere; plain changes: field | new | delete | restore
    kind: str
    old: str = ""
    new: str = ""  # the incoming value, cleaned and ruled as it would be stored
    raw: str = ""  # the file's own value, where cleaning or the applicability rule changed it
    note: str = ""  # why a Status changes
    details: tuple = ()  # (column, old, new): what moving the requirement here would write

    @property
    def decision_name(self) -> str:
        return decision_name(self.req_key, self.field)

    @property
    def token(self) -> str:
        return untick_token(self.req_key, self.field, self.new)

    @property
    def choices(self) -> dict:
        return CHOICES.get(self.kind, {})


@dataclass
class ImportSummary:
    total_rows: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    restored: int = 0
    skipped_no_id: int = 0
    duplicate_keys: list = field(default_factory=list)  # same key on several source rows
    links_resolved: int = 0
    links_external: int = 0
    links_origin: int = 0  # ParentID marked "Created" — originates in its own document (project-wide, like links_*)
    links_ignored: int = 0  # ParentID content that is not an identifier at all
    cleaned_values: list = field(default_factory=list)  # (req_key, column, raw) subsystem lists flattened
    applicability_forced: list = field(default_factory=list)  # req_keys whose Compliance became "-"
    links_deeper: int = 0  # parent references to a deeper level: never a parent, not traced
    deleted_in_source: int = 0  # rows the file itself marks deleted (see is_marked_deleted)
    marked_deleted: list = field(default_factory=list)  # req_keys newly marked deleted by this import
    superseded: list = field(default_factory=list)  # labels of documents this import took over completely
    decided: list = field(default_factory=list)  # (req_key, field, what was done) per conflict
    unticked: list = field(default_factory=list)  # (req_key, field, incoming value) plain changes left out
    kept: list = field(default_factory=list)  # (req_key, field, value) kept by an earlier decision
    lost: list = field(default_factory=list)  # req_keys absent from the file and mentioned nowhere in it


@dataclass
class ImportPlan:
    """What an import would do, computed without writing anything."""

    document: Document
    recipe: dict  # the Document fields an applied import stores with its rows
    summary: ImportSummary  # what the file says; apply_plan adds what was written
    values: dict = field(default_factory=dict)  # incoming req_key -> its values, as they would be stored
    existing: set = field(default_factory=set)  # incoming keys this document already has
    marked: set = field(default_factory=set)  # incoming keys that arrive deleted
    in_source: set = field(default_factory=set)  # of those, the ones the file itself marks deleted
    conflicts: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    kept: list = field(default_factory=list)  # kept by an earlier decision
    doomed: int = 0  # active requirements the update would mark deleted
    active: int = 0

    @property
    def mass_deletion(self) -> bool:
        """Most of a document deleted by one update is more often a wrong file,
        sheet or ID column than a real revision."""
        return self.doomed * 2 > self.active

    @property
    def lost(self) -> list:
        """Requirements the file dropped without a word: an error in the
        document, never a plain change."""
        return [c.req_key for c in self.conflicts if c.kind == "lost"]

    def undecided(self, decisions: dict) -> list:
        return [c for c in self.conflicts if decisions.get((c.req_key, c.field)) not in c.choices]


class ReviewRequired(Exception):
    """A plan was applied with a conflict nobody decided."""

    def __init__(self, items: list):
        super().__init__("undecided: " + ", ".join(f"{i.req_key} {i.field}" for i in items))
        self.items = items


def _refuse_collisions(mapping: dict) -> None:
    clashes = _mapping_collisions(mapping)
    if clashes:
        raise ValueError(
            "; ".join(f"columns {', '.join(srcs)} all map to {target}" for target, srcs in clashes)
            + " — map one of them there and skip or re-map the others. Nothing was changed."
        )


# Where a mention of a vanished ID does not explain it: its own row (gone) and
# a ParentID naming it (that is a child still relying on it, which is worse).
_NOT_A_MENTION = ("RequirementID", "ParentID")


def _mentioned_in(key: str, incoming: dict) -> str:
    """Where the file names this ID other than as an ID or a parent, as
    "ROW (Column)", e.g. a change note "INS-0018 merged into INS-0003"; ""
    when nowhere. Only the columns the mapping reads are searched."""
    pattern = re.compile(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", re.IGNORECASE)
    for row_key, row in incoming.items():
        for column, value in row.items():
            if column not in _NOT_A_MENTION and pattern.search(_clean(value)):
                return f"{row_key} ({column})"
    return ""


def read_rows(
    path: Path,
    *,
    sheet_name: str | None = None,
    header_row: int = 1,
    column_mappings: dict | None = None,
    id_template: str | None = None,
    pdf_settings: str | None = None,
) -> tuple:
    """The file's rows as an import reads them, keyed by RM column: (rows, the
    mapping applied, the RM columns the file carries). What plan_import
    compares with the database, and what the mapping page previews."""
    lib = rm()
    if detect_kind(path) == "pdf":
        # The core's PDF reader with the scheme, crop and labels chosen on
        # screen. The chosen column mapping is applied by hand here since
        # nothing downstream of this (normalize_dataframe etc.) runs for PDFs.
        settings_dict = json.loads(pdf_settings) if pdf_settings else {}
        columns, extracted = lib.pdf_extract.extract(path, settings_dict)

        # Mirrors the non-pdf branch below: an explicit choice wins, otherwise
        # fall back to RM's alias table — a caller that posts no choice for a
        # column (the bulk import, run_import) leaves it to its suggestion,
        # so that has to be re-derived here or it silently contributes nothing.
        chosen = column_mappings or {}
        applied = {c: chosen.get(c) or lib.auto_target(c) for c in columns}
        applied = {c: t for c, t in applied.items() if t}
        mapping = {c: t for c, t in applied.items() if t != "skip"}

        _refuse_collisions(mapping)
        rows = [
            {target: row.get(src, "") for src, target in mapping.items()}
            for row in extracted
        ]
        return rows, applied, set(mapping.values())

    # RM's automatic first pass is dictated here: the cache only reaches
    # columns RM considers unmapped, so the user's own choice for an
    # automatic column has to go in through that pass. A "skip" goes in
    # too: it has to win over RM's own rule.
    overrides = {}
    for column in inspect_file(path, sheet_name=sheet_name, header_row=header_row).columns:
        target = (column_mappings or {}).get(column) or lib.auto_target(column)
        if target:
            overrides[column] = target
    if id_template:
        # The template's IDs are the RequirementID (its column, standardized,
        # is "requirementid"); an ID column of the file ("ID") only feeds it.
        overrides.update({c: "skip" for c, t in overrides.items() if t == "RequirementID" and c != "requirementid"})
    # Left to RM, a second column for one target would be a terminal prompt.
    _refuse_collisions(overrides)

    # The choices reach RM's second pass through its FileCache, a "skip" too
    # (see corrected_column_mapping). A throwaway one per read: a choice never
    # outlives the request that posted it, where a kept one (a preview's, a
    # cancelled run's) would silently answer a later read of the same file.
    scratch = tempfile.TemporaryDirectory()
    cache = lib.FileCache(cache_dir=scratch.name)
    cache.save_choices(str(path), column_mappings={**(column_mappings or {}), **overrides})
    if sheet_name:
        cache.save_choices(str(path), sheet_name=sheet_name)

    with scratch, corrected_column_mapping(overrides), non_interactive(), source_text_kept():
        processor = lib.ExcelProcessor(cache)
        requirements = processor.extract_requirements(
            path, sheet_name=sheet_name, id_template=id_template or None, header_row=header_row
        )
        df = processor.requirements_to_dataframe(requirements)
        df = processor.normalize_dataframe(df)
    return df.to_dict(orient="records"), overrides, set(overrides.values()) - {"skip"}


def _incoming(rows: list, summary: ImportSummary) -> dict:
    """req_key -> its row, counting the rows without an ID and the duplicate
    keys into ``summary``.

    A multi-ID cell ("ID1 ID2") is several requirements, split as the CLI
    tracer splits it (the core's requirement_ids: "ABC-A IRD 2001" is one ID)."""
    incoming: dict[str, dict] = {}
    for row in rows:
        keys = rm().requirement_ids(_clean(row.get("RequirementID")))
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
    return incoming


PREVIEW_ROWS = 25  # requirements the mapping page shows


def preview(path: Path, **options) -> dict:
    """The first requirements of the file as the import reads them, in
    the RM columns the file carries, with the counts that show a wrong setting
    (a header row or ID template that yields no IDs, an ID column that is not
    unique). ``options``: those of read_rows."""
    rows, _applied, carried = read_rows(path, **options)
    summary = ImportSummary(total_rows=len(rows))
    incoming = _incoming(rows, summary)
    columns = ["RequirementID", *(c for c in rm().COLUMNS if c in carried and c != "RequirementID")]
    shown = [{"RequirementID": key, **{c: _clean(row.get(c)) for c in columns[1:]}}
             for key, row in list(incoming.items())[:PREVIEW_ROWS]]
    return {"columns": columns, "rows": shown, "requirements": len(incoming), "summary": summary}


def plan_import(
    db: Session,
    project: Project,
    document: Document,
    path: Path,
    *,
    sheet_name: str | None = None,
    header_row: int = 1,
    column_mappings: dict | None = None,
    id_template: str | None = None,
    original_filename: str = "",
    pdf_settings: str | None = None,
    replacing_ids: bool = False,
) -> ImportPlan:
    """Read the file and classify every difference to the stored document.
    Writes nothing; ``document`` may be a new one not yet in the session.
    ``replacing_ids``: the user changed the RequirementID mapping on purpose,
    so the old IDs vanish by that choice, not because the document lost them."""
    from .rules import applicable_compliance

    # What the recipe that produced the stored rows filled from its file; read
    # before this import replaces the recipe (see "dropped" below).
    previously_carried = {t for t in _recipe(document).values() if t and t != "skip"}

    rows, applied, carried = read_rows(
        path, sheet_name=sheet_name, header_row=header_row, column_mappings=column_mappings,
        id_template=id_template, pdf_settings=pdf_settings,
    )
    # The RM columns this file actually supplies. RM hands back all eighteen
    # whatever the file held, so a column the file never had arrives as blanks —
    # and writing those over an existing requirement would erase values that
    # came from somewhere else (the UVIE csv has no Applicability/Compliance,
    # so every re-import would wipe the verdicts recorded for it). A column the
    # file does not carry makes no claim about the requirement, and is left alone.
    carried.add("RequirementID")
    # A column the previous recipe filled from its file and this one does not
    # (a re-map moved it, or the update skips it): its stored values came from
    # the file and would go with it. Each non-empty one is a conflict.
    dropped = previously_carried - carried

    recipe = {
        "original_filename": original_filename or path.name,
        "stored_path": str(path),
        # The recipe goes with the rows it produced, so it can be corrected later
        # against the stored file instead of being reconstructed from memory: the
        # mapping applied (automatic columns and skips too), not only what was posted.
        "sheet_name": sheet_name or "",
        "header_row": header_row,
        "id_template": id_template or "",
        "column_mappings": json.dumps(applied),
    }
    if pdf_settings:
        recipe["pdf_settings"] = pdf_settings
    plan = ImportPlan(document, recipe, ImportSummary(total_rows=len(rows)))
    summary = plan.summary
    incoming = _incoming(rows, summary)

    in_project = db.query(Requirement).filter_by(project_id=project.id).all()
    # a new document has no id yet: everything of the project is elsewhere
    existing_in_doc = {r.req_key: r for r in in_project if document.id is not None and r.document_id == document.id}
    existing_elsewhere = {r.req_key: r for r in in_project if r.req_key not in existing_in_doc}
    # Not one row identifiable: the sync below would mark every stored
    # requirement absent, i.e. delete the whole document. That is a missing ID
    # template or a wrong RequirementID column, never a real update.
    if existing_in_doc and not incoming:
        raise ValueError(
            f"No row of {original_filename or path.name} yields a RequirementID — check the "
            "ID template and the RequirementID column. Nothing was changed."
        )

    latest = _latest_changes(db, list(existing_in_doc.values()))
    touched = {req_id for (req_id, _field), change in latest.items() if change.source in USER_SOURCES}

    def owned_by_user(req: Requirement, column: str) -> bool:
        change = latest.get((req.id, column))
        return change is not None and change.source in USER_SOURCES

    def rejected(req: Requirement, column: str, value: str) -> bool:
        """Did the user keep this field over exactly this file value before?"""
        change = latest.get((req.id, column))
        return change is not None and change.source == "review" and change.note == value

    def incoming_values(req_key: str, row: dict, existing: Requirement | None) -> tuple:
        """The row as it would be stored, cleaned and with the cross-field rules
        already applied, and the file's own value of each field they changed.

        Rules are applied here rather than to the saved Requirement afterwards
        so that a value the rule corrects is simply never written — which is
        what makes re-running an import a no-op instead of a fresh pair of
        change records on every run.

        For an existing requirement, columns the file does not carry keep their
        stored value (see ``carried`` above), except those the previous recipe
        of this document filled from its file (``dropped``): those would be emptied.
        """
        values, raw = {}, {}
        for col, attr in RM_COLUMN_TO_ATTR.items():
            if col == "RequirementID":
                continue
            if existing is not None and col not in carried:
                own = col in dropped and existing.document_id == document.id
                values[col] = "" if own else getattr(existing, attr) or ""
                continue
            value = _clean(row.get(col))
            if col in SHORT_VALUE_COLUMNS and col not in FLAGGED_VALUE_COLUMNS:
                cleaned = clean_short_value(value)
                if cleaned != value:
                    summary.cleaned_values.append((req_key, col, value))
                    raw[col] = value
                value = cleaned
            values[col] = value

        # Only when the file says something about the pair: a stored pair the
        # file never touched is the Resolve view's business, not this import's.
        if existing is None or {"Applicability", "Compliance"} & carried:
            ruled = applicable_compliance(values["Applicability"], values["Compliance"])
            if ruled != values["Compliance"]:
                summary.applicability_forced.append(req_key)
                if existing is None or "Compliance" in carried:
                    raw.setdefault("Compliance", values["Compliance"])
                values["Compliance"] = ruled
        return values, raw

    def status_change(req: Requirement, target: str, note: str) -> None:
        if target == req.status:
            return
        deleting = target == "deleted"
        item = Item(req.req_key, "Status", "delete" if deleting else "restore", req.status, target, note=note)
        if rejected(req, "Status", target):
            plan.kept.append(item)
            return
        # deleting: the user touched any of its fields; restoring: its Status was set by hand
        by_user = req.id in touched if deleting else owned_by_user(req, "Status")
        (plan.conflicts if by_user else plan.changes).append(item)
        plan.doomed += deleting

    for key, row in incoming.items():
        req = existing_in_doc.get(key) or existing_elsewhere.get(key)
        values, raw = incoming_values(key, row, req)
        plan.values[key] = values
        if is_marked_deleted(values):
            summary.deleted_in_source += 1
            plan.in_source.add(key)
        # Every requirement of a superseded document is withdrawn with it.
        if key in plan.in_source or document.superseded_by_id is not None:
            plan.marked.add(key)

        if req is None:
            plan.changes.append(Item(key, "", "new", new=values["Title"] or values["Definition"]))
            continue
        current = {col: getattr(req, RM_COLUMN_TO_ATTR[col]) or "" for col in values}
        differences = [(col, current[col], value) for col, value in values.items() if value != current[col]]
        if key in existing_elsewhere:
            status = "deleted" if key in plan.marked else "active"
            if status != req.status:  # the move restores or deletes it as well
                differences.append(("Status", req.status, status))
            plan.conflicts.append(Item(key, "Document", "elsewhere", req.document.label, document.label,
                                       details=tuple(differences)))
            continue
        plan.existing.add(key)
        for col, old, new in differences:
            item = Item(key, col, "field", old, new, raw.get(col, ""))
            if col in dropped:
                item.kind = "dropped"  # whoever owns it
                plan.conflicts.append(item)
                continue
            if owned_by_user(req, col):
                item.kind = "edited"
            if rejected(req, col, new):
                plan.kept.append(item)
            elif item.kind == "edited":
                plan.conflicts.append(item)
            else:
                plan.changes.append(item)
        status_change(req, "deleted" if key in plan.marked else "active",
                      "marked deleted in source document" if key in plan.marked
                      else "present, and not marked deleted, in re-imported document")

    # Requirements that vanished from a re-imported document are marked, not
    # dropped. One the file mentions nowhere is lost: a document that drops a
    # requirement without a word has an error, so it is always asked about.
    for key, req in existing_in_doc.items():
        if key in incoming or req.status == "deleted":
            continue
        mention = _mentioned_in(key, incoming)
        if mention or replacing_ids:
            note = f"mentioned in {mention}" if mention else "the RequirementID mapping changed"
            status_change(req, "deleted", f"absent from re-imported document; {note}")
            continue
        plan.conflicts.append(Item(key, "Status", "lost", req.status, "deleted",
                                   note="absent from the file and mentioned nowhere in it"))
        plan.doomed += 1
    plan.active = sum(req.status == "active" for req in existing_in_doc.values())
    return plan


def apply_plan(
    db: Session,
    project: Project,
    plan: ImportPlan,
    decisions: dict | None = None,
    unticked=(),
) -> ImportSummary:
    """Write the plan: every plain change except the unticked ones (their
    ``Item.token``), and every conflict as decided (``decisions``: (req_key,
    field) -> one of the item's choices). Refuses a plan with an undecided
    conflict. A field or deletion kept over the file's value is recorded as a
    ``review`` change with the rejected value in its note."""
    decisions = decisions or {}
    undecided = plan.undecided(decisions)
    if undecided:
        raise ReviewRequired(undecided)
    document, summary = plan.document, plan.summary
    if document.id is None:
        db.add(document)
        db.flush()
    reqs = {r.req_key: r for r in db.query(Requirement).filter_by(project_id=project.id)}
    written = set()  # keys of the stored requirements this import changed

    def set_status(req: Requirement, status: str, note: str) -> None:
        record_change(db, req, "Status", req.status, status, source="import", note=note)
        req.status = status
        if status == "active":
            summary.restored += 1
        elif req.req_key in plan.in_source:
            summary.marked_deleted.append(req.req_key)
        else:  # absent from the file, or its document is superseded
            summary.removed += 1

    def take(item: Item) -> None:
        key = item.req_key
        if item.kind == "new":
            req = Requirement(project_id=project.id, document_id=document.id, req_key=key,
                              **{RM_COLUMN_TO_ATTR[col]: value for col, value in plan.values[key].items()})
            if key in plan.marked:
                req.status = "deleted"
            if key in plan.in_source:
                summary.marked_deleted.append(key)
            db.add(req)
            summary.created += 1
            return
        req = reqs[key]
        if item.kind == "elsewhere":
            record_change(db, req, "Document", item.old, item.new, source="import", note="moved by import")
            req.document = document
            write_fields(db, req, plan.values[key], source="import")
            for column, old, new in item.details:
                if column == "Status":
                    set_status(req, new, "moved by import")
        elif item.field == "Status":
            set_status(req, item.new, item.note)
        else:
            write_fields(db, req, {item.field: item.new}, source="import")
        written.add(key)

    for item in plan.changes:
        if item.token not in unticked:
            take(item)
            continue
        if item.kind != "new":  # a new requirement left out is simply not created
            record_rejection(db, reqs[item.req_key], item.field, item.old, item.new)
        summary.unticked.append((item.req_key, item.field, item.new))
    for item in plan.conflicts:
        choice = decisions[(item.req_key, item.field)]
        summary.decided.append((item.req_key, item.field, item.choices[choice][1]))
        if choice == "keep" and item.kind != "dropped":
            record_rejection(db, reqs[item.req_key], item.field, item.old, item.new)
        elif choice not in ("keep", "skip"):
            take(item)
    summary.kept = [(item.req_key, item.field, item.old) for item in plan.kept]
    summary.lost = plan.lost
    db.flush()  # a requirement moved here by take() now has this document_id
    for req in reqs.values():  # this issue of the document sets the flag, or resolves it
        if req.document_id == document.id:
            req.lost = req.req_key in plan.lost

    for key in written:
        reqs[key].version += 1
    summary.updated = len(written & plan.values.keys())
    summary.unchanged = len(plan.existing - written)

    for name, value in plan.recipe.items():
        setattr(document, name, value)
    document.imported_at = utcnow()

    db.flush()
    counts = rebuild_links(db, project)
    summary.links_resolved = counts.resolved
    summary.links_external = counts.external
    summary.links_origin = counts.origin
    summary.links_ignored = counts.ignored
    summary.links_deeper = counts.deeper

    from .supersession import auto_supersede

    summary.superseded = [doc.label for doc in auto_supersede(db, project, document)]

    db.commit()
    return summary


def run_import(db: Session, project: Project, document: Document, path: Path, *,
               decisions: dict | None = None, unticked=(), **options) -> ImportSummary:
    """Plan and apply in one step, for a caller that knows its decisions
    already (``options``: those of plan_import)."""
    plan = plan_import(db, project, document, path, **options)
    return apply_plan(db, project, plan, decisions, unticked)


@dataclass
class LinkCounts:
    resolved: int = 0  # parent key matched a requirement of this project
    external: int = 0  # identifier-shaped, but no such requirement here
    origin: int = 0  # "Created" — the requirement originates in its own document
    ignored: int = 0  # not an identifier — no trace edge, see unparsed_parent_refs
    deeper: int = 0  # resolves to a requirement at a deeper level: never a parent, no edge


def not_upward(child, parent, levels: dict) -> str:
    """Why a resolved parent cannot be one, or "" if it can. A parent sits in
    the child's level or a lower-numbered one: level 3 takes parents in levels
    0 to 3, never in 4 or 5 ("deeper level"). Unranked documents (level None)
    are not judged. Naming itself is allowed but traces nowhere ("itself")."""
    if parent is child:
        return "itself"
    child_level, parent_level = levels.get(child.document_id), levels.get(parent.document_id)
    if child_level is None or parent_level is None or parent_level <= child_level:
        return ""
    return "deeper level"


def _parent_resolver(everything: list):
    """ParentID token -> the requirement it names, or None. Exact key first, then
    the core's norm_id (case and separators ignored; the CLI uses it too) where
    the normalized form is unambiguous."""
    lib = rm()
    by_key = {r.req_key: r for r in everything}
    norms: dict[str, list] = {}
    for r in everything:
        norms.setdefault(lib.norm_id(r.req_key), []).append(r)
    by_norm = {n: reqs[0] for n, reqs in norms.items() if len(reqs) == 1}
    return lambda token: by_key.get(token) or by_norm.get(lib.norm_id(token))


def _levels(db: Session, project: Project) -> dict:
    return {doc.id: doc.hierarchy_level for doc in db.query(Document).filter_by(project_id=project.id)}


def not_upward_parent_refs(db: Session, project: Project) -> list:
    """(child, token, parent, why) for every ParentID token naming a requirement
    that is not above the child (``not_upward``). rebuild_links makes no edge
    for them; this is how Resolve finds them again."""
    everything = db.query(Requirement).filter_by(project_id=project.id).all()
    resolve, levels = _parent_resolver(everything), _levels(db, project)
    return [
        (req, token, parent, why)
        for req in everything if req.parent_refs
        for token in rm().parent_ids(req.parent_refs)
        if (parent := resolve(token)) is not None and (why := not_upward(req, parent, levels))
    ]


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
    resolve, levels = _parent_resolver(everything), _levels(db, project)

    counts = LinkCounts()
    for req in everything:
        for parent_key in lib.parent_ids(req.parent_refs or ""):
            if is_origin_marker(parent_key):
                # Origin, not a reference: the requirement starts here.
                counts.origin += 1
                continue
            parent = resolve(parent_key)
            why = not_upward(req, parent, levels) if parent is not None else ""
            if why:
                # Never a parent: a deeper level (an error, Resolve lists it),
                # or itself (harmless). No edge.
                counts.resolved += 1
                counts.deeper += why != "itself"
                continue
            if parent is None and not looks_like_id(parent_key):
                # Prose, placeholders and truncated ids in the source cell —
                # tracked by tracing.unparsed_parent_refs, never a trace edge.
                counts.ignored += 1
                continue
            db.add(
                RequirementLink(
                    project_id=project.id,
                    child_id=req.id,
                    parent_id=parent.id if parent else None,
                    parent_key=parent_key,
                    resolved=parent is not None,
                )
            )
            if parent:
                counts.resolved += 1
            else:
                counts.external += 1
    return counts

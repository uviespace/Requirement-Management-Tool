"""Every table a project page shows, as rows a download can carry.

One writer (``table_response``) turns any ``Table`` into CSV or XLSX; one
builder per page table fills it. Each builder calls the service function its
page calls, so a download cannot disagree with the page about which rows or
columns exist.

The key in ``TABLES`` is the URL, ``/projects/<slug>/export/table/<name>.csv``
(or ``.xlsx``), and the page's own query string — search, status, sort, which
document — arrives as ``params``. Values are written as the pages show them
(stored values, traced ↑/↓ values); the project's output settings belong to the
requirement exports and the trace matrix, not to these.
"""
import io
import re
from dataclasses import dataclass, field

from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import ChangeRecord, Document, Glossary, Project, Requirement, RequirementLink, project_row
from ..rm_bridge import rm

from . import exporter
from .render_profiles import RFC4180
from .requirements_table import TABLE_COLUMNS, document_requirement_rows
from .supersession import lost_parent_refs, superseded_comparison, text_match
from .tracing import (
    DECISION_LABELS,
    RESOLUTION_LABELS,
    build_flowdown,
    compute_traced_values,
    external_parent_review,
    flowdown_resolution,
    parentless,
    ordered_documents,
    deeper_level_refs,
    special_char_values,
)
from .vocabulary import OutputValues


class TableError(ValueError):
    """The request names something this project does not have."""


@dataclass
class Table:
    name: str  # file name and sheet title; the route makes it filename-safe
    header: list
    rows: list = field(default_factory=list)  # lists of str (or int) as long as header


# ── the one writer ────────────────────────────────────────────────────────────

FORMATS = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _text(value) -> str:
    return "" if value is None else str(value)


def _csv(table: Table) -> bytes:
    # The byte order mark makes Excel read the file as UTF-8. Cells are written
    # as they are: one starting "=", "+", "-" or "@" is often requirement text
    # ("-40 °C"), so it is not escaped against formula reading (the Export page
    # says so).
    rows = [table.header] + table.rows
    return ("\ufeff" + RFC4180.render_rows([[_text(cell) for cell in row] for row in rows])).encode("utf-8")


def _xlsx(table: Table) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = re.sub(r"[\[\]:*?/\\]", "_", table.name)[:31] or "Table"
    top_left = Alignment(wrap_text=True, vertical="top")
    for number, row in enumerate([table.header] + table.rows, start=1):
        for column, value in enumerate(row, start=1):
            if isinstance(value, str):
                # Control characters are legal in a requirement and illegal in
                # an XLSX string: written as _xHHHH_, as the CLI writes them;
                # and a value starting "=" is text, not a formula.
                cell = sheet.cell(number, column, rm().escape_cell(value))
                cell.data_type = "s"
            else:
                cell = sheet.cell(number, column, value)
            cell.alignment = top_left
            if number == 1:
                cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    for column, cells in enumerate(zip(table.header, *table.rows), start=1):
        longest = max(max((len(line) for line in _text(c).split("\n")), default=0) for c in cells)
        sheet.column_dimensions[get_column_letter(column)].width = min(max(longest + 2, 8), 60)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def table_response(table: Table, fmt: str, filename_stem: str) -> Response:
    content = _csv(table) if fmt == "csv" else _xlsx(table)
    return Response(
        content=content,
        media_type=FORMATS[fmt],
        headers={"Content-Disposition": f'attachment; filename="{filename_stem}.{fmt}"'},
    )


# ── builders: one per table a project page shows ──────────────────────────────


def _document(db: Session, project: Project, value) -> Document:
    document = project_row(db, Document, value, project)
    if document is None:
        raise TableError("Unknown document")
    return document


def _keys(requirements) -> str:
    return " ".join(r.req_key for r in requirements)


def _titled(req) -> str:
    return f"{req.title} — {req.definition}" if req.title else req.definition


def documents_table(db: Session, project: Project, params) -> Table:
    """Overview page: the document hierarchy with live and deleted counts."""
    counts = {
        (document_id, status): n
        for document_id, status, n in db.query(
            Requirement.document_id, Requirement.status, func.count(Requirement.id)
        )
        .filter(Requirement.project_id == project.id)
        .group_by(Requirement.document_id, Requirement.status)
    }
    rows = [
        [
            "" if d.hierarchy_level is None else d.hierarchy_level,
            d.label,
            d.title,
            d.doc_code,
            d.revision,
            d.source_kind.replace("_", " "),
            d.superseded_by.label if d.superseded_by else "",
            counts.get((d.id, "active"), 0),
            counts.get((d.id, "deleted"), 0),
            d.imported_at.strftime("%Y-%m-%d %H:%M") if d.imported_at else "",
        ]
        for d in ordered_documents(project)
    ]
    header = ["Level", "Label", "Title", "Code", "Revision", "Kind", "Superseded by", "Active", "Deleted", "Imported"]
    return Table("documents", header, rows)


# The ↑ values the page prints under Applicability and Compliance.
_UP_LABEL = {"applicability": "Appl. ↑", "compliance": "Comp. ↑"}


def requirements_table(db: Session, project: Project, params) -> Table:
    """One document's requirements table as the page shows it now (the same
    document_requirement_rows call): every column the page can show, and the
    traced ↑/↓ values."""
    document = _document(db, project, params.get("document_id"))
    view = document_requirement_rows(db, project, document, *(
        params.get(key) or "" for key in ("status", "q", "sort", "dir", "group")))
    columns = [c for c in TABLE_COLUMNS if c.kind != "actions"]
    header = []
    for c in columns:
        header.append(c.label)
        if c.key in _UP_LABEL:
            header.append(_UP_LABEL[c.key])
    header += ["Status", "Orphaned"] + (["Group"] if view.groups else [])

    rows = []
    for group, requirements in view.groups or [("", view.requirements)]:
        for r in requirements:
            t, link = view.traced.get(r.id), view.links[r.id]
            row = []
            for c in columns:
                if c.kind == "parents":
                    row.append(" ".join([p.req_key for p in link["parents"]] + link["external_parents"]
                                        + (["Created"] if link["origin"] else [])))
                elif c.kind == "children":
                    row.append(_keys(link["children"]))
                elif c.kind == "traced":  # Column.key names the TracedValues field
                    row.append(getattr(t, c.key) if t else "")
                else:
                    row.append(getattr(r, c.attr))
                    if c.key in _UP_LABEL:
                        row.append(getattr(t, "up_" + c.key) if t else "")
            rows.append(row + [r.status, "yes" if view.orphaned.get(r.id) else ""] + ([group] if group else []))
    return Table(f"requirements_{document.label}", header, rows)


def trace_table(db: Session, project: Project, params) -> Table:
    """The flowdown trace matrix of the whole project (exporter.trace_matrix)."""
    output = OutputValues.for_project(db, project)
    traced = compute_traced_values(db, project)
    header, rows = exporter.trace_matrix(build_flowdown(db, project), traced, output)
    return Table("flowdown_trace", header, rows)


def _resolve_inputs(db: Session, project: Project):
    """Loaded once for every Resolve list, as resolve_view does."""
    reqs = db.query(Requirement).filter_by(project_id=project.id, status="active").all()
    links = db.query(RequirementLink).filter_by(project_id=project.id).all()
    return reqs, links


def resolve_parents_table(db: Session, project: Project, params) -> Table:
    """Resolve: unresolved parent references awaiting or carrying a decision."""
    reqs, links = _resolve_inputs(db, project)
    review = external_parent_review(db, project, reqs=reqs, links=links)
    refs = sorted(review.unreviewed + review.missing_doc + review.external,
                  key=lambda ref: (ref.prefix, ref.parent_key))
    rows = [
        [
            ref.parent_key,
            ref.prefix,
            DECISION_LABELS.get(ref.decision or "", ref.decision),
            ref.note,
            _keys(ref.children),
            "\n".join(f"{c.req_key}: {_titled(c)}" for c in ref.children),
        ]
        for ref in refs
    ]
    header = ["Parent key", "Group", "Status", "Note", "Referenced by", "Referencing requirements"]
    return Table("resolve_parent_references", header, rows)


def resolve_top_parents_table(db: Session, project: Project, params) -> Table:
    """Resolve: parent references of the most abstract document, check-only."""
    reqs, links = _resolve_inputs(db, project)
    review = external_parent_review(db, project, reqs=reqs, links=links)
    documents = ", ".join(d.label for d in review.top_documents)
    rows = [[key, count, documents] for key, count in review.top_refs]
    return Table("resolve_top_level_references", ["Parent key", "Referenced by (count)", "Most abstract document"], rows)


def resolve_unparsed_table(db: Session, project: Project, params) -> Table:
    """Resolve: ParentID cell text that is not an identifier."""
    reqs, links = _resolve_inputs(db, project)
    review = external_parent_review(db, project, reqs=reqs, links=links)
    rows = [[u.text, _keys(u.children)] for u in review.unparsed]
    return Table("resolve_unparsed_parent_text", ["Cell text", "Requirements"], rows)


def resolve_special_values_table(db: Session, project: Project, params) -> Table:
    """Resolve: Compliance/Applicability values holding line breaks or control characters."""
    reqs, _links = _resolve_inputs(db, project)
    rows = [[v.column, v.cleaned, _keys(v.requirements)] for v in special_char_values(db, project, reqs=reqs)]
    return Table("resolve_special_values", ["Column", "Reads as", "Requirements"], rows)


def resolve_deeper_table(db: Session, project: Project, params) -> Table:
    """Resolve: parent references to a deeper level, never traced."""
    rows = [
        [ref.child.req_key, ref.child.document.label, ref.parent.req_key, ref.parent.document.label,
         _titled(ref.child)]
        for ref in deeper_level_refs(db, project)
    ]
    header = ["Requirement", "Document", "Names as parent", "Parent document", "Definition"]
    return Table("resolve_deeper_references", header, rows)


def resolve_parentless_table(db: Session, project: Project, params) -> Table:
    """Resolve: requirements below the top level with no parent and no Created."""
    rows = [[r.req_key, r.document.label, r.parent_refs, _titled(r)] for r in parentless(db, project)]
    return Table("resolve_without_parent", ["Requirement", "Document", "ParentID", "Definition"], rows)


def _successor_basis(s) -> str:
    if s.basis == "named":
        return "named, but deleted too" if s.requirement.status == "deleted" else "named"
    return text_match(s.score)


def resolve_lost_table(db: Session, project: Project, params) -> Table:
    """Resolve: parent references lost to a withdrawn requirement."""
    rows = []
    for ref in lost_parent_refs(db, project):
        found = "\n".join(
            f"{s.requirement.req_key} ({_successor_basis(s)}): {s.requirement.definition}" for s in ref.successors
        ) or f"nothing in {ref.scope.label} names it or reads like it"
        parent_document = ref.parent.document.label
        if ref.parent.document.id != ref.scope.id:
            parent_document += f" → {ref.scope.label}"
        rows.append([ref.child.req_key, ref.child.document.label, ref.parent.req_key, parent_document,
                     ref.parent.definition, found])
    header = ["Requirement", "Document", "Names as parent", "Parent document", "Withdrawn text",
              "Found in the current document"]
    return Table("resolve_lost_parent_references", header, rows)


def resolve_flowdown_table(db: Session, project: Project, params) -> Table:
    """Resolve: requirements without flowdown, all documents or one (?document_id=)."""
    reqs, links = _resolve_inputs(db, project)
    only = _document(db, project, params.get("document_id")) if params.get("document_id") else None
    rows = [
        [g.document.label, r.req_key, r.title, r.definition,
         RESOLUTION_LABELS.get(r.resolution or "", r.resolution), r.resolution_note]
        for g in flowdown_resolution(db, project, reqs=reqs, links=links)
        if only is None or g.document.id == only.id
        for r in g.unreviewed + g.implement + g.not_applicable
    ]
    name = "resolve_without_flowdown" + (f"_{only.label}" if only else "")
    return Table(name, ["Document", "ID", "Title", "Definition", "Status", "Note"], rows)


def superseded_table(db: Session, project: Project, params) -> Table:
    """Superseded: each old requirement beside what replaced it and its old trace
    (?doc= the superseded document, ?show=all for rows nothing traced to)."""
    superseded = [d for d in ordered_documents(project) if d.superseded_by_id]
    wanted = params.get("doc")
    current = next((d for d in superseded if str(d.id) == wanted), superseded[0] if superseded else None)
    if current is None:
        raise TableError("No document of this project is superseded")
    view = superseded_comparison(db, project, current, everything=params.get("show") == "all")
    rows = []
    for row in view.rows:
        replaced_by = []
        for r in row.replacements:
            basis = (
                "named" if r.basis == "named"
                else f"re-bound by {', '.join(b.req_key for b in r.by)}" if r.basis == "re-bound"
                else text_match(r.score)
            )
            deleted = ", deleted too" if r.requirement.status == "deleted" else ""
            replaced_by.append(f"{r.requirement.req_key} ({basis}{deleted}): {r.requirement.definition}")
        trace = []
        for c in row.trace:
            now = ", ".join(p.req_key for p in c.now) or "no live parent"
            trace.append(
                f"{c.requirement.req_key} ({c.requirement.document.label})"
                f"{', still names it' if c.still_names else ''} → {now}"
            )
        rows.append([row.old.req_key, row.old.title, row.old.definition, "\n".join(replaced_by), "\n".join(trace)])
    header = ["Old requirement", "Old title", "Old definition", "Replaced by", "Old trace — and its parents now"]
    return Table(f"superseded_{current.label}", header, rows)


def glossary_table(db: Session, project: Project, params) -> Table:
    entries = db.query(Glossary).filter_by(project_id=project.id).order_by(Glossary.acronym).all()
    return Table("glossary", ["Acronym", "Definition"], [[g.acronym, g.definition] for g in entries])


def changes_table(db: Session, project: Project, params) -> Table:
    """Change log, newest first, filtered by ?q= like the page. The page stops at
    500 rows to stay readable; a file that silently stopped there would be a
    truncated record, so this one carries every matching change."""
    query = db.query(ChangeRecord).filter_by(project_id=project.id)
    q = (params.get("q") or "").strip()
    if q:
        query = query.filter(ChangeRecord.req_key.like(f"%{q}%"))
    rows = [
        [c.changed_at.strftime("%Y-%m-%d %H:%M:%S"), c.req_key, c.field, c.old_value, c.new_value, c.source, c.note]
        for c in query.order_by(ChangeRecord.changed_at.desc())
    ]
    return Table("change_log", ["When", "Requirement", "Field", "Old", "New", "Source", "Note"], rows)


# name -> (label, builder). ``requirements`` and ``superseded`` need a document
# in the query string, so the Export view lists them per document.
TABLES = {
    "documents": ("Documents overview", documents_table),
    "requirements": ("Requirements of a document", requirements_table),
    "trace": ("Flowdown trace", trace_table),
    "resolve-parents": ("Resolve: unresolved parent references", resolve_parents_table),
    "resolve-top-parents": ("Resolve: references of the most abstract document", resolve_top_parents_table),
    "resolve-unparsed": ("Resolve: ParentID text that is not an identifier", resolve_unparsed_table),
    "resolve-special-values": ("Resolve: values with line breaks or control characters", resolve_special_values_table),
    "resolve-deeper": ("Resolve: parent references to a deeper level (not traced)", resolve_deeper_table),
    "resolve-parentless": ("Resolve: requirements without a parent", resolve_parentless_table),
    "resolve-lost": ("Resolve: parent references lost to a withdrawn requirement", resolve_lost_table),
    "resolve-flowdown": ("Resolve: requirements without flowdown", resolve_flowdown_table),
    "superseded": ("Superseded document against its successor", superseded_table),
    "glossary": ("Glossary", glossary_table),
    "changes": ("Change log", changes_table),
}
PROJECT_WIDE = [name for name in TABLES if name not in ("requirements", "superseded")]

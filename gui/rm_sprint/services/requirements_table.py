"""A document's requirements table: its columns, and the rows it shows for a
filter, search, sort and grouping. The page (routers/requirements.py) and its
download (services/table_exports.py) both read their rows from here, so the
two cannot disagree about which rows or columns exist."""
from dataclasses import dataclass

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models import Document, Project, Requirement, RequirementLink
from .importer import has_origin_marker
from .rules import is_not_applicable
from .tracing import compute_orphaned, compute_traced_values


@dataclass(frozen=True)
class Column:
    """One column of the requirements table.

    The single source of truth for the header, the body cells, the width
    defaults and the show/hide chooser, so those four can't drift apart.

    Every column is always rendered: which ones you actually see is a client-side
    preference stored per project, which is why the table carries no <colgroup> —
    widths sit on the <th> (fixed layout reads them the same way) so hiding a
    column is a plain class toggle that can't desynchronise from the rows.
    """

    key: str  # stable id — used in the chooser and in the saved width/visibility state
    label: str
    kind: str  # how the cell renders: see the {% if %} ladder in requirements_table.html
    width: str
    attr: str = ""  # Requirement attribute this column reads
    sort: str = ""  # sortable on this attribute when set
    default: bool = True  # part of the default visible set


# Widths sum to ~86.5rem for the default set, which fits a 1440px viewport
# inside container-fluid px-4 without a horizontal scrollbar. Dragging a column
# grows the table past that — the point of the fixed layout.
TABLE_COLUMNS = [
    Column("parents", "ParentID", "parents", "5.5rem"),
    Column("req_key", "ID", "key", "7.5rem", attr="req_key", sort="req_key"),
    Column("children", "Children", "children", "5.5rem"),
    Column("title", "Title", "prose", "7.5rem", attr="title", sort="title"),
    Column("definition", "Definition", "prose-edit", "12rem", attr="definition"),
    Column("notes", "Notes", "prose-edit", "5rem", attr="notes"),
    Column("subsys_applicability", "SubSys Appl.", "text", "5rem",
           attr="subsys_applicability", sort="subsys_applicability"),
    Column("applicability", "Applicability", "annotation", "7.5rem",
           attr="applicability", sort="applicability"),
    Column("down_applicability", "Appl. ↓", "traced", "4.5rem"),
    Column("compliance", "Compliance", "annotation", "7rem",
           attr="compliance", sort="compliance"),
    Column("down_compliance", "Comp. ↓", "traced", "4.5rem"),
    Column("compliance_notes", "Compliance Notes", "annotation", "7rem", attr="compliance_notes"),
    Column("req_type", "Type", "text", "7rem", attr="req_type", sort="req_type", default=False),
    Column("sub_type", "SubType", "text", "7rem", attr="sub_type", sort="sub_type", default=False),
    Column("remarks", "Remarks", "prose", "12rem", attr="remarks", default=False),
    Column("responsibility", "Responsibility", "text", "8rem",
           attr="responsibility", sort="responsibility", default=False),
    Column("verification", "Verification", "text", "7rem",
           attr="verification", sort="verification", default=False),
    Column("verification_notes", "VerificationNotes", "prose", "10rem",
           attr="verification_notes", default=False),
    Column("reference_document", "ReferenceDocument", "text", "9rem",
           attr="reference_document", default=False),
    Column("original_esa_identifier", "OriginalESAIdentifier", "text", "9rem",
           attr="original_esa_identifier", default=False),
    Column("updates_made", "UpdatesMade", "prose", "10rem", attr="updates_made", default=False),
    Column("actions", "", "actions", "8rem"),
]

SORTABLE = {c.sort: c for c in TABLE_COLUMNS if c.sort}


def direct_links(db: Session, project, requirements: list[Requirement]) -> dict:
    """For each requirement, its Direct Links: the immediate (one-hop) parent/child
    Requirement rows, not the transitive flowdown chain (see services/tracing.py).

    Lets the requirements table render clickable, expandable parent/child rows
    inline so an imported document's auto-resolved links can be eyeballed against
    the neighboring definitions. External (unresolved) parent keys are kept
    verbatim since there's no requirement row to expand; this doesn't distinguish
    a genuinely external reference from a broken/typo'd one.
    """
    ids = [r.id for r in requirements]
    links = {
        r.id: {
            "parents": [],
            "children": [],
            "external_parents": [],
            # "Created" in ParentID: originates here, so no parent is missing.
            "origin": has_origin_marker(r.parent_refs),
        }
        for r in requirements
    }
    if not ids:
        return links

    req_links = (
        db.query(RequirementLink)
        .filter(RequirementLink.project_id == project.id)
        .filter(or_(RequirementLink.child_id.in_(ids), RequirementLink.parent_id.in_(ids)))
        .all()
    )
    related_ids = {rl.child_id for rl in req_links} | {rl.parent_id for rl in req_links if rl.parent_id}
    related = {r.id: r for r in db.query(Requirement).filter(Requirement.id.in_(related_ids)).all()}

    for rl in req_links:
        if rl.child_id in links:
            if rl.parent_id and rl.parent_id in related:
                links[rl.child_id]["parents"].append(related[rl.parent_id])
            elif not rl.resolved:
                links[rl.child_id]["external_parents"].append(rl.parent_key)
        if rl.parent_id in links and rl.child_id in related:
            links[rl.parent_id]["children"].append(related[rl.child_id])

    for entry in links.values():
        entry["parents"].sort(key=lambda r: r.req_key)
        entry["children"].sort(key=lambda r: r.req_key)
        entry["external_parents"].sort()
    return links


@dataclass
class RequirementRows:
    status: str  # the status filter in effect: "active", "deleted" or "all"
    sort: str  # a key of SORTABLE
    descending: bool
    requirements: list  # filtered and sorted; grouped, the applicable ones first
    groups: list | None  # grouped: [("Applicable", [...]), ("Not applicable", [...])]
    traced: dict  # requirement id -> TracedValues
    links: dict  # requirement id -> direct_links entry
    orphaned: dict


def document_requirement_rows(db: Session, project: Project, document: Document, status: str = "",
                              q: str = "", sort: str = "", dir: str = "asc", group: str = "") -> RequirementRows:
    # Every row of a superseded document is withdrawn: opening it on "active"
    # would show an empty table.
    status = status or ("all" if document.superseded_by_id else "active")
    query = db.query(Requirement).filter_by(project_id=project.id, document_id=document.id)
    if status in ("active", "deleted"):
        query = query.filter(Requirement.status == status)
    if q.strip():
        needle = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Requirement.req_key.like(needle),
                Requirement.title.like(needle),
                Requirement.definition.like(needle),
            )
        )

    # Sorting composes with the status/search filter rather than replacing it,
    # so a review pass can be "the NC rows matching this search". req_key is the
    # tiebreaker everywhere, so equal values keep the document's own order.
    if sort not in SORTABLE:
        sort = "req_key"
    descending = dir == "desc"
    order = getattr(Requirement, sort)
    query = query.order_by(order.desc() if descending else order.asc())
    if sort != "req_key":
        query = query.order_by(Requirement.req_key.asc())
    requirements = query.all()

    # Grouped: the same rows split into Applicable / Not applicable per the
    # Applicability Rule, so a reviewer can work through one bucket at a time.
    groups = None
    if group == "applicability":
        not_applicable = [r for r in requirements if is_not_applicable(r.applicability)]
        skip = {r.id for r in not_applicable}
        groups = [("Applicable", [r for r in requirements if r.id not in skip]), ("Not applicable", not_applicable)]
        requirements = groups[0][1] + not_applicable

    # Shared across compute_traced_values and compute_orphaned so the project's
    # requirements/links are loaded once instead of once per function.
    all_reqs = db.query(Requirement).filter_by(project_id=project.id).all()
    resolved = db.query(RequirementLink).filter_by(project_id=project.id, resolved=True).all()
    return RequirementRows(
        status=status,
        sort=sort,
        descending=descending,
        requirements=requirements,
        groups=groups,
        traced=compute_traced_values(db, project, reqs=all_reqs, links=resolved),
        links=direct_links(db, project, requirements),
        orphaned=compute_orphaned(db, project, reqs=all_reqs, links=resolved),
    )

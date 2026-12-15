"""Flowdown trace: ancestry of each leaf requirement across document levels.

Mirrors the RM tracer's model (child -> parent walk, ancestors grouped by
hierarchy level, unresolved parents reported as external) but works directly
on the project database instead of normalized files.
"""
import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from ..models import (
    RM_COLUMN_TO_ATTR,
    Document,
    ParentKeyDecision,
    Project,
    Requirement,
    RequirementLink,
)
from ..rm_bridge import rm
from .importer import (
    FLAGGED_VALUE_COLUMNS,
    clean_short_value,
    not_upward_parent_refs,
    has_origin_marker,
    has_special_chars,
    is_origin_marker,
)
from .vocabulary import rollup


@dataclass
class TraceRow:
    leaf: Requirement
    external: list  # unresolved parent keys anywhere on the ancestry path
    ancestors_by_doc: dict  # document id -> sorted list of ancestor req_keys


@dataclass
class TraceResult:
    documents: list  # hierarchy order (level 0 first, unranked last)
    rows: list = field(default_factory=list)
    # Deleted requirements stay in the trace — a withdrawn requirement is still
    # where its children came from — but are shown as deleted wherever they
    # appear, as a leaf or as an ancestor.
    deleted_keys: set = field(default_factory=set)


def ordered_documents(project: Project) -> list:
    return sorted(
        project.documents,
        key=lambda d: (d.hierarchy_level is None, d.hierarchy_level or 0, d.id),
    )


def aggregate_compliance(values) -> str:
    """Worst-case aggregation: NC > PC > C. Unknown values are listed verbatim."""
    vals = {v.strip() for v in values if v and v.strip()}
    if not vals:
        return ""
    for worst in ("NC", "PC", "C"):
        if worst in vals:
            return worst
    return "/".join(sorted(vals))


def _union(values) -> str:
    vals = {v.strip() for v in values if v and v.strip()}
    return ", ".join(sorted(vals))


@dataclass
class TracedValues:
    # Rolled up from the live implementers — descendants in the most derived
    # document level, i.e. the software (vocabulary.rollup, the quality report's
    # rule); empty when nothing implements the requirement.
    up_compliance: str = ""
    up_applicability: str = ""
    up_count: int = 0  # how many implementers the rollup is taken over
    down_compliance: str = ""  # inherited from ancestors (more abstract requirements)
    down_applicability: str = ""
    # Traced values run over the whole chain, but the table only expands Direct
    # Links (one hop). These count the requirements contributing a value from
    # deeper than that hop, per field, so a row can say so instead of looking
    # like the expansion accounts for the aggregate.
    up_compliance_deeper: int = 0
    up_applicability_deeper: int = 0
    down_compliance_deeper: int = 0
    down_applicability_deeper: int = 0


def compute_traced_values(
    db: Session, project: Project, reqs: list = None, links: list = None
) -> dict:
    """Per requirement id: compliance/applicability traced through the flowdown.

    Upward (up_*), a requirement gets the rollup of its implementers: its live
    descendants in the most derived document level — on a real project the software
    requirements (vocabulary.rollup, the quality report's rule). Requirements
    in between contribute nothing of their own; one that nothing implements
    yet would otherwise turn every rollup above it into TBD, where the report
    simply does not count it. Downward (down_*), a requirement shows what its ancestors
    say: worst-case compliance, the union of applicabilities. Only the standard
    Applicability column participates — SubSysApplicability is never traced.

    Deleted requirements keep their trace links but carry no values, and a
    chain stops at them: what sits below a deleted requirement no longer
    implements anything through it.

    ``reqs``/``links`` let a caller that already loaded the project's rows
    (e.g. alongside ``compute_orphaned``) pass them in instead of this
    function re-querying the same tables.
    """
    if reqs is None:
        reqs = db.query(Requirement).filter_by(project_id=project.id, status="active").all()
    else:
        reqs = [r for r in reqs if r.status == "active"]
    if links is None:
        links = db.query(RequirementLink).filter_by(project_id=project.id, resolved=True).all()
    else:
        links = [link for link in links if link.resolved]

    by_id = {r.id: r for r in reqs}
    parents_of: dict[int, list] = {}
    children_of: dict[int, list] = {}
    for link in links:
        if link.parent_id in by_id and link.child_id in by_id:
            parents_of.setdefault(link.child_id, []).append(link.parent_id)
            children_of.setdefault(link.parent_id, []).append(link.child_id)

    def collect(start: int, adjacency: dict) -> set:
        seen: set = set()
        stack = list(adjacency.get(start, []))
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(adjacency.get(current, []))
        return seen

    def deeper(chain: list, adjacency: dict, req_id: int, attr: str, combine) -> int:
        """How many value-carrying requirements beyond one hop the traced value
        depends on — 0 whenever expanding this row's Direct Links would already
        produce the same value, since then there is nothing the user is missing.
        """
        one_hop = [by_id[i] for i in adjacency.get(req_id, []) if i in by_id]
        if combine(getattr(r, attr) for r in one_hop) == combine(
            getattr(r, attr) for r in chain
        ):
            return 0
        direct_ids = {r.id for r in one_hop}
        return sum(
            1
            for r in chain
            if r.id not in direct_ids and (getattr(r, attr) or "").strip()
        )

    # The implementing level: the most derived ranked document level. Without
    # ranked documents there is no level to point at, and the leaves stand in.
    levels = {d.id: d.hierarchy_level for d in project.documents}
    _top, deepest = level_bounds(project)

    def implementers(descendants: list) -> list:
        if deepest is None:
            return [r for r in descendants if not children_of.get(r.id)]
        return [r for r in descendants if levels.get(r.document_id) == deepest]

    def rolled_deeper(leaves: list, req_id: int, position: int, attr: str) -> int:
        """``deeper`` for the rollup, which is taken over the implementers rather
        than the whole chain: compare what the direct children's own values give."""
        one_hop = [by_id[i] for i in children_of.get(req_id, [])]
        if rollup(one_hop)[position] == rollup(leaves)[position]:
            return 0
        direct_ids = {r.id for r in one_hop}
        return sum(
            1 for r in leaves if r.id not in direct_ids and (getattr(r, attr) or "").strip()
        )

    result: dict[int, TracedValues] = {}
    for req in reqs:
        # A ParentID cycle reaches the requirement itself: never its own source.
        descendants = [by_id[i] for i in collect(req.id, children_of) if i != req.id]
        ancestors = [by_id[i] for i in collect(req.id, parents_of) if i != req.id]
        leaves = implementers(descendants)
        up_applicability, up_compliance = rollup(leaves) if leaves else ("", "")
        result[req.id] = TracedValues(
            up_compliance=up_compliance,
            up_applicability=up_applicability,
            up_count=len(leaves),
            down_compliance=aggregate_compliance(r.compliance for r in ancestors),
            down_applicability=_union(r.applicability for r in ancestors),
            up_compliance_deeper=rolled_deeper(leaves, req.id, 1, "compliance") if leaves else 0,
            up_applicability_deeper=rolled_deeper(leaves, req.id, 0, "applicability") if leaves else 0,
            down_compliance_deeper=deeper(
                ancestors, parents_of, req.id, "compliance", aggregate_compliance
            ),
            down_applicability_deeper=deeper(
                ancestors, parents_of, req.id, "applicability", _union
            ),
        )
    return result


def compute_orphaned(
    db: Session, project: Project, reqs: list = None, links: list = None
) -> dict[int, bool]:
    """Per requirement id: has every upward path been cut off by deletion?

    A requirement with several Direct Link parents keeps its trace as long as
    any one of them is still active — losing one branch of several does not
    lose the requirement (see the deleted-parent badge on Direct Links,
    _requirement_row.html). It only counts as orphaned once every parent
    above it is gone, deleted directly or itself orphaned, which is why this
    is a fixpoint over the whole project rather than a one-hop check:
    deleting a requirement's only parent flags it, and that then flags
    everything that in turn depended only on it, all the way down.
    Requirements with no Direct Link parents at all (origin, external-only)
    are never orphaned — there is no lineage to lose.
    """
    if reqs is None:
        reqs = db.query(Requirement).filter_by(project_id=project.id).all()
    by_id = {r.id: r for r in reqs}
    if links is None:
        links = db.query(RequirementLink).filter_by(project_id=project.id, resolved=True).all()
    else:
        links = [link for link in links if link.resolved]
    parents_of: dict[int, list[int]] = {}
    for link in links:
        if link.parent_id:
            parents_of.setdefault(link.child_id, []).append(link.parent_id)

    orphaned = {r.id: False for r in reqs}
    changed = True
    while changed:
        changed = False
        for req in reqs:
            if req.status == "deleted" or orphaned[req.id]:
                continue
            parent_ids = parents_of.get(req.id)
            if not parent_ids:
                continue
            if all(by_id[pid].status == "deleted" or orphaned[pid] for pid in parent_ids):
                orphaned[req.id] = True
                changed = True
    return orphaned


@dataclass
class ParentRef:
    """One unresolved parent key referenced from a derived document, with the
    requirements referencing it and the recorded review decision."""

    parent_key: str
    prefix: str  # key family (identifier without the numeric tail), for grouping
    decision: str = ""  # "" | external | missing_doc
    note: str = ""
    children: list = field(default_factory=list)  # referencing Requirements


@dataclass
class UnparsedRef:
    """A ParentID cell holding text that is not an identifier, listed whole so
    the source document can be cleaned up. Only its identifiers are traced."""

    text: str  # the whole cell's tokens, in source order
    children: list = field(default_factory=list)  # requirements whose cell holds it


# What a parent-key decision and a flowdown resolution read as on the Resolve
# page, in its downloads, its messages and the change log.
DECISION_LABELS = {"": "to review", "missing_doc": "document missing", "external": "legit external"}
RESOLUTION_LABELS = {"": "to review", "implement": "needs implementation", "not_applicable": "not applicable"}


@dataclass
class ParentReview:
    top_documents: list  # most abstract level — parents unverifiable by definition
    top_refs: list = field(default_factory=list)  # (parent_key, ref count), check-only
    unreviewed: list = field(default_factory=list)  # ParentRef awaiting a decision
    external: list = field(default_factory=list)  # decided: legit external requirement
    missing_doc: list = field(default_factory=list)  # decided: document still to be imported
    unparsed: list = field(default_factory=list)  # UnparsedRef, check-only
    origins: list = field(default_factory=list)  # (Document, count), informational


def _key_prefix(key: str) -> str:
    match = re.match(r"(.+?)[-_ ]\d+\w*$", key)
    return match.group(1) if match else key


def origin_counts(db: Session, project: Project, reqs: list = None) -> list:
    """Per document: how many active requirements declare their origin there.

    A ParentID of "Created" names no parent — it says the requirement starts in
    the document it sits in. Those requirements are complete as imported: no
    missing document, nothing to resolve upward.
    """
    if reqs is None:
        reqs = (
            db.query(Requirement)
            .filter(Requirement.project_id == project.id, Requirement.status == "active")
            .filter(Requirement.parent_refs != "")
            .all()
        )
    else:
        reqs = [r for r in reqs if r.status == "active" and r.parent_refs]
    counts: dict[int, int] = {}
    for req in reqs:
        if has_origin_marker(req.parent_refs):
            counts[req.document_id] = counts.get(req.document_id, 0) + 1
    return [(doc, counts[doc.id]) for doc in ordered_documents(project) if doc.id in counts]


def unparsed_parent_refs(db: Session, project: Project, reqs: list = None, links: list = None) -> list:
    """ParentID cells holding text the import did not read as a reference, grouped.

    Derived by subtracting the link rows from the source cell: the importer
    creates one link per token it accepted, so whatever is left over is the
    prose, placeholder or truncated id that was skipped (see
    ``importer.looks_like_id``). Origin markers are subtracted too — they are
    deliberate content, not something to clean up (see ``origin_counts``) — and
    so is a reference to a deeper level, listed by ``deeper_level_refs``, or to
    the requirement itself. A cell with anything left over is listed whole.
    """
    if reqs is None:
        reqs = (
            db.query(Requirement)
            .filter(Requirement.project_id == project.id, Requirement.status == "active")
            .filter(Requirement.parent_refs != "")
            .all()
        )
    else:
        reqs = [r for r in reqs if r.status == "active" and r.parent_refs]
    if links is None:
        links = db.query(RequirementLink).filter_by(project_id=project.id).all()
    linked: dict[int, set] = {}
    for link in links:
        linked.setdefault(link.child_id, set()).add(link.parent_key)

    for child, token, _parent, _why in not_upward_parent_refs(db, project):
        linked.setdefault(child.id, set()).add(token)

    groups: dict[str, UnparsedRef] = {}
    for req in sorted(reqs, key=lambda r: r.req_key):
        known = linked.get(req.id, set())
        tokens = rm().parent_ids(req.parent_refs)
        if any(
            token not in known and not is_origin_marker(token)
            for token in tokens
        ):
            # the whole cell, as the CLI warning shows it: a number in the prose
            # ("see section 5") became an external parent, and this is why
            text = " ".join(tokens)
            groups.setdefault(text, UnparsedRef(text=text)).children.append(req)
    return [groups[text] for text in sorted(groups)]


def external_parent_review(
    db: Session, project: Project, reqs: list = None, links: list = None
) -> ParentReview:
    """Unresolved parent references, split by whether they need review.

    References from the most abstract document(s) (lowest hierarchy level)
    point outside the dataset by definition — they are listed for checking but
    never flagged. References from every other document must be reviewed:
    legit external requirement, or a document still to be imported.
    """
    docs = [d for d in ordered_documents(project) if d.superseded_by_id is None]
    ranked = [d.hierarchy_level for d in docs if d.hierarchy_level is not None]
    top_level = min(ranked) if ranked else None
    top_doc_ids = {d.id for d in docs if top_level is not None and d.hierarchy_level == top_level}

    decisions = {
        d.parent_key: d
        for d in db.query(ParentKeyDecision).filter_by(project_id=project.id)
    }
    review = ParentReview(top_documents=[d for d in docs if d.id in top_doc_ids])

    top_counts: dict[str, int] = {}
    refs: dict[str, ParentRef] = {}
    if links is None:
        unresolved = db.query(RequirementLink).filter_by(project_id=project.id, resolved=False).all()
    else:
        unresolved = [link for link in links if not link.resolved]
    for link in unresolved:
        if link.child.status != "active":
            continue  # a withdrawn requirement's parents are nobody's open question
        if link.child.document_id in top_doc_ids:
            top_counts[link.parent_key] = top_counts.get(link.parent_key, 0) + 1
        else:
            ref = refs.setdefault(
                link.parent_key,
                ParentRef(parent_key=link.parent_key, prefix=_key_prefix(link.parent_key)),
            )
            ref.children.append(link.child)

    review.top_refs = sorted(top_counts.items())
    review.unparsed = unparsed_parent_refs(db, project, reqs=reqs, links=links)
    review.origins = origin_counts(db, project, reqs=reqs)
    for key in sorted(refs):
        ref = refs[key]
        ref.children.sort(key=lambda r: r.req_key)
        decision = decisions.get(key)
        if decision:
            ref.decision, ref.note = decision.decision, decision.note
        bucket = {
            "": review.unreviewed,
            "external": review.external,
            "missing_doc": review.missing_doc,
        }.get(ref.decision, review.unreviewed)
        bucket.append(ref)
    return review


@dataclass
class DeeperRef:
    """A parent reference that resolves to a requirement at a deeper level than
    the child's. Never a parent, so never traced (importer.not_upward); an error
    in the source document, which only its owner can fix."""

    child: Requirement
    parent: Requirement


def lost_requirements(db: Session, project: Project) -> list:
    """Requirements the latest issue of their document dropped and mentions
    nowhere (Requirement.lost); a superseded document's successor resolves them."""
    return sorted(
        (r for r in db.query(Requirement).filter_by(project_id=project.id, lost=True)
         if r.document.superseded_by_id is None),
        key=lambda r: (r.document.label, r.req_key),
    )


def deeper_level_refs(db: Session, project: Project) -> list:
    """Parent references of live requirements to a deeper level, child key
    order; not traced (importer.rebuild_links)."""
    refs = {
        (child.id, parent.id): DeeperRef(child=child, parent=parent)
        for child, _token, parent, why in not_upward_parent_refs(db, project)
        if child.status == "active" and why == "deeper level"
    }
    return sorted(refs.values(), key=lambda r: (r.child.req_key, r.parent.req_key))


@dataclass
class DirtyValue:
    """A Compliance/Applicability value holding line breaks or control
    characters, kept as written at import — check-only, like an Unparsed
    Parent Reference: the fix belongs in the source document."""

    column: str
    raw: str
    cleaned: str
    requirements: list = field(default_factory=list)


def special_char_values(db: Session, project: Project, reqs: list = None) -> list:
    """Short values carrying line breaks or control characters, grouped.

    Scanned from current data rather than recorded at import time, so a value
    stops showing up once its corrected document is re-imported or the value
    is edited (an edit cleans it).
    """
    attrs = [(col, RM_COLUMN_TO_ATTR[col]) for col in FLAGGED_VALUE_COLUMNS]
    if reqs is None:
        reqs = (
            db.query(Requirement)
            .filter(Requirement.project_id == project.id, Requirement.status == "active")
            .all()
        )
    else:
        reqs = [r for r in reqs if r.status == "active"]
    groups: dict[tuple, DirtyValue] = {}
    for req in sorted(reqs, key=lambda r: r.req_key):
        for column, attr in attrs:
            raw = getattr(req, attr) or ""
            if not has_special_chars(raw):
                continue
            entry = groups.setdefault(
                (column, raw),
                DirtyValue(column=column, raw=raw, cleaned=clean_short_value(raw)),
            )
            entry.requirements.append(req)
    return [groups[key] for key in sorted(groups)]


@dataclass
class ResolutionGroup:
    """One document's active requirements bucketed by flowdown resolution."""

    document: Document
    unreviewed: list = field(default_factory=list)  # no children, no decision yet
    implement: list = field(default_factory=list)  # decided: flowdown still to be established
    not_applicable: list = field(default_factory=list)  # decided: no further trace down needed
    traced_count: int = 0  # requirements resolved by having children


def level_bounds(project: Project) -> tuple:
    """(top, deepest): the most abstract and the most derived level of the live
    ranked documents, (None, None) without any."""
    ranked = [d.hierarchy_level for d in project.documents
              if d.hierarchy_level is not None and d.superseded_by_id is None]
    return (min(ranked), max(ranked)) if ranked else (None, None)


def flowdown_resolution(
    db: Session, project: Project, reqs: list = None, links: list = None
) -> list[ResolutionGroup]:
    """Per document: which active requirements still lack a flowdown resolution.

    A requirement counts as resolved when some other requirement derives from
    it (it has Direct Link children) or when it was explicitly marked not
    applicable. Requirements marked "implement" stay listed until the flowdown
    actually exists; gaining a child auto-resolves either mark.

    The deepest level (below another one) has no flowdown by nature, only
    parents: its documents are not listed here, but in parentless().
    """
    if reqs is None:
        reqs = db.query(Requirement).filter_by(project_id=project.id, status="active").all()
    else:
        reqs = [r for r in reqs if r.status == "active"]
    if links is None:
        resolved_links = db.query(RequirementLink).filter_by(project_id=project.id, resolved=True).all()
    else:
        resolved_links = [link for link in links if link.resolved]
    # Only a live child resolves the flowdown: a requirement whose children were
    # all deleted has lost its implementation and is open again.
    active_ids = {r.id for r in reqs}
    parent_ids = {
        link.parent_id for link in resolved_links if link.parent_id and link.child_id in active_ids
    }

    top, deepest = level_bounds(project)
    groups = {
        doc.id: ResolutionGroup(document=doc)
        for doc in ordered_documents(project)
        if doc.superseded_by_id is None  # nothing flows down from a superseded document
        and (deepest == top or doc.hierarchy_level != deepest)
    }
    for req in sorted(reqs, key=lambda r: r.req_key):
        group = groups.get(req.document_id)
        if group is None:
            continue
        if req.id in parent_ids:
            group.traced_count += 1
        elif req.resolution == "not_applicable":
            group.not_applicable.append(req)
        elif req.resolution == "implement":
            group.implement.append(req)
        else:
            group.unreviewed.append(req)
    return list(groups.values())


def parentless(db: Session, project: Project, reqs: list = None, links: list = None) -> list:
    """Active requirements below the top level whose ParentID names nothing — no
    requirement, no external ID — and does not say Created. Below the top,
    every requirement derives from something or originates in its document;
    for the deepest level, which has no flowdown, this is the one check."""
    top, _deepest = level_bounds(project)
    if reqs is None:
        reqs = db.query(Requirement).filter_by(project_id=project.id).all()
    if links is None:
        links = db.query(RequirementLink).filter_by(project_id=project.id).all()
    named = {link.child_id for link in links}
    order = {doc.id: i for i, doc in enumerate(ordered_documents(project))}
    found = [
        r for r in reqs
        if r.status == "active" and r.id not in named and not has_origin_marker(r.parent_refs)
        and r.document.superseded_by_id is None
        and r.document.hierarchy_level is not None and top is not None and r.document.hierarchy_level > top
    ]
    return sorted(found, key=lambda r: (order.get(r.document_id, 0), r.req_key))


def _ancestor_ids(links_of_child: dict, start: int) -> set:
    """The ids of every requirement above ``start`` (itself too, when a ParentID
    cycle leads back to it), going up the resolved links of ``links_of_child``."""
    seen, stack = set(), [start]
    while stack:
        for link in links_of_child.get(stack.pop(), []):
            if link.resolved and link.parent_id and link.parent_id not in seen:
                seen.add(link.parent_id)
                stack.append(link.parent_id)
    return seen


def reference_cells(db: Session, document: Document):
    """``fill(ids)`` for the core's refill_source: the refreshed reference cell
    of a source row of ``document``, from the database by the core's rule
    (reference_cell). Ancestors follow every trace edge upward, external
    parents included; deleted ones are marked; "Created" is the ParentID
    origin marker. An ID that is not this document's requirement traces nothing.
    """
    reqs = db.query(Requirement).filter_by(project_id=document.project_id).all()
    links = db.query(RequirementLink).filter_by(project_id=document.project_id).all()
    by_id = {r.id: r for r in reqs}
    by_key = {r.req_key: r for r in reqs}

    links_of_child: dict[int, list] = {}
    children: dict[str, set] = {}
    for link in links:
        links_of_child.setdefault(link.child_id, []).append(link)
        key = by_id[link.parent_id].req_key if link.parent_id else link.parent_key
        children.setdefault(key, set()).add(by_id[link.child_id].req_key)

    def ancestors(req) -> set:
        ids = _ancestor_ids(links_of_child, req.id) - {req.id}  # never its own ancestor
        external = {  # parents that are no requirement of the project
            link.parent_key for i in ids | {req.id} for link in links_of_child.get(i, []) if not link.parent_id
        }
        return {by_id[i].req_key for i in ids} | external

    def fill(ids) -> str:
        own = [by_key[k] for k in ids if k in by_key and by_key[k].document_id == document.id]
        return rm().reference_cell(
            set().union(*map(ancestors, own)),
            lambda k: children.get(k, ()),
            lambda k: k in by_key and by_key[k].status == "deleted",
            any(has_origin_marker(r.parent_refs) for r in own),
        )

    return fill


def build_flowdown(db: Session, project: Project) -> TraceResult:
    docs = ordered_documents(project)
    doc_order = {d.id: i for i, d in enumerate(docs)}

    # Deleted requirements included: see TraceResult.deleted_keys.
    reqs = db.query(Requirement).filter_by(project_id=project.id).all()
    links = db.query(RequirementLink).filter_by(project_id=project.id).all()

    by_id = {r.id: r for r in reqs}
    links_of_child: dict[int, list] = {}
    children_of: dict[int, set] = {}
    for link in links:
        links_of_child.setdefault(link.child_id, []).append(link)
        if link.resolved and link.parent_id:
            children_of.setdefault(link.parent_id, set()).add(link.child_id)

    # Leaves: requirements nobody derives from (RM default filter) — or only
    # their own ancestors do: a ParentID cycle (A names B, B names A) would
    # otherwise leave none of its members as a leaf and drop it from the trace.
    # Every descendant counts, as in the CLI: with D naming A and A, B naming
    # each other, D is the only leaf. A superseded document's requirements
    # appear only where something still names them.
    def is_leaf(req_id: int) -> bool:
        ancestors = _ancestor_ids(links_of_child, req_id)
        seen, stack = set(), [req_id]
        while stack:
            for child in children_of.get(stack.pop(), ()):
                if child not in ancestors:
                    return False
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
        return True

    superseded = {d.id for d in docs if d.superseded_by_id is not None}
    leaves = [
        r for r in reqs
        if r.document_id not in superseded and (r.id not in children_of or is_leaf(r.id))
    ]

    result = TraceResult(
        documents=docs, deleted_keys={r.req_key for r in reqs if r.status == "deleted"}
    )
    for leaf in leaves:
        external: list = []
        ancestors: dict = {}
        seen = {leaf.id}
        stack = [leaf.id]
        while stack:
            current = stack.pop()
            for link in links_of_child.get(current, []):
                if link.resolved and link.parent_id:
                    if link.parent_id in seen:
                        continue
                    seen.add(link.parent_id)
                    parent = by_id.get(link.parent_id)
                    if parent:
                        ancestors.setdefault(parent.document_id, []).append(parent.req_key)
                        stack.append(parent.id)
                elif link.parent_key not in external:
                    external.append(link.parent_key)
        for keys in ancestors.values():
            keys.sort()
        result.rows.append(TraceRow(leaf=leaf, external=sorted(external), ancestors_by_doc=ancestors))

    result.rows.sort(key=lambda tr: (doc_order.get(tr.leaf.document_id, len(docs)), tr.leaf.req_key))
    return result

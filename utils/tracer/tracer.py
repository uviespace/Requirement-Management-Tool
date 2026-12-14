import logging
from collections import defaultdict
from typing import Dict, List, Set, Tuple

from utils.tracer.loader import looks_like_id, norm_id

log = logging.getLogger(__name__)


class RequirementsTracer:
    """Core tracing engine for parent-child requirement relationships.

    Usage (programmatic — also used by the CLI):
        tracer = RequirementsTracer()
        tracer.add_source(entries)          # from loader.load_requirements()
        tracer.set_hierarchy([...])
        tracer.link_extra(extra_entries)     # optional
        ancestry = tracer.trace()
        ancestry = tracer.filter_redundant(ancestry)
    """

    def __init__(self):
        self.parent_to_children: Dict[str, Set[str]] = defaultdict(set)
        self.child_to_parents: Dict[str, Set[str]] = defaultdict(set)
        self.all_requirements: Dict[str, Dict] = {}
        self.file_sources: Dict[str, str] = {}
        self.file_hierarchy: Dict[str, int] = {}
        self.file_hierarchy_order: List[str] = []
        self.extra_links: List[str] = []
        self._by_norm: Dict[str, List[str]] = defaultdict(list)  # norm_id -> loaded IDs

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_source(self, entries: List[Dict]) -> int:
        """Ingest loaded requirement dicts. Returns count added.

        A RequirementID that is already loaded keeps its first definition (and
        level); the duplicate is reported and not added.
        """
        count = 0
        for entry in entries:
            req = entry["requirement"]
            first = self.all_requirements.get(req.requirement_id)
            if first:
                log.warning(
                    "Duplicate RequirementID %s in '%s' ignored; keeping the one from '%s'",
                    req.requirement_id, entry["label"], first["file_label"],
                )
                continue
            self.all_requirements[req.requirement_id] = {
                "Requirement": req,
                "deleted": entry["deleted"],
                "file_label": entry["label"],
            }
            self.file_sources[req.requirement_id] = entry["label"]
            self._by_norm[norm_id(req.requirement_id)].append(req.requirement_id)
            count += 1
        return count

    def set_hierarchy(self, order: List[str]) -> None:
        """Set file hierarchy from most abstract (index 0) to most derived."""
        self.file_hierarchy = {label: i for i, label in enumerate(order)}
        self.file_hierarchy_order = list(order)
        log.info("Hierarchy set (%d levels):", len(order))
        for i, label in enumerate(order):
            log.info("  [%d] %s", i, label)

    def link_extra(self, entries: List[Dict]) -> None:
        """Add extra-linked requirements that may reference any hierarchy level.

        Call *after* set_hierarchy() and add_source() for all main sources.
        """
        if not entries:
            return
        label = entries[0]["label"]
        self.add_source(entries)
        self.extra_links.append(label)
        next_level = len(self.file_hierarchy_order)
        self.file_hierarchy[label] = next_level
        self.file_hierarchy_order.append(label)
        log.info("Linked extra requirements: %s as level %d", label, next_level)

        for entry in entries:
            req = entry["requirement"]
            if self.all_requirements[req.requirement_id]["Requirement"] is not req:
                continue  # duplicate ID, not added by add_source
            self._add_relationship(req, entry["deleted"])

    def trace(self) -> Dict[str, Dict[str, Dict[int, str]]]:
        """Build relationships bottom-up, then scrape full ancestry.

        Returns ancestry keyed by file label -> req_id -> {level: ids_str}.
        """
        self._build_relationships()
        self._report_cycles()
        ancestry = self._scrape_ancestry()
        if self.extra_links:
            ancestry = self._handle_extra_links(ancestry)
        return ancestry

    def filter_redundant(
        self, ancestry: Dict[str, Dict[str, Dict[int, str]]]
    ) -> Dict[int, Dict[str, Dict[int, str]]]:
        """Keep only leaf requirements not already covered as ancestors.

        Returns ancestry keyed by hierarchy level (int) -> req_id -> path.
        """
        def ids(path: Dict[int, str]) -> Set[str]:
            return {pid.replace(" [DELETED]", "") for val in path.values() for pid in val.split("\n")}

        # Every row's ancestors, then which of them something derives from.
        # Collected over all levels first, so neither row order nor a parent
        # at the same or a lower level decides it; deleted ancestors count too.
        own: Dict[str, Set[str]] = defaultdict(set)
        for reqs in ancestry.values():
            for req_id, level_dict in reqs.items():
                own[req_id.split(" [via ")[0]] |= ids(level_dict)
        # A ParentID cycle (A names B, B names A): a requirement derived only
        # by its own ancestors is still a leaf, or the cycle would vanish.
        covered = {
            anc for req_id, ancestors in own.items() for anc in ancestors
            if req_id not in own.get(anc, ())
        }

        filtered: Dict[int, Dict[str, Dict[int, str]]] = defaultdict(dict)
        for label in self.file_hierarchy_order[::-1]:
            for req_id, level_dict in ancestry.get(label, {}).items():
                if req_id not in covered:
                    filtered[self.file_hierarchy[label]][req_id] = level_dict
        return filtered

    def ancestors(self, req_id: str) -> Set[str]:
        """Every ancestor of a loaded requirement, as bare IDs (call after trace())."""
        deleted = bool(self.all_requirements[req_id]["deleted"])
        return {a.replace(" [DELETED]", "") for a in self._trace_ancestors(req_id, deleted)}

    def verify_coverage(self, ancestry: Dict, stage: str = "") -> Dict:
        """Check that every loaded requirement appears in the ancestry output.

        Returns a dict with coverage statistics (useful for programmatic checks).
        """
        ancestry_keys: Set[str] = set()
        ancestry_values: Set[str] = set()

        for _key, reqs in ancestry.items():
            for req_id, path in reqs.items():
                clean_id = req_id.split(" [via ")[0].replace(" [DELETED]", "")
                ancestry_keys.add(clean_id)
                for val_str in path.values():
                    for v in val_str.split("\n"):
                        stripped = v.replace(" [DELETED]", "").strip()
                        if stripped:
                            ancestry_values.add(stripped)

        all_ids = set(self.all_requirements.keys())
        all_ancestry_ids = ancestry_keys | ancestry_values

        missing_as_key = all_ids - ancestry_keys
        missing_entirely = all_ids - all_ancestry_ids
        parent_only = ancestry_values - all_ids

        tag = f" [{stage}]" if stage else ""
        log.info("--- Coverage Check%s ---", tag)
        log.info("  Total loaded requirements: %d", len(all_ids))
        log.info("  Ancestry keys (leaf rows):  %d", len(ancestry_keys))
        log.info("  Ancestry values (in paths): %d", len(ancestry_values))
        log.info("  IDs missing as keys:        %d", len(missing_as_key))
        log.info("  IDs missing entirely:        %d", len(missing_entirely))
        log.info("  Parent-only (not loaded):    %d", len(parent_only))

        if missing_entirely:
            log.warning("  LOST IDs (not in any key or value):")
            for mid in sorted(missing_entirely):
                lbl = self.all_requirements[mid].get("file_label", "?")
                log.warning("      %s  (%s)", mid, lbl)
        else:
            log.info("  All requirement IDs are covered.")

        return {
            "total": len(all_ids),
            "keys": len(ancestry_keys),
            "values": len(ancestry_values),
            "missing_as_key": sorted(missing_as_key),
            "missing_entirely": sorted(missing_entirely),
            "parent_only": sorted(parent_only),
        }

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _resolve(self, token: str):
        """The loaded ID a ParentID token names: itself, else the one ID equal
        to it under norm_id (case and separators ignored); None if unknown."""
        if token in self.all_requirements:
            return token
        matches = self._by_norm.get(norm_id(token), [])
        return matches[0] if len(matches) == 1 else None

    def _parent_keys(self, req) -> Tuple[List[str], List[str]]:
        """(parents, prose) of a requirement's ParentID tokens.

        A token that names a loaded requirement is that requirement's ID; an
        unknown identifier-shaped token is an external parent; anything else
        is prose (no trace edge). "Created" marks an origin, not a parent;
        "Untraced" is what the reference fill wrote for no parent found, and
        the fill reports it (one warning per requirement, not two).
        """
        parents, prose = [], []
        for token in req.parent_id.split():
            if token.lower() in ("created", "untraced"):
                continue
            key = self._resolve(token)
            if key is None and not looks_like_id(token):
                prose.append(token)
            else:
                parents.append(key or token)
        return parents, prose

    def _add_relationship(self, req, deleted: str) -> None:
        child_id = req.requirement_id
        parents, prose = self._parent_keys(req)
        if prose:
            # the whole cell: a number in the prose ("see section 5") is traced
            # as an external parent, and this is where the user sees why
            log.warning(
                "ParentID of %s holds text that is not an identifier, %s: '%s'",
                child_id,
                "only its identifiers are traced" if parents else "nothing is traced",
                " ".join(req.parent_id.split()),
            )
        not_upward = self._not_upward_parents(req, parents)
        if not deleted:  # like the GUI's Resolve, which lists active requirements
            self._report_not_upward(req, not_upward)
        for p in parents:
            if p in not_upward:
                continue  # never a parent: no trace edge
            if deleted:
                self.parent_to_children[p].add(child_id + " [DELETED]")
                self.child_to_parents[child_id + " [DELETED]"].add(p)
            else:
                self.parent_to_children[p].add(child_id)
                self.child_to_parents[child_id].add(p)

    def _not_upward_parents(self, req, parents: List[str]) -> Dict[str, str]:
        """parent -> why, for the parents that are not above the child: itself,
        or another document not before the child's in [hierarchy] order (the
        CLI's levels). A parent sits in a lower-numbered level, or in the
        child's own document (its internal flowdown); the others never are."""
        child_id = req.requirement_id
        label = self.all_requirements[child_id]["file_label"]
        level = self.file_hierarchy.get(label)
        result = {}
        for p in parents:
            if p not in self.all_requirements:
                continue
            parent_label = self.all_requirements[p]["file_label"]
            parent_level = self.file_hierarchy.get(parent_label)
            if p == child_id:
                result[p] = "itself"
            elif parent_label == label:
                continue  # a document's own flowdown: allowed
            elif level is not None and parent_level is not None and parent_level >= level:
                result[p] = f"deeper level, {parent_label}"  # unranked documents are not judged
        return result

    def _report_not_upward(self, req, not_upward: Dict[str, str]) -> None:
        """One warning per parent that is not above the child (the GUI's
        Resolve list): an error in the source document, not traced. Naming
        itself is harmless, but traces nowhere."""
        child_id = req.requirement_id
        for p, why in sorted(not_upward.items()):
            if why == "itself":
                log.warning("ParentID of %s names itself; it traces nowhere", child_id)
            else:
                log.warning(
                    "ParentID of %s names %s, a parent reference that doesn't point upward (%s): never a parent, not traced",
                    child_id, p, why,
                )

    def _report_cycles(self) -> None:
        """One warning per ParentID cycle (A names B, B names A). The links are
        kept; filter_redundant keeps the members leaves unless something
        outside the cycle derives from them."""
        seen: Set[str] = set()
        for req_id in sorted(self.all_requirements):
            if req_id in seen:
                continue
            cycle = {a for a in self.ancestors(req_id) if a in self.all_requirements and req_id in self.ancestors(a)}
            if cycle:
                members = sorted(cycle | {req_id})
                seen.update(members)
                log.warning("ParentID cycle through %s: each is its own ancestor; the links are kept",
                            ", ".join(members))

    def _build_relationships(self) -> None:
        """Traverse the hierarchy bottom-up to build parent-child links."""
        for file_label in self.file_hierarchy_order[::-1]:
            if file_label in self.extra_links:
                continue
            relevant = [
                (rid, d)
                for rid, d in self.all_requirements.items()
                if d["file_label"] == file_label
            ]
            log.info(
                "Processing %s (level %d): %d requirements",
                file_label,
                self.file_hierarchy[file_label],
                len(relevant),
            )
            for req_id, data in relevant:
                self._add_relationship(data["Requirement"], data["deleted"])

    def _trace_ancestors(self, req_id: str, is_deleted: bool) -> List[str]:
        """BFS upward from a requirement, returning ancestor IDs."""
        lookup = req_id + " [DELETED]" if is_deleted else req_id
        queue = list(self.child_to_parents.get(lookup, set()))
        path: List[str] = []
        visited: Set[str] = {req_id}  # a self-reference or a cycle: never its own ancestor
        while queue:
            current = queue.pop()
            if current in visited:
                continue
            visited.add(current)
            cur_data = self.all_requirements.get(current, {})
            cur_deleted = bool(cur_data.get("deleted", ""))
            path.append(current + (" [DELETED]" if cur_deleted else ""))
            cur_lookup = current + " [DELETED]" if cur_deleted else current
            queue.extend(self.child_to_parents.get(cur_lookup, set()))
        return path

    def _group_by_level(self, path: List[str]) -> Dict[int, str]:
        """Group ancestor IDs by their hierarchy level."""
        groups: Dict[int, List[str]] = defaultdict(list)
        for anc_id in path:
            lvl = self.file_hierarchy.get(
                self.all_requirements.get(
                    anc_id.replace(" [DELETED]", ""), {}
                ).get("file_label", ""),
                -1,
            )
            groups[lvl].append(anc_id)
        return {lvl: "\n".join(sorted(groups[lvl])) for lvl in sorted(groups, reverse=True)}

    def _scrape_ancestry(self) -> Dict[str, Dict[str, Dict[int, str]]]:
        """Trace each requirement's full ancestry, grouped by hierarchy level."""
        result: Dict[str, Dict[str, Dict[int, str]]] = {}
        for label in self.file_hierarchy_order:
            if label in self.extra_links:
                continue
            log.info("Scraping ancestry for: %s", label)
            level_reqs = sorted(
                (rid, d)
                for rid, d in self.all_requirements.items()
                if d["file_label"] == label
            )
            result[label] = {
                rid: self._group_by_level(
                    self._trace_ancestors(rid, bool(d["deleted"]))
                )
                for rid, d in level_reqs
            }
        return result

    def _handle_extra_links(
        self, ancestry: Dict[str, Dict[str, Dict[int, str]]]
    ) -> Dict[str, Dict[str, Dict[int, str]]]:
        """Integrate extra-linked requirements into the ancestry dict.

        Each parent of an extra requirement that is a traced hierarchy
        requirement contributes its own ancestry plus itself (one
        "<id> [via <parent>]" row per parent); other parents go to level -1.
        """
        for label in self.extra_links:
            ancestry[label] = {}
            extra_level = self.file_hierarchy[label]
            log.info(
                "Integrating extra links for: %s (level %d)", label, extra_level
            )

            for req_id, data in self.all_requirements.items():
                if data["file_label"] != label:
                    continue

                # Sorted so the output never depends on set order
                parent_ids = sorted(set(self._parent_keys(data["Requirement"])[0]))

                if not parent_ids:
                    ancestry[label][req_id] = {}
                    continue

                matched_paths: Dict[str, Dict[int, List[str]]] = {}
                unmatched_parents: List[str] = []

                for pid in parent_ids:
                    # The parent's own ancestry plus the parent itself, not the
                    # paths of other rows that merely contain the parent (those
                    # are its descendants and siblings).
                    src_data = self.all_requirements.get(pid, {})
                    src_label = src_data.get("file_label")
                    path = ancestry.get(src_label, {}).get(pid)
                    if path is None or src_label in self.extra_links:
                        unmatched_parents.append(pid)
                        continue
                    matched_paths[pid] = defaultdict(list)
                    for lvl, val_str in path.items():
                        matched_paths[pid][lvl].extend(val_str.split("\n"))
                    matched_paths[pid][self.file_hierarchy[src_label]].append(
                        pid + (" [DELETED]" if src_data["deleted"] else "")
                    )

                if matched_paths:
                    for pid, ppath in matched_paths.items():
                        ppath[-1].extend(unmatched_parents)
                        ancestry[label][f"{req_id} [via {pid}]"] = {
                            lvl: "\n".join(sorted(set(ids)))
                            for lvl, ids in ppath.items()
                            if ids
                        }
                else:
                    ancestry[label][req_id] = {-1: "\n".join(parent_ids)}

            total = sum(
                1 for d in self.all_requirements.values() if d["file_label"] == label
            )
            log.info(
                "  Integrated %d / %d %s requirements",
                len(ancestry[label]),
                total,
                label,
            )
        return ancestry

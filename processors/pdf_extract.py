"""PDF requirement extraction: page rendering, table and keyword-line readout schemes.

One reader for the CLI and the GUI. The GUI chooses the scheme, page range,
header/footer crop and labels on screen (pdf_setup.html) and calls ``extract``
with them; the CLI's ``PDFProcessor`` reads the keyword-line layout with the
default labels and no crop (lines outside a block are ignored anyway).

Header/footer trim and page exclusion are expressed once — a per-page clip rect and an
included-page list — and reused identically by both schemes and by the live preview, so
a setting means the same thing wherever it is read.
"""
import logging
import re
from pathlib import Path

import pymupdf

from utils.base_processor import BaseProcessor, Requirement

log = logging.getLogger(__name__)

# The keyword-line layout's labels, as a starting point the user can edit —
# label text, delimiter and start/end markers are all settings, not literals
# baked into the scanner. Validated against the real
# document this scheme was built for (a multi-page TRS table): a
# label's own line is normally short, and any further unlabeled lines are its
# multi-line continuation — except "Object Type :", whose own value is a
# one-word category ("Requirement" / "Info") immediately followed by the
# requirement's actual free-text description with no label of its own. A
# target written as "A>B" keeps that distinction: the line's own value goes to
# A, its continuation goes to B instead of back onto A.
DEFAULT_KEYWORD_FIELDS = {
    "ID": "RequirementID",
    "Object Type": "Type>Definition",
    "Source": "ParentID",
    "Verification Method": "Verification",
    "Compliance": "Compliance",
    "Subsystem Allocation": "Responsibility",
    "Justification & Comments": "Notes",
    "Compliance Comment": "ComplianceNotes",
}
DEFAULT_START_LABEL = "ID"
DEFAULT_END_LABEL = "Compliance Comment"
DEFAULT_DELIMITER = ":"


# Everything a user can get wrong here — a damaged file, a page that is not
# there, a pattern that does not compile — is a ValueError, which every route
# reports on the form instead of answering 500.

def _open(path):
    try:
        return pymupdf.open(str(path))
    except RuntimeError as exc:  # pymupdf.FileDataError and kin
        raise ValueError(f"{Path(path).name} is not a readable PDF") from exc


def _page(doc, index: int):
    if not 0 <= index < doc.page_count:
        raise ValueError(f"No page {index + 1}: the document has {doc.page_count}")
    return doc[index]


def _compile(pattern: str):
    try:
        return re.compile(pattern) if pattern else None
    except re.error as exc:
        raise ValueError(f"Pattern {pattern!r} does not compile: {exc}") from exc


def page_count(path) -> int:
    with _open(path) as doc:
        return doc.page_count


def render_page_png(path, page_index: int, dpi: int = 110) -> bytes:
    with _open(path) as doc:
        pix = _page(doc, page_index).get_pixmap(dpi=dpi)
        return pix.tobytes("png")


def page_size(path, page_index: int = 0):
    """(width_pt, height_pt) of one page — assumes a uniform page size across
    the document, true of every source PDF sampled so far."""
    with _open(path) as doc:
        r = _page(doc, page_index).rect
        return r.width, r.height


def _included_pages(doc, settings: dict) -> list:
    excluded = set(settings.get("excluded_pages") or [])
    return [i for i in range(doc.page_count) if i not in excluded]


def _clip_rect(page, header_pt: float, footer_pt: float) -> pymupdf.Rect:
    r = page.rect
    return pymupdf.Rect(r.x0, r.y0 + header_pt, r.x1, r.y1 - footer_pt)


def _normalize_header(cells) -> list:
    return [" ".join(str(c or "").split()) for c in cells]


def _join_wrapped(text: str) -> str:
    """Join a cell's wrapped lines back into one value.

    A narrow ID column wraps "R-ABC-0012" as "R-ABC-\\n0012" — collapsing that
    to a plain space ("R-ABC- 0012") reads as *two* identifiers once run_import
    splits RequirementID/ParentID cells on whitespace (RM's one-cell-several-ids
    convention), silently losing the prefix from every requirement key. A line
    ending in a hyphen is a wrapped continuation, not a word boundary, so it
    joins with nothing; everything else joins with a space, same as normal text
    wrap.
    """
    lines = str(text or "").split("\n")
    joined = lines[0] if lines else ""
    for line in lines[1:]:
        joined += line if joined.endswith("-") else " " + line
    return " ".join(joined.split())


def extract_table(path, settings: dict):
    """Table scheme: PyMuPDF's own table detector, clipped to exclude the header/footer band.

    A later page's table is only appended when its header row matches the first
    table's exactly (after whitespace normalization) — DOORS exports reprint the same
    header on every section break, but a genuinely different table shape (an appendix,
    a differently-columned aside) is kept out rather than silently forced into the
    first table's columns.
    """
    header_pt = float(settings.get("header_pt", 0) or 0)
    footer_pt = float(settings.get("footer_pt", 0) or 0)
    table_index = int(settings.get("table_index", 0) or 0)

    columns: list = []
    rows: list = []
    with _open(path) as doc:
        for i in _included_pages(doc, settings):
            page = doc[i]
            clip = _clip_rect(page, header_pt, footer_pt)
            tables = page.find_tables(clip=clip).tables
            if not tables or table_index >= len(tables):
                continue
            data = tables[table_index].extract()
            if not data:
                continue
            header, *body = data
            header = _normalize_header(header)
            if not columns:
                columns = header
            elif header != columns:
                continue
            for raw in body:
                rows.append({col: _join_wrapped(val) for col, val in zip(columns, raw)})
    return columns, rows


def extract_keyword_line(path, settings: dict):
    """Keyword-line scheme: a labeled field starts on a line and continues until the
    next recognized label or the end-of-block marker.

    Which label starts a block, which ends it, the label/value delimiter, and the
    label -> target-column map are all settings.
    """
    header_pt = float(settings.get("header_pt", 0) or 0)
    footer_pt = float(settings.get("footer_pt", 0) or 0)
    start_label = settings.get("start_label") or DEFAULT_START_LABEL
    end_label = settings.get("end_label") or DEFAULT_END_LABEL
    delimiter = settings.get("delimiter") or DEFAULT_DELIMITER
    fields = settings.get("fields") or DEFAULT_KEYWORD_FIELDS
    # A document that packs several values onto one unlabeled line — an ID,
    # status and verification code separated by "/" rather than each on its
    # own "label :" line (the SpaceWire spec) — has no
    # literal label a block can start on. start_pattern is a regex with named
    # groups for that case: a matching line starts a block and its groups are
    # read straight into their (identically-named) target columns, and
    # body_field is where the free text that follows — again with no label of
    # its own — accumulates. Leaving start_pattern unset keeps the normal
    # start_label/end_label/fields behaviour unchanged.
    start_pattern = settings.get("start_pattern") or ""
    body_field = settings.get("body_field") or ""
    start_re = _compile(start_pattern)
    # Without an end_label, a regex-started block has nothing marking where its
    # content actually ends — it runs until the next start_pattern match, which
    # on the SpaceWire spec means ~1 in 4 blocks absorb the next section's
    # heading ("4.4" on its own line, then "Printed Circuit Board (PCB)
    # Tracks") whenever a subsection boundary falls right after a requirement.
    # stop_pattern names lines that are never real block content — matching one
    # ends the block there, discarding whatever the crude next-match boundary
    # would otherwise have swept in after it.
    stop_pattern = settings.get("stop_pattern") or ""
    stop_re = _compile(stop_pattern)

    # "Target" is the usual case: the label's own value, and any further
    # unlabeled lines continue that same value. "Target>Continuation" is for a
    # label like "Object Type :" whose own value is short and immediately
    # followed by free text that belongs in a different field entirely.
    targets = {label: spec.split(">", 1) if ">" in spec else (spec, spec) for label, spec in fields.items()}
    columns = list(dict.fromkeys(t for pair in targets.values() for t in pair))
    if start_re:
        columns = list(dict.fromkeys(columns + list(start_re.groupindex.keys())))
    if body_field and body_field not in columns:
        columns.append(body_field)

    def starts_label(line: str, label: str) -> bool:
        return line.startswith(label + delimiter) or line.startswith(label + " " + delimiter)

    lines: list = []
    with _open(path) as doc:
        for i in _included_pages(doc, settings):
            page = doc[i]
            clip = _clip_rect(page, header_pt, footer_pt)
            text = page.get_text(clip=clip)
            lines.extend(line.strip() for line in text.split("\n") if line.strip())

    blocks: list = []
    current: list = []
    if start_re:
        for line in lines:
            if start_re.match(line):
                if current:
                    blocks.append(current)
                current = [line]
            elif current:
                current.append(line)
        if current:
            blocks.append(current)
    else:
        def close():
            # A block whose end label is missing or mangled still holds a
            # requirement: keep it (ended by the next start label or the end
            # of the document) and say so, rather than dropping it unseen.
            if not any(starts_label(line, end_label) for line in current):
                log.warning("PDF block %r ends without the end label %r; kept, ended by the next %r label or the end of the document",
                            current[0], end_label, start_label)
            blocks.append(current)

        # A block runs to the next start label. The lines after its end label
        # stay in the end label's field (see below): a heading between blocks
        # lands there and shows, a multi-line comment is not cut short.
        for line in lines:
            if starts_label(line, start_label):
                if current:
                    close()
                current = [line]
            elif current:
                current.append(line)
        if current:
            close()

    rows = []
    for block in blocks:
        values = {col: "" for col in columns}
        active = body_field or None
        remaining = block
        if start_re:
            m = start_re.match(block[0])
            if m:
                for name, val in m.groupdict().items():
                    values[name] = (val or "").strip()
                remaining = block[1:]
        after_end = False
        for line in remaining:
            if stop_re and stop_re.match(line):
                break
            matched = None
            for label, (own_target, continue_target) in targets.items():
                if not after_end and starts_label(line, label):
                    values[own_target] = line.split(delimiter, 1)[1].strip()
                    matched = continue_target
                    break
            after_end = after_end or (not start_re and starts_label(line, end_label))
            if matched:
                active = matched
            elif active:
                sep = "" if values[active].endswith("-") else " "
                values[active] = (values[active] + sep + line).strip()
        rows.append(values)
    return columns, rows


def extract(path, settings: dict):
    scheme = (settings or {}).get("scheme", "table")
    if scheme == "keyword_line":
        return extract_keyword_line(path, settings or {})
    return extract_table(path, settings or {})


def parse_page_ranges(spec: str, page_count: int) -> list:
    """'1-24, 139' (1-based, as shown to the user) -> sorted 0-based page indices.

    Out-of-range numbers are dropped rather than raising — a range typed against
    the wrong page count (e.g. before a page was re-counted) should not crash the
    preview, just exclude nothing for that piece.
    """
    excluded = set()
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
        else:
            start_s = end_s = part
        try:
            start, end = int(start_s), int(end_s)
        except ValueError:
            continue
        for n in range(start, end + 1):
            if 1 <= n <= page_count:
                excluded.add(n - 1)
    return sorted(excluded)


class PDFProcessor(BaseProcessor):
    """The CLI's PDF reader: the keyword-line scheme with its default labels
    ("ID :" ... "Compliance Comment :")."""

    def extract_requirements(self, input_path: Path) -> list:
        _, rows = extract(input_path, {"scheme": "keyword_line"})
        return [Requirement.from_row(row) for row in rows]

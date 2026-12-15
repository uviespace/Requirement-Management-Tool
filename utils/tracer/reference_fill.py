"""The reference fill: a source file written back with one column refreshed
from the trace.

A team that keeps its own requirements in a file of its own (for instance a
``.csv_SEMICOLON`` typeset by LaTeX, its IDs built by an ID template) names
each requirement's parents in a reference column. After a trace, that column
is rewritten in the file's own format with what the trace found, one rule for
CLI and GUI (``reference_cell``):

- the requirement's nearest traced parents, its "leaf ancestors": of all its
  ancestors, those none of whose children is also one of its ancestors, so a
  parent named together with its own ancestor keeps only the parent. If that
  leaves none (a cycle), all of them. Sorted; a deleted one marked " [DELETED]".
- none: "Created" when the requirement says it has no parent by design (its
  ParentID is ``Created``), else "Untraced".

The CLI fills from the tracer (cfg section ``[reference_fill]``,
``write_reference_fill``), the GUI from its database (gui/rm_gui).
"""

import codecs
import csv
import io
import logging
from pathlib import Path

from openpyxl import load_workbook

from utils.base_processor import apply_id_template
from utils.cache import FileCache
from utils.constants import COLUMN_MAPPING
from utils.io_helpers import csvsimple_rows, read_table, sniff_delimiter
from utils.tracer.loader import requirement_ids

log = logging.getLogger(__name__)

DELETED = " [DELETED]"
CREATED = "Created"
UNTRACED = "Untraced"


def reference_cell(ancestors, children_of, is_deleted, created: bool) -> str:
    """A requirement's refreshed reference cell.

    ancestors:   every ancestor ID of the requirement (itself excluded)
    children_of: ID -> the IDs of its children
    is_deleted:  ID -> is that requirement deleted
    created:     the requirement has no parent by design
    """
    ancestors = set(ancestors)
    leaves = {a for a in ancestors if ancestors.isdisjoint(children_of(a))} or ancestors
    if leaves:
        return ", ".join(a + DELETED if is_deleted(a) else a for a in sorted(leaves))
    return CREATED if created else UNTRACED


def _column(columns, name: str):
    """The header called ``name``: exactly, else ignoring case and outer spaces."""
    key = name.strip().lower()
    return next((c for c in columns if str(c) == name), None) or next(
        (c for c in columns if str(c).strip().lower() == key), None
    )


def refill_source(path, column: str, fill, *, sheet=None, id_template=None, id_column=None, header_row=1) -> bytes:
    """The file at ``path`` in its own format with ``column``'s cells rewritten.

    A row's RequirementIDs are built as an import builds them: the ID template
    over the raw columns, else the ID column (``id_column``, or the one RM's
    aliases make RequirementID). ``fill(ids)`` gives the row's new cell; a row
    without an ID keeps its own. Everything else stays as it was: the columns
    and their order, the rows and their order, the delimiter or csvsimple
    braces, the workbook's other sheets and cells, the rows above ``header_row``.
    """
    path = Path(path)
    writers = {".xlsx": _write_xlsx, ".csv": _write_csv, ".csv_semicolon": _write_csvsimple}
    write = writers.get(path.suffix.lower())
    if write is None:
        raise ValueError(f"{path.name}: only .xlsx, .csv and .csv_SEMICOLON files can be written back")
    df = read_table(path, sheet, header_row=header_row)
    target = _column(df.columns, column)
    if target is None:
        raise ValueError(
            f"{path.name} has no column '{column}' (its columns: {', '.join(map(str, df.columns))})"
        )
    if id_template:
        ids = apply_id_template(df.copy(), id_template, path.name)["RequirementID"]
    else:
        id_col = _column(df.columns, id_column) if id_column else next(
            (c for c in df.columns if COLUMN_MAPPING.get(str(c).strip().lower().replace('"', "")) == "RequirementID"),
            None,
        )
        if id_col is None:
            raise ValueError(f"{path.name}: no RequirementID column and no ID template")
        ids = df[id_col]
    values = [fill(row_ids) if row_ids else None for row_ids in ids.map(requirement_ids)]
    return write(path, sheet, list(df.columns).index(target), values, header_row)


def _write_xlsx(path: Path, sheet, position: int, values: list, header_row: int) -> bytes:
    workbook = load_workbook(path)
    ws = workbook[sheet] if sheet else workbook.worksheets[0]  # read_table's sheet
    for row, value in enumerate(values, start=header_row + 1):  # read_table: from column A
        if value is not None:
            ws.cell(row=row, column=position + 1, value=value)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


def _decoded(path: Path):
    """The text as read_table decodes it, and the codec that writes it back."""
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig"), "utf-8-sig" if raw.startswith(codecs.BOM_UTF8) else "utf-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252"), "cp1252"


def _below(text: str, header_row: int):
    """The lines above the header, kept as they are, and the table from its header on."""
    lines = text.splitlines(keepends=True)
    return "".join(lines[:header_row - 1]), "".join(lines[header_row - 1:])


def _write_csv(path: Path, sheet, position: int, values: list, header_row: int) -> bytes:
    text, codec = _decoded(path)
    head, text = _below(text, header_row)
    delimiter = sniff_delimiter(path)
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    if sum(map(bool, rows)) != len(values) + 1:  # read_table skips blank lines, as here
        raise ValueError(f"{path.name}: its rows do not line up with the table read from it")
    cells = iter([None, *values])  # the header keeps its cell
    for row in rows:
        value = next(cells) if row else None
        if value is not None:
            row += [""] * (position + 1 - len(row))
            row[position] = value
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter, lineterminator="\r\n" if "\r\n" in text else "\n").writerows(rows)
    return (head + out.getvalue()).encode(codec)


def _write_csvsimple(path: Path, sheet, position: int, values: list, header_row: int) -> bytes:
    """Line by line, every other field as written (braces included)."""
    text, codec = _decoded(path)
    head, text = _below(text, header_row)
    cells = iter([None, *values])  # csvsimple_rows skips empty lines, as here
    out = [head]
    for line in text.splitlines(keepends=True):
        body = line.splitlines()[0]
        end = line[len(body):]
        value = next(cells) if body else None
        if value is not None:
            fields = csvsimple_rows(body, raw=True)[0]
            fields += [""] * (position + 1 - len(fields))
            fields[position] = "{" + value + "}" if ";" in value else value
            body = ";".join(fields)
        out.append(body + end)
    return "".join(out).encode(codec)


def write_reference_fill(tracer, fill, output_dir) -> Path:
    """Write ``fill.source``'s file into ``output_dir`` with ``fill.column``
    refreshed from a traced ``tracer`` (config.ReferenceFill). Never over the source."""
    source = Path(fill.source.filepath)
    output = Path(output_dir) / fill.output
    if output.resolve() == source.resolve():
        raise ValueError(f"[reference_fill] output {output} is the source file itself; name another file")
    reqs = tracer.all_requirements
    untraced = []

    def cell(ids):
        own = [rid for rid in ids if rid in reqs]
        text = reference_cell(
            set().union(*map(tracer.ancestors, own)),
            lambda a: {c.replace(DELETED, "") for c in tracer.parent_to_children.get(a, ())},
            lambda a: bool(reqs.get(a, {}).get("deleted")),
            any("created" in reqs[rid]["Requirement"].parent_id.lower().split() for rid in own),
        )
        if text == UNTRACED:
            untraced.extend(ids)
        return text

    # No ID template: the ID column is the one the normalize step was told about
    # (its cached mapping answers) when RM's aliases do not know the header.
    answers = FileCache().get_choices(str(source)).get("column_mappings", {})
    content = refill_source(
        source, fill.column, cell, sheet=fill.source.sheet, id_template=fill.source.id_template,
        id_column=next((col for col, target in answers.items() if target == "RequirementID"), None),
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(output.name + ".part")  # a failed write never passes for the output
    partial.write_bytes(content)
    partial.replace(output)
    log.info("Column '%s' of '%s' refreshed from the trace: %s", fill.column, fill.source.label, output)
    if untraced:
        log.warning("%d requirement(s) of '%s' Untraced: %s", len(untraced), fill.source.label, ", ".join(untraced))
    return output

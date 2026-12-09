"""Bridge to the RM repository, used as a library.

RM is the repository root this app sits in (settings.rm_path, one level up
from gui/) and uses absolute imports rooted there (``utils``, ``processors``),
so that directory is put on sys.path before importing.

RM's processors are interactive on the CLI (sheet selection, column mapping
via ``debug_input``). In the web app those choices are collected in the import
form and pre-seeded into RM's FileCache instead; ``non_interactive()`` makes
sure any prompt RM would still raise becomes an exception rather than a hung
server process.
"""
import sys
import threading
import types
from contextlib import contextmanager

from .config import settings

# The patches below swap module globals of the RM library, shared by every
# request thread: two imports interleaving would each save the other's patch
# as "the original" and restore it after the other cleaned up, leaving it in
# place for the life of the process. Held for the whole with-block, re-entrant
# because one import nests all three.
# ponytail: imports run one at a time; fine for a single-user tool.
_patch_lock = threading.RLock()


class InteractiveInputRequired(RuntimeError):
    """RM asked for terminal input; the web flow must supply the choice instead."""

    def __init__(self, prompt: str):
        super().__init__(
            "RM requires an interactive choice that was not provided by the "
            f"import form: {prompt!r}"
        )
        self.prompt = prompt


def _ensure_rm_on_path():
    rm_dir = str(settings.rm_path)
    if rm_dir not in sys.path:
        sys.path.insert(0, rm_dir)


_rm = None


def rm() -> types.SimpleNamespace:
    """Import and cache the RM classes/constants used by the app."""
    global _rm
    if _rm is None:
        _ensure_rm_on_path()
        from processors import ExcelProcessor, pdf_extract
        from utils import COLUMN_MAPPING, COLUMNS, FileCache
        from utils.io_helpers import csvsimple_rows, escape_cell, read_table
        from utils.tracer.loader import (
            has_special_chars,
            is_marked_deleted,
            looks_like_id,
            norm_id,
            parent_ids,
            requirement_ids,
        )
        from utils.tracer.reference_fill import reference_cell, refill_source

        _rm = types.SimpleNamespace(
            ExcelProcessor=ExcelProcessor,
            pdf_extract=pdf_extract,  # the PDF reader (page images, table / keyword-line schemes)
            FileCache=FileCache,
            COLUMNS=list(COLUMNS),
            COLUMN_MAPPING=dict(COLUMN_MAPPING),
            csvsimple_rows=csvsimple_rows,
            read_table=read_table,
            escape_cell=escape_cell,  # a control character as xlsx can hold it, _xHHHH_
            # the rules CLI and GUI share: RequirementID and ParentID tokens,
            # matching, ID shape, the deleted marker, special characters
            requirement_ids=requirement_ids,
            parent_ids=parent_ids,
            norm_id=norm_id,
            looks_like_id=looks_like_id,
            is_marked_deleted=is_marked_deleted,
            has_special_chars=has_special_chars,
            # the reference fill: a source file written back with one column
            # refreshed from the trace, by the rule the CLI fills with
            reference_cell=reference_cell,
            refill_source=refill_source,
        )
    return _rm


@contextmanager
def corrected_column_mapping(targets: dict):
    """Override RM's column aliases for the duration of one import.

    RM maps columns in a first pass that reads ``COLUMN_MAPPING`` directly and
    never consults the FileCache (``ExcelProcessor._map_columns``), so a wrong
    alias cannot be corrected by seeding cached choices — the only way in is the
    table itself. It is restored on the way out, so this never leaks into
    another import or another consumer of the library.

    ``targets`` maps a standardized source column name to the RM column it
    should land in, or to "skip": that takes the column out of the table, so
    RM's second pass reads the cached "skip" for it and drops it.
    """
    _ensure_rm_on_path()
    import utils.constants as _constants

    live = _constants.COLUMN_MAPPING
    missing = object()
    saved = {}
    with _patch_lock:
        try:
            for column, target in targets.items():
                previous = live.get(column, missing)
                if target == "skip":
                    if previous is not missing:
                        saved[column] = live.pop(column)
                elif previous != target:
                    saved[column] = previous
                    live[column] = target
            yield
        finally:
            for column, previous in saved.items():
                if previous is missing:
                    live.pop(column, None)
                else:
                    live[column] = previous


@contextmanager
def source_text_kept():
    """Keep cell text as the source wrote it for the duration of one import.

    RM's ``normalize_unicode_text`` keeps every printable character but drops
    control characters and rewrites line-break and space variants — right for
    RM's own outputs, wrong for a database of record that reports a control
    character in Compliance instead of silently removing it (Resolve,
    tracing.special_char_values). Only that step is switched off; the rest of
    RM's cleaning (stripping, _x000D_) still runs. Restored on the way out.
    """
    _ensure_rm_on_path()
    import utils.text_processing as _text_mod

    with _patch_lock:
        original = _text_mod.normalize_unicode_text
        _text_mod.normalize_unicode_text = lambda text: text if isinstance(text, str) else str(text)
        try:
            yield
        finally:
            _text_mod.normalize_unicode_text = original


@contextmanager
def non_interactive():
    """Replace RM's prompt (debug_input, as the Excel processor imported it)
    with one that raises instead of blocking."""
    _ensure_rm_on_path()
    import processors.excel_processor as _excel_mod

    def _raise(prompt):
        raise InteractiveInputRequired(str(prompt))

    with _patch_lock:
        original = _excel_mod.debug_input
        _excel_mod.debug_input = _raise
        try:
            yield
        finally:
            _excel_mod.debug_input = original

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
        from utils import COLUMNS, FileCache
        from utils.constants import auto_target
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
            auto_target=auto_target,  # the column a header maps to by itself, CLI and GUI alike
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
    """Dictate RM's automatic column mapping for the duration of one import.

    RM maps columns in a first pass (``auto_target``, as the Excel processor
    imported it) that never consults the FileCache, so neither the user's
    choice for an automatic column nor a "skip" for a column named after an RM
    field could reach it through seeded choices — the only way in is the rule
    itself. It is restored on the way out, so this never leaks into another
    import or another consumer of the library.

    ``targets`` maps a standardized source column name to the RM column it
    should land in, or to "skip"; any other column (the RequirementID an ID
    template builds) keeps RM's rule. A skipped column is unmapped for RM's
    first pass, so its second pass reads the cached "skip" for it and drops it.
    """
    _ensure_rm_on_path()
    import processors.excel_processor as _excel_mod

    def dictated(column) -> str:
        target = targets[column] if column in targets else original(column)
        return "" if target == "skip" else target

    with _patch_lock:
        original = _excel_mod.auto_target
        _excel_mod.auto_target = dictated
        try:
            yield
        finally:
            _excel_mod.auto_target = original


@contextmanager
def source_text_kept():
    """Keep cell text as the source wrote it for the duration of one import.

    RM's ``normalize_unicode_text`` NFC-composes text, rewrites line-break and
    space variants (NBSP) and drops control characters. Compliance and
    Applicability no longer need this patch: the core keeps those as written
    itself (``clean_column``, VERDICT_COLUMNS), so Resolve can list them. What
    it still does is keep the other fields as the source wrote them, where the
    CLI normalizes. It stays because every document imported so far was stored
    that way: dropping it would make the next re-import of each one write
    change records for text nobody changed. Only that step is switched off;
    the rest of RM's cleaning (stripping, _x000D_) still runs. Restored on the
    way out.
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

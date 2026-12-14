"""Normalize configured sources, then run the tracer on the normalized outputs."""

from __future__ import annotations

import configparser
import logging
import os
from pathlib import Path
from typing import Optional, Tuple

from requirements_processor import normalize_source
from utils.tracer.config import SourceEntry, TracerConfig, load_config
from requirements_tracer import run_trace
from utils import FileCache

log = logging.getLogger(__name__)


def run_normalize_and_trace(
    cfg_path: str | Path,
    normalized_dir: Optional[str | Path] = None,
    output_dir: Optional[str | Path] = None,
    debug: Optional[bool] = None,
    no_filter: bool = False,
) -> Tuple[TracerConfig, Path, int]:
    """Run the management pipeline first, then trace the normalized outputs.

    Returns the generated config, its path and run_trace's status (0 = success).
    """
    cfg_path = Path(cfg_path).resolve()
    config = load_config(str(cfg_path))

    trace_output_dir = Path(output_dir or config.output_dir).resolve()
    normalized_output_dir = Path(
        normalized_dir or trace_output_dir / "normalized_for_trace"
    ).resolve()
    normalized_output_dir.mkdir(parents=True, exist_ok=True)

    cache = FileCache()
    generated_config = _build_generated_config(
        config=config,
        normalized_dir=normalized_output_dir,
        trace_output_dir=trace_output_dir,
        cache=cache,
        debug=debug,
    )

    generated_config_path = normalized_output_dir / "trace_pipeline.generated.cfg"
    write_generated_trace_config(generated_config_path, generated_config)

    log.info("Running tracer against normalized sources...")
    status = run_trace(
        generated_config,
        output_dir=str(trace_output_dir),
        debug=generated_config.debug,
        no_filter=no_filter,
    )
    return generated_config, generated_config_path, status


def _build_generated_config(
    config: TracerConfig,
    normalized_dir: Path,
    trace_output_dir: Path,
    cache: FileCache,
    debug: Optional[bool] = None,
) -> TracerConfig:
    """Normalize all configured inputs (requirements_processor.normalize_source,
    one file per label) and build a trace config for the outputs."""

    def normalize_entry(entry: SourceEntry) -> SourceEntry:
        log.info(
            "Normalizing source '%s' from %s%s",
            entry.label,
            entry.filepath,
            f" [sheet: {entry.sheet}]" if entry.sheet else "",
        )
        output_path = normalize_source(entry, normalized_dir, cache)
        if output_path is None:
            raise ValueError(f"Failed to normalize source '{entry.label}'")

        return SourceEntry(
            label=entry.label,
            filepath=str(output_path.resolve()),
            sheet=None,
            id_template=None,  # already baked into the normalized file
        )

    generated_sources = [normalize_entry(source) for source in config.sources]
    generated_extra_links = [normalize_entry(source) for source in config.extra_links]

    return TracerConfig(
        output_dir=str(trace_output_dir),
        sources=generated_sources,
        hierarchy=list(config.hierarchy),
        extra_links=generated_extra_links,
        export_xlsx=config.export_xlsx,
        debug=config.debug if debug is None else debug,
        # the fill writes back the original source file, not its normalized copy
        reference_fill=config.reference_fill,
    )


def write_generated_trace_config(output_path: Path, config: TracerConfig) -> None:
    """Persist the generated config so the trace can be repeated on the normalized files.

    Paths are written relative to the generated file's own folder (load_config
    resolves them from there), never absolute, so the file can be committed
    without leaking the local directory layout.
    """
    def rel(path: str) -> str:
        return os.path.relpath(path, output_path.parent)

    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str

    parser["general"] = {
        "output_dir": rel(config.output_dir),
        "debug": str(config.debug).lower(),
    }
    parser["sources"] = {
        entry.label: rel(entry.filepath) for entry in config.sources
    }
    parser["hierarchy"] = {
        "order": ", ".join(config.hierarchy)
    }
    if config.extra_links:
        parser["extra_links"] = {
            entry.label: rel(entry.filepath) for entry in config.extra_links
        }
    parser["export"] = {
        "ancestry_xlsx": config.export_xlsx
    }
    # ponytail: [reference_fill] is not written here; this file reproduces the
    # trace, the fill runs from the original cfg. Add a file key if a rerun needs it.

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file_handle:
        parser.write(file_handle)


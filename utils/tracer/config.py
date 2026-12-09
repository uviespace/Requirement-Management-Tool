import configparser
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

log = logging.getLogger(__name__)


@dataclass
class SourceEntry:
    """A single data source: label + filepath + optional sheet name."""
    label: str
    filepath: str
    sheet: Optional[str] = None
    id_template: Optional[str] = None


@dataclass
class ReferenceFill:
    """[reference_fill]: write the file of source ``source`` back into the
    output directory as ``output``, its ``column`` refreshed from the trace
    (utils/tracer/reference_fill.py)."""
    source: SourceEntry
    column: str
    output: str


@dataclass
class TracerConfig:
    """All settings parsed from a .cfg file.

    load_config resolves output_dir and source paths against the cfg file's
    own folder, so they do not depend on the working directory.
    """
    output_dir: str = "output"
    sources: List[SourceEntry] = field(default_factory=list)
    hierarchy: List[str] = field(default_factory=list)
    extra_links: List[SourceEntry] = field(default_factory=list)
    export_xlsx: str = "ancestry_trace.xlsx"
    debug: bool = False
    reference_fill: Optional[ReferenceFill] = None


def load_config(cfg_path: str) -> TracerConfig:
    """Parse a .cfg file and return a TracerConfig."""
    cfg_path = Path(cfg_path).resolve()
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config file not found: {cfg_path}")

    # No interpolation: '%' is literal (a path may contain '%20')
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # preserve key case
    try:
        parser.read(cfg_path)
    except configparser.Error as exc:  # one line: the messages span several
        raise ValueError(f"{cfg_path.name} is not a valid config file: {' '.join(str(exc).split())}") from exc

    config = TracerConfig()
    base_dir = cfg_path.parent

    # [general]
    if parser.has_section("general"):
        config.output_dir = parser.get("general", "output_dir", fallback="output")
        config.debug = parser.getboolean("general", "debug", fallback=False)
    config.output_dir = str((base_dir / config.output_dir).resolve())

    # [sources]
    if parser.has_section("sources"):
        for label, value in parser.items("sources"):
            se = _parse_source_entry(label, value, base_dir)
            config.sources.append(se)
            log.info("Source: %s -> %s (sheet: %s)", se.label, se.filepath, se.sheet)

    # [hierarchy]
    if parser.has_section("hierarchy"):
        order_str = parser.get("hierarchy", "order", fallback="")
        config.hierarchy = [s.strip() for s in order_str.split(",") if s.strip()]

    # [extra_links]
    if parser.has_section("extra_links"):
        for label, value in parser.items("extra_links"):
            se = _parse_source_entry(label, value, base_dir)
            config.extra_links.append(se)
            log.info("Extra link: %s -> %s (sheet: %s)", se.label, se.filepath, se.sheet)

    # [transforms] — label → RequirementID synthesis template, e.g. R-{Cat}-{N}/{Type}
    transforms: Dict[str, str] = {}
    if parser.has_section("transforms"):
        for label, template in parser.items("transforms"):
            transforms[label] = template
    for se in config.sources + config.extra_links:
        if se.label in transforms:
            se.id_template = transforms[se.label]
            log.info("Transform for '%s': %s", se.label, se.id_template)

    # [export]
    if parser.has_section("export"):
        config.export_xlsx = parser.get("export", "ancestry_xlsx", fallback="ancestry_trace.xlsx")

    # [reference_fill]
    if parser.has_section("reference_fill"):
        fill = parser["reference_fill"]
        label = fill.get("source", "").strip()
        entry = next((s for s in config.sources + config.extra_links if s.label == label), None)
        if entry is None:
            raise ValueError(f"[reference_fill] source '{label}' is not a label of [sources] or [extra_links]")
        if not fill.get("column", "").strip():
            raise ValueError("[reference_fill] needs the column to refresh: column = <header>")
        path = Path(entry.filepath)
        config.reference_fill = ReferenceFill(
            source=entry,
            column=fill["column"].strip(),
            output=fill.get("output", f"{path.stem}_refreshed{path.suffix}").strip(),
        )

    _validate_config(config)
    return config


def _parse_source_entry(label: str, value: str, base_dir: Path) -> SourceEntry:
    """Parse 'filepath [:: sheet_name]' into a SourceEntry."""
    parts = value.split("::")
    filepath = parts[0].strip()
    sheet = parts[1].strip() if len(parts) > 1 else None
    if not Path(filepath).is_absolute():
        filepath = str((base_dir / filepath).resolve())
    return SourceEntry(label=label, filepath=filepath, sheet=sheet)


def _validate_config(config: TracerConfig) -> None:
    """Check config consistency (does not check file existence)."""
    source_labels = {s.label for s in config.sources}
    for label in config.hierarchy:
        if label not in source_labels:
            raise ValueError(
                f"Hierarchy label '{label}' not found in [sources]. "
                f"Available: {source_labels}"
            )
    if not config.sources:
        raise ValueError("No [sources] defined in config file.")
    if not config.hierarchy:
        raise ValueError("No [hierarchy] order defined in config file.")
    for entry in config.sources:
        if entry.label not in config.hierarchy:
            log.warning("[sources] label '%s' is missing from [hierarchy] order: its requirements are "
                        "not traced, and appear only as Level -1 (External) ancestors", entry.label)
    # Per-source files (normalized, compliance) are named after the label slug
    seen: Dict[str, str] = {}
    for entry in config.sources + config.extra_links:
        stem = slugify_label(entry.label)
        if stem in seen:
            raise ValueError(
                f"Labels '{seen[stem]}' and '{entry.label}' both give the file "
                f"name '{stem}'; use labels that differ in letters or digits."
            )
        seen[stem] = entry.label


def slugify_label(label: str) -> str:
    """Convert a config label into a filesystem-safe stem."""
    slug = re.sub(r"[^A-Za-z0-9]+", "_", label.strip()).strip("_")
    return slug.lower() or "source"

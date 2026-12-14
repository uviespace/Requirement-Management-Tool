#!/usr/bin/env python3
"""The RM command line, one entry point for every job:

  python requirements_cli.py manage   ...   normalize requirement documents (Excel, CSV, PDF)
  python requirements_cli.py trace    ...   trace the sources a .cfg lists
  python requirements_cli.py pipeline ...   normalize a .cfg's sources, then trace them
  python requirements_cli.py matrix   ...   split an annotated trace into per-source compliance matrices

Every command takes --help.
"""

import argparse
import logging
import sys

import compliance_matrix
import requirements_processor
import requirements_tracer
from utils.tracer.pipeline import run_normalize_and_trace


def pipeline(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="requirements_cli.py pipeline",
        description="Normalize configured sources, then run the tracer on them.",
    )
    parser.add_argument(
        "-c",
        "--config",
        required=True,
        help="Path to the tracer configuration file describing the source hierarchy.",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        help="Override the trace output directory from the config.",
    )
    parser.add_argument(
        "--normalized-dir",
        help="Directory for the intermediate normalized files.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        default=None,
        help="Force tracer debug file output.",
    )
    parser.add_argument(
        "--no-filter",
        action="store_true",
        help="Skip redundant-ancestry filtering during trace export.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable INFO/DEBUG logging for the pipeline.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)-8s %(message)s",
        stream=sys.stdout,
    )
    try:
        _, generated_config_path, status = run_normalize_and_trace(
            cfg_path=args.config,
            normalized_dir=args.normalized_dir,
            output_dir=args.output_dir,
            debug=args.debug,
            no_filter=args.no_filter,
        )
    except (FileNotFoundError, ValueError) as exc:  # a config error, a source that did not normalize
        logging.getLogger(__name__).error("%s", exc)
        return 1
    print(f"Generated pipeline config: {generated_config_path}")
    return status


COMMANDS = {
    "manage": requirements_processor.main,
    "trace": requirements_tracer.main,
    "pipeline": pipeline,
    "matrix": compliance_matrix.main,
}


def main(argv=None) -> int:
    # The command's own parser reads everything after the command name, options
    # included (argparse.REMAINDER would refuse a leading "-c").
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] not in COMMANDS:
        status = 0 if not argv or argv[0] in ("-h", "--help") else 2
        if status:
            print(f"Unknown command '{argv[0]}'. Choose one of: {', '.join(COMMANDS)}.", file=sys.stderr)
        print(__doc__)
        return status
    return COMMANDS[argv[0]](argv[1:]) or 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:  # Ctrl+C or end of input at a prompt
        print("\nOperation cancelled by user.")
        sys.exit(130)

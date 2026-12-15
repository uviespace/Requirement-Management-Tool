"""
I/O helper utilities for interactive prompts and file operations.
"""

import re
from pathlib import Path

import pandas as pd

EXCEL_EXTS = (".xlsx", ".xls", ".xlsm")


def sniff_delimiter(filepath) -> str:
    """Detect the column delimiter of a CSV/TSV file from its header line.

    Files written by this project use ';', but external exports may use ',' or
    tabs, so the delimiter is read from the file rather than guessed from its name.
    """
    with open(filepath, "r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        header = fh.readline()
    counts = {d: header.count(d) for d in (";", "\t", ",")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def csvsimple_rows(text: str, sep: str = ";", raw: bool = False) -> list:
    """The rows of a LaTeX csvsimple file (``.csv_SEMICOLON``).

    A field holding the separator is wrapped in braces; double quotes are
    ordinary text. Read the RFC 4180 way, the braces stay in the values and a
    row with a separator inside braces has too many fields. ``raw`` keeps a
    field's grouping braces (the field as written, for writing a file back).
    """
    rows = []
    for line in text.splitlines():
        if line == "":
            continue
        fields, chars, depth, grouped = [], [], 0, False
        for char in line:
            if char == "{":
                depth += 1
                if depth == 1 and not chars and not raw:
                    grouped = True  # opening brace of a grouped field: not content
                    continue
            elif char == "}":
                depth -= 1
                if depth == 0 and grouped:
                    continue  # its closing brace
            elif char == sep and depth == 0:
                fields.append("".join(chars))
                chars, grouped = [], False
                continue
            chars.append(char)
        fields.append("".join(chars))
        rows.append(fields)
    return rows


def _read_csvsimple(path, nrows=None, header_row=1) -> pd.DataFrame:
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    text = "".join(text.splitlines(keepends=True)[header_row - 1:])  # the lines above the header are no table
    if nrows == 0:  # the header only: its first non-empty line
        text = next((line for line in text.splitlines() if line), "")
    rows = csvsimple_rows(text)
    if not rows:
        raise ValueError(f"{Path(path).name} is empty")
    header, body = rows[0], rows[1:]
    for line_no, row in enumerate(body, start=header_row + 1):
        if len(row) > len(header):
            # A separator outside any brace group: guessing would shift every column after it.
            raise ValueError(
                f"{Path(path).name} line {line_no}: {len(row)} fields, header has {len(header)}"
                " — a ';' outside braces?"
            )
        row.extend([""] * (len(header) - len(row)))
    return pd.DataFrame(body, columns=header, dtype=str)


# XML, and so xlsx, cannot hold these control characters. OOXML writes one as
# _xHHHH_ (Excel decodes that on open); write_xlsx and read_table do the same,
# so a value kept as written survives an xlsx file. Other _xHHHH_ text, such
# as Excel's _x000D_, is left as it was.
_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_XML_ILLEGAL_ESCAPED = re.compile(r"_x00(0[0-8BCEFbcef]|1[0-9A-Fa-f])_")


def escape_cell(value):
    if not isinstance(value, str):
        return value
    return _XML_ILLEGAL.sub(lambda m: f"_x{ord(m.group()):04X}_", value)


def _unescape_cell(value):
    if not isinstance(value, str) or "_x" not in value:
        return value
    return _XML_ILLEGAL_ESCAPED.sub(lambda m: chr(int(m.group(1), 16)), value)


def write_xlsx(df: pd.DataFrame, path, **kwargs) -> None:
    """``df.to_excel`` that writes the control characters xlsx cannot hold as _xHHHH_."""
    df.apply(lambda column: column.map(escape_cell)).to_excel(path, **kwargs)


def read_table(path, sheet_name=None, nrows=None, header_row=1) -> pd.DataFrame:
    """Read a CSV/TSV file or one Excel sheet with every cell as text.

    Only truly empty cells become "": "1001" stays "1001" (not 1001.0), and
    "N/A", "NA", "None", "null" stay as written instead of turning into blanks.
    Excel reads ``sheet_name`` (default: the first sheet), decoding the control
    characters ``write_xlsx`` escapes. CSV delimiters are
    sniffed; the encoding is UTF-8 (with or without BOM), else cp1252. A
    ``.csv_SEMICOLON`` file is read as csvsimple (see ``csvsimple_rows``).
    ``nrows=0`` reads the header only. ``header_row`` is the row holding the
    column names, counted from 1 as Excel numbers rows and an editor numbers
    lines: the rows above it (a title block) are not read.
    """
    if not isinstance(header_row, int) or header_row < 1:
        raise ValueError(f"The header row is counted from 1, not {header_row!r}")
    suffix = Path(path).suffix.lower()
    if suffix in EXCEL_EXTS:
        df = pd.read_excel(path, sheet_name=sheet_name or 0, dtype=str, keep_default_na=False, nrows=nrows,
                           skiprows=header_row - 1)
        return df.apply(lambda column: column.map(_unescape_cell))
    if suffix == ".csv_semicolon":
        return _read_csvsimple(path, nrows, header_row)
    kwargs = dict(sep=sniff_delimiter(path), dtype=str, keep_default_na=False, nrows=nrows, skiprows=header_row - 1)
    try:
        return pd.read_csv(path, encoding="utf-8-sig", **kwargs)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="cp1252", **kwargs)


def debug_input(prompt):
    """The one interactive prompt (the GUI replaces it, rm_bridge.non_interactive).

    Raises:
        KeyboardInterrupt: on Ctrl+C or end of input (EOF). A prompt nobody
            answered aborts the run; it is never returned as a choice that a
            caller could act on or cache.
    """
    try:
        return input(prompt)
    except EOFError:
        raise KeyboardInterrupt from None


def detect_file_type(file_path):
    """
    Detect the type of requirements file based on extension.
    
    Args:
        file_path: Path to file (str or Path object)
        
    Returns:
        String: 'excel', 'csv', 'pdf', or 'unknown'
    """
    path = Path(file_path)
    ext = path.suffix.lower()
    
    if ext in ['.xlsx', '.xls', '.xlsm']:
        return 'excel'
    elif ext in ('.csv', '.csv_semicolon'):
        return 'csv'
    elif ext == '.pdf':
        return 'pdf'
    else:
        return 'unknown'


def get_output_path(input_path, output_dir='output', suffix='_normalized'):
    """
    Generate appropriate output path for processed file.
    
    Args:
        input_path: Input file path
        output_dir: Output directory (default: 'output')
        suffix: Suffix to add to filename (default: '_normalized')
        
    Returns:
        Path object for output file
    """
    output_directory = Path(output_dir)
    output_directory.mkdir(parents=True, exist_ok=True)
    return output_directory / f"{Path(input_path).stem}{suffix}.csv"

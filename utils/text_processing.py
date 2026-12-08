"""
Text processing utilities for requirements normalization.
Handles Unicode normalization, cell cleaning, and text formatting.
"""

import unicodedata
import re


# CR/CRLF and the other control characters that act as line breaks
_LINE_BREAKS = re.compile(r"\r\n?|[\x0b\x0c\x85]")
# Control characters (Unicode Cc) other than tab and line feed
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f-\x9f]")
# Unicode space separators (Zs) other than the plain space
_SPACES = re.compile(r"[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]")


def normalize_unicode_text(text):
    """
    Normalize Unicode text without losing characters.

    NFC-composes the text (so "e" + combining accent and "é" compare equal),
    turns line breaks into "\\n" and Unicode spaces into plain spaces, and drops
    the remaining control characters. Everything printable is kept: µ, °, Ω,
    ß, ≈, ≤, "10⁻⁶" come out as they went in.

    Args:
        text: Input text

    Returns:
        Normalized text
    """
    if not isinstance(text, str):
        return str(text)
    text = _LINE_BREAKS.sub("\n", unicodedata.normalize("NFC", text))
    return _CONTROL.sub("", _SPACES.sub(" ", text))


# One-token verdicts (C, PC, Y). Edge whitespace is trimmed like anywhere else
# ("C\n" is C), but a line break or control character inside one is a damaged
# source cell: kept as written and reported (tracer loader WARNING, GUI
# Resolve), never repaired silently.
VERDICT_COLUMNS = ("Compliance", "Applicability")


def clean_cell_value(value, keep_controls=False):
    """
    Clean a single cell value for consistent processing.
    
    Converts to string, strips whitespace, normalizes Unicode.
    Optional: remove quotes and convert line breaks.
    
    Args:
        value: Cell value from DataFrame
        keep_controls: trim the edges only and keep every other character
            as written (for VERDICT_COLUMNS)
        
    Returns:
        Cleaned string value
    """
    if value is None or (isinstance(value, float) and value != value):  # NaN check
        return ""
    
    # Strip whitespace, normalize Unicode characters
    text = str(value).strip()
    if not keep_controls:
        text = normalize_unicode_text(text)

    # Replace _x000D_ with actual line breaks
    text = text.replace('_x000D_', '')
    
    return text


def clean_column(values, column):
    """clean_cell_value over one column's values; VERDICT_COLUMNS keep theirs as written."""
    return values.apply(clean_cell_value, keep_controls=column in VERDICT_COLUMNS)


def normalize_whitespace(text):
    """
    Normalize whitespace in text (collapse multiple spaces, trim).
    
    Args:
        text: Input text
        
    Returns:
        Text with normalized whitespace
    """
    return re.sub(r'\s+', ' ', text.strip())


def truncate_keyword(text, keyword_map):
    """
    Handle truncated keywords by checking for partial matches.
    
    Used in PDF parsing where keywords may be split across lines.
    Example: "Compliance Comment :" might appear as "ompliance Comment :"
    
    Args:
        text: Line of text to check
        keyword_map: Dictionary of keywords to field names
        
    Returns:
        Tuple of (matched_keyword, field_name) or (None, None)
    """
    for keyword, field in keyword_map.items():
        if keyword in text:
            return keyword, field
    return None, None

def reformat_itemize_in_text(text: str) -> str:
    """Find and reformat all \\begin{itemize}...\\end{itemize} blocks in a text string."""
    blocks = _extract_itemize_blocks(text)
    for block in blocks:
        text = text.replace(block, _reformat_itemize_block(block) + "\n")
    return text

def _extract_itemize_blocks(text: str) -> list[str]:
    """Extract all top-level \\begin{itemize}...\\end{itemize} blocks, handling nesting."""
    results = []
    depth = 0
    start = -1

    for m in re.finditer(r'\\(begin|end){itemize}', text):
        if m.group(1) == 'begin':
            if depth == 0:
                start = m.start()
            depth += 1
        else:
            depth -= 1
            if depth == 0 and start != -1:
                results.append(text[start:m.end()])
                start = -1

    return results

def _reformat_itemize_block(block: str) -> str:
    """Reformat a single \\begin{itemize}...\\end{itemize} block with proper indentation."""
    
    block = block.replace('\\begin{itemize}', '\n\\begin{itemize}')
    block = block.replace('\\end{itemize}', '\n\\end{itemize}')
    block = block.replace('\\item', '\n\\item')

    depth = 0
    new_lines = []
    for line in block.splitlines():
        if line.startswith('\\begin{itemize}'):
            new_line = "  " * depth + line.strip()
            depth += 1
        elif line.startswith('\\end{itemize}'):
            depth -= 1
            new_line = "  " * depth + line.strip()
        else:
            new_line = "  " * depth + line.strip()
        
        new_lines.append(new_line)
            
        block = "\n".join(new_lines)
    return block

"""Functions that transform a value and touch nothing else.

These need no database, no app and no RM, so they run in microseconds and can
be exhaustive about edge cases. Everything that *can* be tested at this layer
should be: a failure here names one function, and there is nowhere else for the
bug to be hiding.
"""
import pytest

from rm_sprint.services.importer import (
    _mapping_collisions,
    _split_mapping,
    clean_short_value,
    has_origin_marker,
    has_special_chars,
    is_origin_marker,
    looks_like_id,
)
from rm_sprint.rm_bridge import rm
from rm_sprint.services.rules import is_not_applicable
from rm_sprint.services.tracing import aggregate_compliance


# ---------------------------------------------------------------- cleaning

@pytest.mark.parametrize(
    "raw, expected",
    [
        ("C", "C"),                    # already clean: must pass through untouched
        ("", ""),
        ("PC\nTBC", "PC TBC"),         # wrapped spreadsheet cell
        ("A\tB", "A B"),
        ("Y\r\nN", "Y N"),
        ("a  b", "a b"),               # runs collapse
        ("  Y  ", "Y"),                # surrounding whitespace goes
        ("N/A​X", "N/AX"),        # zero-width character is dropped, not spaced
        ("A\x07B", "AB"),              # control character likewise
    ],
)
def test_clean_short_value(raw, expected):
    """This function rewrites stored data on every import and every inline save,
    so its exact behaviour is a contract, not an implementation detail."""
    assert clean_short_value(raw) == expected


def test_cleaning_separates_rather_than_welds():
    """A line break means the cell held two things; deleting it would fuse them.

    Pinned deliberately: welding is precisely the corruption an <input> caused
    in the edit form ("R-ABC-0101\\nR-ABC-0102" -> one unresolvable key), and the
    cheapest way to reintroduce it here is a well-meaning "strip whitespace".
    """
    assert clean_short_value("PC\nTBC") != "PCTBC"


@pytest.mark.parametrize(
    "value, special",
    [("C", False), ("", False), ("a b", False), ("PC\nTBC", True), ("Y\t", True),
     ("C\x07", True), ("N/A\u200bX", True)],
)
def test_has_special_chars_is_the_cli_rule(value, special):
    """The Resolve list is derived from this predicate, and the CLI warns by the
    same one (utils/tracer/loader.has_special_chars): line breaks, tabs, control
    and zero-width characters. Edge whitespace is trimmed at import, silently."""
    assert has_special_chars(value) is special


# ------------------------------------------------------- applicability rule

@pytest.mark.parametrize("value", ["N", "n", " N ", "N\n", "\tN"])
def test_not_applicable_accepts_the_single_token(value):
    assert is_not_applicable(value) is True


@pytest.mark.parametrize("value", ["Y", "", "-", "No", "N/A", "NN"])
def test_not_applicable_rejects_everything_else(value):
    assert is_not_applicable(value) is False


def test_doubled_cell_is_not_treated_as_N():
    """"N N" comes from a source cell holding "N\\nN". It probably means N, but
    the rule refuses to guess and leaves it for a human — pinned because
    "helpfully" matching it would silently rewrite Compliance on rows nobody
    reviewed."""
    assert is_not_applicable("N N") is False


# ------------------------------------------------------------ ID parsing

@pytest.mark.parametrize(
    "cell, keys",
    [
        ("A-1 B-2\nC-3", ["A-1", "B-2", "C-3"]),
        ("R-1,R-2", ["R-1,R-2"]),           # only whitespace separates RequirementIDs
        ("ABC-A IRD 2001", ["IRD-2001"]),   # a prefixed reference is one ID
        ("-", []),                          # table artifacts are not IDs
        ("A-1 --- B-2", ["A-1", "B-2"]),
    ],
)
def test_requirement_id_cells_split_as_the_cli_splits_them(cell, keys):
    """The importer keys requirements by the core's requirement_ids, so a cell
    gives the same requirements in the GUI as in the CLI trace (it used to split
    on , and ; too: "ABC-A IRD 2001" made three GUI keys, one CLI key)."""
    assert rm().requirement_ids(cell) == keys


@pytest.mark.parametrize(
    "token, is_id",
    [
        ("R-ABC-0001", True),
        ("R_XYZ_0100", True),
        ("TBD", False),          # placeholder, not a reference
        ("R-ABC-", False),       # truncated id
        ("Figure", False),       # review commentary
        ("1001", True),          # a digit and ID characters make an ID (4b)
        ("L1-SYS-001", True),
        ("R-XYZ-1.0/A", True),
        ("(see", False),         # other characters: prose
    ],
)
def test_looks_like_id(token, is_id):
    """What is not an identifier never becomes a trace edge — it is recovered
    on the Resolve view instead. Getting this wrong either invents links or
    hides real ones."""
    assert looks_like_id(token) is is_id


def test_origin_marker_is_recognised_case_insensitively():
    """"Created" states that a requirement starts in its own document. It is not
    a missing parent, and must never be reported as one."""
    assert is_origin_marker("Created") and is_origin_marker("created")
    assert has_origin_marker("Created") is True
    assert has_origin_marker("R-ABC-1") is False


# ------------------------------------------------------------ aggregation

def test_compliance_aggregates_worst_case():
    """NC beats PC beats C: a parent is only as compliant as its worst child."""
    assert aggregate_compliance(["C", "NC", "C"]) == "NC"
    assert aggregate_compliance(["C", "PC"]) == "PC"
    assert aggregate_compliance(["C", "C"]) == "C"
    assert aggregate_compliance(["", None]) == ""


def test_unknown_vocabulary_is_concatenated_not_coerced():
    """A project writing Y/-/??? instead of C/PC/NC is not making a mistake.
    Pinned because "cleaning up" these values would silently rewrite the
    compliance position of a whole document."""
    assert aggregate_compliance(["Y", "-"]) == "-/Y"


# ------------------------------------------------------- column mapping

@pytest.fixture
def aliases(monkeypatch):
    """The core's live alias table, to break one entry for a test (restored after)."""
    rm()
    import utils.constants

    return lambda column, target: monkeypatch.setitem(utils.constants.COLUMN_MAPPING, column, target)


def test_exact_column_name_beats_a_wrong_alias(aliases):
    """The subsystem data loss in one assertion.

    RM's alias table sent "applicability" to SubSysApplicability, so a file with
    both columns lost one: the Y/N landed in the subsystem field and the
    subsystem abbreviations were dropped. An exact name match now wins (the
    core's auto_target, the rule the CLI uses too).
    """
    aliases("applicability", "SubSysApplicability")
    assert rm().auto_target("applicability") == "Applicability"
    assert rm().auto_target("subsysapplicability") == "SubSysApplicability"


def test_aliases_still_apply_to_columns_named_differently(aliases):
    """The exact-match rule must not disable the alias table it sits in front
    of — most real files name their columns nothing like the schema."""
    aliases("comment", "Notes")
    assert rm().auto_target("comment") == "Notes"
    assert rm().auto_target("something else") == ""


def test_pdf_headers_map_through_the_aliases_whatever_their_case():
    """A PDF table keeps its header case ("ID", "Parent", "Text"); an xlsx or CSV
    header arrives lower-cased. Both map the same way."""
    assert _split_mapping(rm(), ["ID", "Parent", "Text", "Verification"])["auto_mapping"] == {
        "ID": "RequirementID", "Parent": "ParentID", "Text": "Definition", "Verification": "Verification",
    }


def test_collisions_are_reported():
    """Two source columns aiming at one target: only one survives the import.
    Detecting it is the difference between a warning and silent data loss."""
    assert _mapping_collisions({"a": "Notes", "b": "Notes", "c": "Title"}) == [
        ("Notes", ["a", "b"])
    ]


def test_no_collision_when_targets_differ():
    assert _mapping_collisions({"a": "Notes", "b": "Title", "c": "skip", "d": "skip"}) == []

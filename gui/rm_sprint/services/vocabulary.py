"""Rolled-up Applicability/Compliance and the vocabulary exports print them in.

Two separate things live here because every output needs both, in this order:

1. **Rollup** — a *suggestion* for a requirement's Applicability/Compliance
   once the requirements implementing it are taken into account: the tables show
   it as the grey ↑ value, and nothing writes it — the user types the value they
   accept. Taken over a requirement's implementers — its live descendants in the
   most derived document level, the software on a real project
   (tracing.compute_traced_values):

       all C                            -> C
       only NC                          -> NC
       no C, NC with PC or unassessed   -> NC?    (most likely NC: review it)
       C mixed with PC / NC             -> PC     (mixed evidence is partial, not worst-case)
       no C, only PC                    -> PC
       only not-applicable              -> -
       anything else unassessed         -> TBD    (a blank is nobody's judgement, never NC)

   Applicability: applies if any implementer applies; does not apply if every one says
   so; otherwise TBD. A requirement that does not apply has Compliance "-".

2. **Output vocabulary** — the tokens an export writes. Stored values are left as
   the sources wrote them (A or Y, N, NA or -); a project picks Y/N or A/NA for
   its outputs and may override any single token on top of that.
"""
import json
from dataclasses import dataclass, field

from .importer import clean_short_value
from .rules import NOT_APPLICABLE_COMPLIANCE

UNASSESSED = "TBD"
# No implementer complies and one does not: most likely NC, but the others
# (PC, or not assessed yet) leave room, so the suggestion asks for a review.
REVIEW_NC = "NC?"
APPLIES, DOES_NOT_APPLY = "Y", "N"

_APPLIES_TOKENS = {"Y", "A", "YES"}
_NOT_APPLIES_TOKENS = {"N", "NA", "NO", "N/A"}
_NA_COMPLIANCE_TOKENS = {"-", "NA", "N/A"}
_COMPLIANCE_TOKENS = {"C", "PC", "NC"}


def _token(value) -> str:
    return clean_short_value(value or "").upper()


def applicability_state(value) -> str:
    """Y, N, or "" when the value says neither (blank, "TBD", "N N", ...)."""
    token = _token(value)
    if token in _APPLIES_TOKENS:
        return APPLIES
    if token in _NOT_APPLIES_TOKENS:
        return DOES_NOT_APPLY
    return ""


def fold_applicability(values) -> str:
    states = [applicability_state(v) for v in values]
    if APPLIES in states:
        return APPLIES
    if not states or "" in states:
        return UNASSESSED
    return DOES_NOT_APPLY


def fold_compliance(values) -> str:
    """Anything outside C/PC/NC/not-applicable — blank, "TBD", a project's own
    "Y" — is unassessed: it states no judgement this rule can combine, and
    reading it as NC would invent one. An NC without any C is the exception:
    whatever the unassessed ones turn out to be, the result cannot be C, so it
    is suggested as REVIEW_NC rather than hidden behind TBD."""
    seen = set()
    for value in values:
        token = _token(value)
        if token in _NA_COMPLIANCE_TOKENS:
            seen.add(NOT_APPLICABLE_COMPLIANCE)
        elif token in _COMPLIANCE_TOKENS:
            seen.add(token)
        else:
            seen.add(UNASSESSED)
    seen.discard(NOT_APPLICABLE_COMPLIANCE)
    if not seen:
        return NOT_APPLICABLE_COMPLIANCE
    if seen == {"NC"}:
        return "NC"
    if "NC" in seen and "C" not in seen:
        return REVIEW_NC
    if UNASSESSED in seen:
        return UNASSESSED
    if seen == {"C"}:
        return "C"
    return "PC"


def rollup(requirements) -> tuple[str, str]:
    """(Applicability, Compliance) rolled up from these requirements' own values."""
    requirements = list(requirements)
    applicability = fold_applicability(r.applicability for r in requirements)
    if applicability == DOES_NOT_APPLY:
        return applicability, NOT_APPLICABLE_COMPLIANCE
    if applicability == UNASSESSED:
        return applicability, UNASSESSED
    return applicability, fold_compliance(r.compliance for r in requirements)


# ── output vocabulary ────────────────────────────────────────────────────────

# Each preset is just a pre-filled replacement table; a project's own entries
# are applied on top. "stored" writes values exactly as held.
PRESETS = {
    "stored": {"label": "As stored", "applicability": {}, "compliance": {}},
    "yn": {
        "label": "Y / N",
        "applicability": {"A": "Y", "NA": "N"},
        "compliance": {"NA": "-"},
    },
    "ana": {
        "label": "A / NA",
        "applicability": {"Y": "A", "N": "NA"},
        "compliance": {"-": "NA"},
    },
}
DEFAULT_PRESET = "stored"
FIELDS = ("applicability", "compliance")


def _normalize_table(table: dict) -> dict:
    """Keys matched case-insensitively on the cleaned value; "" is a valid key
    (a blank cell can be given a replacement, e.g. "TBD")."""
    return {clean_short_value(str(k)).upper(): str(v) for k, v in (table or {}).items()}


@dataclass
class OutputVocabulary:
    preset: str = DEFAULT_PRESET
    custom: dict = field(default_factory=lambda: {f: {} for f in FIELDS})

    @classmethod
    def from_json(cls, raw: str) -> "OutputVocabulary":
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {}
        preset = data.get("preset") if data.get("preset") in PRESETS else DEFAULT_PRESET
        return cls(preset=preset, custom={f: dict(data.get(f) or {}) for f in FIELDS})

    def to_json(self) -> str:
        return json.dumps({"preset": self.preset, **self.custom}, sort_keys=True)

    def table(self, field_name: str) -> dict:
        table = _normalize_table(PRESETS[self.preset][field_name])
        table.update(_normalize_table(self.custom.get(field_name)))
        return table

    def apply(self, field_name: str, value) -> str:
        value = value or ""
        return self.table(field_name).get(clean_short_value(value).upper(), value)


def parse_replacements(text: str) -> dict:
    """One ``value = replacement`` per line, as typed on the settings form.

    Split on the first "=", so a replacement may itself contain one. A line
    starting with "=" gives the blank cell a replacement. Lines without "="
    are ignored rather than guessed at.
    """
    table = {}
    for line in (text or "").splitlines():
        if "=" not in line:
            continue
        value, replacement = line.split("=", 1)
        table[value.strip()] = replacement.strip()
    return table


def format_replacements(table: dict) -> str:
    return "\n".join(f"{value} = {replacement}" for value, replacement in (table or {}).items())


@dataclass
class OutputValues:
    """Applicability/Compliance as one project's exports should write them: the
    entered values in its vocabulary. A rolled-up value is a suggestion and is
    never exported in place of what the user entered."""

    vocabulary: OutputVocabulary

    @classmethod
    def for_project(cls, db, project) -> "OutputValues":
        return cls(vocabulary=OutputVocabulary.from_json(project.output_vocabulary))

    def pair(self, requirement) -> tuple[str, str]:
        return (
            self.vocabulary.apply("applicability", requirement.applicability or ""),
            self.vocabulary.apply("compliance", requirement.compliance or ""),
        )


# Stored values, printed as stored — what every export did before the
# setting existed, and what a caller without a project gets.
AS_STORED = OutputValues(vocabulary=OutputVocabulary())

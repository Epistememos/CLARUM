"""The formal workflow model (intermediate representation).

This is the single source of truth. The readable rulebook, the Obsidian graph,
the PDF and the Python code are all generated from it. The LLM never writes
code: it only proposes changes to this model, which are validated before
being applied.
"""
from __future__ import annotations

import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_serializer, model_validator

ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

Certainty = Literal["confirmed", "stated", "inferred", "suggested"]
Origin = Literal["expert", "llm_inference", "best_practice", "test_round"]
DataType = Literal["string", "integer", "decimal", "boolean", "date", "enum"]
Kind = Literal["input", "term", "derived", "decision", "judgment", "outcome", "meta"]

# Outcomes every compiled workflow can return on top of the expert's outcomes.
SYSTEM_OUTCOMES = {
    "INVALID_INPUT": "A required input is missing or has the wrong type/value.",
    "ESCALATE": "No rule applies, rules conflict, data is missing or a judgment is needed. "
    "The workflow never guesses: a human must decide.",
}

CERTAINTY_HELP = {
    "confirmed": "The expert explicitly confirmed it.",
    "stated": "The expert said it (verbatim quote recorded) but has not re-confirmed it.",
    "inferred": "Clarum inferred it. Must be confirmed by the expert.",
    "suggested": "Best practice proposed by Clarum. Not part of the workflow until accepted.",
}


class Source(BaseModel):
    origin: Origin = "llm_inference"
    turn: int | None = None
    quote: str = ""  # verbatim expert words, or the rationale for an inference
    url: str = ""  # for best practices found on the web
    expert: str = ""  # which expert said or confirmed it; set by code, never taken from the model

    @field_validator("quote", "url", mode="before")
    @classmethod
    def _empty(cls, v):  # models often send null for "no value": treat it as empty, not as an error
        return "" if v is None else v

    @model_serializer(mode="wrap")
    def _without_empty_expert(self, handler):  # with one expert there is nothing to tell apart
        out = handler(self)
        if not out.get("expert"):
            out.pop("expert", None)
        return out


class Element(BaseModel):
    id: str
    description: str = ""
    certainty: Certainty = "inferred"
    source: Source = Field(default_factory=Source)
    derived_from: list[str] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _check_id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"id '{v}' must be snake_case (a-z, 0-9, _), start with a letter")
        return v


class Lookup(BaseModel):
    """Where an input comes from when it is not a column of the expert's data. What exists: catalog.py."""

    source: str  # taf, forecast
    fact: str  # which of its facts
    fixed: dict[str, str] = Field(default_factory=dict)  # setting -> the same value for every case
    given: dict[str, str] = Field(default_factory=dict)  # setting -> the input that holds it

    @field_validator("fixed", mode="before")
    @classmethod
    def _as_text(cls, v):  # models send 45.5 as well as "45.5"
        return {k: str(x) for k, x in v.items()} if isinstance(v, dict) else v


class InputField(Element):
    type: DataType
    required: bool = True
    allowed_values: list[str] = Field(default_factory=list)
    # enum values the expert confirmed need no rule of their own (they follow the same rules as the rest)
    follows_general_rules: list[str] = Field(default_factory=list)
    unit: str = ""
    example: str = ""
    lookup: Lookup | None = None  # None: a column of the expert's data

    @model_validator(mode="after")
    def _may_be_missing(self):  # a service can be down: the rules then escalate, the row itself is not invalid
        if self.lookup is not None:
            self.required = False
        return self


class Term(Element):
    """Glossary / data dictionary entry."""

    name: str
    definition: str
    maps_to: list[str] = Field(default_factory=list)


class Derived(Element):
    type: DataType
    expression: str


class Rule(Element):
    when: list[str] = Field(default_factory=list)  # ANDed expressions; [] = always
    output: str
    explanation: str = ""


class Decision(Element):
    question: str
    hit_policy: Literal["unique", "first", "collect"] = "unique"
    outputs: list[str]
    rules: list[Rule] = Field(default_factory=list)
    # hit policy "first": "rule_a>rule_b" means the expert said rule_a wins when both apply; "rule_a>*" over all
    precedence: list[str] = Field(default_factory=list)


class Judgment(Element):
    """A step that cannot be made fully deterministic.

    Decided at run time by a human or an LLM, always against explicit,
    measurable criteria and a closed list of outputs.
    """

    question: str
    criteria: list[str]
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str]


class MessageTemplate(BaseModel):
    """What to send when this result is reached. {placeholders}: see messages.py."""

    to: str = ""  # who receives it: a role ("the employee") or a placeholder for a column holding an address
    subject: str = ""
    body: str = ""


class ReportTemplate(BaseModel):
    """A report the workflow produces, filled by code from the results. {placeholders}: see reports.py."""

    id: str
    title: str = ""
    scope: Literal["run", "case"] = "run"  # one report per run of a file or sheet, or one per case
    outcomes: list[str] = Field(default_factory=list)  # case reports only: for these results (empty: every case)
    audience: str = ""  # who reads it
    body: str = ""  # Markdown


class Outcome(Element):
    action: Literal["approve", "reject", "escalate", "flag", "request_info", "other"] = "other"
    meaning: str = ""
    message: MessageTemplate | None = None


class Meta(BaseModel):
    name: str = "Untitled workflow"
    purpose: str = ""
    final_decision: str | None = None


class TestCase(BaseModel):
    id: str
    name: str
    kind: str = "normal"
    record: dict = Field(default_factory=dict)
    judgment_values: dict = Field(default_factory=dict)
    expected_outcome: str
    covers: list[str] = Field(default_factory=list)
    note: str = ""


class Rejection(BaseModel):
    summary: str
    reason: str = ""
    turn: int | None = None


class Disagreement(BaseModel):
    """A change one expert asked for to something another expert settled: held until they decide."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    kind: str
    element: str  # the element the change replaces (a decision, when it is about one of its rules)
    contested: list[str] = Field(default_factory=list)  # what in it another expert settled
    by: str  # who asked for the change
    against: list[str] = Field(default_factory=list)  # who settled what it changes
    words: str = ""  # what they wrote
    before: dict = Field(default_factory=dict)
    after: dict | None = None  # None: it removes the element
    change: dict = Field(default_factory=dict)  # as proposed, applied if accepted
    turn: int = 0


class Workflow(BaseModel):
    version: int = 0
    meta: Meta = Field(default_factory=Meta)
    inputs: list[InputField] = Field(default_factory=list)
    terms: list[Term] = Field(default_factory=list)
    derived: list[Derived] = Field(default_factory=list)
    decisions: list[Decision] = Field(default_factory=list)
    judgments: list[Judgment] = Field(default_factory=list)
    outcomes: list[Outcome] = Field(default_factory=list)
    tests: list[TestCase] = Field(default_factory=list)
    rejected: list[Rejection] = Field(default_factory=list)
    reports: list[ReportTemplate] = Field(default_factory=list)  # saved by the expert only
    disagreements: list[Disagreement] = Field(default_factory=list)  # open ones only

    # ---- lookup helpers -------------------------------------------------
    def collection(self, kind: str) -> list:
        return {
            "input": self.inputs,
            "term": self.terms,
            "derived": self.derived,
            "decision": self.decisions,
            "judgment": self.judgments,
            "outcome": self.outcomes,
        }[kind]

    def elements(self) -> list[tuple[str, Element]]:
        out: list[tuple[str, Element]] = []
        for kind in ("input", "term", "derived", "decision", "judgment", "outcome"):
            out += [(kind, e) for e in self.collection(kind)]
        for d in self.decisions:
            out += [("rule", r) for r in d.rules]
        return out

    def find(self, element_id: str) -> tuple[str, Element] | None:
        for kind, e in self.elements():
            if e.id == element_id:
                return kind, e
        return None

    def value_names(self) -> set[str]:
        """Names usable inside expressions."""
        return {e.id for e in self.inputs + self.derived + self.decisions + self.judgments}

    def final_outcomes(self) -> list[str]:
        fd = self.meta.final_decision
        for d in self.decisions:
            if d.id == fd:
                return list(d.outputs)
        return []


MODEL_CLASSES: dict[str, type[Element]] = {
    "input": InputField,
    "term": Term,
    "derived": Derived,
    "decision": Decision,
    "judgment": Judgment,
    "outcome": Outcome,
}

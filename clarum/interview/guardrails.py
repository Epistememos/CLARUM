"""What a change to the rulebook may do, and the checks behind it. Applying the change is changes.py's work.

Who asks for a change decides what it may do: see the four authorities. A check either passes, lowers the certainty of
what is changed (it then blocks until the expert confirms it), or raises Refused with a reason the model can act on.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ..rulebook import expr as X
from ..rulebook.ir import Decision, Element, Meta, Origin, Rule, Workflow
from . import guard, numbers
from .session import Session, expert_corpus, latest_expert, who_said

SETTLED = ("stated", "confirmed")
LOCKED = {"input": "column", "outcome": "result"}  # kinds whose id is a name the expert's own systems use


class Refused(Exception):
    """The change is not made; the reason is for the model, or for the expert who asked."""


@dataclass(frozen=True)
class Authority:
    by: str = "expert"  # as the change log names it
    confirms: Origin | None = None  # what it changes is confirmed, with this origin; None: the certainty has to be earned
    quote: str = ""
    keeps_unchanged: bool = True  # what stays the same keeps its certainty and its source
    changes_rules: bool = True  # may change, drop or reorder rules the expert settled
    asks_others: bool = True  # what another expert settled is held until they agree


FROM_MODEL = Authority(by="llm")
SUGGESTION = Authority(confirms="best_practice", changes_rules=False)  # the expert accepted an addition, not a rewrite
EXPERT_EDIT = Authority(confirms="expert", quote="edited and saved by the expert", keeps_unchanged=False, asks_others=False)
AGREED = Authority(confirms="expert", asks_others=False)  # an expert agreed to exactly this change


class Check:
    """The checks on one batch of changes. `targets`: the ids the question just answered was about."""

    def __init__(self, s: Session, targets: set[str], authority: Authority) -> None:
        self.s, self.targets, self.authority = s, targets, authority
        self.corpus, self.latest = expert_corpus(s), latest_expert(s)
        self.notes: dict[str, list[str]] = defaultdict(list)  # title -> lines, shown in the chat

    # ---- one element -------------------------------------------------------------------------

    def element(self, e: Element, old: Element | None, parent: str = "") -> None:
        """Decide the certainty of a new or changed element, and whose words it rests on."""
        a = self.authority
        if e.source.turn is None:
            e.source.turn = self.s.turn
        if a.keeps_unchanged and old is not None and content(old) == content(e):
            e.derived_from = sorted(set(e.derived_from) | set(old.derived_from))
            if not self._upgraded(e, old, parent):
                e.certainty, e.source = old.certainty, old.source
                return
        elif isinstance(e, Rule) and settled(old) and not a.changes_rules:
            raise Refused(f"it would change rule '{e.id}', which the expert settled")
        elif a.confirms:
            e.certainty, e.source.origin, e.source.quote = "confirmed", a.confirms, a.quote or e.source.quote
        else:
            self._earn(e, old, parent)
        self._sign(e)

    def _targeted(self, e: Element, parent: str) -> bool:
        return e.id in self.targets or parent in self.targets

    def _upgraded(self, e: Element, old: Element, parent: str) -> bool:
        """The same content, better supported now? After a "no" it has to change, not to be confirmed."""
        if self.authority.confirms:
            return False
        if e.certainty == "confirmed" and self._targeted(e, parent):
            if not guard.says_no(self.latest):
                return True
            if old.certainty != "confirmed":
                self.notes["not confirmed"].append(f"{e.id}: the expert said no, so it stays {old.certainty} until it is changed")
            return False
        return e.certainty == "stated" and old.certainty == "inferred" and self._backed(e)

    def _earn(self, e: Element, old: Element | None, parent: str) -> None:
        targeted = self._targeted(e, parent)
        if settled(old) and not (targeted or self._fresh(e)):
            raise Refused(f"'{e.id}' is {old.certainty} by the expert; you cannot change it unless the expert just asked "
                          f"for the change. Ask the expert first (put '{e.id}' in question.targets).")
        if e.certainty == "confirmed" and not targeted:
            e.certainty = "stated"
        if e.certainty == "stated" and not self._backed(e):
            e.certainty, e.source.origin = "inferred", "llm_inference"
        if e.certainty == "suggested" and e.source.origin != "best_practice":
            e.certainty = "inferred"

    def _fresh(self, e: Element) -> bool:
        return e.source.origin == "expert" and guard.quote_found(e.source.quote, self.latest)

    def _backed(self, e: Element) -> bool:
        """The expert wrote these words, and every number the rule uses."""
        if e.source.origin != "expert" or not guard.quote_found(e.source.quote, self.corpus):
            return False
        shown = self.s.question.text if self.s.question else ""  # a number they were asked about and answered
        used = {n for text in formulas(e) for n in X.numbers(text)}
        if unsaid := numbers.not_said(used, f"{self.corpus}\n{shown}"):
            self.notes["number check"].append(f"{e.id}: the expert never said {', '.join(f'{n:g}' for n in unsaid)}, kept as inferred")
            return False
        return True

    def _sign(self, e: Element) -> None:
        if e.certainty == "stated":
            e.source.expert = who_said(self.s, lambda text: guard.quote_found(e.source.quote, text)) or self.s.speaker
        else:
            e.source.expert = self.s.speaker if e.certainty == "confirmed" else ""

    def name(self, kind: str, e: Element, old: Element | None) -> None:
        """Column and result lock: the id must be a name the expert gave, or one a question showed them."""
        if getattr(e, "lookup", None):  # not a column of theirs: _lookups in the checklist asks about it instead
            return
        if kind not in LOCKED or not settled(e) or settled(old) or guard.mentions(self.corpus, e.id):
            return
        q = self.s.question
        if q and e.id in self.targets and guard.mentions(q.text, e.id) and not guard.says_no(self.latest):
            return
        e.certainty = "inferred"
        self.notes[f"{LOCKED[kind]} lock"].append(f"{e.id}: not a {LOCKED[kind]} name the expert gave, kept as inferred")

    # ---- a decision and its rules ----------------------------------------------------------------

    def rules(self, new: Decision, old: Decision | None, wf: Workflow) -> None:
        """Call it before element(new), which may replace the quote the order rests on."""
        before = {r.id: r for r in old.rules} if old else {}
        everywhere = {r.id: r for d in wf.decisions for r in d.rules}  # a rule may come from another decision
        asked_order = new.id in self.targets or bool(self.targets & set(before)) or any(map(self._fresh, [new, *new.rules]))
        for r in new.rules:
            self.element(r, before.get(r.id) or everywhere.get(r.id), new.id)

        after = [r.id for r in new.rules]
        gone = [i for i, r in before.items() if settled(r) and i not in after]
        if gone and not (self.authority.changes_rules and all(i in self.targets or new.id in self.targets for i in gone)):
            raise Refused(f"decision {new.id}: cannot remove stated/confirmed rules {gone} without asking the expert")

        # when the first match wins, the order decides the result
        kept = [i for i, r in before.items() if settled(r) and i in after]
        moved = kept != [i for i in after if i in kept]
        if moved and "first" in (new.hit_policy, old.hit_policy) and not (asked_order and self.authority.changes_rules):
            raise Refused(f"decision {new.id}: the order of {kept} decides which one wins; ask the expert before changing it "
                          f"(put the rules in question.targets)")

    # ---- removing, and the workflow itself ---------------------------------------------------------

    def removal(self, old: Element) -> None:
        within = [r for r in getattr(old, "rules", []) if settled(r)]
        lost = [e.id for e in [old, *within] if settled(e) and e.id not in self.targets and old.id not in self.targets]
        if lost or (settled(old) or within) and not self.authority.changes_rules:
            raise Refused(f"cannot delete '{old.id}' without asking the expert, who settled {lost or old.id} "
                          f"(put it in question.targets)")

    def meta(self, before: Meta, after: Meta, wf: Workflow) -> None:
        """Another settled decision as the final one changes every result. A new one has its own certainty to earn."""
        was, now = (next((d for d in wf.decisions if d.id == m.final_decision), None) for m in (before, after))
        new = now is not None and now.source.turn == self.s.turn
        asked = self.targets & {before.final_decision, after.final_decision, "workflow"}
        if was is not now and settled(was) and settled(now) and not new and not asked:
            raise Refused(f"'{before.final_decision}' gives the final result; ask the expert before making it "
                          f"'{after.final_decision}' (put both in question.targets)")


def settled(e: Element | None) -> bool:
    return e is not None and e.certainty in SETTLED


def content(e: Element) -> dict:
    """What an element says, without where it comes from. The rules of a decision are compared one by one."""
    return e.model_dump(exclude={"certainty", "source", "derived_from", "rules"})


def formulas(e: Element) -> list[str]:
    return [*getattr(e, "when", []), *([e.expression] if hasattr(e, "expression") else [])]


def of_others(s: Session, old: Element | None, new: Element | None) -> list[Element]:
    """What this change (None: a removal) alters among the things another expert settled."""
    if old is None or not s.speaker:
        return []
    old_rules, after = getattr(old, "rules", []), {r.id: r for r in getattr(new, "rules", [])}
    before = [r.id for r in old_rules]
    reordered = [i for i in before if i in after] != [i for i in after if i in before]
    altered = [old] if new is None or content(old) != content(new) else []
    altered += [r for r in old_rules if reordered or r.id not in after or content(r) != content(after[r.id])]
    return [e for e in altered if settled(e) and e.source.expert not in ("", s.speaker)]

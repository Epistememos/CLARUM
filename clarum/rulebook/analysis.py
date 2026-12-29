"""Deterministic completeness checklist.

The interview is finished only when this returns no blocking issue (and the
expert signs off). Checks are done by code, not by the LLM:

* structure: unique ids, valid expressions, every referenced name defined,
  outputs declared, a final decision, an outcome per final output, no cycles
* traceability: nothing the LLM inferred or suggested stays unconfirmed
* coverage: the compiled workflow is run on systematically generated boundary
  cases to find gaps (no rule applies), overlaps (two rules of a "unique"
  table apply) and rules that never fire.
"""
from __future__ import annotations

import datetime as dt
import itertools
import random
from dataclasses import asdict, dataclass, field
from decimal import Decimal

from . import catalog, compiler
from . import expr as X
from .ir import Workflow
from .messages import unknown_placeholders
from .reports import unknown_placeholders as report_unknown

MAX_SAMPLES = 3000
STILL_RUNS = {"unconfirmed", "pending_suggestion", "unmentioned_values", "disagreement", "bad_lookup", "lookup_unconfirmed"}  # open questions that do not stop the code from running


@dataclass
class Issue:
    code: str
    severity: str  # "blocking" | "warning"
    message: str
    element_ids: list[str] = field(default_factory=list)
    example: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _block(code: str, message: str, *ids: str) -> Issue:
    return Issue(code, "blocking", message, list(ids))


# ---- structure: one function per check ---------------------------------------------------------

def _structure(wf: Workflow) -> list[Issue]:
    issues, uses = _formulas(wf)
    return [*_duplicate_ids(wf), *issues, *_empty_lists(wf), *_unmentioned_values(wf), *_lookups(wf), *_placeholders(wf), *_cycles(uses),
            *_final_decision(wf), *_unused(wf, uses)]


def _duplicate_ids(wf: Workflow) -> list[Issue]:
    issues, seen = [], {}
    for kind, e in wf.elements():
        if e.id in seen:
            issues.append(_block("duplicate_id", f"id '{e.id}' is used by a {seen[e.id]} and a {kind}", e.id))
        seen[e.id] = kind
    return issues


def _formulas(wf: Workflow) -> tuple[list[Issue], dict[str, set[str]]]:
    """Problems inside each value, judgment and decision, and which names each of them uses."""
    names = wf.value_names()
    issues: list[Issue] = []
    uses: dict[str, set[str]] = {}

    def names_in(owner: str, text: str) -> set[str]:
        try:
            used = X.names(text)
        except X.ExprError as err:
            issues.append(_block("bad_expression", f"{owner}: {err}", owner))
            return set()
        issues.extend(_block("undefined_name", f"{owner} uses '{n}', which is not defined as an input or value", owner)
                      for n in sorted(used - names))
        return used & names

    for d in wf.derived:
        uses[d.id] = names_in(d.id, d.expression)
    for j in wf.judgments:
        uses[j.id] = set(j.inputs) & names
        issues += [_block("undefined_name", f"judgment {j.id} uses '{n}', which is not defined", j.id) for n in sorted(set(j.inputs) - names)]
        if len(j.criteria) < 2:
            issues.append(_block("vague_judgment", f"judgment {j.id} needs at least 2 measurable criteria", j.id))
        if len(j.outputs) < 2:
            issues.append(_block("judgment_outputs", f"judgment {j.id} needs a closed list of at least 2 outputs", j.id))
    for d in wf.decisions:
        uses[d.id] = set()
        if not d.outputs:
            issues.append(_block("no_outputs", f"decision {d.id} declares no possible outputs", d.id))
        if not d.rules:
            issues.append(_block("empty_decision", f"decision {d.id} has no rules", d.id))
        for r in d.rules:
            if r.output not in d.outputs:
                issues.append(_block("undeclared_output", f"rule {r.id} outputs '{r.output}', not declared in {d.id}.outputs {d.outputs}", r.id, d.id))
            for w in r.when:
                uses[d.id] |= names_in(r.id, w)
        # an "always" rule anywhere but last hides the rules after it
        always = next((i for i, r in enumerate(d.rules) if not r.when), None) if d.hit_policy == "first" else None
        if always is not None and always < len(d.rules) - 1:
            rid = d.rules[always].id
            issues.append(_block("shadowed_rules", f"in {d.id}, rule {rid} always matches, so the rules after it can never apply", rid))
    return issues, uses


def _empty_lists(wf: Workflow) -> list[Issue]:
    return [_block("enum_values", f"input {i.id} is a list of choices but its allowed values are not defined", i.id)
            for i in wf.inputs if i.type == "enum" and not i.allowed_values]


def _lookups(wf: Workflow) -> list[Issue]:
    """A looked-up fact must exist, and the expert must have agreed to where it comes from."""
    issues = []
    for i in wf.inputs:
        if i.lookup is None:
            continue
        issues += [_block("bad_lookup", f"input {i.id}: {p}", i.id) for p in catalog.problems(wf, i)]
        if i.certainty != "confirmed":
            issues.append(_block("lookup_unconfirmed", f"input {i.id} will be looked up: {catalog.describe(i.lookup)}. Ask the expert to "
                                 "confirm that source and its settings (one question can cover every fact from the same source)", i.id))
    return issues


def _placeholders(wf: Workflow) -> list[Issue]:
    issues = []
    for o in wf.outcomes:
        if o.message is not None and (bad := unknown_placeholders(wf, o.message)):
            issues.append(_block("bad_placeholder", f"the message for {o.id} uses {', '.join('{' + b + '}' for b in bad)}, "
                                 "which the rulebook does not know", o.id))
    for r in wf.reports:
        if bad := report_unknown(wf, r):
            issues.append(_block("bad_placeholder", f"the report {r.id} uses {', '.join(bad)}, which the rulebook cannot fill", r.id))
    return issues


def _cycles(uses: dict[str, set[str]]) -> list[Issue]:
    issues: list[Issue] = []
    done: set[str] = set()

    def visit(n: str, path: list[str]) -> None:
        if n in path:  # back where we came from
            loop = path[path.index(n):] + [n]
            issues.append(_block("cycle", "circular definition: " + " -> ".join(loop), *loop))
        elif n not in done:
            for m in uses.get(n, ()):
                visit(m, path + [n])
            done.add(n)

    for n in uses:
        visit(n, [])
    return issues


def _final_decision(wf: Workflow) -> list[Issue]:
    fd = wf.meta.final_decision
    if not fd:
        return [_block("no_final_decision", "the workflow does not say which decision gives the final outcome")]
    d = next((d for d in wf.decisions if d.id == fd), None)
    if d is None:
        return [_block("no_final_decision", f"final decision '{fd}' does not exist", fd)]
    issues = []
    if d.hit_policy == "collect":
        issues.append(_block("final_collect", f"final decision {fd} must return one outcome (hit policy unique or first)", fd))
    defined = {o.id for o in wf.outcomes}
    return issues + [_block("undefined_outcome", f"final outcome '{o}' has no definition (what action follows?)", fd)
                     for o in d.outputs if o not in defined]


def _unused(wf: Workflow, uses: dict[str, set[str]]) -> list[Issue]:
    used = set().union({wf.meta.final_decision}, *uses.values(), *(i.lookup.given.values() for i in wf.inputs if i.lookup))
    issues = [Issue("unused_input", "warning", f"input {i.id} is not used by any rule", [i.id]) for i in wf.inputs if i.id not in used]
    return issues + [Issue("term_mapping", "warning", f"term {t.id} maps to unknown element '{m}'", [t.id])
                     for t in wf.terms for m in t.maps_to if wf.find(m) is None]


def _all_formulas(wf: Workflow) -> list[str]:
    return [d.expression for d in wf.derived] + [w for d in wf.decisions for r in d.rules for w in r.when]


def _unmentioned_values(wf: Workflow) -> list[Issue]:
    """An enum value no rule names may need a rule of its own (lodging always needs a receipt): ask, don't assume."""
    named: dict[str, set[str]] = {}
    for text in _all_formulas(wf):
        try:
            pairs = X.thresholds(text)
        except X.ExprError:
            continue  # reported as bad_expression
        for name, value in pairs:
            if name and isinstance(value, str):
                named.setdefault(name, set()).add(value.lower())
    issues: list[Issue] = []
    for i in wf.inputs:
        if i.type != "enum":
            continue
        settled = named.get(i.id, set()) | {v.lower() for v in i.follows_general_rules}
        open_ = [v for v in i.allowed_values if v.lower() not in settled]
        if open_:
            vals = ", ".join(f"'{v}'" for v in open_)
            issues.append(Issue("unmentioned_values", "blocking",
                                f"input {i.id}: no rule mentions {vals}. Ask whether each follows the same rules as the "
                                f"others (then list it in {i.id}.follows_general_rules) or needs a rule of its own", [i.id]))
    return issues


def _traceability(wf: Workflow) -> list[Issue]:
    issues: list[Issue] = []
    for kind, e in wf.elements():
        if e.certainty == "inferred" and getattr(e, "lookup", None):
            continue  # see _lookups
        if e.certainty == "inferred" and kind == "input":
            issues.append(Issue("unconfirmed", "blocking", f"input {e.id} was inferred by Clarum: ask whether the expert's "
                                f"data has a column named exactly '{e.id}' (show that name in the question)", [e.id]))
        elif e.certainty == "inferred" and kind == "outcome":
            issues.append(Issue("unconfirmed", "blocking", f"result {e.id} was inferred by Clarum: ask whether the expert "
                                f"uses a result named exactly '{e.id}' (show that name in the question)", [e.id]))
        elif e.certainty == "inferred":
            issues.append(Issue("unconfirmed", "blocking", f"{kind} {e.id} was inferred by Clarum and must be confirmed by the expert", [e.id]))
        elif e.certainty == "suggested":
            issues.append(Issue("pending_suggestion", "blocking", f"{kind} {e.id} is a suggested best practice awaiting accept/reject", [e.id]))
    return issues


# ---- coverage by boundary sampling ---------------------------------------------------

def _candidates(wf: Workflow) -> dict[str, list]:
    """Values worth trying for each input: around every limit the rules mention."""
    per_name: dict[str, set] = {}  # input -> what it is compared with
    loose_numbers: set = set()  # limits on computed values: which input they come from is unknown
    date_consts: set[dt.date] = set()
    input_ids = {i.id for i in wf.inputs}
    for t in _all_formulas(wf):
        try:
            pairs = X.thresholds(t)
        except X.ExprError:
            continue
        for name, value in pairs:
            if isinstance(value, tuple) and value[0] == "date":
                try:
                    date_consts.add(dt.date.fromisoformat(value[1]))
                except ValueError:
                    pass
                continue
            # a threshold on a computed value (expression, derived value, other decision) cannot be
            # set directly: it becomes a candidate for every numeric and date input it may come from
            if name is None or name not in input_ids:
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    loose_numbers.add(value)
                if name is None:
                    continue
            per_name.setdefault(name, set()).add(value)

    base = dt.date(2025, 1, 15)
    day_offsets = sorted({0} | {int(n) + k for n in loose_numbers if abs(n) <= 3650 for k in (-1, 0, 1)})

    cands: dict[str, list] = {}
    for i in wf.inputs:
        consts = per_name.get(i.id, set())
        vals: list = []
        if i.type in ("integer", "decimal"):
            nums = sorted({c for c in consts if isinstance(c, (int, float)) and not isinstance(c, bool)} | (loose_numbers if not consts else set()))
            step = 1 if i.type == "integer" else Decimal("0.01")
            for c in nums:
                c = Decimal(str(c)) if i.type == "decimal" else int(c)
                vals += [c - step, c, c + step]
            vals += [0, 1000] if not vals else []
            vals = sorted(set(vals))
        elif i.type == "boolean":
            vals = [True, False]
        elif i.type == "enum":
            vals = list(i.allowed_values)
        elif i.type == "date":
            vals = [base + dt.timedelta(days=o) for o in day_offsets]
            for d in date_consts:
                vals += [d - dt.timedelta(days=1), d, d + dt.timedelta(days=1)]
            vals = sorted(set(vals))
        else:
            vals = sorted({str(c) for c in consts}) + ["(other text)"]
        if not i.required:
            vals.append(None)
        cands[i.id] = vals or [None]
    for j in wf.judgments:
        cands[f"__judgment__{j.id}"] = list(j.outputs)
    return cands


def _samples(cands: dict[str, list]) -> list[dict]:
    """Every combination, or MAX_SAMPLES of them when there are too many."""
    keys = list(cands)
    total = 1
    for k in keys:
        total *= len(cands[k])
    if total <= MAX_SAMPLES:
        return [dict(zip(keys, combo)) for combo in itertools.product(*(cands[k] for k in keys))]
    rng = random.Random(42)  # deterministic
    out = []
    # make sure every candidate value of every input appears at least once
    for k in keys:
        for v in cands[k]:
            s = {kk: rng.choice(cands[kk]) for kk in keys}
            s[k] = v
            out.append(s)
    while len(out) < MAX_SAMPLES:
        out.append({k: rng.choice(cands[k]) for k in keys})
    return out


def _fmt(sample: dict) -> dict:
    return {k.replace("__judgment__", "judgment:"): (str(v) if v is not None else None) for k, v in sample.items()}


def _showing_every_match(wf: Workflow) -> dict[str, object]:
    """"first" decisions stop at the first match: compiled to collect every match instead, they show which rules compete."""
    out = {}
    for d in wf.decisions:
        if d.hit_policy == "first" and len(d.rules) > 1:
            copy = wf.model_copy(deep=True)
            next(x for x in copy.decisions if x.id == d.id).hit_policy = "collect"
            out[d.id] = compiler.load(compiler.compile_workflow(copy))
    return out


def _matched(result: dict, decision_id: str) -> list[str]:
    return next((t.get("matched", []) for t in result["trace"] if t.get("node") == decision_id), [])


def _precedence(wf: Workflow, conflicts: dict[tuple[str, str, str], dict]) -> list[Issue]:
    """Rules with different results for the same case, unless the expert already said which one wins."""
    issues: list[Issue] = []
    decisions = {d.id: d for d in wf.decisions}
    # one question per rule, not per pair: "does lateness win over every documentation problem?"
    rivals: dict[tuple[str, str], list] = {}
    for (did, a, b), ex in conflicts.items():
        said = decisions[did].precedence
        if f"{a}>{b}" in said or f"{a}>*" in said:
            continue
        if f"{b}>{a}" in said or f"{b}>*" in said:
            issues.append(Issue("precedence", "blocking", f"decision {did}: the expert said rule {b} wins over {a}, but "
                                f"{a} comes first, so {a} wins. Move {b} before {a}", [a, b, did], ex))
            continue
        rivals.setdefault((did, a), []).append((b, ex))
    for (did, a), others in rivals.items():
        out = {r.id: r.output for r in decisions[did].rules}
        names = ", ".join(f"{b} ({out[b]})" for b, _ in others)
        msg = (f"decision {did}: rule {a} ({out[a]}) wins over {names} only because it comes first; they all apply to "
               f"some cases (example below). Ask the expert in one question whether {a} should win over all of them. "
               f"If yes, record '{a}>*' in {did}.precedence; if not, record each answer as '{a}>rule' or 'rule>{a}' "
               f"and put the winner first")
        issues.append(Issue("precedence", "blocking", msg, [a, *(b for b, _ in others), did], others[0][1]))
    return issues


def coverage(wf: Workflow, module=None) -> tuple[list[Issue], dict]:
    if module is None:
        module = compiler.load(compiler.compile_workflow(wf))
    samples = _samples(_candidates(wf))
    every_match = _showing_every_match(wf)
    fired: dict[str, int] = {r.id: 0 for d in wf.decisions for r in d.rules}
    status_count: dict[str, int] = {}
    # what is wrong -> the first case that shows it
    gaps: dict[str, dict] = {}
    overlaps: dict[tuple[str, str], dict] = {}
    conflicts: dict[tuple[str, str, str], dict] = {}

    for s in samples:
        record = {k: v for k, v in s.items() if not k.startswith("__judgment__")}
        jv = {k.removeprefix("__judgment__"): v for k, v in s.items() if k.startswith("__judgment__")}
        judge = lambda node, q, c, i, o, jv=jv: jv[node]  # noqa: E731
        for d in wf.decisions:  # each on its own, so a problem in one hides no other
            res = module.run(record, judge=judge, node=d.id)
            status_count[res["status"]] = status_count.get(res["status"], 0) + 1
            for rid in (rid for t in res["trace"] for rid in t.get("matched", [])):
                fired[rid] = fired.get(rid, 0) + 1
            if f"decision '{d.id}'" in res["reason"]:  # not a decision this one depends on
                if res["status"] == "no_rule_matched":
                    gaps.setdefault(d.id, _fmt(s))
                elif res["status"] == "ambiguous":
                    overlaps.setdefault((d.id, res["reason"]), _fmt(s))
            if d.id in every_match:
                rules = {r.id: r for r in d.rules}
                for a, b in itertools.combinations(_matched(every_match[d.id].run(record, judge=judge, node=d.id), d.id), 2):
                    if rules[a].when and rules[b].when and rules[a].output != rules[b].output:  # an "otherwise" rule obviously comes last
                        conflicts.setdefault((d.id, a, b), _fmt(s))

    issues = [Issue("gap", "blocking", f"decision {did}: no rule says what to do in some cases (example below)", [did], ex)
              for did, ex in gaps.items()]
    issues += [Issue("overlap", "blocking", reason, [did], ex) for (did, reason), ex in list(overlaps.items())[:10]]
    issues += _precedence(wf, conflicts)
    issues += [Issue("never_fires", "warning", f"rule {r.id} never applied in {len(samples)} generated cases: it may be unreachable or contradictory", [r.id])
               for d in wf.decisions for r in d.rules if not fired[r.id]]
    return issues, {"samples": len(samples), "fired": fired, "status": status_count}


def analyze(wf: Workflow) -> tuple[list[Issue], dict]:
    issues = _structure(wf) + _traceability(wf)
    issues += [Issue("disagreement", "blocking", f"{d.by} wants to change {', '.join(d.contested)}, settled by {', '.join(d.against)}. "
                     "It is held until they decide", [d.element, *d.contested])
               for d in wf.disagreements]
    stats: dict = {}
    broken = [i for i in blocking(issues) if i.code not in STILL_RUNS]
    if wf.decisions and not broken:
        try:
            cov, stats = coverage(wf)
            issues += cov
        except Exception as e:  # compiled code failed: report, never crash the interview
            issues.append(Issue("compile_error", "blocking", f"the workflow could not be compiled/run: {e}", []))
    return issues, stats


def blocking(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.severity == "blocking"]

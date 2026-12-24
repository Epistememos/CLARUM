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

from . import compiler
from . import expr as X
from .ir import Workflow
from .messages import unknown_placeholders
from .reports import unknown_placeholders as report_unknown

MAX_SAMPLES = 3000


@dataclass
class Issue:
    code: str
    severity: str  # "blocking" | "warning"
    message: str
    element_ids: list[str] = field(default_factory=list)
    example: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _structure(wf: Workflow) -> list[Issue]:
    issues: list[Issue] = []
    seen: dict[str, str] = {}
    for kind, e in wf.elements():
        if e.id in seen:
            issues.append(Issue("duplicate_id", "blocking", f"id '{e.id}' is used by a {seen[e.id]} and a {kind}", [e.id]))
        seen[e.id] = kind

    names = wf.value_names()
    deps: dict[str, set[str]] = {}

    def check_expr(owner: str, text: str) -> set[str]:
        try:
            used = X.names(text)
        except X.ExprError as err:
            issues.append(Issue("bad_expression", "blocking", f"{owner}: {err}", [owner]))
            return set()
        for n in used - names:
            issues.append(Issue("undefined_name", "blocking", f"{owner} uses '{n}', which is not defined as an input or value", [owner]))
        return used & names

    for d in wf.derived:
        deps[d.id] = check_expr(d.id, d.expression)
    for j in wf.judgments:
        deps[j.id] = set(j.inputs) & names
        for n in set(j.inputs) - names:
            issues.append(Issue("undefined_name", "blocking", f"judgment {j.id} uses '{n}', which is not defined", [j.id]))
        if len(j.criteria) < 2:
            issues.append(Issue("vague_judgment", "blocking", f"judgment {j.id} needs at least 2 measurable criteria", [j.id]))
        if len(j.outputs) < 2:
            issues.append(Issue("judgment_outputs", "blocking", f"judgment {j.id} needs a closed list of at least 2 outputs", [j.id]))
    for d in wf.decisions:
        deps[d.id] = set()
        if not d.outputs:
            issues.append(Issue("no_outputs", "blocking", f"decision {d.id} declares no possible outputs", [d.id]))
        if not d.rules:
            issues.append(Issue("empty_decision", "blocking", f"decision {d.id} has no rules", [d.id]))
        for r in d.rules:
            if r.output not in d.outputs:
                issues.append(Issue("undeclared_output", "blocking", f"rule {r.id} outputs '{r.output}', not declared in {d.id}.outputs {d.outputs}", [r.id, d.id]))
            for w in r.when:
                deps[d.id] |= check_expr(r.id, w)
        if d.hit_policy == "first":
            always = [i for i, r in enumerate(d.rules) if not r.when]
            if always and always[0] < len(d.rules) - 1:
                issues.append(Issue("shadowed_rules", "blocking", f"in {d.id}, rule {d.rules[always[0]].id} always matches, so the rules after it can never apply", [d.rules[always[0]].id]))

    for i in wf.inputs:
        if i.type == "enum" and not i.allowed_values:
            issues.append(Issue("enum_values", "blocking", f"input {i.id} is a list of choices but its allowed values are not defined", [i.id]))
    issues += _unmentioned_values(wf)
    for o in wf.outcomes:
        if o.message is not None:
            bad = unknown_placeholders(wf, o.message)
            if bad:
                issues.append(Issue("bad_placeholder", "blocking", f"the message for {o.id} uses "
                                    f"{', '.join('{' + b + '}' for b in bad)}, which the rulebook does not know", [o.id]))
    for r in wf.reports:
        bad = report_unknown(wf, r)
        if bad:
            issues.append(Issue("bad_placeholder", "blocking", f"the report {r.id} uses {', '.join(bad)}, which the "
                                f"rulebook cannot fill", [r.id]))

    # cycles
    state: dict[str, int] = {}

    def visit(n: str, path: list[str]) -> None:
        if state.get(n) == 1:
            cyc = path[path.index(n):] + [n]
            issues.append(Issue("cycle", "blocking", "circular definition: " + " -> ".join(cyc), cyc))
            return
        if state.get(n) == 2:
            return
        state[n] = 1
        for m in deps.get(n, ()):
            visit(m, path + [n])
        state[n] = 2

    for n in deps:
        visit(n, [])

    fd = wf.meta.final_decision
    dec = {d.id: d for d in wf.decisions}
    if not fd:
        issues.append(Issue("no_final_decision", "blocking", "the workflow does not say which decision gives the final outcome", []))
    elif fd not in dec:
        issues.append(Issue("no_final_decision", "blocking", f"final decision '{fd}' does not exist", [fd]))
    else:
        if dec[fd].hit_policy == "collect":
            issues.append(Issue("final_collect", "blocking", f"final decision {fd} must return one outcome (hit policy unique or first)", [fd]))
        outcome_ids = {o.id for o in wf.outcomes}
        for out in dec[fd].outputs:
            if out not in outcome_ids:
                issues.append(Issue("undefined_outcome", "blocking", f"final outcome '{out}' has no definition (what action follows?)", [fd]))

    # usage
    used: set[str] = set()
    for v in deps.values():
        used |= v
    if fd:
        used.add(fd)
    for i in wf.inputs:
        if i.id not in used:
            issues.append(Issue("unused_input", "warning", f"input {i.id} is not used by any rule", [i.id]))
    for t in wf.terms:
        for m in t.maps_to:
            if wf.find(m) is None:
                issues.append(Issue("term_mapping", "warning", f"term {t.id} maps to unknown element '{m}'", [t.id]))
    return issues


def _unmentioned_values(wf: Workflow) -> list[Issue]:
    """An enum value no rule names may need a rule of its own (lodging always needs a receipt): ask, don't assume."""
    exprs = [d.expression for d in wf.derived] + [w for d in wf.decisions for r in d.rules for w in r.when]
    named: dict[str, set[str]] = {}
    for text in exprs:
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
    per_name: dict[str, set] = {}
    loose_numbers: set = set()
    date_consts: set[dt.date] = set()
    input_ids = {i.id for i in wf.inputs}
    texts: list[str] = [d.expression for d in wf.derived]
    texts += [w for d in wf.decisions for r in d.rules for w in r.when]
    for t in texts:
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


def coverage(wf: Workflow, module=None) -> tuple[list[Issue], dict]:
    if module is None:
        module = compiler.load(compiler.compile_workflow(wf))
    samples = _samples(_candidates(wf))
    # "first" decisions stop at the first match, so a copy that collects every match shows which rules compete
    firsts = [d for d in wf.decisions if d.hit_policy == "first" and len(d.rules) > 1]
    collecting = {}
    for d in firsts:
        v = wf.model_copy(deep=True)
        next(x for x in v.decisions if x.id == d.id).hit_policy = "collect"
        collecting[d.id] = compiler.load(compiler.compile_workflow(v))
    conflicts: dict[tuple, dict] = {}
    fired: dict[str, int] = {r.id: 0 for d in wf.decisions for r in d.rules}
    gaps: dict[str, dict] = {}
    overlaps: dict[tuple, dict] = {}
    status_count: dict[str, int] = {}

    for s in samples:
        record = {k: v for k, v in s.items() if not k.startswith("__judgment__")}
        jv = {k[len("__judgment__"):]: v for k, v in s.items() if k.startswith("__judgment__")}
        judge = lambda node, q, c, i, o, jv=jv: jv[node]  # noqa: E731
        # evaluate every decision on its own so problems in any table are found
        for d in wf.decisions:
            res = module.run(record, judge=judge, node=d.id)
            status_count[res["status"]] = status_count.get(res["status"], 0) + 1
            for t in res["trace"]:
                for rid in t.get("matched", []):
                    fired[rid] = fired.get(rid, 0) + 1
            own = f"decision '{d.id}'" in res["reason"]
            if res["status"] == "no_rule_matched" and own and d.id not in gaps:
                gaps[d.id] = _fmt(s)
            if res["status"] == "ambiguous" and own:
                key = (d.id, res["reason"])
                overlaps.setdefault(key, _fmt(s))
        for d in firsts:
            res = collecting[d.id].run(record, judge=judge, node=d.id)
            matched = next((t.get("matched", []) for t in res["trace"] if t.get("node") == d.id), [])
            rules = {r.id: r for r in d.rules}
            for i, a in enumerate(matched):
                for b in matched[i + 1:]:
                    ra, rb = rules[a], rules[b]
                    if ra.when and rb.when and ra.output != rb.output:  # an "otherwise" rule obviously comes last
                        conflicts.setdefault((d.id, a, b), _fmt(s))

    issues: list[Issue] = []
    for did, ex in gaps.items():
        issues.append(Issue("gap", "blocking", f"decision {did}: no rule says what to do in some cases (example below)", [did], ex))
    for (did, reason), ex in list(overlaps.items())[:10]:
        issues.append(Issue("overlap", "blocking", reason, [did], ex))
    decisions = {d.id: d for d in wf.decisions}
    # one question per rule, not per pair: "does lateness win over every documentation problem?"
    open_by_rule: dict[tuple, list] = {}
    for (did, a, b), ex in conflicts.items():
        p = decisions[did].precedence
        if f"{a}>{b}" in p or f"{a}>*" in p:
            continue
        if f"{b}>{a}" in p or f"{b}>*" in p:
            issues.append(Issue("precedence", "blocking", f"decision {did}: the expert said rule {b} wins over {a}, but "
                                f"{a} comes first, so {a} wins. Move {b} before {a}", [a, b, did], ex))
            continue
        open_by_rule.setdefault((did, a), []).append((b, ex))
    for (did, a), rivals in open_by_rule.items():
        out = {r.id: r.output for r in decisions[did].rules}
        names = ", ".join(f"{b} ({out[b]})" for b, _ in rivals)
        msg = (f"decision {did}: rule {a} ({out[a]}) wins over {names} only because it comes first; they all apply to "
               f"some cases (example below). Ask the expert in one question whether {a} should win over all of them. "
               f"If yes, record '{a}>*' in {did}.precedence; if not, record each answer as '{a}>rule' or 'rule>{a}' "
               f"and put the winner first")
        issues.append(Issue("precedence", "blocking", msg, [a, *(b for b, _ in rivals), did], rivals[0][1]))
    for d in wf.decisions:
        for r in d.rules:
            if fired.get(r.id, 0) == 0:
                issues.append(Issue("never_fires", "warning", f"rule {r.id} never applied in {len(samples)} generated cases: it may be unreachable or contradictory", [r.id]))
    stats = {"samples": len(samples), "fired": fired, "status": status_count}
    return issues, stats


def analyze(wf: Workflow) -> tuple[list[Issue], dict]:
    issues = _structure(wf) + _traceability(wf)
    issues += [Issue("disagreement", "blocking", f"{d.by} wants to change {', '.join(d.contested)}, settled by {', '.join(d.against)}. "
                     "It is held until they decide", [d.element, *d.contested])
               for d in wf.disagreements]
    stats: dict = {}
    structural_blockers = [i for i in issues if i.severity == "blocking" and i.code not in ("unconfirmed", "pending_suggestion", "unmentioned_values", "disagreement")]
    if wf.decisions and not structural_blockers:
        try:
            cov, stats = coverage(wf)
            issues += cov
        except Exception as e:  # compiled code failed: report, never crash the interview
            issues.append(Issue("compile_error", "blocking", f"the workflow could not be compiled/run: {e}", []))
    return issues, stats


def blocking(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.severity == "blocking"]

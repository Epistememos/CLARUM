"""Deterministic compiler: Workflow model -> standalone Python module.

Same model in, byte-identical code out. No LLM is involved. The generated
module has no dependency on Clarum and exposes:

    run(record: dict, judge=None) -> dict

The result always contains: outcome, status, reason, trace, values.
The code never guesses: when no rule applies, rules conflict, data is
missing or a judgment is needed without a judge, it returns ESCALATE.
"""
from __future__ import annotations

import json
import types
from . import expr as X
from .ir import Workflow

_RUNTIME = r'''
import datetime as _dt
from decimal import Decimal, InvalidOperation


class Escalate(Exception):
    def __init__(self, status, reason):
        super().__init__(reason)
        self.status = status
        self.reason = reason


def _f_days_between(a, b):
    return (b - a).days
def _f_date(s):
    return _dt.date.fromisoformat(s)
def _f_lower(s):
    return s.lower()
def _f_upper(s):
    return s.upper()
def _f_contains(s, sub):
    return str(_v(sub)).lower() in str(_v(s)).lower()
def _f_is_missing(x):
    return x is None or (isinstance(x, str) and x.strip() == "")
def _f_year(d):
    return d.year
def _f_month(d):
    return d.month
_f_abs, _f_min, _f_max, _f_round, _f_len = abs, min, max, round, len

_TRUE = {"true", "yes", "y", "1", "oui"}
_FALSE = {"false", "no", "n", "0", "non"}


def _missing(v):
    if v is None:
        return True
    if isinstance(v, float) and v != v:  # NaN coming from pandas
        return True
    return isinstance(v, str) and v.strip() == ""


def _number(raw):
    """A plain number, or one with thousands commas (1,234.50). Anything else is refused, never guessed: 7.500,50 is not 7.5."""
    if isinstance(raw, bool):
        raise ValueError("boolean given")
    s = str(raw).strip()
    if "," in s:
        whole, _, cents = s.lstrip("+-").partition(".")
        first, *groups = whole.split(",")
        if not (1 <= len(first) <= 3 and all(len(g) == 3 for g in groups) and (first + "".join(groups) + cents).isdigit()):
            raise ValueError("commas can only separate thousands, as in 1,234.50")
        s = s.replace(",", "")
    d = Decimal(s)
    if not d.is_finite() or abs(d.adjusted()) > 30:
        raise ValueError("not a usable number")
    return d


def _coerce(name, spec, raw):
    t = spec["type"]
    if t == "integer":
        d = _number(raw)
        if d != d.to_integral_value():
            raise ValueError("not a whole number")
        return int(d)
    if t == "decimal":
        return _number(raw)
    if t == "boolean":
        if isinstance(raw, bool):
            return raw
        s = str(raw).strip().lower()
        if s in _TRUE:
            return True
        if s in _FALSE:
            return False
        raise ValueError("not a yes/no value")
    if t == "date":
        if isinstance(raw, _dt.datetime):
            return raw.date()
        if isinstance(raw, _dt.date):
            return raw
        return _dt.date.fromisoformat(str(raw).strip()[:10])
    if t == "enum":
        s = str(raw).strip()
        if s not in spec["allowed_values"]:
            raise ValueError(f"must be one of {spec['allowed_values']}")
        return s
    return str(raw)


def validate(record):
    """Return (clean_values, errors). Never fills in defaults."""
    clean, errors = {}, []
    for name, spec in INPUTS.items():
        raw = record.get(name)
        if _missing(raw):
            if spec["required"]:
                errors.append(f"{name}: required value is missing")
            clean[name] = None
            continue
        try:
            clean[name] = _coerce(name, spec, raw)
        except (ValueError, InvalidOperation, TypeError) as e:
            errors.append(f"{name}: invalid {spec['type']} value {raw!r} ({e})")
    return clean, errors


class _Ctx:
    def __init__(self, values, judge):
        self.values = dict(values)
        self.cache = {}
        self.trace = []
        self.judge = judge
        self.stack = []

    def V(self, name):
        if name in self.values:
            return self.values[name]
        if name in self.cache:
            return self.cache[name]
        if name in self.stack:
            raise Escalate("error", f"circular definition through '{name}'")
        node = NODES.get(name)
        if node is None:
            raise Escalate("error", f"unknown name '{name}'")
        self.stack.append(name)
        try:
            value = node(self)
        finally:
            self.stack.pop()
        self.cache[name] = value
        return value


def _v(x):
    """A value about to be compared: a missing one is never silently unequal."""
    if x is None:
        raise TypeError("a value needed here is missing")
    return x


def _b(x):
    """Strict truth value: a missing value is never silently treated as false."""
    if x is None:
        raise TypeError("a value needed here is missing")
    return bool(x)


def _not(x):
    return not _b(x)


def _cond(c, rule_id, fn, text):
    try:
        return _b(fn(c.V))
    except Escalate:
        raise
    except (TypeError, ArithmeticError, AttributeError, ValueError) as e:
        raise Escalate("missing_data", f"rule {rule_id}: cannot evaluate `{text}` ({e})")


def _decide(c, node_id, policy, rules):
    matched = []
    for rule_id, conds, output, explanation in rules:
        if all(_cond(c, rule_id, fn, text) for fn, text in conds):
            matched.append((rule_id, output, explanation))
            if policy == "first":
                break
    entry = {"node": node_id, "policy": policy, "matched": [m[0] for m in matched]}
    c.trace.append(entry)
    if policy == "collect":
        entry["output"] = [m[1] for m in matched]
        entry["explanations"] = [m[2] for m in matched]
        return entry["output"]
    if not matched:
        raise Escalate("no_rule_matched", f"decision '{node_id}': no rule applies to this case")
    if policy == "unique" and len(matched) > 1:
        raise Escalate("ambiguous", f"decision '{node_id}': rules {[m[0] for m in matched]} all apply but give one answer each")
    entry["output"] = matched[0][1]
    entry["explanations"] = [matched[0][2]]
    return matched[0][1]


def _derive(c, node_id, fn, text):
    try:
        value = fn(c.V)
    except Escalate:
        raise
    except (TypeError, ArithmeticError, AttributeError, ValueError) as e:
        raise Escalate("missing_data", f"value '{node_id}': cannot compute `{text}` ({e})")
    c.trace.append({"node": node_id, "value": str(value)})
    return value


def _judge(c, node_id, spec):
    if c.judge is None:
        raise Escalate("needs_judgment", f"'{node_id}' needs a human/LLM judgment: {spec['question']}")
    inputs = {n: c.V(n) for n in spec["inputs"]}
    out = c.judge(node_id, spec["question"], spec["criteria"], inputs, spec["outputs"])
    if out not in spec["outputs"]:
        raise Escalate("invalid_judgment", f"judgment '{node_id}' returned {out!r}, not one of {spec['outputs']}")
    c.trace.append({"node": node_id, "judgment": out})
    return out


def _jsonable(v):
    if isinstance(v, (Decimal, _dt.date)):
        return str(v)
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    return v


def run(record, judge=None, node=None):
    """Run the workflow on one record (dict of input name -> raw value)."""
    values, errors = validate(record)
    if errors:
        return {"outcome": "INVALID_INPUT", "status": "invalid_input", "reason": "; ".join(errors),
                "trace": [], "values": {}}
    c = _Ctx(values, judge)
    target = node or FINAL_DECISION
    try:
        if target is None:
            raise Escalate("error", "workflow has no final decision")
        outcome = c.V(target)
        status, reason = "ok", explain(c.trace)
    except Escalate as e:
        outcome, status, reason = "ESCALATE", e.status, e.reason
    return {"outcome": _jsonable(outcome), "status": status, "reason": reason, "trace": c.trace,
            "values": {k: _jsonable(v) for k, v in {**c.values, **c.cache}.items()}}


def explain(trace):
    parts = []
    for t in trace:
        if t.get("matched"):
            parts.append(f"{t['node']} -> {t['output']} (rule {', '.join(t['matched'])})")
    return "; ".join(parts)
'''


def _lit(v) -> str:
    return repr(v)


def _c(text: str, n: int = 100) -> str:
    """Model text placed in a comment: one line, so it can never become code."""
    return " ".join(str(text).split())[:n]


def _doc(text: str) -> str:
    """Model text placed in a docstring: one line, no backslash, cannot close the string."""
    return _c(text, 300).replace("\\", "/").replace('"', "'")


def compile_workflow(wf: Workflow) -> str:
    # text from the model goes in through _c, _doc or repr: it can never become code
    lines: list[str] = [
        f'"""AUTO-GENERATED by CLARUM from workflow "{_doc(wf.meta.name)}" (model version {wf.version}).',
        "",
        "Do not edit by hand: change the rulebook and recompile.",
        f"Purpose: {_doc(wf.meta.purpose)}",
        '"""',
        _RUNTIME.strip("\n"),
        "",
        "",
        "# ---- input contract -------------------------------------------------------",
        "INPUTS = {",
    ]
    for i in wf.inputs:
        spec = {"type": i.type, "required": i.required, "allowed_values": i.allowed_values}
        lines.append(f"    {i.id!r}: {_lit(spec)},  # {_c(i.description, 80)}")
    lines += ["}", f"FINAL_DECISION = {wf.meta.final_decision!r}", f"OUTCOMES = {_lit([o.id for o in wf.outcomes])}", ""]

    lines.append("# ---- derived values ---------------------------------------------------------")
    for d in wf.derived:
        py = X.to_python(d.expression)
        lines += [
            f"def _node_{d.id}(c):",
            f"    # {_c(d.description)}  [certainty: {d.certainty}]",
            f"    return _derive(c, {d.id!r}, lambda V: {py}, {d.expression!r})",
            "",
        ]

    lines.append("# ---- judgments (the only non-deterministic steps) ---------------------------")
    for j in wf.judgments:
        spec = {"question": j.question, "criteria": j.criteria, "inputs": j.inputs, "outputs": j.outputs}
        lines += [f"def _node_{j.id}(c):", f"    return _judge(c, {j.id!r}, {_lit(spec)})", ""]

    lines.append("# ---- decision tables --------------------------------------------------------")
    for d in wf.decisions:
        lines += [f"# {_c(d.question)}", f"_RULES_{d.id} = ["]
        for r in d.rules:
            conds = ", ".join(f"(lambda V: {X.to_python(w)}, {w!r})" for w in r.when)
            lines.append(f"    # {r.id}: {_c(r.explanation)}  [certainty: {r.certainty}]")
            lines.append(f"    ({r.id!r}, [{conds}], {r.output!r}, {r.explanation!r}),")
        lines += [
            "]",
            f"def _node_{d.id}(c):",
            f"    return _decide(c, {d.id!r}, {d.hit_policy!r}, _RULES_{d.id})",
            "",
        ]

    # the runtime finds each value by its name here, and computes it when it is first needed
    node_ids = [n.id for n in wf.derived + wf.judgments + wf.decisions]
    lines.append("NODES = {")
    lines += [f"    {n!r}: _node_{n}," for n in node_ids]
    lines.append("}")
    return "\n".join(lines) + "\n"


def load(source: str, name: str = "clarum_workflow") -> types.ModuleType:
    module = types.ModuleType(name)
    exec(compile(source, f"<{name}>", "exec"), module.__dict__)
    return module


def run_case(module: types.ModuleType, record: dict, judgment_values: dict | None = None) -> dict:
    """Run one test case, its judgment steps answered by the saved values. A crash is a result with status "error"."""
    saved = judgment_values or {}
    judge = (lambda node, question, criteria, inputs, outputs: saved.get(node)) if saved else None
    try:
        return module.run(record, judge=judge)
    except Exception as e:  # one bad case must not stop the others
        return {"outcome": "ERROR", "status": "error", "reason": str(e), "trace": []}


def compile_tests(wf: Workflow, module_name: str) -> str:
    cases = [t.model_dump() for t in wf.tests]
    return f'''"""AUTO-GENERATED regression tests for "{_doc(wf.meta.name)}" (model version {wf.version})."""
import json

import pytest

import {module_name} as wf

CASES = json.loads({json.dumps(json.dumps(cases, ensure_ascii=False))})


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case(case):
    jv = case.get("judgment_values") or {{}}
    judge = (lambda node, q, crit, inputs, outs: jv[node]) if jv else None
    result = wf.run(case["record"], judge=judge)
    assert result["outcome"] == case["expected_outcome"], result["reason"]
'''


def write_module(wf: Workflow, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(compile_workflow(wf))


__all__ = ["compile_workflow", "compile_tests", "load", "run_case", "write_module"]

"""Report templates: the reports a workflow produces, filled by code from the results.

The rulebook's code decides each case; a report template, saved by the expert, says what report follows. Nothing
in a report is written by a model at run time: every figure and every line comes from the results.

Case reports (one per case, optionally only for some results) take the message placeholders:
  {any input, derived value or decision id}, {outcome}, {reasons}
Run reports (one per run of a file or sheet) take figures over all the cases:
  {total}                   how many cases
  {count:RESULT}            how many cases got RESULT            {percent:RESULT}  the same as a share
  {sum:VALUE}               the sum of a numeric value           {sum:VALUE:RESULT} over the cases with RESULT
  {cases:RESULT}            a table of the cases with RESULT (or {cases:all}), with the reason for each
  {outcomes}                a table: each result, how many, what share
Both take {date}, {workflow} and {version}.
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from decimal import Decimal, InvalidOperation

from .ir import ReportTemplate, Workflow
from .messages import reasons

_PH = re.compile(r"\{([a-z][a-z0-9_]*)(?::([a-z0-9_]+))?(?::([a-z0-9_]+))?\}")
COMMON = {"date", "workflow", "version"}
CASE_SPECIAL = {"outcome", "reasons"}
RUN_WORDS = {"total", "outcomes"}
RUN_FUNCS = {"count", "percent", "sum", "cases"}


def unknown_placeholders(wf: Workflow, t: ReportTemplate) -> list[str]:
    """Placeholders the rulebook cannot fill, written as they appear."""
    values, results = wf.value_names(), set(wf.final_outcomes()) | {o.id for o in wf.outcomes}
    bad = []
    for m in _PH.finditer(f"{t.title}\n{t.body}"):
        name, a, b = m.groups()
        ok = name in COMMON
        if t.scope == "case":
            ok = ok or (a is None and (name in values or name in CASE_SPECIAL))
        else:
            ok = ok or (name in RUN_WORDS and a is None)
            ok = ok or (name in ("count", "percent") and a in results and b is None)
            ok = ok or (name == "cases" and (a in results or a == "all") and b is None)
            ok = ok or (name == "sum" and a in values and (b is None or b in results))
        if not ok:
            bad.append(m.group(0))
    return sorted(set(bad))


def _num(v) -> Decimal | None:
    try:
        return Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _fmt(d: Decimal) -> str:
    return f"{d:,.2f}".rstrip("0").rstrip(".") if d != d.to_integral() else f"{d:,.0f}"


def _md(text) -> str:
    return str(text).replace("|", "/").replace("\n", " ")


def _cases_table(wf: Workflow, rows: list[dict], results: list[dict], which: str) -> str:
    cols = [i.id for i in wf.inputs][:3]
    picked = [(k, rows[k], r) for k, r in enumerate(results) if which == "all" or r.get("outcome") == which]
    if not picked:
        return "_none_"
    head = "| # | " + " | ".join(cols) + " | result | why |\n|" + "---|" * (len(cols) + 3)
    lines = [f"| {k + 1} | " + " | ".join(_md(row.get(c, "")) for c in cols)
             + f" | {_md(r.get('outcome', ''))} | {_md(reasons(r) or r.get('reason', ''))} |" for k, row, r in picked]
    return head + "\n" + "\n".join(lines)


def render_run(t: ReportTemplate, wf: Workflow, rows: list[dict], results: list[dict], version: int | None = None,
               today: dt.date | None = None) -> tuple[str, str]:
    """(title, Markdown body) of a run report over all the cases."""
    counts = Counter(str(r.get("outcome")) for r in results)
    total = len(results)
    common = {"date": (today or dt.date.today()).isoformat(), "workflow": wf.meta.name, "version": str(version or wf.version)}

    def value(m: re.Match) -> str:
        name, a, b = m.groups()
        if name in common and a is None:
            return common[name]
        if name == "total":
            return str(total)
        if name == "count":
            return str(counts.get(a, 0))
        if name == "percent":
            return f"{100 * counts.get(a, 0) / total:.0f}%" if total else "0%"
        if name == "sum":
            nums = [_num((r.get("values") or {}).get(a)) for r in results if b is None or r.get("outcome") == b]
            return _fmt(sum((n for n in nums if n is not None), Decimal(0)))
        if name == "cases":
            return _cases_table(wf, rows, results, a)
        if name == "outcomes":
            lines = [f"| {_md(o)} | {n} | {100 * n / total:.0f}% |" for o, n in counts.most_common()] if total else []
            return "| result | cases | share |\n|---|---|---|\n" + "\n".join(lines)
        return m.group(0)

    return _PH.sub(value, t.title), _PH.sub(value, t.body)


def render_case(t: ReportTemplate, wf: Workflow, result: dict, version: int | None = None,
                today: dt.date | None = None) -> tuple[str, str]:
    """(title, Markdown body) of a report about one case."""
    values = {k: "" if v is None else str(v) for k, v in (result.get("values") or {}).items()}
    values.update(outcome=str(result.get("outcome", "")), reasons=reasons(result),
                  date=(today or dt.date.today()).isoformat(), workflow=wf.meta.name, version=str(version or wf.version))

    def fill(text: str) -> str:
        return _PH.sub(lambda m: values.get(m.group(1), m.group(0)) if m.group(2) is None else m.group(0), text)

    return fill(t.title), fill(t.body)


def applies(t: ReportTemplate, result: dict) -> bool:
    return t.scope == "case" and (not t.outcomes or result.get("outcome") in t.outcomes)

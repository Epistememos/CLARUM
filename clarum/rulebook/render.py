"""Human-readable rulebook (Markdown) generated from the model."""
from __future__ import annotations

from .catalog import describe
from .ir import CERTAINTY_HELP, SYSTEM_OUTCOMES, Workflow

POLICY_TEXT = {
    "unique": "Exactly one rule must apply. If none or several apply, the case is escalated.",
    "first": "Rules are checked in order; the first one that applies wins. If none applies, the case is escalated.",
    "collect": "Every rule that applies adds its result to a list (the list may be empty).",
}
MARK = {"confirmed": "", "stated": "", "inferred": " *(to confirm)*", "suggested": " *(suggested)*"}


def _cond(when: list[str]) -> str:
    if not when:
        return "*always (otherwise)*"
    return " *and* ".join(f"`{w}`" for w in when)


def _cell(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ")


def rulebook_markdown(wf: Workflow, for_tester: bool = False) -> str:
    m = (lambda c: "") if for_tester else (lambda c: MARK.get(c, ""))
    out: list[str] = [f"# {wf.meta.name}", ""]
    if wf.meta.purpose:
        out += [wf.meta.purpose, ""]
    if not for_tester:
        out += [f"*Model version {wf.version}.*", ""]

    out += ["## 1. Input contract", "", "Each case processed by this workflow is one record with these fields.", "",
            "| Field | Type | Required | Allowed values / unit | Meaning |", "|---|---|---|---|---|"]
    for i in wf.inputs:
        allowed = ", ".join(i.allowed_values) if i.allowed_values else i.unit
        out.append(f"| `{i.id}`{m(i.certainty)} | {i.type} | {'yes' if i.required else 'no'} | {_cell(allowed)} | {_cell(i.description)} |")
    out.append("")
    looked_up = [i for i in wf.inputs if i.lookup]
    if looked_up and not for_tester:
        out += ["Looked up just before the rules run, unless the record already has a value. What cannot be found stays empty:", ""]
        out += [f"- `{i.id}`: {describe(i.lookup)}" for i in looked_up] + [""]

    out += ["## 2. Definitions", ""]
    for t in wf.terms:
        maps = f" (see {', '.join(f'`{x}`' for x in t.maps_to)})" if t.maps_to else ""
        out.append(f"- *{t.name}*{m(t.certainty)}: {t.definition}{maps}")
    for d in wf.derived:
        out.append(f"- `{d.id}`{m(d.certainty)} ({d.type}) = `{d.expression}`. {d.description}")
    if not wf.terms and not wf.derived:
        out.append("*None yet.*")
    out.append("")

    out += ["## 3. Decisions", ""]
    for n, d in enumerate(wf.decisions, 1):
        final = " — *final decision*" if d.id == wf.meta.final_decision else ""
        out += [f"### 3.{n} {d.question} (`{d.id}`){final}{m(d.certainty)}", "",
                f"Possible results: {', '.join(f'`{o}`' for o in d.outputs)}. {POLICY_TEXT[d.hit_policy]}", "",
                "| # | Rule | When | Then | Why |", "|---|---|---|---|---|"]
        for k, r in enumerate(d.rules, 1):
            out.append(f"| {k} | `{r.id}`{m(r.certainty)} | {_cell(_cond(r.when))} | `{r.output}` | {_cell(r.explanation or r.description)} |")
        out.append("")

    if wf.judgments:
        out += ["## 4. Judgment steps", "", "These steps need a human (or an LLM under supervision) to decide, using the criteria below.", ""]
        for j in wf.judgments:
            out += [f"### {j.question} (`{j.id}`){m(j.certainty)}", "", "Criteria:"]
            out += [f"- {c}" for c in j.criteria]
            out += ["", f"Looks at: {', '.join(f'`{x}`' for x in j.inputs) or '-'}. Possible answers: {', '.join(f'`{o}`' for o in j.outputs)}.", ""]

    out += ["## 5. Outcomes", ""]
    for o in wf.outcomes:
        out.append(f"- `{o.id}`{m(o.certainty)} — action: {o.action}. {o.meaning or o.description}")
        if o.message is not None and not for_tester:
            out.append(f"  - message to {o.message.to or '?'}: *{o.message.subject}*")
            out += [f"    > {line}" if line else "    >" for line in o.message.body.splitlines()]
    for k, v in SYSTEM_OUTCOMES.items():
        out.append(f"- `{k}` — {v}")
    out.append("")

    if for_tester:
        return "\n".join(out)

    if wf.reports:  # inside section 5: what the workflow produces besides each result
        out += ["Reports this workflow produces (filled by code from the results):", ""]
        for r in wf.reports:
            scope = "one per run" if r.scope == "run" else ("one per case" + (f" with {', '.join(r.outcomes)}" if r.outcomes else ""))
            out.append(f"- `{r.id}` *{r.title}*: {scope}" + (f", for {r.audience}" if r.audience else ""))
        out.append("")

    pending = [(k, e) for k, e in wf.elements() if e.certainty in ("inferred", "suggested")]
    out += ["## 6. Traceability", ""]
    out += [f"- *{c}*: {h}" for c, h in CERTAINTY_HELP.items()]
    if pending:
        out += ["", "Still open:"] + [f"- {k} `{e.id}` ({e.certainty})" for k, e in pending]
    out.append("")
    if wf.rejected:
        out += ["## 7. Rejected suggestions", ""] + [f"- {r.summary} — *{r.reason}*" for r in wf.rejected] + [""]
    if wf.tests:
        out += ["## 8. Regression tests", "", f"{len(wf.tests)} validated test cases.", "",
                "| Case | Kind | Expected | Covers |", "|---|---|---|---|"]
        out += [f"| {_cell(t.name)} | {t.kind} | `{t.expected_outcome}` | {', '.join(t.covers)} |" for t in wf.tests]
    return "\n".join(out)

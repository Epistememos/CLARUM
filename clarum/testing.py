"""Test rounds.

1. An independent tester model reads ONLY the written rulebook and writes test
   cases (normal, boundary, invalid input, missing data, traps) with its
   predicted outcome.
2. The compiled code runs every case.
3. The interviewer model (who knows what the expert intended) judges each case.
4. Disagreements become questions for the expert, one at a time.
5. The expert approves the round: the cases become the regression suite.
"""
from __future__ import annotations

import json
import re

from . import compiler, prompts
from .engine import (Question, Session, TestRun, _dialogue, _llm, _model_json, _names, interviewer_turn,
                     refresh_analysis, trace_call)
from .ir import SYSTEM_OUTCOMES, TestCase
from .render import rulebook_markdown


def _parse_obj(text: str) -> dict:
    try:
        v = json.loads(text or "{}")
        return v if isinstance(v, dict) else {}
    except json.JSONDecodeError:
        return {}


def _execute(s: Session, cases: list[dict]) -> None:
    module = compiler.load(compiler.compile_workflow(s.workflow))
    for c in cases:
        jv = c.get("judgment_values") or {}
        judge = (lambda node, q, crit, inputs, outs, jv=jv: jv.get(node)) if jv else None
        try:
            res = module.run(c["record"], judge=judge)
        except Exception as e:  # never let one bad case break the round
            res = {"outcome": "ERROR", "status": "error", "reason": str(e), "trace": []}
        c["actual_outcome"] = res["outcome"] if isinstance(res["outcome"], str) else json.dumps(res["outcome"])
        c["actual_status"] = res["status"]
        c["actual_reason"] = res["reason"]
        c["fired"] = sorted({rid for t in res["trace"] for rid in t.get("matched", [])})


def _tester_cases(s: Session, extra: str = "") -> list[dict]:
    llm = _llm(s)
    user = f"<rulebook>\n{rulebook_markdown(s.workflow, for_tester=True)}\n</rulebook>"
    if extra:
        user += f"\n\n<request>\n{extra}\n</request>"
    out = llm.call(purpose="tester", system=prompts.TESTER_SYSTEM, user=user, schema=prompts.TESTER_SCHEMA,
                   model=s.settings.tester_model)
    trace_call(s, llm, "tester reads only the rulebook" if not extra else "tester targets uncovered rules")
    cases = []
    for raw in out.get("cases", []):
        cases.append({
            "name": raw.get("name", "case"), "kind": raw.get("kind", "normal"),
            "record": _parse_obj(raw.get("record_json")), "judgment_values": _parse_obj(raw.get("judgment_values_json")),
            "predicted_outcome": raw.get("predicted_outcome", ""), "predicted_rules": raw.get("predicted_rules", []),
            "reasoning": raw.get("reasoning", ""), "ambiguity": raw.get("ambiguity", ""),
        })
    return cases


def all_rule_ids(s: Session) -> list[str]:
    return [r.id for d in s.workflow.decisions for r in d.rules]


def run_test_round(s: Session) -> None:
    n = len(s.test_runs) + 1
    cases = _tester_cases(s)
    _execute(s, cases)
    kinds = {}
    for c in cases:
        kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
    s.trace("action", "write test cases", [f"{len(cases)} cases: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in kinds.items())])

    fired = {rid for c in cases for rid in c["fired"]}
    missing = [rid for rid in all_rule_ids(s) if rid not in fired]
    if missing:  # every branch must be exercised at least once
        rules = {r.id: r for d in s.workflow.decisions for r in d.rules}
        req = "No case so far makes these rules apply. Write cases that do:\n" + "\n".join(
            f"- {rid}: when {' AND '.join(rules[rid].when) or 'always'} -> {rules[rid].output}" for rid in missing)
        more = _tester_cases(s, req)
        _execute(s, more)
        cases += more

    for i, c in enumerate(cases, 1):
        c["name"] = f"R{n}.{i:02d} {c['name']}"
    fired_now, untested_now = coverage_of(s, cases)
    s.trace("check", "compile and run the cases", [f"{len(cases)} cases · {len(fired_now)} of {len(fired_now) + len(untested_now)} rules exercised"])

    # the interviewer judges against the expert's intent
    llm = _llm(s)
    brief = [{k: c[k] for k in ("name", "kind", "record", "judgment_values", "predicted_outcome", "predicted_rules", "ambiguity",
                               "actual_outcome", "actual_status", "actual_reason")} for c in cases]
    user = (f"<workflow_model>\n{_model_json(s.workflow)}\n</workflow_model>\n\n"
            f"<expert_transcript>\n{_dialogue(s, 40)}\n</expert_transcript>\n\n"
            f"<cases>\n{json.dumps(brief, default=str)}\n</cases>")
    out = llm.call(purpose="judge", system=prompts.JUDGE_SYSTEM, user=user, schema=prompts.JUDGE_SCHEMA)
    trace_call(s, llm, "judge against your intent")
    verdicts = {v["case"]: v for v in out.get("verdicts", [])}
    for c in cases:
        v = verdicts.get(c["name"], {})
        if not v:
            # the judge skipped it: agree only when tester and code agree
            agree = c["predicted_outcome"] == c["actual_outcome"]
            v = {"verdict": "agree" if agree else "needs_expert", "intended_outcome": c["actual_outcome"],
                 "explanation": "not judged", "fix_suggestion": "",
                 "question_for_expert": f"For case '{c['name']}', the code says {c['actual_outcome']} but an independent reading says {c['predicted_outcome']}. Which is right?",
                 "targets": c["fired"]}
        c.update({k: v.get(k, "") for k in ("verdict", "intended_outcome", "explanation", "fix_suggestion", "question_for_expert")})
        c["targets"] = v.get("targets", []) or c["fired"]
        c["review"] = "open" if c["verdict"] != "agree" else "ok"

    s.test_runs.append(TestRun(round=n, cases=cases, summary=out.get("summary", "")))
    by_verdict = {}
    for c in cases:
        by_verdict[c["verdict"]] = by_verdict.get(c["verdict"], 0) + 1
    s.trace("action", "compare tester, code and intent", [" · ".join(f"{v} {k.replace('_', ' ')}" for k, v in by_verdict.items())])
    s.review_queue = [c["name"] for c in cases if c["review"] == "open"]
    agreed = len(cases) - len(s.review_queue)
    s.say(f"Test round {n}: {len(cases)} cases, {agreed} agreed, {len(s.review_queue)} to review with you. "
          f"{out.get('summary', '')}", "system")
    if s.review_queue:
        s.phase = "test_review"
        _ask_next_review(s)
    else:
        s.phase = "testing"
        s.say("All cases agree. Review the round in the Tests tab and approve it to make it the regression suite.", "system")


def _case(s: Session, name: str) -> dict | None:
    for c in s.test_runs[-1].cases if s.test_runs else []:
        if c["name"] == name:
            return c
    return None


def _ask_next_review(s: Session) -> None:
    while s.review_queue:
        c = _case(s, s.review_queue[0])
        if c is None:
            s.review_queue.pop(0)
            continue
        label = {"tester_misread": "The rulebook wording was misunderstood",
                 "logic_mismatch": "The code may not do what you intended",
                 "needs_expert": "I need your decision"}.get(c["verdict"], "Please check")
        if c.get("still_wrong"):
            label = f"Still wrong after the update: you said the correct result is `{c['expected_by_expert']}`"
        record = ", ".join(f"{k}={v}" for k, v in c["record"].items())
        text = (f"{label}. Case *{c['name']}* ({c['kind']})\n\nRecord: {record}\n\n"
                f"Code result: `{c['actual_outcome']}` ({c['actual_reason']}). Independent reading predicted: "
                f"`{c['predicted_outcome']}`.\n\n{c['question_for_expert'] or c['explanation']}")
        if c["fix_suggestion"]:
            text += f"\n\nProposed fix: {c['fix_suggestion']}"
        options = [f"Correct result is {c['actual_outcome']}"]
        if c["predicted_outcome"] != c["actual_outcome"]:
            options.append(f"Correct result is {c['predicted_outcome']}")
        if c["fix_suggestion"]:
            options.append("Apply the proposed fix")
        s.question = Question(text=text, options=options, targets=list(c.get("targets", [])), kind="test_review", ref=c["name"])
        s.say(text)
        return
    s.question = None
    rerun(s)
    if _reopen_mismatches(s):
        return
    s.phase = "testing"
    s.say("Review finished and all cases were re-run on the updated code. Check the Tests tab, then approve the round "
          "(or run another round).", "system")


def _expected_from_answer(s: Session, c: dict, text: str) -> str | None:
    """The outcome the expert says is right for this case, or None when the answer does not say."""
    t = text.strip()
    m = re.fullmatch(r"correct result is (\S+)", t, re.I)
    if m:
        return m.group(1)
    if t.lower() == "apply the proposed fix":
        return c.get("intended_outcome") or None
    known = set(s.workflow.final_outcomes()) | set(SYSTEM_OUTCOMES) | {c["actual_outcome"], c["predicted_outcome"]}
    said = {o for o in known if o and _names(t, o.lower())}
    return said.pop() if len(said) == 1 else None


def _reopen_mismatches(s: Session) -> int:
    """Cases whose code result is not what the expert said go back to the expert, never into the suite."""
    cases = s.test_runs[-1].cases if s.test_runs else []
    wrong = [c for c in cases if c.get("expected_by_expert") and c["actual_outcome"] != c["expected_by_expert"]]
    for c in wrong:
        c["review"], c["still_wrong"] = "open", True
    if wrong:
        s.review_queue = [c["name"] for c in wrong]
        s.phase = "test_review"
        s.trace("check", "compare with your answers", [f"{c['name']}: code says {c['actual_outcome']}, you said "
                                                       f"{c['expected_by_expert']}" for c in wrong[:5]])
        s.say(f"{len(wrong)} case(s) still do not give the result you said. I will ask about each again.", "system")
        _ask_next_review(s)
    return len(wrong)


def answer_review(s: Session, text: str) -> None:
    c = _case(s, s.question.ref) if s.question else None
    if c is not None:
        note = (f"The expert is reviewing test case '{c['name']}': record {json.dumps(c['record'])}, code result "
                f"{c['actual_outcome']} ({c['actual_reason']}), tester prediction {c['predicted_outcome']}, your verdict "
                f"{c['verdict']}: {c['explanation']}. Proposed fix: {c['fix_suggestion'] or 'none'}. Update the model so the "
                f"code produces what the expert says is correct, and/or clarify descriptions/explanations so the rulebook "
                f"cannot be misread. Ask a question only if the expert's answer is unclear.")
        before = s.workflow.version
        interviewer_turn(s, text, note)
        c["review"] = "resolved"
        c["expert_answer"] = text
        c["expected_by_expert"] = _expected_from_answer(s, c, text) or c.get("expected_by_expert")
        c["still_wrong"] = False
        c["model_changed"] = s.workflow.version != before
        if s.review_queue and s.review_queue[0] == c["name"]:
            s.review_queue.pop(0)
        if s.question is not None and s.question.kind == "interview":
            return  # the interviewer needs a clarification first; the queue resumes afterwards
    _ask_next_review(s)


def rerun(s: Session) -> None:
    if s.test_runs:
        _execute(s, s.test_runs[-1].cases)


def coverage_of(s: Session, cases: list[dict]) -> tuple[set[str], list[str]]:
    fired = {rid for c in cases for rid in c.get("fired", [])}
    return fired, [rid for rid in all_rule_ids(s) if rid not in fired]


def approve_round(s: Session) -> bool:
    """The expert approves the current behaviour: cases become the regression suite.

    Refused while a case gives a different result from the one the expert said is right: those go back to review.
    """
    if not s.test_runs:
        return False
    rerun(s)
    if _reopen_mismatches(s):
        return False
    run = s.test_runs[-1]
    tests = []
    for i, c in enumerate(run.cases, 1):
        if c.get("actual_status") == "error":
            continue
        tests.append(TestCase(id=f"t{run.round}_{i:02d}", name=c["name"], kind=c["kind"], record=c["record"],
                              judgment_values=c.get("judgment_values") or {}, expected_outcome=c["actual_outcome"],
                              covers=c.get("fired", []), note=c.get("expert_answer", "")))
    s.workflow.tests = tests
    s.workflow.version += 1
    s.trace("action", "save regression suite", [f"{len(tests)} tests · model v{s.workflow.version}"])
    s.question = None
    s.review_queue = []
    s.phase = "complete"
    refresh_analysis(s)
    _, untested = coverage_of(s, run.cases)
    msg = f"Approved: {len(tests)} regression tests saved with model version {s.workflow.version}."
    if untested:
        msg += f" Warning: these rules are not covered by any test: {', '.join(untested)}."
    s.say(msg + " You can now export the rulebook, code and knowledge graph.", "system")
    return True

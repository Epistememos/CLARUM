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
from collections import Counter

from ..llm import prompts
from ..rulebook import compiler
from ..rulebook.ir import SYSTEM_OUTCOMES, TestCase
from ..rulebook.render import rulebook_markdown
from . import guard
from .context import ask, dialogue, model_json
from .interviewer import interviewer_turn
from .phases import move
from .session import Case, Question, Session, TestRun, refresh_analysis


def _parse_obj(text: str) -> dict:
    try:
        v = json.loads(text or "{}")
        return v if isinstance(v, dict) else {}
    except json.JSONDecodeError:
        return {}


def _execute(s: Session, cases: list[Case]) -> None:
    module = compiler.load(compiler.compile_workflow(s.workflow))
    for c in cases:
        res = compiler.run_case(module, c.record, c.judgment_values)
        c.actual_outcome = res["outcome"] if isinstance(res["outcome"], str) else json.dumps(res["outcome"])
        c.actual_status, c.actual_reason = res["status"], res["reason"]
        c.fired = sorted({rule for step in res["trace"] for rule in step.get("matched", [])})


def _tester_cases(s: Session, extra: str = "") -> list[Case]:
    user = f"<rulebook>\n{rulebook_markdown(s.workflow, for_tester=True)}\n</rulebook>"
    if extra:
        user += f"\n\n<request>\n{extra}\n</request>"
    out = ask(s, "tester targets uncovered rules" if extra else "tester reads only the rulebook", purpose="tester",
              system=prompts.TESTER_SYSTEM, user=user, schema=prompts.TESTER_SCHEMA, model=s.settings.tester_model)
    plain = ("name", "kind", "predicted_outcome", "predicted_rules", "reasoning", "ambiguity")
    return [Case(**{k: raw[k] for k in plain if k in raw}, record=_parse_obj(raw.get("record_json")),
                 judgment_values=_parse_obj(raw.get("judgment_values_json"))) for raw in out.get("cases", [])]


def all_rule_ids(s: Session) -> list[str]:
    return [r.id for d in s.workflow.decisions for r in d.rules]


def _write_and_run(s: Session, n: int) -> list[Case]:
    """The cases of round n, with what the code answers. A second request covers the rules the first one missed."""
    cases = _tester_cases(s)
    _execute(s, cases)
    kinds = Counter(c.kind for c in cases)
    s.trace("action", "write test cases", [f"{len(cases)} cases: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in kinds.items())])

    _, missing = coverage_of(s, cases)
    if missing:
        rules = {r.id: r for d in s.workflow.decisions for r in d.rules}
        more = _tester_cases(s, "No case so far makes these rules apply. Write cases that do:\n" + "\n".join(
            f"- {rid}: when {' AND '.join(rules[rid].when) or 'always'} -> {rules[rid].output}" for rid in missing))
        _execute(s, more)
        cases += more

    for i, c in enumerate(cases, 1):
        c.name = f"R{n}.{i:02d} {c.name}"
    fired, untested = coverage_of(s, cases)
    s.trace("check", "compile and run the cases", [f"{len(cases)} cases · {len(fired)} of {len(fired) + len(untested)} rules exercised"])
    return cases


def _judge(s: Session, cases: list[Case]) -> str:
    """The interviewer, who knows what the expert meant, compares prediction and result. Returns its summary."""
    shown = {"name", "kind", "record", "judgment_values", "predicted_outcome", "predicted_rules", "ambiguity",
             "actual_outcome", "actual_status", "actual_reason"}
    user = (f"<workflow_model>\n{model_json(s.workflow)}\n</workflow_model>\n\n"
            f"<expert_transcript>\n{dialogue(s, 40)}\n</expert_transcript>\n\n"
            f"<cases>\n{json.dumps([c.model_dump(include=shown) for c in cases], default=str)}\n</cases>")
    out = ask(s, "judge against your intent", purpose="judge", system=prompts.JUDGE_SYSTEM, user=user, schema=prompts.JUDGE_SCHEMA)
    verdicts = {v["case"]: v for v in out.get("verdicts", [])}
    for c in cases:
        v = verdicts.get(c.name)
        if v:
            for k in ("verdict", "intended_outcome", "explanation", "fix_suggestion", "question_for_expert"):
                setattr(c, k, v.get(k, ""))
            c.targets = v.get("targets") or c.fired
        else:  # skipped by the judge: agree only when tester and code do
            c.verdict = "agree" if c.predicted_outcome == c.actual_outcome else "needs_expert"
            c.intended_outcome, c.explanation, c.targets = c.actual_outcome, "not judged", c.fired
            c.question_for_expert = (f"For case '{c.name}', the code says {c.actual_outcome} but an independent reading "
                                     f"says {c.predicted_outcome}. Which is right?")
        c.review = "ok" if c.verdict == "agree" else "open"
    s.trace("action", "compare tester, code and intent",
            [" · ".join(f"{v} {k.replace('_', ' ')}" for k, v in Counter(c.verdict for c in cases).items())])
    return out.get("summary", "")


def run_test_round(s: Session) -> None:
    n = len(s.test_runs) + 1
    cases = _write_and_run(s, n)
    summary = _judge(s, cases)
    s.test_runs.append(TestRun(round=n, cases=cases, summary=summary))
    s.review_queue = [c.name for c in cases if c.review == "open"]
    s.say(f"Test round {n}: {len(cases)} cases, {len(cases) - len(s.review_queue)} agreed, {len(s.review_queue)} to review with you. "
          f"{summary}", "system")
    if s.review_queue:
        move(s, "cases_to_review")
        ask_next_review(s)
    else:
        move(s, "cases_agreed")
        s.say("All cases agree. Review the round in the Tests tab and approve it to make it the regression suite.", "system")


def _case(s: Session, name: str) -> Case | None:
    for c in s.test_runs[-1].cases if s.test_runs else []:
        if c.name == name:
            return c
    return None


def ask_next_review(s: Session) -> None:
    while s.review_queue:
        c = _case(s, s.review_queue[0])
        if c is None:
            s.review_queue.pop(0)
            continue
        label = {"tester_misread": "The rulebook wording was misunderstood",
                 "logic_mismatch": "The code may not do what you intended",
                 "needs_expert": "I need your decision"}.get(c.verdict, "Please check")
        if c.still_wrong:
            label = f"Still wrong after the update: you said the correct result is `{c.expected_by_expert}`"
        record = ", ".join(f"{k}={v}" for k, v in c.record.items())
        text = (f"{label}. Case *{c.name}* ({c.kind})\n\nRecord: {record}\n\n"
                f"Code result: `{c.actual_outcome}` ({c.actual_reason}). Independent reading predicted: "
                f"`{c.predicted_outcome}`.\n\n{c.question_for_expert or c.explanation}")
        if c.fix_suggestion:
            text += f"\n\nProposed fix: {c.fix_suggestion}"
        options = [f"Correct result is {c.actual_outcome}"]
        if c.predicted_outcome != c.actual_outcome:
            options.append(f"Correct result is {c.predicted_outcome}")
        if c.fix_suggestion:
            options.append("Apply the proposed fix")
        s.question = Question(text=text, options=options, targets=list(c.targets), kind="test_review", ref=c.name)
        s.say(text)
        return
    s.question = None
    rerun(s)
    if _reopen_mismatches(s):
        return
    move(s, "cases_agreed")
    s.say("Review finished and all cases were re-run on the updated code. Check the Tests tab, then approve the round "
          "(or run another round).", "system")


def _expected_from_answer(s: Session, c: Case, text: str) -> str | None:
    """The outcome the expert says is right for this case, or None when the answer does not say."""
    t = text.strip()
    m = re.fullmatch(r"correct result is (\S+)", t, re.I)
    if m:
        return m.group(1)
    if t.lower() == "apply the proposed fix":
        return c.intended_outcome or None
    known = set(s.workflow.final_outcomes()) | set(SYSTEM_OUTCOMES) | {c.actual_outcome, c.predicted_outcome}
    said = {o for o in known if o and guard.mentions(t, o.lower())}
    return said.pop() if len(said) == 1 else None


def _reopen_mismatches(s: Session) -> int:
    """Cases whose code result is not what the expert said go back to the expert, never into the suite."""
    cases = s.test_runs[-1].cases if s.test_runs else []
    wrong = [c for c in cases if c.expected_by_expert and c.actual_outcome != c.expected_by_expert]
    for c in wrong:
        c.review, c.still_wrong = "open", True
    if wrong:
        s.review_queue = [c.name for c in wrong]
        move(s, "cases_to_review")
        s.trace("check", "compare with your answers", [f"{c.name}: code says {c.actual_outcome}, you said "
                                                       f"{c.expected_by_expert}" for c in wrong[:5]])
        s.say(f"{len(wrong)} case(s) still do not give the result you said. I will ask about each again.", "system")
        ask_next_review(s)
    return len(wrong)


def answer_review(s: Session, text: str) -> None:
    c = _case(s, s.question.ref) if s.question else None
    if c is not None:
        note = (f"The expert is reviewing test case '{c.name}': record {json.dumps(c.record)}, code result "
                f"{c.actual_outcome} ({c.actual_reason}), tester prediction {c.predicted_outcome}, your verdict "
                f"{c.verdict}: {c.explanation}. Proposed fix: {c.fix_suggestion or 'none'}. Update the model so the "
                f"code produces what the expert says is correct, and/or clarify descriptions/explanations so the rulebook "
                f"cannot be misread. Ask a question only if the expert's answer is unclear.")
        before = s.workflow.version
        interviewer_turn(s, text, note)
        c.review = "resolved"
        c.expert_answer = text
        c.expected_by_expert = _expected_from_answer(s, c, text) or c.expected_by_expert
        c.still_wrong = False
        c.model_changed = s.workflow.version != before
        if s.review_queue and s.review_queue[0] == c.name:
            s.review_queue.pop(0)
        if s.question is not None and s.question.kind == "interview":
            return  # the interviewer needs a clarification first; the queue resumes afterwards
    ask_next_review(s)


def rerun(s: Session) -> None:
    if s.test_runs:
        _execute(s, s.test_runs[-1].cases)


def coverage_of(s: Session, cases: list[Case]) -> tuple[set[str], list[str]]:
    fired = {rid for c in cases for rid in c.fired}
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
        if c.actual_status == "error":
            continue
        tests.append(TestCase(id=f"t{run.round}_{i:02d}", name=c.name, kind=c.kind, record=c.record,
                              judgment_values=c.judgment_values, expected_outcome=c.actual_outcome,
                              covers=c.fired, note=c.expert_answer))
    s.workflow.tests = tests
    s.workflow.version += 1
    s.trace("action", "save regression suite", [f"{len(tests)} tests · model v{s.workflow.version}"])
    s.question = None
    s.review_queue = []
    move(s, "approved")
    refresh_analysis(s)
    _, untested = coverage_of(s, run.cases)
    msg = f"Approved: {len(tests)} regression tests saved with model version {s.workflow.version}."
    if untested:
        msg += f" Warning: these rules are not covered by any test: {', '.join(untested)}."
    s.say(msg + " You can now export the rulebook, code and knowledge graph.", "system")
    return True

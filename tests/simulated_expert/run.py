"""Interview the simulated expert with CLARUM, then score the result by code. Costs API money.

    .venv\\Scripts\\python -m tests.simulated_expert.run --runs 1

Each run: CLARUM (default settings) interviews the expert until the core rulebook is complete, the turn limit, or
the budget. Then both rulebooks are compiled and run on the same records:
- agreement: the answer key's boundary cases (from CLARUM's own case generator), same outcome or not;
- planted gaps: the records in expert.GAPS, all must match for a gap to count as caught.
Nothing is saved to data/: the sessions live only in the results files.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

from clarum.config import Settings
from clarum.interview import Session, blocking_issues, handle_expert_message, refresh_analysis
from clarum.llm.client import BudgetExceeded, LLMError
from clarum.rulebook import analysis, compiler

from .answer_key import accountable_plan
from .expert import BASE, GAPS, OPENING, SimulatedExpert

OUT = Path(__file__).resolve().parent / "results"


def interview(max_turns: int, settings: Settings, expert: SimulatedExpert, log) -> tuple[Session, str]:
    s = Session(settings=settings, title="simulated expert: accountable plan")
    dialogue = [("expert", OPENING)]
    nudges = 0
    try:
        handle_expert_message(s, OPENING)
        for _ in range(max_turns):
            if s.phase != "clarify":
                return s, "core complete" if s.phase == "best_practices" else f"phase {s.phase}"
            q = s.question
            if q is None:  # the interviewer stopped asking while something still blocks: offer help, twice at most
                if nudges == 2:
                    return s, "stalled: no question while blocking issues remain"
                nudges += 1
                text = "Is there anything else you need from me?"
            else:
                dialogue += [("clarum", m.text) for m in s.transcript if m.role == "clarum" and m.turn == s.turn]
                text = expert.answer(dialogue, q.text, q.why, q.options)
            dialogue.append(("expert", text))
            log(f"  turn {s.turn}: {('Q: ' + q.text[:160]) if q else '(no question)'}\n           A: {text[:200]}")
            handle_expert_message(s, text)
        return s, "core complete" if s.phase == "best_practices" else f"turn limit ({max_turns})"
    except BudgetExceeded as e:
        return s, f"budget reached: {e}"
    except LLMError as e:
        return s, f"API error: {e}"


def score(s: Session) -> dict:
    key = accountable_plan()
    key_code = compiler.load(compiler.compile_workflow(key))
    try:
        mine = compiler.load(compiler.compile_workflow(s.workflow))
    except Exception as e:
        return {"compiled": False, "error": str(e)}

    def same(record: dict) -> tuple[bool, str, str]:
        want = key_code.run(record)["outcome"]
        got = mine.run(record)["outcome"]
        got = got if isinstance(got, str) else json.dumps(got)
        return want == got, want, got

    # the answer key's boundary cases, written as they appear in her spreadsheet (yes/no, ISO dates, plain numbers);
    # a report filed before the expense cannot happen, so it is left out
    cell = lambda v: ("yes" if v else "no") if isinstance(v, bool) else v.isoformat() if isinstance(v, dt.date) else str(v)  # noqa: E731
    cases = [{k: cell(v) for k, v in c.items()} for c in analysis._samples(analysis._candidates(key))
             if c["report_date"] >= c["expense_date"]]
    by_outcome: dict[str, list[int]] = {}
    wrong = []
    for c in cases:
        ok, want, got = same(c)
        by_outcome.setdefault(want, [0, 0])[0 if ok else 1] += 1
        if not ok and len(wrong) < 8:
            wrong.append({"record": c, "answer_key": want, "clarum": got})
    agree = sum(v[0] for v in by_outcome.values())

    gaps = []
    for name, what, records in GAPS:
        results = [same({**BASE, **r}) for r in records]
        gaps.append({"gap": name, "what": what, "caught": all(ok for ok, _, _ in results),
                     "records": [{"delta": r, "answer_key": w, "clarum": g} for r, (_, w, g) in zip(records, results)]})

    wf = s.workflow
    return {
        "compiled": True,
        "agreement": round(agree / len(cases), 4), "cases": len(cases),
        "by_answer_key_outcome": {k: {"agree": v[0], "differ": v[1]} for k, v in by_outcome.items()},
        "examples_that_differ": wrong,
        "gaps_caught": sum(g["caught"] for g in gaps), "gaps_total": len(gaps), "gaps": gaps,
        "inputs_match": sorted(i.id for i in wf.inputs) == sorted(i.id for i in key.inputs),
        "clarum_inputs": [i.id for i in wf.inputs],
        "clarum_rules": {d.id: [f"{r.id}: {' and '.join(r.when) or 'always'} -> {r.output}" for r in d.rules] for d in wf.decisions},
        "still_inferred": sorted(e.id for _, e in wf.elements() if e.certainty == "inferred"),
        "blocking_left": [i["message"] for i in blocking_issues(s)],
    }


def rescore() -> None:
    """Score every saved run again from the rulebook it stored (after a scoring fix). No API calls."""
    from clarum.rulebook.ir import Workflow
    for p in sorted(OUT.glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        s = Session()
        s.workflow = Workflow.model_validate(r["rulebook"])
        refresh_analysis(s)
        before = r["score"].get("agreement")
        r["score"] = score(s)
        p.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{p.name}: agreement {before} -> {r['score'].get('agreement')}, gaps {r['score'].get('gaps_caught')}/7")


def main() -> None:
    if "--rescore" in sys.argv:
        return rescore()
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--max-turns", type=int, default=25)
    ap.add_argument("--expert-model", default="claude-sonnet-5-5")
    ap.add_argument("--interviewer-model", default=None, help="default: CLARUM's own default model")
    ap.add_argument("--style", default="cooperative", choices=["cooperative", "withholding"],
                    help="cooperative: answers what is asked; withholding: holds details back and writes carelessly")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    log = lambda m: print(m, flush=True)  # noqa: E731

    for n in range(args.runs):
        settings = Settings()  # CLARUM exactly as a user gets it: interviewer and budget defaults
        if args.interviewer_model:
            settings.model = settings.tester_model = args.interviewer_model
        expert = SimulatedExpert(args.expert_model, args.style)
        t0 = time.time()
        log(f"run {n + 1}: interviewer {settings.model} ({settings.effort}), expert {args.expert_model} ({args.style})")
        s, ended = interview(args.max_turns, settings, expert, log)
        result = {
            "when": dt.datetime.now().isoformat(timespec="seconds"),
            "interviewer": settings.model, "effort": settings.effort, "expert": args.expert_model, "style": args.style,
            "ended": ended, "expert_answers": sum(1 for m in s.transcript if m.role == "expert") - 1,
            "minutes": round((time.time() - t0) / 60, 1),
            "cost_usd": {"interviewer": s.ledger.total, "expert": expert.ledger.total},
            "score": score(s),
            "transcript": [{"role": m.role, "text": m.text, "kind": m.kind, "detail": m.detail} for m in s.transcript],
            "rulebook": json.loads(s.workflow.model_dump_json()),
        }
        tag = lambda m: m.replace("claude-", "").split("-")[0]  # noqa: E731  opus, sonnet, haiku
        path = OUT / f"{args.style}_{tag(settings.model)}-vs-{tag(args.expert_model)}_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
        path.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
        sc = result["score"]
        log(f"run {n + 1}: {ended} | {result['expert_answers']} answers | ${sum(result['cost_usd'].values()):.3f} | "
            + (f"agreement {sc['agreement']:.1%} on {sc['cases']} cases | gaps {sc['gaps_caught']}/{sc['gaps_total']}"
               if sc.get("compiled") else f"did not compile: {sc.get('error')}") + f" | {path.name}")


if __name__ == "__main__":
    sys.exit(main())

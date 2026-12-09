# CLARUM screenshots: a tour of the app

These screenshots come from the running app, using two demo sessions built from the expense-report example in
the tests (`scripts/demo_sessions.py`). The demo conversation was written by hand to show the flow. It is not
model output, and the demos made no API calls ($0.00).

To regenerate them:

```powershell
.venv\Scripts\python scripts\demo_sessions.py
.venv\Scripts\streamlit run app.py --server.port 8502
.venv\Scripts\python scripts\screenshots.py
```

---

## 1. Starting a new workflow

![new workflow](01_new_workflow.png)

**Sidebar (left)**
- **clarum**: app name and tagline.
- **session**: switch between interviews. Each interview is saved to disk after every step, so you can stop and
  pick it up later. "new workflow" starts a fresh one.
- **phase trail**: *describe / clarify / best practices / test / done*. The current phase is shown in rose.
- **cost bar**: money spent on this interview against its budget. Nothing more is sent once the budget is
  reached.
- **settings** (open by default on a new workflow):
  - *expert*: non-technical (plain language, concrete scenarios, no formulas) or technical (field names, types
    and formulas shown directly).
  - *domain*: compliance or operations. This tells the model which best practices are typical.
  - *interviewer model* / *tester model*: the model that runs the interview, and the separate model that tests
    the rulebook.
  - *effort*: how hard the model thinks per turn. Higher effort is more thorough and more expensive.
  - *budget per interview*: a hard spending stop.
  - *best-practice suggestions*: the maximum number of suggestions to review.
  - Below the visible part: *mask personal data* (emails, IBANs, card and phone numbers are masked before
    anything is sent), *web search for best practices*, and *refusal fallback*.
- **rose vine**: decoration.

**Main area**
- **title** (the workflow's name once you start), the **quote** and the **vine divider**.
- **empty chat**: instructions telling you to write everything you know about the workflow in your own words.
- **chat box** at the bottom: your first message is the free-text description.
- **tabs (right)**: empty until the interview starts.

---

## 2. Mid-interview: the conversation and the live rulebook

![interview and rulebook](02_interview_rulebook.png)

**Conversation (left column)**
- **you**: the expert's description.
- **clarum**: a short acknowledgement of what changed in the rulebook, then **one question**. Here it asks about
  a boundary: is an entertainment expense of *exactly* 200 EUR flagged? "200 or more" and "above 200" give
  different code, so it has to ask.
- **why this question** (italic, above the buttons): Clarum always explains why it is asking.
- **answer buttons**: one-click answers. You can always type a free answer in the chat box instead.

**Rulebook tab (right column)**
- The readable rulebook, rewritten after every answer:
  - *input contract*: every field a case must contain, with its type, whether it is required, and its allowed
    values.
  - *definitions*: the glossary and computed values, e.g. `days_late = days_between(expense_date, submission_date)`.
  - *decisions*: each decision table, with its rules, conditions, result and the reason for the rule.
  - *outcomes*: the final results and the action each one leads to.
  - *traceability*: elements that are still unconfirmed.
- *model version*: goes up with every change, so you always know which version you are looking at.

---

## 3. Checklist: what still blocks completion

![checklist](03_checklist.png)

- **Checked by code, not by the model.** The interview cannot end while anything is marked *blocking*.
- **blocking** (rose): here, `flag_entertainment` was *inferred*. Clarum assumed "200 or more" includes exactly
  200, and an assumption must be confirmed by the expert. That is exactly what the pending question asks.
- Other things the checklist catches:
  - **gaps**: a case where no rule says what to do, shown with a concrete example case.
  - **overlaps**: two rules that both apply when only one may.
  - **undefined names**, **invalid formulas**, **cycles**.
  - **rules that never fire**.
  - **suggestions** that haven't been accepted or rejected yet.
- **576 generated boundary cases per decision**: the code compiles the rulebook and runs it on values just
  below, at and just above every threshold, for every combination of inputs, including thresholds on computed
  values such as "more than 30 days late".

---

## 4. Graph: traceability at a glance

![graph](04_graph.png)

- Every element of the rulebook is a node: inputs (ovals), the glossary entry (note shape), computed values
  (boxes), decisions (hexagons), rules (rounded boxes) and outcomes (double octagons).
- **Arrows** point to what an element uses. For example, `reject_late` uses `days_late`, which uses
  `expense_date` and `submission_date`.
- **Fill shows certainty**:
  - *confirmed* (white): the expert explicitly confirmed it.
  - *stated* (dark, white border): the expert said it, and a word-for-word quote is recorded.
  - *inferred* (dashed rose): Clarum's assumption, still to be confirmed. Here, `flag_entertainment`.
  - *suggested* (rose): a proposed best practice not yet accepted.
- **export** produces the full version as an Obsidian vault: one note per rule and term, with links, the
  expert's source quote, and the same certainty colours in the graph view.

---

## 5. Code: the compiled workflow, run on a real record

![code and run](05_code_run.png)

- **try one record**: paste a case as JSON and press *run*. Here, a 250 EUR entertainment expense submitted 11
  days later.
- **result**: the outcome is `flag`, status `ok`, and the **reason** names the exact rules that fired
  (`receipt_check -> ok (rule receipt_ok); final_decision -> flag (rule flag_entertainment)`).
- **trace**: every step the code took. `days_late` was computed as 11, then each decision table was evaluated.
- Further down (not visible): **run a file**, which runs a whole CSV or Excel file (one case per row) and offers
  the results for download, and the **generated Python code** itself.
- This code is produced from the rulebook by a compiler, not by the model. The same rulebook always produces
  the same code, and the same input always gets the same answer. When no rule applies, rules conflict or data is
  missing, it returns `escalate` instead of guessing.

---

## 6. Log: every change and every cent

![log](06_log.png)

- **changes**: one row per change to the rulebook, with the turn, model version, who made it, the operation, the
  element and the reason. Nothing changes silently: a stated or confirmed rule cannot be modified unless the
  expert was just asked about it.
- **cost**: total spent. Below it (not visible) is one row per model call: model, tokens, web searches, cost and
  duration.
- **certainty legend**: what confirmed, stated, inferred and suggested mean.
- If the guardrails refuse a change the model proposed, the refusal and its reason appear at the top of this
  tab.

---

## 7. Tests: the independent test round, approved

![tests](07_tests.png)

**Conversation (left)**: the end of the test phase.
- *note*: a test round ran with 7 cases. 6 agreed and 1 needs the expert.
- **clarum** asks about the disagreement: should a late entertainment expense be flagged or rejected?
- **you**: "rejected. lateness always wins."
- *note*: the round was approved, and 7 regression tests were saved with model version 2.

**Tests tab (right)**
- How a round works: a **second model reads only the written rulebook**, without the conversation, and writes
  test cases with its predicted result. The compiled code runs each case. Clarum then compares both with what
  the expert intended.
- **table columns**:
  - *case*: the case name.
  - *kind*: `normal`, `boundary` (exactly on a threshold), `trap` (looks like it should go one way but the rules
    say otherwise), `invalid_input` (missing or wrong data), or `missing_data`.
  - *tester*: what the independent reader predicted.
  - *code*: what the code actually returned.
  - *verdict*: Clarum's judgment.
- **verdicts**:
  - *agree*: tester, code and expert intent all match.
  - *tester_misread*: the code is right but the wording misled the reader, so the rulebook text gets clarified.
    Here: the tester predicted `flag` for a late entertainment expense, but the rules are checked in order and
    lateness comes first.
  - *logic_mismatch* (not shown): the code is wrong, so a rule is fixed.
  - *needs_expert* (not shown): only the expert can decide.
- **coverage: 6 of 6 rules exercised**: every branch of the workflow is tested at least once. Rules that no case
  triggers are listed, and the tester is asked for extra cases aimed at them.
- **expandable rows**: each case's full record, the tester's reasoning, the code's explanation and the expert's
  answer.
- **regression suite**: approved cases become a pytest file exported with the code, so any future change to
  the rulebook is checked against them.

---

## 8. A real interview (live model, not a demo)

These four screenshots show an actual session run against the API, with Haiku 5.5 as the interviewer: an
**IT department annual expense audit (FY2026)**, described by the persona "Dana Whitfield, senior staff
accountant". The interview had 92 messages, reached the *done* phase, and cost **$0.043** in total.

Capture it again with `scripts\screenshots.py http://localhost:8502 <session id>`.

| | |
|---|---|
| ![real rulebook](real_rulebook.png) | **Rulebook**: the workflow "IT department annual expense audit (FY2026)", ledger accounts 6400–6475, sample-based summary. **Model version 31**: the rulebook was revised 31 times during the interview. Left: the end of the conversation, where Clarum asked about rule *order* (scope check before the auditor-conflict check) and the expert answered with one click. |
| ![real checklist](real_checklist.png) | **Checklist (0)**: nothing blocks. One warning remains: the input `posting_date` is collected but not used by any rule. That can be intentional (informational only), but it is worth knowing. The coverage check ran **3000** generated cases per decision, the cap. |
| ![real tests](real_tests.png) | **Tests**: 14 approved regression tests. The round summary shows the loop doing its job: 9 cases agreed, 2 were wording problems, and **one was a real logic error**. Case r1.07, an account (6476) just outside the audited range, was approved because no rule used the in-scope population. It was fixed with the expert before approval. |
| ![real graph](real_graph.png) | **Graph**: around 30 elements. Most are white (*confirmed* by the expert). `audit_result` is the final decision, linked to the checks it depends on (scope, auditor conflict, threshold, sampling, invoice/PO/payment matching). |

Things this real run revealed (worth improving next):
- The session title is the first 60 characters of the expert's first message. The workflow's own name would
  read better.
- With around 30 elements the graph gets dense. The Obsidian export is easier to explore.

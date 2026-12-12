# Progress

What was built, what is still broken, what comes next. Newest last.

## 2026-12-09

- First proof of concept (`2f37198`): the formal rulebook model, a whitelisted expression language, a
  deterministic compiler to Python, the completeness checklist, the interview engine with its guardrails, test
  rounds (an independent tester model, then a judge), and PDF and Obsidian export.
- Restyled the UI, added screenshots, and fixed coverage for thresholds on computed values such as "more than 30
  days late" (`bd6d458`).

## 2026-12-10

- Reworked the interface and added the shared asset map (ontology) across rulebooks (`8fdb87f`).
- Reviewed the whole project. The bugs found are listed under Open issues below.
- The chat now shows each step between your answer and the next question: the model call (tokens, cost,
  time), rulebook updates, checks, refused changes, test-round steps (`c84f09e`).
- Model calls return a reasoning summary, shown in the chat as a "thinking" step.
- Header: a rotating line from a public-domain poem. Ivy line art replaced the roses; the empty chat shows a
  five-petal flame lily.
- Screenshots retaken at 2x (1440×1280) for the new UI, and the tour text updated.

## 2026-12-12

- Asset categories (`91f990c`). Each rulebook names the asset it actually handles ("employee expense claim", "it
  ledger expense") and links it to a general category ("expense") with `kind_of`. The category connects every
  rulebook's version of the asset. The merge code checks the hierarchy (no loops, existing placements kept, missing
  categories created). Assets no rulebook uses any more are hidden. Exported vaults show "kind of" and "kinds".
- 3D graph (`91f990c`): drag to turn, drag a node to move it, shift-drag to pan, scroll to zoom, double-click to
  reset. It turns slowly when idle and stays still with reduced motion. Hand-drawn on a canvas, no 3D library.
- Simpler run instructions in the README, and this progress log (`91f990c`).

Not committed yet:

- Simulated expert test ([tests/simulated_expert](tests/simulated_expert/README.md)). A second model plays a
  fictional payroll compliance manager whose hidden rulebook comes from IRS Publication 463 (accountable plan
  expenses). Her opening description leaves out seven details on purpose. CLARUM interviews her, then code compares
  both compiled rulebooks on 960 boundary cases. Two expert styles: cooperative, and withholding (answers only part
  of each question, never volunteers, writes with typos, never says anything false).
- Results, 18 runs, $2.53 in total:

  | interviewer | expert | cooperative: agreement / gaps | withholding: agreement / gaps | cost per run |
  |---|---|---|---|---|
  | Opus 5.5 (default) | Sonnet 5.5 | 98.1-100% / 6-7 of 7 | 100% / 7 of 7 | $0.27-0.48 |
  | Haiku 5.5 | Sonnet 5.5 | 100% / 7 of 7 | 0-100% / 0-7 of 7 | $0.02-0.05 |
  | Haiku 5.5 | Haiku 5.5 | 93.3-100% / 6-7 of 7 | 0-87.8% / 0-3 of 7 | $0.01-0.02 |

- What it found:
  - The interviewer pins down vague boundaries ("about two months", "over $75") with concrete examples, and digs
    when the expert answers only part of a question.
  - It can declare the rulebook complete without asking whether a category changes the rules: one Opus run and two
    Haiku runs missed that lodging always needs a receipt.
  - It often asks two or three things in one turn, against the one-question rule.
  - Haiku renamed or added a spreadsheet column in 3 of its 12 runs, so the rulebook rejects the expert's real data
    (scored 0%), even though its rules were 98-100% right. Opus never did.
  - CLARUM accepts a new column or a new result as soon as the expert agrees, even one that contradicts her opening.
  - Haiku is a poor simulated expert: it contradicts its own rulebook, so the Haiku-vs-Haiku rows are not a fair
    measure of the interviewer.
- Tests sorted into `unit/`, `integration/`, `simulated_expert/` and `fixtures/` (see [tests/README.md](tests/README.md)).

## Open issues

From the 2026-12-10 review, most serious first.

1. A best-practice suggestion is marked rejected when the model only asks a follow-up question, before the
   expert has decided (`engine._answer_suggestion`).
2. The regression suite can save an outcome the expert said was wrong: a review case is marked resolved even
   when the model was not changed (`testing.answer_review`, `testing.approve_round`).
3. The quote check is weak: any quote of 3 characters or more counts as the expert's words, and "confirmed" is
   granted to anything named in the last question, whatever the expert answered (`guard.quote_found`).
4. When a call pauses twice (web search), the earlier part of the answer is dropped (`llm.LLM.call`).
5. A failed model call leaves the expert's message with no reply, and retrying duplicates it. Errors other than
   API and budget errors are not saved (`app.act`).
6. The budget is checked before each call only, so one call can go past it.

Minor: the chat CSS forces font weight 300; the chat jumps to the bottom on every rerun; a fallback model missing
from `PRICES` is costed at the requested model's price.

## Next

- Re-map the three rulebooks to the new categories, retake the two graph screenshots, update tour sections 5 and 6.
- Fix issues 1, 2 and 5.
- From the simulated expert test: treat the columns the expert names as fixed (renaming or adding one needs her
  confirmation of the exact name), and the same for results; make the checklist ask about any enum value no rule
  mentions; enforce one question per turn; add a stricter expert and a second, unrelated rule set.
- A demo mode for hosting: open on the finished demo sessions, live interviews only with the visitor's own key.
- Run one real workflow with a real expert, and measure: turns needed, gaps the checks caught, whether the compiled
  rules match the expert's past decisions.

## Notes

- Poetic (raised $50M at a $500M valuation, June 2026) bets on the same idea: understand the work with AI, run it
  as deterministic code. It reads existing procedures and automates whole processes. CLARUM interviews the expert
  and covers single decisions, with visible checks. The interview, which gets undocumented rules out of an
  expert's head, is the part Poetic does not describe publicly.

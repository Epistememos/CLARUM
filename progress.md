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

## 2026-12-12 (not committed yet)

- Asset categories. Each rulebook names the asset it actually handles ("employee expense claim", "it ledger
  expense") and links it to a general category ("expense") with `kind_of`. The category connects every rulebook's
  version of the asset. The merge code checks the hierarchy (no loops, existing placements kept, missing categories
  created). Assets no rulebook uses any more are hidden. Exported vaults show "kind of" and "kinds".
- 3D graph: drag to turn, drag a node to move it, shift-drag to pan, scroll to zoom, double-click to reset. It turns
  slowly when idle and stays still with reduced motion. Hand-drawn on a canvas, no 3D library.
- README: simpler run instructions.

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
- A demo mode for hosting: open on the finished demo sessions, live interviews only with the visitor's own key.
- Run one real workflow with a real expert, and measure: turns needed, gaps the checks caught, whether the compiled
  rules match the expert's past decisions.

## Notes

- Poetic (raised $50M at a $500M valuation, June 2026) bets on the same idea: understand the work with AI, run it
  as deterministic code. It reads existing procedures and automates whole processes. CLARUM interviews the expert
  and covers single decisions, with visible checks. The interview, which gets undocumented rules out of an
  expert's head, is the part Poetic does not describe publicly.

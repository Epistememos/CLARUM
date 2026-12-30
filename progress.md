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

## 2026-12-13

- Column lock. An input whose name the expert never wrote stays "inferred" (which blocks completion) until a
  question shows the exact name and the expert confirms it. The checklist says which name to confirm, the chat
  shows a "column lock" step when it applies, and a best practice that needs a new column names it before the
  expert accepts. The prompt tells the interviewer to copy the expert's column names and never rename them.
- Reran the six withholding Haiku runs with it ($0.22): every run kept the expert's columns, none scored 0%
  (now 92.3-98.1%, before 0-100%). The code guard was not needed in these runs; the prompt was enough.
- Result lock, the same for outcomes: a result name the expert never wrote stays "inferred" until a question shows
  it. Three more Haiku-vs-Haiku withholding runs ($0.07): 100%, 91.6%, 97.2%; all kept her three results. One run
  still called the rulebook complete after 3 answers.

## 2026-12-14

- Committed the column and result lock (`18a810d`).
- The checklist blocks while a choice of a list is neither named in a rule nor confirmed to follow the general
  rules (new input field `follows_general_rules`). Six Haiku-vs-Sonnet runs ($0.22): five at 100%, one at 95.3%
  (the $75 boundary); none missed lodging, which 4 of the 9 previous Haiku runs had.

## 2026-12-15

- Fixed review issue 2: the regression suite can no longer save a result the expert said was wrong. The answer to
  a review case records the result the expert wants (a "Correct result is X" option, the proposed fix, or a free
  answer naming one result). After the rulebook is updated the case is rerun; if it still disagrees it goes back to
  the expert, and approving the round is refused until it agrees.
- Fixed review issue 3: a quote must be at least two words and 6 characters, and an answer that starts with "no"
  can't confirm an element the model left unchanged (or confirm a column or result name).
- Reran Haiku vs Sonnet: four runs finished (100, 100, 97.2, 95.0%, all 7 gaps caught, 4 to 11 answers) before the
  API credit ran out; the two cut-off runs were deleted. The new "no" check never had to step in. The two misses
  were rule order: a transportation expense with no business purpose got through, and a late line with no business
  purpose was sent back instead of reported as wages.

- The offline tests now run on every push (GitHub Actions, `.github/workflows/tests.yml`).
- Which rule wins: in a decision where the first matching rule wins, the checklist blocks while two rules with
  different results both apply to a case (it shows one) and the expert hasn't said which should win. The answer
  is recorded in the decision's `precedence` ("late>missing_docs"); an order that contradicts it is flagged too.
  On the IRS answer key it finds exactly three competing pairs, including the two behind the last runs' misses.
  Six Haiku-vs-Sonnet runs with it ($0.39): 100, 100, 99.1, 95.3, 95.3, 94.4%. No run got the order wrong any
  more (lateness now wins in every run), but interviews took about twice as many answers (6 to 22, median 15,
  against 4 to 11) and cost twice as much, and overall agreement did not go up: the misses moved to the $75
  boundary (two runs) and, in one run, the receipt rule itself. Haiku tends to build one flat table with many
  rules, which makes many competing pairs (up to 10). Next: group the pairs into one question per rule ("does
  lateness win over every documentation problem?") instead of one per pair.

## 2026-12-16

- Which rule wins, one question per rule: the competing pairs are grouped by rule, and "late>*" records that a
  rule wins over every rule it competes with. Six Haiku-vs-Sonnet runs ($0.30): 7 to 14 answers (median 10.5,
  against 15 with one question per pair), agreement 100, 100, 100, 100, 96.2, 94.4%. Lateness won in every run;
  four runs used "rule>*". The misses left: the $75 boundary and the transportation exception.
- Message templates. Each result can carry a template (to, subject, body) with placeholders filled by code from
  the case: any input or computed value, `{outcome}`, and `{reasons}` (the explanations of the rules that
  decided). Claude drafts them in one call ($0.02 with Opus), the expert edits and saves each one in the Rulebook
  tab, and only saved ones count. Running a file in the Code tab lists every row's message and adds it to the CSV.
  Checked in the real app (save, run a file, read the messages) and with a real drafting call.

## 2026-12-17

- New look, modelled on poetic.com: paper-white page, near-black ink, one ultramarine accent, Inter Tight (an open
  font close to Suisse Intl). Big tight headings at weight 500, small upper-case labels after a dot, black pill
  buttons, thin rules instead of boxes, black cards with a blue corner square, and a numbered step trail ("/1
  describe"). The poem line is typed in blue; the ivy sits beside the title and in the sidebar, the lily on the
  empty chat. Everything is denser: smaller gaps, shorter table rows, compact expanders. The chat no longer
  forces weight 300.
- Sidebar laid out like Claude's: the name with a hide-sidebar icon and a settings gear, then "new workflow" and
  "search" (filters as you type), a foldable "recents" list where hovering a workflow shows a ··· button for its
  actions (right-click still works), and a budget row fixed at the bottom (a ring for the share spent, the cost,
  the model and effort). Settings moved from the sidebar into a window. Screenshots retaken, one added for the
  settings window.
- Home page: the app now opens on a poem, *mimesis* (written for Clarum), usage totals over every workflow
  (rulebooks, rules, expert answers, approved tests, shared assets, spend), and the graph of all rulebooks. No
  tabs. Clicking the name in the sidebar comes back home. Settings chosen at home carry into the next new
  workflow.
- Graph focus: clicking a node turns the 3D graph into a flat map with that node in the middle and its neighbours
  in a ring, each line named by its relationship with an arrow for its direction. Click a neighbour to move on;
  Escape, empty space, a double-click or "back to 3d" returns. The focus survives the rerun each click causes.
  On the home page a focused rulebook gets an "open this rulebook" button.
- Workflows page (sidebar, under search): every workflow with its phase, version, checks, approved tests, deployed
  version and requests. Deploy freezes one version (code, rulebook, manifest with sha256) only when it compiles,
  nothing blocks and every approved regression test passes; earlier versions stay, so going back is one click.
  A local API (`python -m clarum.serve`, standard library, port 8600, this computer only) answers
  `POST /workflows/<id>/run` with the live version and logs each request. Start and stop it from the page.
  Workflows can be deleted there too (only when not live). The address now follows the page, so a reload stays
  on it. 6 new tests (48 in all), and a browser run end to end on a throwaway copy: deploy, real requests, stop,
  delete.

## 2026-12-19

- Google, through Google's own Workspace MCP servers (generally available since 2026-11-24; from 2027-02-01 AI
  agents must use them or Google's CLI rather than the REST APIs). `google.py`: sign-in with the user's Desktop
  OAuth client, calls through the MCP Python SDK (2.4). Tool and argument names are read from each server's own
  list, so nothing hard-codes a schema; a mismatch fails with what the server takes. When a Google server asks to
  confirm (form elicitation), CLARUM says yes only for an action a person confirmed.
- Report templates (`reports.py`): per run (totals, counts and shares per result, sums, tables of cases with
  their reason) or per case. The interview now asks once whether the workflow produces reports; Claude drafts the
  templates in the Rulebook tab, the expert saves them (a logged change, new version), code fills them. Unknown
  placeholders block in the checklist.
- Runs and the outbox (`actions.py`): run a Google Sheet or a file through the live version; the outbox holds
  reports (new Docs, or Markdown without Google), Gmail drafts, sending (needs a confirm and an address), and
  writing results back into the sheet (needs a confirm, shown first).
- Fixed: the deploy gate read the checklist saved with the workflow, which can predate a check. It now runs the
  checklist again. Re-run with today's checks, none of the four saved workflows can be deployed yet (4 to 5
  blocking items each: which rule wins, list choices no rule mentions).
- 9 new tests (57 in all) with stand-in Google servers built on the real MCP server class; a browser run on a
  throwaway copy: save a report, deploy, run a CSV, create the report.

## 2026-12-20

- Tried against Google itself (the user's account, a throwaway workflow and test sheet): sign-in, 4 servers (gmail
  30 tools, drive 18, docs 2, sheets 9), a CSV made into a Google Sheet, read back, a run of 7 rows, the run report
  as a Google Doc (Markdown converted to real headings and tables), 3 Gmail drafts, the results written back as
  two columns. Test files then trashed. What differed from Google's guide: Docs only reads and edits (no create),
  so reports are made with Drive's create_file from Markdown; Gmail has no send_draft, send_message with draftId
  sends a draft as it is. Google asked for its own confirmation before trashing files (CLARUM answered yes because
  the action was approved) but not before writing into a sheet, so there CLARUM's confirm is the only one.

## Open issues

From the 2026-12-10 review, most serious first.

1. (fixed 2026-12-28) A best-practice suggestion is marked rejected when the model only asks a follow-up question, before the
   expert has decided (`interview/suggestions.py`).
2. (fixed 2026-12-15) The regression suite could save an outcome the expert said was wrong.
3. (fixed 2026-12-15) The quote check was weak, and "confirmed" was granted whatever the expert answered. Still
   a heuristic: an answer that disagrees without starting with "no" is not caught.
4. When a call pauses twice (web search), the earlier part of the answer is dropped (`llm/client.py`).
5. A failed model call leaves the expert's message with no reply, and retrying duplicates it. Errors other than
   API and budget errors are not saved (`ui/state.py`).
6. The budget is checked before each call only, so one call can go past it.

Minor: the chat jumps to the bottom on every rerun; a fallback model missing
from `PRICES` is costed at the requested model's price.

## Next

- Re-map the three rulebooks to the new categories, retake the two graph screenshots, update tour sections 5 and 6.
- Fix issue 5.
- From the simulated expert test: enforce one question per turn; add a stricter expert and a second, unrelated rule set.
- A demo mode for hosting: open on the finished demo sessions, live interviews only with the visitor's own key.
- Run one real workflow with a real expert, and measure: turns needed, gaps the checks caught, whether the compiled
  rules match the expert's past decisions.

## Notes

- Poetic (raised $50M at a $500M valuation, June 2026) bets on the same idea: understand the work with AI, run it
  as deterministic code. It reads existing procedures and automates whole processes. CLARUM interviews the expert
  and covers single decisions, with visible checks. The interview, which gets undocumented rules out of an
  expert's head, is the part Poetic does not describe publicly.

## 2026-12-21

- Workflows page reworked to be easier to follow: three views (workflows, outbox with a count, connections), one card
  per workflow with a track (interview → tests → live → runs) and a single next-step button (answer N open items,
  test it, fix failing tests, deploy vN, run) with a line saying why. Run opens a small window and lands on the
  outbox. Answering open items refreshes the workflow's checklist, reopens clarify and leaves a note in its chat.

## 2026-12-24

- Refactor: `clarum/` is now packages (rulebook, llm, interview, deployment, ontology, export, actions, ui) and `app.py`
  went from 1,250 lines to an entry point. Imports only go down the layers and none is hidden in a function any more;
  a test checks both. Styles and browser code are real `.css` and `.js` files. The API command is now
  `python -m clarum.deployment.serve`.
- Logic made sounder on the way:
  - writing back to a sheet: with a blank row in the data, the results below it landed one row too high, and a value
    beyond the last named column could be written over. Each result now goes on the row its case came from;
  - a run names its version once: a deploy in the middle of a run can no longer mix two versions;
  - the deploy checks are data (blocking, failing, tests, error), no longer recognised by the words of a message;
  - stopping the API ends a process only while the API answers (an old pid may belong to another program);
  - a live workflow cannot be deleted (it was only the button that prevented it);
  - the next step, reopening, deploying and deleting moved out of the page into `lifecycle.py`, with tests.
- 65 tests (8 new). Old and new code compared on the four saved workflows: same prompts, message to the model,
  checklist, compiled code, rulebook and graph; same text on 20 views; 20 browser steps on throwaway copies. No paid
  model call and no Google call was made after the refactor.
- Several experts on one workflow. Sign-in page with accounts (optional password), people per workflow with an owner,
  authors on messages and rules, disagreements held until the other expert or the owner decides, passing a question on,
  live updates, "for you" in the sidebar. Saves carry a revision, so a save never erases somebody else's, and a step works
  on a copy, so one that is interrupted leaves nothing half done. Workflows from before have no owner and stay open to all.
  `CLARUM_DATA` points the app at another data folder.
- Checked with two browsers and a stand-in model (19 steps), 10 new tests (75 in all) and 5 real Haiku turns ($0.007). The
  first real turn proposed only half of a change and asked the wrong expert; after clearer instructions, 4 of 4 were right.
- Not done: routing a question to the right expert by itself; screenshots in the tour predate the sign-in page.
- Loading: Streamlit's file watcher froze the server for 7 to 9 seconds after every page (it scans every loaded library). It is
  off now, so a page loads in about 0.3 s, but code changes need a restart. The Anthropic library is loaded with the first
  question instead of the first page. A workflow object left in an open tab by older code is loaded again, not a crash.
- Live calls (`clarum/call/`, the call tab): microphone and computer sound, Whisper large-v3-turbo on the graphics card (11 s of speech in
  about 1 s; `small` on the processor without one), a board of question cards in three columns, transcript correction, then the rulebook.
  Cutting at pauses, the filter for what Whisper invents in silence, and the hints come from the live call of my Rampart project.
- Checked: 11 new tests (87 in all), 10 browser steps with real Whisper and a synthetic conversation, and real Haiku on a scripted
  call (about $0.11 in all, most of it one rulebook build with Opus). The first instructions left answered cards up, the second closed
  four too early in one run of three. Now the model must quote the answer and code looks it up: over five runs (45 cards), one closed
  too early and three late. An answer takes about 5 s.
- Not checked: a real call with two people, the microphone itself, French, an hour-long call, a computer without a graphics card.
- After the first real call (4 minutes, Claude voice playing the expert): the board filled up to twelve cards and then had no room for
  better ones, a contradiction card was closed by the very sentence that caused it, and a card with two questions in it never left.
  Now six cards at most, the rest wait; a more important question replaces a less important card; Claude can withdraw and re-rank; a
  question is only answered by what is said after it came up; urgent ones flash and stay until answered. Replayed that call
  through the new board four times ($0.07). Haiku without its thinking step was four times faster (1.6 s, not 7 s) but repeated itself: not used.
- Cards that repeat each other in other words: `clarum/call/meaning.py` compares every new question with all earlier ones (all-MiniLM-L6-v2 through
  onnxruntime, 23 MB, 4 ms, nothing new to install). From 0.8 on it is the same question, unless the numbers differ or one says above and
  the other below; from 0.35 to 0.8 Haiku answers one short question without thinking (about 0.8 s). On 37 pairs, mostly from my calls, labelled by hand:
  16 of 17 repeats found, 2 of 20 different ones merged; contradictions are compared more strictly since. The limits were set on these same pairs. Also
  tried: model2vec (0.03 ms, less exact), bge-small, two multilingual models (no better), a Quora cross-encoder (330 MB, slow, no better).
- The top row changes only for an urgent question, or for a must know in place of something less. Undo restores the exact board if nothing
  moved since. Closed cards fade out, the others slide. A request of a call is given up after 30 s (one had stalled for minutes).
- Replayed two real calls ($0.07): 12 new questions each. A few merges are debatable: a precise question can go into a broader one.
- *Process so far*, during a call: the lines up to the expert's last words go through the rulebook build in the background (`lifecycle.process_call`),
  then Haiku compares the board with the new rulebook and asks about its gaps. The rest is built after the call; if nothing is left, that
  is done by itself. With the real model on a scripted call: 27 s for the first part, 14 s for the cards.
- That test showed a correction getting lost: "the limit is 150, I was wrong" was acknowledged, but the rule kept 100. The instructions
  forbade a change that code allows (one quoted from the newest message). Rewritten: 3 of 3 runs change the rule, 1 of 3 before. The
  chat had the same problem.
- A file being read at that moment could not be replaced on Windows, so a save could fail: it is tried again now.
- Not checked: *process so far* on a real call, or with one microphone and the real model.
- Tested deploying on throwaway copies (deploy, API, file run, stop, in a browser and over HTTP, no model). Found and fixed: an amount of
  "Infinity" was approved and "7.500,50" read as 7.5; requests failed while the live version switched (67 in one test) and some were missing
  from the log (6 of 300 at once); starting the API twice left two on one port; broken requests got no answer; code edited after its
  deploy still ran, and its recorded sha256 was not that of the file.
- A run on a file showed only totals when the rulebook has no reports or messages: every run now keeps a table of its rows, with a download.
- Not checked: a run on a real Google Sheet since these changes. "7,500" is read as 7500 and "7.500" as 7.5: a European file needs a look.
- Palantir AIP: a deployed version can be downloaded as a Foundry Python function (`deployment/aip.py`): the frozen code unchanged plus one
  typed function, which returns JSON text because the documentation does not say that a structured result is accepted. Tested with a
  stand-in for Foundry's `functions.api`, not in Foundry. Message templates and reports are not part of it.

## 2026-12-28

Refactor on the branch `refactor/building-blocks`, one commit per step. Layers, prompts and saved sessions stay as they were.

- `files.py`: everything in `data/` is written whole and read with a retry. Hammered by three readers for 15 s, 165 saves worked and
  none failed (before: 7 worked, 15 failed). Mapping a rulebook no longer erases what a colleague mapped meanwhile.
- `interview/phases.py`: the only place a phase changes (it was 15 places in 6 files); a test keeps it so. Asking about a best practice no
  longer counts as rejecting it. *Skip phase* goes from testing straight to done.
- `interview/guardrails.py`: one table says what each source of changes may do, one method per check. Five gaps closed: an accepted best
  practice could rewrite or re-label the expert's rules; the order of rules, the final decision, and confirmed rules inside a deleted
  table could change silently; a rule could quote the expert and use a number they never said (`numbers.py`).
- Test cases have a type (`Case`). One helper asks the model and shows the step. The checklist is one function per check: same result on
  27 rulebooks, seven of them from saved sessions. The drawings are SVG files, byte for byte what the code drew.
- Two simulated interviews with Haiku afterwards: see the results folder. No new check fired wrongly.
- Not checked: a live call, Google, and the new guardrails with Opus.

## 2026-12-29

- Lookups: an input can come from a public web service (`rulebook/catalog.py` describes them, `lookups/` reads them). First two: the
  airport forecast (TAF) and a 16-day forecast. Fetched before the rules, kept with the result, confirmed by the expert.
- Closed a gap in the compiled code: `==`, `!=`, `in` and `contains` treated a missing value as "different", so a flight could be kept
  because the storm could not be looked up. They now escalate, as `<` and `>` did. Same checklist on 27 rulebooks, and the 21
  approved tests of saved sessions still pass. A version deployed before this keeps its old code until it is deployed again.
- Tried with the real services and an interview with Haiku ($0.01, my answers): it proposed the TAF by itself and asked whether
  temporary weather counts and for how long. Five rows gave the expected results.
- Not checked: the whole path in the browser, a Google Sheet with lookups, an interview about the 16-day forecast, Opus.
- Suggesting dates: `examples/flights/slots.py` lists the slots and picks the offers, the rulebook judges in between. The 16-day
  forecast now also says whether a flight is in daylight. Tried on 504 rows with the real forecast and example limits, 2 s.

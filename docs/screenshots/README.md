# CLARUM screenshots: a tour of the app

These screenshots come from the running app. Most use two demo sessions built from the expense-report example in
the tests (`scripts/demo_sessions.py`); their conversations were written by hand to show the flow, and only the
asset mapping in the graph screenshots came from a real model call (Haiku 5.5, about $0.001). The chat screenshot
is a short session run against the real API (Haiku 5.5, $0.005), so its steps are what the app actually did.

To regenerate them (2x resolution, 1440×1280 window; the chat shot falls back to the expense demo if the live
session is not there):

```powershell
.venv\Scripts\python scripts\demo_sessions.py
.venv\Scripts\streamlit run app.py --server.port 8502
.venv\Scripts\python scripts\screenshots.py http://localhost:8502 [real-session-id]
```

Design, modelled on poetic.com: paper-white page (`#FDFDFC`), near-black ink (`#21201C`), one ultramarine accent
(`#221FC3`), and Inter Tight. Big tight headings, small upper-case labels after a dot, black pill buttons, thin
rules instead of boxes, black cards with a blue corner square. Lowercase text, a dense layout, and pen-and-ink line
art: trailing ivy and a flame lily.

---

## Home

![home](00_home.png)

The page the app opens on (and the one you return to by clicking the name in the sidebar). No tabs:
- **A poem**, *mimesis*, written for Clarum: how imitation drives the world, from a child learning a word to the
  habit that becomes a rule. The last stanza, in blue, is what Clarum does: it writes the habit down.
- **Usage**: totals over every saved workflow: rulebooks (and how many are done), rules, answers from experts,
  approved regression tests, assets shared between rulebooks, and money spent with the number of model calls.

![home graph](00_home_graph.png)

- **All rulebooks**: the shared ontology. Click a node to focus it, as in the graph tab (screenshot 5): for a
  rulebook, the assets it maps to, and an *open this rulebook* button under the graph; for an asset, what it is
  and which rulebooks use it. Rulebooks not yet mapped to the ontology are counted but not drawn.
- The budget row at the bottom of the sidebar shows the total spent across all workflows. Settings opened here
  apply to the next workflow you start.

---

## 1. Starting a new workflow

![new workflow](01_new_workflow.png)

**Sidebar**: laid out like Claude's.
- **Top row**: the name, then two icons: the panel icon hides the sidebar, the **gear** opens the settings.
- **+ new workflow** starts a fresh interview. **search** filters the list as you type (Escape clears it).
- **Recents**: every workflow, most recently active first, with its phase in small print. Click one to open it.
  Click *recents* to fold the list. Hover a workflow and click **···** (or right-click it) for its actions (see
  screenshot 10).
- **Budget row**, fixed at the bottom: a ring fills with the share of the budget spent, then the cost, the model
  and the effort. Nothing more is sent once the budget is reached. Clicking it also opens the settings.

![settings](01_settings.png)

**Settings** (a window over the page; they belong to the open workflow):
- *expert*: non-technical (plain language, concrete scenarios) or technical (field names and formulas shown).
- *domain*: compliance or operations.
- *interviewer model* / *tester model*.
- *effort*.
- *budget per interview*.
- *best-practice suggestions*.
- *mask personal data*, *web search*, *refusal fallback*.

**Main area**
- **Phase trail** above the title (*/1 describe /2 clarify /3 best practices /4 test /5 done*), the current phase
  marked with a blue dot.
- **Title**, then a line from a poem typed in blue (a new one every 10 seconds, erased and typed out again), with
  the ivy to the right and a black rule underneath.
- **One menu**: *chat · rulebook · checklist · tests · graph · code · log*. The chat is part of the menu, and the
  selected tab stays selected when you click buttons, switch workflows or run actions.
- **Chat, empty**: write everything you know about the workflow in your own words.

---

## 2. Chat: one question at a time

![chat](02_chat.png)

The chat reads like a terminal transcript, so you see what Clarum did between your answer and its next question:
- **`>` in a grey band with a black edge**: your message. Here the expert says the 2% tolerance is measured against the purchase
  order amount.
- **grey dot, *thinking***: the model call, with the model, tokens in and out, cost and time.
- **blue dot, *update rulebook***: the new version (v2 → v3) and every element that changed (`~` changed,
  `+` added, `-` removed).
- **blue dot, *run checks***: the checklist, recomputed by code: how many items still block, and the first ones.
- **black dot**: what Clarum tells you, then **one question**. Here it asks about a boundary: is an invoice
  *exactly* 2% above the order still a match? "up to 2%" and "less than 2%" give different code, so it has to ask.
- **`⎿` line**: why it asks. Clarum always explains its question.
- **Numbered answers**: one click. You can always type a free answer in the box below instead.

When the guardrails refuse a change, a red dot says which and why.

---

## 3. Rulebook

![rulebook](03_rulebook.png)

The readable rulebook, rewritten after every answer:
- *input contract*: every field a case must contain, with its type, whether it is required, and its allowed
  values.
- *definitions*: the glossary and computed values.
- *decisions*: each table with its rules, conditions, result and the reason for the rule.
- *outcomes*: the final results and the action each one leads to.
- *traceability*: elements still unconfirmed.
- *model version*: goes up with every change.

---

## 4. Checklist

![checklist](04_checklist.png)

- **Checked by code, not by the model.** The interview cannot end while anything is *blocking*.
- Here, one blocking item: `flag_entertainment` is Clarum's *assumption* (inferred) and must be confirmed, so
  Clarum's next question asks the expert about it.
- The checklist also catches:
  - **gaps**: a case where no rule applies, shown with an example.
  - **overlaps**: two rules apply when only one may.
  - **undefined names**, **invalid formulas**, **cycles**.
  - **rules that never fire**.
  - **suggestions** not yet accepted or rejected.
- **Generated boundary cases**: the compiled rulebook is run on values just below, at and above every threshold,
  in every combination of inputs, including thresholds on computed values such as "more than 30 days late".

---

## 5. Graph: this rulebook mapped to business assets

![graph of one rulebook](05_graph_rulebook.png)

This is an **ontology** view. Clarum identifies the real-world **assets** a rulebook talks about (here: *expense
report*, *expense*, *receipt*) and maps every element of the rulebook to them:
- inputs are *attributes of* an asset (`amount` → expense report),
- terms and computed values *describe* it,
- rules and decisions *concern* it,
- outcomes *apply to* it.

How to read and use it:
- **Blue discs** are assets. Their size grows with the number of connections.
- **A ring around an asset** means *several rulebooks map to it*.
- **Small dark dots** are rulebook elements: black = confirmed, grey = stated, dashed blue = inferred, blue
  ring = suggested.
- **Lines** show what each element uses and which asset it is about.
- Like Obsidian: **drag** to turn the graph, drag a node to move it, **scroll** to zoom, **hover** to highlight a
  node's neighbours, **double-click** to re-centre.
- **Click a node to focus it** (the screenshot shows *expense report* focused). The graph turns into a flat map:
  the node in the middle, everything it connects to in a ring around it, the same relationship side by side. Each
  line is **named by its relationship** (*attribute of*, *describes*, *concerns*, *applies to*, *uses*, *kind
  of*, *maps to*, or a relation between assets such as *includes* or *supported by*), with an arrow showing its
  direction. Faint grey lines show how the neighbours connect to each other. Click a neighbour to move the focus
  to it; **Escape**, a click on empty space, a double-click or **back to 3d** returns to the 3D view.
- The focused node's details are in a black card under the graph: for an asset, its description, other names,
  the rulebooks that use it, and the elements of this rulebook mapped to it.
- **map to ontology / re-map**: one small model call. It proposes the mapping, reusing assets that other
  rulebooks already defined. Code then validates it: asset ids must be valid, links must point to real elements,
  existing assets are never duplicated, and re-mapping replaces the rulebook's old links. The mapping never
  changes the decision logic.

---

## 6. Graph: all rulebooks

![graph of all rulebooks](06_graph_all_rulebooks.png)

- **All rulebooks**: one shared ontology across every workflow. Hollow circles are rulebooks, blue discs are
  assets, and lines show which rulebook maps to which asset, plus relations between assets (*expense report
  submitted by employee*, *expense supported by receipt*).
- Here, both demo rulebooks connect through the same *expense report*, *expense* and *receipt*. That is the
  point: different workflows written by different experts meet at the assets they share. You can then ask
  "which rulebooks touch invoices?" or compare how two departments treat the same asset.
- When a rulebook calls an asset something else ("expense claim"), the model maps it to the existing asset and
  records the word as another name for it.

---

## 7. Code: the compiled workflow, run on a record

![code](07_code_run.png)

- **Try one record**: paste a case as JSON and press *run*. The result shows the outcome (`flag`), the **reason**
  (the exact rules that fired) and the full **trace** (`days_late = 11`, each table evaluated).
- Further down: **run a file**, which runs a CSV or Excel file with one case per row and offers the results for
  download, and the **generated Python code**.
- The code is compiled from the rulebook, not written by the model. The same input always gets the same answer.
  When no rule applies, rules conflict or data is missing, it returns `escalate` instead of guessing.

---

## 8. Tests

![tests](08_tests.png)

- A **second model reads only the written rulebook**, without the conversation, and writes test cases with its
  predicted result. The compiled code runs each case, and Clarum compares both with the expert's intent.
- **Columns**:
  - *case*: the case name.
  - *kind*: normal / boundary / trap / invalid input / missing data.
  - *tester*: what the independent reader predicted.
  - *code*: what the code returned.
  - *verdict*: Clarum's judgment.
  - *review*: whether the case went to the expert.
  - *rules*: the rules that fired.
- **Verdicts**:
  - *agree*: tester, code and intent all match.
  - *tester_misread*: the code is right but the wording misled the reader, so the text is clarified. Here: a late
    entertainment expense is rejected, because lateness is checked first.
  - *logic_mismatch*: the code is wrong, so a rule is fixed.
  - *needs_expert*: only the expert can decide.
- **Coverage**: every rule is exercised at least once. The approved cases become a pytest regression suite that
  is exported with the code.

---

## 9. Log

![log](09_log.png)

- **Changes**: one row per change to the rulebook, with the turn, version, author, operation, element and
  reason. A stated or confirmed rule cannot change unless the expert was just asked about it. Changes the
  guardrails refused are listed at the top with their reason.
- **Cost**: total, then one row per model call (model, tokens, web searches, cost, duration).

---

## 10. Workflow actions

![context menu](10_context_menu.png)

Hover a workflow in the sidebar and click **···**, or right-click it:
- **re-check**: re-run the code checklist.
- **skip phase**: move on to the next phase at your request. Greyed out when the workflow is done.
- **export**: build all the files.

The action applies to that workflow, and opens it if needed.

---

## 11. Export

![export](11_export.png)

After *export*, a panel appears above the menu with:
- **download all (zip)**:
  - the rulebook as PDF and Markdown,
  - the compiled Python module and its pytest regression tests,
  - the formal model (JSON),
  - **two Obsidian vaults**: *this rulebook* (one note per rule, term and input, linked to what it uses and to
    the assets it is about, coloured by certainty) and *the shared ontology* (one note per asset and per
    rulebook).
- **rulebook (pdf)** on its own.

---

## 12. Workflows: from interview to live

![workflows](12_workflows.png)

Opened from **workflows** in the sidebar. Three views: **workflows**, **outbox** (with how many actions wait) and
**connections** (Google and the local API).

**One card per workflow**, with a track of four steps (*interview → tests → live → runs*): a blue dot is done, a
black ring is the step it is on, and each step says where it stands (*4 to answer*, *7 approved*, *v2*, *14
requests*). The black button is always the **next step**, explained on the line under the card:
- **answer N open items**: the checklist (run again with today's checks) still blocks. It opens the workflow on its
  chat, with the checklist refreshed and a note; any message continues the interview, one question at a time.
  Here every saved workflow is at this step: checks added since they were finished (which rule wins, list choices
  no rule mentions) need answers.
- **test it** / **fix failing tests**: run and approve a test round, or fix what fails.
- **deploy vN**: everything is checked; deploying freezes this version (code, rulebook, a manifest with the code's
  sha256) and makes it live. Earlier versions are kept.
- **run**: a small window takes a Google Sheet link or a file; each row is decided by the live version, and what the
  rulebook asks for waits in the **outbox**.

**···**: open, run, *use the api* (ready-to-run requests in curl and PowerShell, and the latest requests), make an
earlier version live, stop answering, delete (only once it no longer answers).

**Outbox**: per run, the reports (new Google Docs, or Markdown files without Google), Gmail drafts, sending them and
writing results back into the sheet. New Docs and drafts are made on one click; sending and writing back open a
preview with a confirm button. **Connections**: sign in with Google (once), and start or stop the local API.

A deployed workflow shows **live vN** in its header and in the sidebar.

---

## 13. A real interview (live model)

An actual session run against the API, with Haiku 5.5 as the interviewer: an **IT department annual expense
audit (FY2026)**. It had 92 messages, 31 versions of the rulebook and 14 approved regression tests, and cost
**$0.043**.

| | |
|---|---|
| ![real chat](real_chat.png) | **Chat**: the end of the interview. Clarum asked about rule *order* (scope check before the auditor-conflict check), then the test round was reviewed and approved. This session predates the trace steps, so the chat rebuilds its *update rulebook* steps from the change log. |
| ![real rulebook](real_rulebook.png) | **Rulebook**: ledger accounts 6400–6475, a sample-based audit summary, model version 31. |
| ![real checklist](real_checklist.png) | **Checklist**: nothing blocks. One warning: `posting_date` is collected but no rule uses it. |
| ![real tests](real_tests.png) | **Tests**: the round caught a real logic error. An account just outside the audited range (6476) was being approved. It was fixed with the expert before approval. |
| ![real graph](real_graph.png) | **Graph**: not mapped to the ontology yet, so it shows only the rulebook's elements. *Map to ontology* would add its assets (ledger account, transaction, invoice, purchase order, auditor...) and connect it to the other rulebooks that use them. |

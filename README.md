# CLARUM: proof of concept

In most companies, some decisions depend on what one person knows: which expenses get approved, which gifts have to be
refused, when a case goes to compliance. Usually only part of it is written down.

CLARUM interviews that person, by chat or during a live call, and turns what they know into a program that decides the
same way every time.

From one interview, you get:

- **A rulebook.** Every rule, limit and exception in plain language, as a PDF.
- **A map of the rules.** It shows how they connect, and which ones the expert said and which ones are still a guess.
- **A program that applies the rules.** It's normal Python code with no AI in it, so the same case always gets the same answer.
- **Tests.** Example cases where the expert confirmed the right answer, rerun when the rules change.

Then you can put it to work:

- **Run it on a spreadsheet.** Each row gets a decision, and a message ready for whoever needs to know.
- **Connect it to Google.** It can read a Google Sheet, write the report in Google Docs and draft the emails in Gmail. It asks
  you before it changes anything that already exists.
- **Use it from other software.** You can lock a tested version and let your other tools on the same computer send it cases.
- **Link several rulebooks.** If two of them talk about the same thing, like an invoice, CLARUM connects them.

## Demo (Rulebook generation)


https://github.com/user-attachments/assets/2eba73b2-eb82-4a2a-bec1-acffcdffb110





## Why I built this

During my internship at Expedia I kept wondering how companies where mistakes are expensive (finance,
compliance, travel operations) can rely on AI at all. LLMs are nondeterministic: ask the same question twice and
you can get two different answers. That's fine for a draft email. It isn't fine for an audit or a compliance
check, where the same case has to get the same answer every time, and where "good enough" means "wrong
sometimes".

Then I came across Poetic, which is working on exactly this problem. That made me curious, so I decided to build
my own proof of concept and experiment with it to see where the hard parts really are.

The idea CLARUM tests is simple: **use the LLM where it is good, and keep it out of where it is not.** The LLM
is good at talking with an expert, spotting ambiguity, asking the right follow-up question and suggesting what
was forgotten. It is not trusted to make the final decision. Everything the interview produces is pinned down
in a formal rulebook, checked by code, tested, and compiled into plain deterministic code. The same input
always gives the same output, every decision can be traced back to a rule, and every rule can be traced back to
what the expert actually said. When no rule applies, the code escalates to a human instead of guessing.

## Run it

Python 3.10+. Commands are for Windows; on macOS or Linux use `.venv/bin/` instead of `.venv\Scripts\`.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\streamlit run app.py
```

For the API key, sign in with `ant auth login`, or create a `.env` file in the repo root:

```
ANTHROPIC_API_KEY=sk-ant-...
```

For live calls (optional), also install the recorder and Whisper, about 1.5 GB with the graphics card libraries:
`.venv\Scripts\pip install -r requirements-call.txt`

After changing the code, restart the app: it does not reload by itself.

The tests run offline, with no API calls: `.venv\Scripts\python -m pytest`

## The flow

| Phase | What happens | Who decides |
|---|---|---|
| 1. Describe | The expert writes everything they know in free text. Clarum builds a first model and marks every assumption as *inferred*. | Expert |
| 2. Clarify | One question per turn, chosen from the **checklist** (gaps, overlaps, undefined names, unconfirmed assumptions, compile errors). Multiple-choice options when possible. | Checklist (code) + expert |
| 3. Best practices | A web-grounded search for practices the expert did not mention. Each one is asked separately: accept, reject, or modify. Rejections are logged with the reason. | Expert |
| 4. Test round | A **second, independent model** reads only the rulebook and writes cases (normal, boundary, invalid input, missing data, trap cases) with its predicted outcome. The compiled code runs every case. The interviewer judges each one against the expert's intent. Disagreements become questions. Every rule must fire at least once (an extra round targets uncovered rules). | Tester + code + judge, then expert |
| 5. Done | The expert approves the round, and the cases become the regression suite. Export the PDF, code, tests and Obsidian vault. Any new message reopens the workflow (the version number increases). | Expert |

The interview cannot finish while the checklist has a blocking issue. The checklist is **computed by code**,
not by the LLM: it compiles the model and runs it on thousands of systematically generated boundary cases to find
gaps (no rule applies), overlaps (two rules apply in a "unique" table) and rules that never fire. It also blocks
while two rules with different results both apply to a case and the expert hasn't said which one wins, and while a
choice of a list (an expense type, say) is in no rule and not confirmed to follow the general rules.

The offline tests run on every push (GitHub Actions); they need no API key.

## Architecture

The arrows follow the work, from what the expert says to what runs. Blue packages use a model, grey ones are plain
code, and everything meets at the rulebook.

```mermaid
flowchart TB
    expert(["Expert"])
    ui["<b>ui</b><br/>the Streamlit app"]

    subgraph write["1. Write the rulebook, with a model"]
        direction LR
        livecall["<b>call</b><br/>live call: transcript<br/>and question cards"]
        interview["<b>interview</b><br/>questions, guardrails,<br/>test rounds"]
        llm["<b>llm</b><br/>Claude client,<br/>costs and budget"]
        livecall -->|handover| interview
        interview <-.-> llm
    end

    rulebook[("<b>rulebook</b><br/>formal model, checklist,<br/>compiler: the source of truth")]

    subgraph run["2. Run it, with no model"]
        direction LR
        lookups["<b>lookups</b><br/>facts from public<br/>web services"]
        deployment["<b>deployment</b><br/>checked, frozen versions<br/>and the local API"]
        actions["<b>actions</b><br/>outbox: a person confirms<br/>sends and sheet updates"]
        lookups -->|facts| deployment
        deployment -->|results| actions
    end

    subgraph share["3. Share and connect it"]
        direction LR
        ontology["<b>ontology</b><br/>assets shared<br/>across rulebooks"]
        export["<b>export</b><br/>PDF, code, tests,<br/>Obsidian vault"]
        ontology --> export
    end

    google(["Google Workspace"])
    weather(["Weather services"])

    expert <--> ui
    ui --> write
    write -->|"changes checked by code"| rulebook
    rulebook -->|"compiled Python"| run
    rulebook --> share
    actions --> google
    weather --> lookups

    classDef model fill:#dbe4ff,stroke:#3b5bdb,color:#111
    classDef code fill:#f4f4f1,stroke:#555,color:#111
    classDef core fill:#111,stroke:#111,color:#fff
    class livecall,interview,llm,ontology model
    class ui,lookups,deployment,actions,export code
    class rulebook core
```

<details>
<summary>Every file, package by package</summary>

```
app.py              the entry point: page setup, sidebar, current page
clarum/
  config.py         settings, model prices, data folders
  files.py          how everything in data/ is read and written: whole files at once, waiting out Windows' locks
  storage.py        saved sessions (JSON), one save never erases another, usage totals
  users.py          accounts on this computer: name, area, optional password
  lifecycle.py      where a workflow stands on its way to live, its next step; deploy, reopen, delete
  rulebook/         the formal rulebook and everything computed from it; no model is called here
    ir.py           the workflow model (single source of truth)
    expr.py         safe, whitelisted expression language for conditions and formulas
    analysis.py     the checklist: structure, traceability, boundary-case coverage
    compiler.py     model -> standalone Python module (+ pytest file); deterministic
    render.py       readable rulebook (Markdown)
    messages.py     message templates per result     reports.py   report templates per run or per case
    refs.py         which elements use which others
    catalog.py      what an input can be looked up from, its settings and facts
  llm/              client.py: structured JSON, cost ledger, budget stop     prompts.py: system prompts and schemas
  interview/        session.py: the state of one interview     phases.py: every move from one phase to the next
    flow.py         where each answer goes
    interviewer.py  one turn of the model     context.py: what it is shown     traces.py: the steps in the chat
    guardrails.py   who may change what, one check each     changes.py: apply, log, refuse or hold a change
    guard.py        PII masking, verbatim quotes, "no"     numbers.py: the numbers an expert said
    collaboration.py  the experts on a workflow, passing a question on, settling disagreements
    suggestions.py  best practices     rounds.py: test rounds and review     templates.py: drafting and saving templates
  call/             live.py: the running call and its threads     audio.py: recording, cutting at pauses     whisper.py
    board.py        the transcript and the question cards     coach.py: what the model does     handover.py: call -> rulebook
    meaning.py      whether two questions ask the same
  lookups/          taf.py: airport forecasts     forecast.py: general forecasts     web.py: reading a public web service
  deployment/       checks.py: what a version must pass     registry.py: frozen versions, going back, request log
                    serve.py: the local HTTP API (standard library only)     api.py: starting and stopping it
                    aip.py: a frozen version as a function for Palantir AIP
  ontology/         store.py: the shared assets, validated by code     mapping.py: the model's proposal     graph.py
  export/           obsidian.py, pdf.py, bundle.py (everything in one zip)
  actions/          outbox.py: runs, and what needs a person to confirm     google.py: sign-in, MCP calls     sheets.py
  ui/               the Streamlit app: state.py, theme.py, widgets.py, sidebar.py, people.py, components.py
    pages/          sign-in, home, workflows, outbox, connections, an open workflow, and the windows (dialogs.py)
    tabs/           one module per tab of an open workflow
    assets/         the stylesheets, the browser code and the drawings (.css, .js, .svg)
```

</details>

A package imports only from those it builds on: `rulebook` from none, `deployment` only from `rulebook` and `lookups` (so nothing that
runs in production can reach a model), `ui` from all. `tests/unit/test_architecture.py` checks it.

The model has these elements: **inputs** (the input contract), **terms** (glossary), **derived values** (formulas),
**decisions** (decision tables with `unique` / `first` / `collect` hit policies, so tables can feed other tables),
**judgments** (non-measurable steps with explicit criteria and a closed list of outputs) and **outcomes** (the action
that follows each result, with an optional message template).

Messages: Claude drafts a template per result (to, subject, body) in the Rulebook tab, and the expert edits and
saves it; only saved templates are used. Placeholders such as `{amount}` or `{reasons}` (why the rules decided)
are filled by code, never by a model at run time, and an unknown placeholder is refused. Running a file in the
Code tab then lists the message for every row and adds it to the downloaded CSV. Running
a live version from the workflows page turns them into Gmail drafts, and sends one only when a person confirms it.

Several experts: everyone signs in with their own account (a name, what they know best, a password if they want one).
The *people* button of a workflow adds colleagues; they see it, everyone else does not. Each message, and each rule an
expert stated or confirmed, keeps its author. When one expert changes what another settled, code **holds** the change: the
current version stays, the checklist blocks (so nothing is deployed), and the other expert, or the workflow's owner, sees
both versions side by side and accepts or refuses. A question can be passed to the colleague who knows. Pages update by
themselves; two people can never answer the same question or erase each other's changes. Accounts tell colleagues apart,
they are not security: anyone who can read `data/` can read everything, and the Google sign-in is shared by all accounts.
Colleagues use the app of the computer it runs on: `streamlit run app.py --server.address 0.0.0.0` opens it to the network.

Live calls: the *call* tab of a workflow records a conversation with an expert (online, in person, or a phone on speaker) and
writes it down with Whisper, on this computer; the sound is not kept, and only text goes to the model. Question cards
show what to ask: six at most, three per row, coloured by priority, and flashing red when the expert contradicts themselves. The other
questions wait, and take a place when one is free. The top row stays put, except for an urgent question, or a *must know* in place of something less;
the second row always gives way to a more important question. Two questions with the same meaning make one card: a small sentence model on this
computer (all-MiniLM-L6-v2, 4 ms) compares them, and Haiku settles the doubtful pairs in about a second. Every few seconds Claude (Haiku by default) reads the last lines, says which
questions were dealt with, withdraws the outdated ones, ranks the rest again and proposes better ones. A card closes only on words code finds in a line the interviewer did not say; and never on words said before the question came up. The
free place is filled from below, and *bring back* undoes it. Online, the microphone and the computer's sound are recorded apart, so
each line has its speaker; with one microphone, the model tells the voices apart at the end. After the call you correct the
transcript, then the expert's own words go through the interview under the same guardrails, and the chat asks about what is open.

During a call, *process so far* puts what was said until then in the rulebook, in about 20 seconds, while you keep talking. What the
rulebook still lacks comes back as question cards, and what is said next becomes part 2. If the expert corrects something later, the
rule changes with it. Each click costs about $0.10 with Opus, so use it when a topic is finished.

Deploying: the *workflows* page (in the sidebar) lists every workflow with its phase, version, checks, approved
tests and deployed version. *Deploy* freezes the current version (its compiled code, the rulebook it came from,
and a manifest with the code's sha256), but only when the code compiles, nothing blocks in the checklist and every
approved regression test passes. Earlier versions are kept, so going back is one click. *Start api* runs
`python -m clarum.deployment.serve` on port 8600, listening on this computer only: `GET /workflows` lists what is live,
`POST /workflows/<id>/run` takes one record (or `{"records": [...]}`) and returns the outcome, the reason, the
computed values and the message to send. No model runs at request time, and every request is logged.

Lookups: an input can be fetched instead of read from the row. Two sources exist: `taf`, the official airport forecast
(aviationweather.gov, about a day ahead), and `forecast`, the general one (open-meteo.com, up to 16 days, free for
non-commercial use). The interview proposes the source, and the checklist blocks until the expert confirms it with its
settings: airport, duration, whether temporary weather counts. The facts are fetched just before the frozen code runs, so
the code itself never goes online. The results table shows each fact and which forecast it came from. A value already in the row is
kept. What cannot be found stays empty, and a rule that needs it escalates. A new source is one entry in
`rulebook/catalog.py` and one function in `lookups/`. Weather results help planning; they do not replace a pilot's briefing.

A rulebook judges cases, it does not invent them. `examples/flights/slots.py` shows how to suggest dates: it lists a pilot's free
slots for each group, a deployed rulebook judges every one on weather and daylight, then it picks offers that do not overlap.

Palantir AIP: *use in palantir aip*, in the menu of a live workflow, downloads the deployed version as one Python file for a
Foundry *Python functions* repository. Once you publish it there, AIP agents and AIP Logic can call it as a tool: the
agent collects the facts, the rulebook decides. CLARUM does not connect to Foundry itself. Built from Palantir's
documentation, not yet tried in a real Foundry account.

Google and reports: a workflow that produces reports gets report templates (the interview asks; Claude drafts
them in the Rulebook tab; the expert saves them; code fills every figure: totals, counts and shares per result,
sums, tables of the cases with a result and why). On the workflows page, *run* takes a Google Sheet or a file
through the live version. The **outbox** then shows the decision and reason for every row (with a CSV download) and what
the rulebook asks for: reports (new Google Docs, or
Markdown files without Google), Gmail drafts from the message templates, sending them, and writing the results
back into the sheet. New Docs and drafts are made on one click; sending and writing back each need a person to
confirm that exact action, and when Google's server asks for confirmation itself, CLARUM says yes only for an
action a person confirmed. The model never calls a tool: code does.

To connect Google (once): open Google's
[quick setup](https://console.cloud.google.com/auth/overview/personal?apis=ws,wsmcp,tasksmcp&clientType=desktop&isAgent=true),
create a Desktop OAuth client with "Use this client for an AI-powered agent", download its JSON, and add it on the
workflows page; then *sign in with google*. The token stays in `data/google/` (never committed). Google's MCP
servers are free up to 5,000 requests a day per product.

Screenshots and a tour of every screen: [docs/screenshots](docs/screenshots/README.md).

## Guardrails (enforced in code, not just in prompts)

- **No invented rules.** "stated" requires a verbatim quote from the expert, otherwise the element is downgraded to
  "inferred", which blocks completion until confirmed. A quote must be at least two words ("yes" proves nothing).
  "confirmed" is only accepted for ids that were the subject of the question the expert just answered, and not when
  the expert answered "no" and the element was left unchanged.
- **No borrowed quotes.** Every number a stated rule uses must be one the expert said, in digits or words ("two months" covers 60
  days), or one in the question they just answered. Otherwise the rule stays "inferred".
- **No silent changes.** A stated or confirmed element cannot be modified or deleted unless the expert was just asked
  about it, or just said so in their own words. The same goes for the order of rules when the first match wins, for confirmed rules
  inside a table that is deleted, and for which decision is final. An accepted best practice can add rules, never rewrite the
  expert's. Every change is in the changelog with before/after.
- **Column and result lock.** Inputs are the columns of the expert's data and outcomes are the results their systems
  receive, so a name the expert never wrote stays "inferred" until a question shows that exact name and the expert
  confirms it. No silent renames, no results the expert didn't list.
- **The regression suite keeps only what the expert said.** When the expert says a test case should give another
  result, the case is rerun after the update; if the code still disagrees, it goes back to the expert, and the round
  cannot be approved until it agrees.
- **Never guess at run time.** The generated code returns `ESCALATE` when no rule applies, rules conflict, a needed
  value is missing (a missing value is never silently read as false) or a judgment step has no judge, and
  `INVALID_INPUT` for bad or missing required fields. Inputs are never defaulted.
- **Schema validation.** Every element is validated (Pydantic). Expressions go through an AST whitelist (no
  attributes, imports or arbitrary calls). Refused changes are sent back to the model once for repair.
- **Code injection.** Text written by the LLM can only reach the generated code as string literals or single-line
  comments.
- **Prompt injection.** Expert text is wrapped and treated as data. Personal data (emails, IBANs, cards, phones) is
  masked before sending (regex-based, basic).
- **Budget.** Hard stop at the per-interview budget (default $1, set in the sidebar). The full cost ledger is in the
  Cost tab.
- **Scope.** The prompts keep the model on the one workflow being defined.

## How well the interviewer works

Tested with a simulated expert ([tests/simulated_expert](tests/simulated_expert/README.md)). A second model plays a
payroll compliance manager whose hidden rulebook comes from IRS Publication 463 (tax-free expense reimbursement).
Her opening description leaves out seven details on purpose: a vague deadline, a boundary, an exception, a rule
she never mentions. CLARUM interviews her, then code compares its compiled rulebook with the hidden one on 960
boundary cases. She comes in two styles: cooperative, and withholding (answers only part of each question, never
volunteers, writes with typos).

| interviewer | expert's style | runs | agreement | details found (of 7) | cost per run |
|---|---|---|---|---|---|
| Claude Opus 5.5 (default) | cooperative | 3 | 98.1-100% | 6-7 | $0.27-0.41 |
| Claude Opus 5.5 (default) | withholding | 3 | 100% | 7 | $0.34-0.48 |
| Claude Haiku 5.5 | cooperative | 3 | 100% | 7 | $0.02-0.05 |
| Claude Haiku 5.5 | withholding | 3 | 0-100% | 0-7 | $0.04 |

The expert is played by Claude Sonnet 5.5 in these runs. What the test showed:

- The interviewer pins down vague wording ("about two months", "over $75") with concrete cases, and keeps asking
  when the expert answers only part of a question.
- It could call the rulebook complete without asking whether a category changes the rules: two of these 12 runs
  missed that lodging always needs a receipt. The checklist now blocks until every choice of a list is either
  named in a rule or confirmed to follow the general rules; in six reruns with Haiku, none missed lodging.
- It often asks two or three things at once.
- In one run Haiku renamed one of the expert's spreadsheet columns (`amount` became `expense_amount`), so the
  rulebook couldn't read her data (the 0% run), even though its rules were 98% right. It renamed or added a column
  in two more runs where Haiku also played the expert. Opus never did. In six reruns with the column lock (see
  Guardrails), Haiku kept her exact column names every time.

## Cost notes

The default is Claude Opus 5.5 at low effort. A full interview (about 15 questions, a best-practice search and a test
round) can come close to $1; the core interview alone cost $0.26-0.46 in the simulated expert test. Claude Haiku 5.5
found the rules nearly as well for about $0.02 an interview. Each request sends
the whole rulebook, the checklist and the last 12 messages, not the whole transcript. The conversation part stays bounded,
but requests grow with the rulebook: from 3,500 to 9,200 tokens over the IT audit interview (31 versions, 7 rules).
The system prompts are cached.

## Known limits of this POC / next steps

- Text and live calls only (no attachments yet). The generated code already runs CSV and Excel files (Code & run tab).
- Several experts can share a workflow, but one at a time: while the model answers one, the others wait. A question goes
  to another expert only when someone passes it on. Accounts tell people apart; they are not security.
- Best practices come from web search. Next: the company's own documents (RAG over policies).
- Live calls are recorded by the computer the app runs on, one at a time, and online calls need Windows or Linux (macOS does not let
  a program record what the computer plays). Speech recognition mishears names and numbers: read the transcript before building.
- Coverage uses boundary sampling, not a solver, so "never fires" is a warning, not a proof.
- Judgment steps escalate when run without a judge. An LLM judge with logging is the next step.
- Lookups cover two weather sources only; reference tables (vendor lists, etc.) are not modelled yet. The downloaded Python
  code and the Palantir AIP function do not look anything up: they expect the facts in the record.

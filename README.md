# CLARUM: proof of concept

CLARUM turns an expert's knowledge of one workflow into:

1. a precise rulebook with no room for interpretation (PDF + Markdown),
2. a traceability graph and data dictionary (Obsidian vault, colour-coded by certainty),
3. deterministic Python code, compiled from the rulebook without any LLM,
4. a regression test suite validated by the expert,
5. a shared ontology of the business assets each rulebook talks about, so different rulebooks connect through the same asset.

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
gaps (no rule applies), overlaps (two rules apply in a "unique" table) and rules that never fire.

## Architecture

```
clarum/
  ir.py        formal workflow model (single source of truth)
  expr.py      safe, whitelisted expression language for conditions/formulas
  compiler.py  model -> standalone Python module (+ pytest file); deterministic
  analysis.py  completeness checklist (structure, traceability, boundary-case coverage)
  engine.py    session, phases, LLM turns, guardrails on every change
  testing.py   tester model / compiled code / judge / expert review / approval
  prompts.py   system prompts (non-technical vs technical expert, domain packs)
  llm.py       Claude client: structured JSON, cost ledger, hard budget stop
  render.py    readable rulebook (Markdown)
  ontology.py  shared ontology of business assets: model-proposed mapping, merged and validated by code
  export.py    PDF, Obsidian vaults (rulebook + shared ontology), code, tests, zip
  guard.py     PII masking, verbatim-quote check
  storage.py   JSON sessions (pause / resume)
  ui_components.py  session list with right-click menu, Obsidian-style force graph (inline JS)
app.py         Streamlit test UI
```

The model has these elements: **inputs** (the input contract), **terms** (glossary), **derived values** (formulas),
**decisions** (decision tables with `unique` / `first` / `collect` hit policies, so tables can feed other tables),
**judgments** (non-measurable steps with explicit criteria and a closed list of outputs) and **outcomes** (the action
that follows each result).

Screenshots and a tour of every screen: [docs/screenshots](docs/screenshots/README.md).

## Guardrails (enforced in code, not just in prompts)

- **No invented rules.** "stated" requires a verbatim quote from the expert, otherwise the element is downgraded to
  "inferred", which blocks completion until confirmed. "confirmed" is only accepted for ids that were the subject of
  the question the expert just answered.
- **No silent changes.** A stated or confirmed element cannot be modified or deleted unless the expert was just asked
  about it, or just said so in their own words. Every change is in the changelog with before/after.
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

## Cost notes

The default is Claude Opus 5.5 at low effort. A full interview (about 15 questions, a best-practice search and a test
round) can come close to $1. For more turns on the same budget, switch the interviewer model to Claude Sonnet 5.5 in
the sidebar. Each request sends the current model, the checklist and the last 12 messages, not the whole transcript,
so request size stays bounded. The system prompts are cached.

## Known limits of this POC / next steps

- Text input only (no attachments yet). The generated code already runs CSV and Excel files (Code & run tab).
- Single expert. Multi-expert collaboration needs per-element authorship and conflict resolution.
- Best practices come from web search. Next: the company's own documents (RAG over policies).
- Coverage uses boundary sampling, not a solver, so "never fires" is a warning, not a proof.
- Judgment steps escalate when run without a judge. An LLM judge with logging is the next step.
- Lookups against reference tables (vendor lists, etc.) are not modelled yet.

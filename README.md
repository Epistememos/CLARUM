# CLARUM: proof of concept

CLARUM turns an expert's knowledge of one workflow into:

1. a precise rulebook with no room for interpretation (PDF + Markdown),
2. a traceability graph and data dictionary (Obsidian vault, colour-coded by certainty),
3. deterministic Python code, compiled from the rulebook without any LLM,
4. a regression test suite validated by the expert.

## Run it

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "sk-ant-..."      # or: ant auth login
.venv\Scripts\streamlit run app.py
.venv\Scripts\python -m pytest            # 15 offline tests, no API calls
```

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
  export.py    PDF, Obsidian vault, code, tests, zip
  guard.py     PII masking, verbatim-quote check
  storage.py   JSON sessions (pause / resume)
app.py         Streamlit test UI
```

The model has these elements: **inputs** (the input contract), **terms** (glossary), **derived values** (formulas),
**decisions** (decision tables with `unique` / `first` / `collect` hit policies, so tables can feed other tables),
**judgments** (non-measurable steps with explicit criteria and a closed list of outputs) and **outcomes** (the action
that follows each result).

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

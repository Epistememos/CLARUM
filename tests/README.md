# Tests

| folder | what it tests | API calls |
|---|---|---|
| [unit/](unit/) | single parts: expression language, compiler, checklist, shared ontology and vault export | none |
| [integration/](integration/) | guardrails, exports and the full interview flow, with a scripted fake model | none |
| [simulated_expert/](simulated_expert/README.md) | the real interviewer against a simulated expert with a hidden answer key | yes, when you run it |
| [fixtures/](fixtures/) | the sample expense rulebook the tests share | |

```powershell
.venv\Scripts\python -m pytest                       # everything offline (unit, integration, answer-key check)
.venv\Scripts\python -m pytest tests\unit            # one folder
.venv\Scripts\python -m tests.simulated_expert.run   # the live test, costs about $0.30 a run
```

`pytest` never calls the API. The simulated expert only runs when you start it yourself.

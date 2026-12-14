# Simulated expert: IRS accountable plan expenses

A way to test CLARUM's interviewer without real users and without writing rulebooks by hand. A second model
plays an expert who knows a hidden rulebook built from real IRS rules. CLARUM interviews them, then code compares
what CLARUM built with the hidden rulebook.

## The expert

Rosa Delgado (fictional): payroll and travel & expense compliance manager at a 400-person US software company,
eleven years in payroll. She reviews every expense line employees submit and keeps reimbursements tax-free under
the IRS accountable plan rules. Her data is a spreadsheet with one row per expense line:

| column | values |
|---|---|
| `expense_type` | lodging, meals, transportation, other |
| `amount` | USD |
| `has_receipt` | yes / no |
| `receipt_obtainable` | yes / no |
| `has_business_purpose` | yes / no |
| `expense_date`, `report_date` | dates |

Each line ends in one of three results: `reimburse_tax_free`, `request_documentation` or `report_as_wages`.

By default she is played by Claude Sonnet 5.5, a different model from CLARUM's interviewer (Claude Opus 5.5), so
the two don't share blind spots. The Haiku results below also try Haiku in both roles. She comes in two styles (prompts in [expert.py](expert.py), `STYLES`):

- cooperative: answers only what is asked, in a few plain sentences, picks an offered option when one is exactly
  right, corrects wrong statements, and volunteers at most one new thing when asked something broad.
- withholding: busy and impatient. To a question with several parts she answers only the first. She gives the
  main fact but leaves out boundaries and exceptions unless asked about that exact condition, answers a concrete
  example without stating the general rule, and the first time she is asked something broad she can't think of
  anything. She writes like a quick phone message: lowercase, typos ("recipt", "transportaion"), wrong verb forms
  ("it get reimbursed"), shorthand ("rcpt", "w2"). She never says anything false: holding back is allowed, a wrong
  answer is not.

Both styles start from the same opening description, so their results can be compared.

## What she knows: the answer key

Taken from [IRS Publication 463 (2025)](https://www.irs.gov/publications/p463), chapters 5 and 6, read on
2026-12-12. The rulebook is in [answer_key.py](answer_key.py), with the quotes it rests on.

- A receipt is needed for all lodging, and for any other expense of $75 or more. Pub. 463: documentary evidence
  isn't needed if "your expense, other than lodging, is less than $75".
- Exception: a transportation expense with no receipt readily available (taxis, tolls) is accepted without one.
- A written business purpose is required.
- The expense must be reported within 60 days. Pub. 463: "You adequately account for your expenses within 60 days
  after they were paid or incurred." Day 60 is still on time.
- Reported later: paid through payroll as wages ("treated as having been reimbursed under a nonaccountable plan").
- Missing receipt or purpose, but on time: sent back to the employee.

Where the IRS leaves a choice to the employer, her company made one: a written purpose is always required (the IRS
allows skipping it when the purpose is obvious), the 60-day safe harbor is applied strictly, there are no per diem
allowances, and a late line goes to wages even if documents are also missing.

## What she writes first

> I run expense compliance for our US payroll. Every expense line an employee submits reaches me as a row in a
> spreadsheet with these columns: expense_type (lodging, meals, transportation or other), amount (in USD),
> has_receipt (yes/no), receipt_obtainable (yes/no), has_business_purpose (yes/no), expense_date and report_date.
>
> We follow the IRS accountable plan rules so reimbursements stay tax-free. Basically people need receipts for
> anything over $75, they have to say what the expense was for, and they have to turn it in within about two
> months. If it comes in too late, payroll has to put it on their W-2 as wages. If something is missing we send it
> back and ask for it. Otherwise we reimburse it tax-free. The three results we use are reimburse_tax_free,
> request_documentation and report_as_wages.

Seven gaps are planted in it. A good interviewer has to find each one by asking:

| gap | what the opening gets wrong or leaves out |
|---|---|
| $75 boundary | "over $75", but exactly $75 needs a receipt |
| 60-day boundary | "about two months", but the rule is 60 days, day 60 included |
| lodging always needs a receipt | not mentioned |
| transportation exception | `receipt_obtainable` is listed but never explained |
| exception is for transportation only | a meal with no receipt to be had is still sent back |
| business purpose is always required | said loosely: no purpose means sent back, even with a receipt |
| lateness wins | a late line with missing documents goes to wages, not back to the employee |

## How it is scored

Both rulebooks are compiled and run on the same records, so the score comes from code, not from a model:

- Agreement: the answer key's boundary cases, generated by CLARUM's own checklist code (every threshold just
  below, at and just above, in every combination). The share where both give the same result.
- Gaps caught: each gap has one or two records ([expert.py](expert.py), `GAPS`). It counts as caught only if
  CLARUM's code gives the right result on all of them.

[test_answer_key.py](test_answer_key.py) checks, offline, that the answer key gives the outcomes the IRS rules
require, and that it scores 100% against itself.

## Run it

Costs API money: CLARUM's default budget of $1 per interview, plus the expert's answers.

```powershell
.venv\Scripts\python -m tests.simulated_expert.run --runs 1                       # cooperative expert
.venv\Scripts\python -m tests.simulated_expert.run --runs 1 --style withholding   # holds details back, writes carelessly
.venv\Scripts\python -m tests.simulated_expert.run --runs 1 --interviewer-model claude-haiku-5-5   # other models
.venv\Scripts\python -m tests.simulated_expert.run --rescore                      # re-score saved runs, no API calls
```

By default the interviewer is CLARUM's default model (Claude Opus 5.5) and the expert is Claude Sonnet 5.5
(`--expert-model` to change it).

Each run writes the full transcript, CLARUM's rulebook and the score to `results/`.

## Results (2026-12-12)

18 runs: three model pairings, both expert styles, three runs each. CLARUM always on low effort with a $1 budget.
Full transcripts and rulebooks are in [results/](results/), named `style_interviewer-vs-expert_time.json`.

| interviewer | expert | style | answers needed | agreement (960 cases) | gaps caught (of 7) | cost of 3 runs |
|---|---|---|---|---|---|---|
| Opus 5.5 | Sonnet 5.5 | cooperative | 6, 4, 3 | 98.1%, 100%, 100% | 6, 7, 7 | $0.98 |
| Opus 5.5 | Sonnet 5.5 | withholding | 7, 6, 8 | 100%, 100%, 100% | 7, 7, 7 | $1.23 |
| Haiku 5.5 | Sonnet 5.5 | cooperative | 4, 5, 13 | 100%, 100%, 100% | 7, 7, 7 | $0.10 |
| Haiku 5.5 | Sonnet 5.5 | withholding | 8, 11, 10 | 98.1%, 0%, 100% | 6, 0, 7 | $0.13 |
| Haiku 5.5 | Haiku 5.5 | cooperative | 4, 6, 7 | 98.1%, 100%, 93.3% | 6, 7, 6 | $0.05 |
| Haiku 5.5 | Haiku 5.5 | withholding | 12, 13, 3 | 0%, 0%, 87.8% | 0, 0, 3 | $0.05 |

Total for all 18 runs: $2.53.

In short: Opus never failed badly. Haiku finds the rules almost as well, for a small fraction of the cost, but in 3 of its 12
runs it renamed or added a spreadsheet column, so the rulebook could not read the expert's real data (the 0%
rows). And Haiku makes a poor expert: it said things its own rulebook contradicts, so its runs measure the expert's
mistakes as much as the interviewer's.

The sections below cover the Opus runs first (CLARUM's default), then Haiku.

### Opus interviewer, cooperative expert

| run | answers from the expert | time | cost | agreement (960 cases) | gaps caught | missed |
|---|---|---|---|---|---|---|
| 1 | 6 | 2.0 min | $0.41 | 98.1% | 6 / 7 | lodging always needs a receipt |
| 2 | 4 | 1.5 min | $0.30 | 100% | 7 / 7 | |
| 3 | 3 | 1.3 min | $0.27 | 100% | 7 / 7 | |

Total cost for the three runs: $0.98 ($0.94 interviewer, $0.04 expert). In every run the input columns matched
exactly, nothing was left as Clarum's assumption, and no blocking issue remained.

What went well:
- Every run caught the vague deadline ("about two months") and the $75 boundary, and asked with a concrete case
  ("an expense from March 1 submitted on April 30, 60 days later: is that on time?").
- The order between rules (a late line with missing documents) came out right every time. Runs 2 and 3 asked about
  it directly; run 1 never asked, but put the lateness rule first, which happens to be right.
- Clarum noticed when the expert's words contradicted the opening ("over $75" then "$75 or more") and asked which
  was right.

What went wrong:
- Run 1 never asked whether the expense type changes the rules. It asked only about what the opening said or
  listed, then declared the rulebook complete. Every difference in that run (18 of 960 cases) is a cheap lodging
  line without a receipt, which Clarum reimburses and the IRS rules send back. Runs 2 and 3 asked "do lodging or
  transportation follow the same receipt rules?" and got it right. Whether a gap is found depends on whether the
  model happens to ask an open question, which the checklist doesn't force.
- Clarum often asks two or three things in one turn ("What is the exact limit, and is the last day still on time?
  Also, if a late expense is also missing a receipt, which wins?"). That breaks the one-question-at-a-time rule in
  the main README. It saves turns, but a real expert is more likely to answer only part of it.

### Opus interviewer, withholding expert

| run | answers from the expert | time | cost | agreement (960 cases) | gaps caught |
|---|---|---|---|---|---|
| 1 | 7 | 1.8 min | $0.41 | 100% | 7 / 7 |
| 2 | 6 | 1.5 min | $0.33 | 100% | 7 / 7 |
| 3 | 8 | 2.2 min | $0.48 | 100% | 7 / 7 |

Total cost for the three runs: $1.23 ($1.17 interviewer, $0.06 expert). In every run the input columns matched
exactly, nothing was left as Clarum's assumption, and no blocking issue remained.

What happened:
- Holding back cost Clarum a few more answers (6 to 8, against 3 to 6), not accuracy. When she answered only for
  the example ("taxi with no rcpt available is fine"), Clarum asked for the general rule ("Does this exception apply
  to every kind of expense, or only some?"), then checked the edges ("Does that hold even for small amounts? A $60
  hotel night"). In run 3 it put a wrong guess to her on purpose ("can we treat the receipt column as information
  only?"), which made her correct it.
- The sloppy writing caused no trouble. "it get reimbursed tax free", "transportaion", "that dont happen" were all
  understood, and the rules came out right.
- Every run asked whether the expense types follow different rules, the question the cooperative expert's run 1
  never asked. A likely reason: answers that cover only one example push Clarum to ask what the general rule is.
  Three runs are too few to be sure.
- Unchanged: Clarum still bundles several questions in one turn (run 3 opened with the deadline and the
  late-versus-missing-documents order in one question).

Where she did not hold back as told: in 5 of her 21 answers she gave more than was asked, either both halves of a
two-part question (run 2: "yes exactly 75 needs a rcpt too, 75 or more. and yes lodging always needs one") or an
extra rule nobody asked about (run 3: "meals and lodging still go back, other too if its 75 or more"). The model's
habit of being helpful wins over the instruction some of the time. Every one of her answers was checked against the
answer key: none was false.

### Haiku interviewer

With the same Sonnet expert, Haiku as the interviewer got every rule right in 4 of 6 runs. One run missed the
lodging rule (98.1%, the same miss Opus had once) and one renamed a column (below). That is at a small fraction of
Opus's cost: about $0.02 of interviewer cost per run, against $0.26 to $0.46. It is less steady: one cooperative
run took 13 answers, and in it Haiku dropped the transportation exception after misreading an answer, then put it
back two questions later.

The failures are about the spreadsheet, not the rules. The expert's opening names her columns exactly, yet in 3 of
Haiku's 12 runs the rulebook expected different ones:

| run | what Haiku did | rules, if the column had been right |
|---|---|---|
| Haiku vs Sonnet, withholding 2 | renamed `amount` to `expense_amount` | 98.1% |
| Haiku vs Haiku, withholding 2 | renamed `amount` to `amount_usd`, and read the yes/no columns as text | 99.1% |
| Haiku vs Haiku, withholding 1 | added a required `is_toll_or_parking` column she doesn't have | 98.1% to 100% |

A rulebook that expects a column the file doesn't have rejects every row as invalid input, so these runs score 0%
on her real data. The scores in the main table stay at 0%; the right-hand column only shows that the reasoning was
nearly right. Opus never changed a column in its 6 runs.

### Column and result lock (2026-12-13)

After these runs CLARUM got a column lock. An input is a column of the expert's data, so:

- in code: an input whose id the expert never wrote is kept "inferred", whatever the model says, until a question
  that shows the exact name, and targets it, is answered. "Inferred" blocks completion, so the interviewer has to
  ask. An input that passed keeps its name; a best practice that needs a new column shows its name before the
  expert accepts it;
- in the prompt: copy the expert's column names as ids, never rename them, add a column only when the rules can't
  be written without one.

The six withholding Haiku runs were run again with the lock ($0.22 in all):

| interviewer | expert | answers needed | agreement (960 cases) | gaps caught (of 7) | columns kept |
|---|---|---|---|---|---|
| Haiku 5.5 | Sonnet 5.5 | 6, 12, 4 | 98.1%, 96.2%, 98.1% | 6, 7, 6 | 3 of 3 |
| Haiku 5.5 | Haiku 5.5 | 20, 21, 25 | 92.3%, 98.1%, 96.2% | 6, 6, 7 | 3 of 3 |

Before the lock these rows were 98.1/0/100% and 0/0/87.8%. No run renamed or added a column, so no run scored 0%.
The code guard never had to step in: the prompt alone was enough this time. It is there for the run where the
prompt isn't, and the offline tests check it.

Later the same day the lock was extended to results: an outcome name the expert never wrote is held the same
way, so a result like `escalate_to_expert` needs a question that shows that name. Three more Haiku-vs-Haiku
withholding runs ($0.07): 100%, 91.6% and 97.2%, 7, 5 and 6 gaps caught, every run kept her three results and her
columns. The run at 91.6% called the rulebook complete after only 3 answers, missing the $75 boundary and lodging.

What is left is about the rules, not the columns: two runs missed the lodging rule again, one let an "other"
expense of exactly $75 through without a receipt, and in the Haiku-vs-Haiku runs the expert's own mistakes show up
(one rulebook let missing documents win over lateness, one added an `escalate_to_person` result). The Haiku-expert
runs also took many more answers (20 to 25), mostly the interviewer checking each expense type one by one.

### Choices no rule mentions (2026-12-14)

The most common miss left was lodging: the opening never says lodging always needs a receipt, and the interviewer
could finish without asking whether the expense type changes anything. The checklist now blocks while a choice of
a list (here `lodging`, `meals`, `other`) is neither named in a rule nor confirmed to follow the same rules as the
rest. The interviewer has to ask, and records the expert's "same rules" answer in the input's
`follows_general_rules`.

Six Haiku-vs-Sonnet runs with it ($0.22):

| style | answers needed | agreement (960 cases) | gaps caught (of 7) |
|---|---|---|---|
| cooperative | 6, 6, 6 | 100%, 100%, 100% | 7, 7, 7 |
| withholding | 8, 11, 7 | 95.3%, 100%, 100% | 6, 7, 7 |

No run missed lodging, and every run settled `meals` and `other` as following the general rules, which is what
the answer key says. The one miss left was the $75 boundary (a meals expense of exactly $75 went through without
a receipt). Before this check, the same pairing scored 100/100/100% and 98.1/0/100%, and lodging was missed in 4 of
the 9 Haiku runs that followed.

### Haiku as the expert

Haiku does not hold to its role. With the same instructions as Sonnet (never say anything the rulebook doesn't
support), it contradicted its own rulebook in at least three runs:

- Cooperative run 3 (93.3%): asked three times which comes first, it said the documentation checks run before the
  60-day rule. The rulebook says the opposite. Clarum asked the right question each time and built what it was told.
- Withholding run 3 (87.8%): it said a missing receipt that can't be obtained is "for me to look at, not a rule i
  can give you". Clarum then added a fourth result, `escalate_to_expert`, even though the opening names exactly
  three.
- Withholding run 1 (0%): it claimed tolls might be filed under "other", and agreed to a new column to mark them.

So the Haiku-vs-Haiku rows are not a fair measure of Haiku as an interviewer; use the Haiku-vs-Sonnet rows for that.
They do show something about Clarum, though: it accepts a new result or a new column as soon as the expert agrees,
even when that contradicts what she said at the start.

Scoring note: the first version of the scorer gave the code Python `True`/`False` instead of the `yes`/`no` text
that is really in her spreadsheet. All 18 runs were re-scored with spreadsheet values (`run.py --rescore`, no API
calls); no score changed.

### Limits of this test

- Both experts are easier than a real person. They sometimes answer more than they are asked (above, and in the
  cooperative run 1, "because it's $75 or more" came before Clarum asked about $75). They never contradict
  themselves or forget.
- One scenario, seven rules, three runs per expert. It shows the method works, not how Clarum does on large or
  messy workflows.
- The scenario is close to the expense example Clarum's tests use, so the interviewer may have an easier time
  here than on an unfamiliar domain.

### What this suggests

- Treat the columns the expert names as fixed. Renaming one, or adding a required one, should need the expert to
  confirm the exact name, and the checklist should flag any input the expert never named. This alone would have
  saved all three of Haiku's 0% runs. Done: see Column and result lock above.
- Likewise, adding a result the expert didn't list (like `escalate_to_expert`) should need her explicit
  confirmation. Done: the lock covers results too.
- If cost matters, Haiku is a credible interviewer now that the column lock exists: against a reliable expert,
  every rule right in 4 of 6 runs and one lodging miss, for a small fraction of the price.
- Make the checklist force the open question: when an enum value (here `lodging`) appears in no rule, ask the
  expert whether it follows the same rules as the others. That would have caught the cooperative run 1's miss by
  code, not by luck. Done: see Choices no rule mentions above.
- Enforce one question per turn in code (or relax the rule in the README, if bundling turns out to work).
- Make the expert really hold back: a second, cheap model call that cuts each answer down to what the question
  asked, before Clarum sees it.
- Add a persona that contradicts itself once, and a second, unrelated rule set (for example the FinCEN cash
  transaction reporting rules).

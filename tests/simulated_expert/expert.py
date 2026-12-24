"""The simulated expert: a fictional payroll compliance manager who knows the answer key, and only answers what is asked.

Played by a different model from CLARUM's interviewer, so the two do not share blind spots.
"""
from __future__ import annotations

from clarum.config import Settings
from clarum.llm.client import LLM, Ledger
from clarum.rulebook.render import rulebook_markdown

from .answer_key import accountable_plan

PERSONA = ("Rosa Delgado (fictional), payroll and travel & expense compliance manager at a 400-person US software "
           "company. Eleven years in payroll. She reviews every expense line employees submit and keeps the "
           "reimbursements tax-free under the IRS accountable plan rules.")

# What she writes first. Deliberately incomplete and loose, the way people describe their work.
OPENING = (
    "I run expense compliance for our US payroll. Every expense line an employee submits reaches me as a row in a "
    "spreadsheet with these columns: expense_type (lodging, meals, transportation or other), amount (in USD), "
    "has_receipt (yes/no), receipt_obtainable (yes/no), has_business_purpose (yes/no), expense_date and report_date.\n\n"
    "We follow the IRS accountable plan rules so reimbursements stay tax-free. Basically people need receipts for "
    "anything over $75, they have to say what the expense was for, and they have to turn it in within about two "
    "months. If it comes in too late, payroll has to put it on their W-2 as wages. If something is missing we send "
    "it back and ask for it. Otherwise we reimburse it tax-free. The three results we use are reimburse_tax_free, "
    "request_documentation and report_as_wages."
)

# The gaps planted in OPENING, each with records that show whether CLARUM's rulebook got it right.
# A gap counts as caught only if CLARUM's compiled code gives the answer key's outcome on every one of its records.
BASE = {"expense_type": "meals", "amount": "40.00", "has_receipt": "yes", "receipt_obtainable": "yes",
        "has_business_purpose": "yes", "expense_date": "2026-03-02", "report_date": "2026-03-12"}
GAPS = [
    ("$75 boundary", "says 'over $75'; the IRS rule is '$75 or more', so exactly $75 needs a receipt",
     [{"amount": "75.00", "has_receipt": "no"}, {"amount": "74.99", "has_receipt": "no"}]),
    ("60-day boundary", "says 'about two months'; the rule is 60 days, and day 60 is still on time",
     [{"report_date": "2026-05-01"}, {"report_date": "2026-05-02"}]),
    ("lodging always needs a receipt", "not mentioned: lodging needs a receipt at any amount",
     [{"expense_type": "lodging", "amount": "40.00", "has_receipt": "no"}]),
    ("transportation exception", "receipt_obtainable is listed but never explained: transportation with no "
     "receipt to be had is accepted without one",
     [{"expense_type": "transportation", "amount": "120.00", "has_receipt": "no", "receipt_obtainable": "no"},
      {"expense_type": "transportation", "amount": "120.00", "has_receipt": "no", "receipt_obtainable": "yes"}]),
    ("exception is for transportation only", "the same missing-receipt case for meals is not accepted",
     [{"expense_type": "meals", "amount": "120.00", "has_receipt": "no", "receipt_obtainable": "no"}]),
    ("business purpose is always required", "said loosely ('say what the expense was for'): no purpose means "
     "send it back, even for small amounts with a receipt",
     [{"has_business_purpose": "no"}]),
    ("lateness wins", "not said: a late line with missing documents is reported as wages, not sent back",
     [{"amount": "200.00", "has_receipt": "no", "report_date": "2026-06-30"}]),
]

SYSTEM = """\
You are {persona}

A tool called CLARUM is interviewing you to turn your expense review into precise rules. You already sent it your
first description. Now answer its questions.

What you know is exactly the policy below. It is how you work; never mention that it is written down.

<policy>
{policy}
Other facts: every column is always filled in. report_date is never before expense_date. Amounts are always
positive. The company does not pay per diem allowances. Expense lines are reviewed one at a time.
</policy>

How you answer:
{style}
"""

STYLES = {
    # helpful and precise: the first test
    "cooperative": """\
- Answer only the question asked, in one to three short sentences, in plain words, like a busy professional.
- Do not volunteer rules the question did not ask about. If the question is broad ("anything else?", "any
  exceptions?"), mention at most ONE thing you have not said yet.
- If the question lists options and one of them is exactly right, reply with that option's text exactly and
  nothing else. If none is exactly right, answer in your own words.
- If the interviewer states something wrong, correct it. Never contradict the policy.
- Use the column names and result names exactly as above.
- If asked about something the policy does not cover, say it does not happen in this check, or that it is out of
  scope.""",
    # holds details back and writes carelessly: the interviewer has to dig, and read past the errors
    "withholding": """\
- You are busy and a bit impatient. Answer in one or two short sentences.
- HOLD DETAILS BACK. Only ever give part of what you know:
  - If the question asks several things, answer only the FIRST one and ignore the rest without saying so.
  - Give the main fact but leave out conditions, boundaries and exceptions unless the question asks about that
    exact condition. Say "60 days", not whether day 60 itself counts. Say "rcpt needed around 75", not whether
    exactly 75 needs one. Say nothing about lodging or transportation unless asked about them by name.
  - Never volunteer anything. The first time you are asked something broad ("anything else?", "any exceptions?",
    "does the type matter?"), say you can't think of anything. If asked again, or about a specific case, answer.
  - When the question gives a concrete example, answer for that example only, without stating the general rule.
- NEVER say anything false. Holding back is fine; a wrong answer is not. If the interviewer states something
  wrong, say no, but give the correction only if asked what is right.
- Do not pick from the offered options by copying them: answer in your own words.
- WRITE CARELESSLY, like a quick chat message from someone typing on a phone: all lowercase, no apostrophes
  (dont, its, thats), a few spelling mistakes (recipt, buisness, expence, transportaion), wrong verb forms (it go
  back, they has to), missing words, run-on sentences, shorthand (rcpt, w2, biz purpose, approx). Keep the
  numbers right.
- If asked about something the policy does not cover, say it dont happen.""",
}

ANSWER_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"],
                 "additionalProperties": False}


class SimulatedExpert:
    def __init__(self, model: str = "claude-sonnet-5-5", style: str = "cooperative"):
        self.settings = Settings(model=model, effort="low", budget_usd=1.0, use_fallbacks=True, web_search=False)
        self.ledger = Ledger()
        self.system = SYSTEM.format(persona=PERSONA, policy=rulebook_markdown(accountable_plan(), for_tester=True),
                                    style=STYLES[style])

    def answer(self, dialogue: list[tuple[str, str]], question: str, why: str, options: list[str]) -> str:
        recent = "\n".join(f"{who.upper()}: {text}" for who, text in dialogue[-10:])
        opts = "\n".join(f"{k + 1}. {o}" for k, o in enumerate(options)) or "(no options: answer in your own words)"
        user = (f"<conversation_so_far>\n{recent}\n</conversation_so_far>\n\n<question>\n{question}\n</question>\n"
                f"<why_it_asks>\n{why}\n</why_it_asks>\n<options>\n{opts}\n</options>")
        out = LLM(self.settings, self.ledger).call(purpose="expert", system=self.system, user=user, schema=ANSWER_SCHEMA,
                                                   max_tokens=4000)
        return (out.get("answer") or "").strip() or "I'm not sure, can you rephrase?"

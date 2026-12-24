"""The hidden answer key: what the simulated expert knows, written as a CLARUM rulebook.

The rules come from IRS Publication 463 (2025), "Travel, Gift, and Car Expenses", read on 2026-12-12 at
https://www.irs.gov/publications/p463. Where the IRS text leaves a choice to the employer, the expert's company
made one; those choices are marked POLICY below.

Sources (verbatim):
- Ch. 5, Documentary evidence: "You must generally have documentary evidence such as receipts, canceled checks,
  or bills, to support your expenses." Exceptions: "Your expense, other than lodging, is less than $75." and "You
  have a transportation expense for which a receipt isn't readily available."
- Ch. 5, Business purpose: "You must generally provide a written statement of the business purpose of an expense."
- Ch. 6, Accountable plans: "You must adequately account to your employer for these expenses within a reasonable
  period of time." Reasonable period: "You adequately account for your expenses within 60 days after they were
  paid or incurred."
- Ch. 6, Accountable plan rules not met: "All reimbursements that fail to meet all three rules for accountable
  plans are generally treated as having been reimbursed under a nonaccountable plan." (reported as wages, W-2 box 1)

POLICY choices of the expert's company:
- A written business purpose is always required (the IRS allows skipping it when the purpose is obvious).
- The 60-day safe harbor is applied strictly: accounted after 60 days -> reported as wages.
- The company does not use per diem allowances, so the per diem exception does not apply.
- A late report is reported as wages even if documents are also missing (lateness cannot be fixed later).
"""
from clarum.rulebook.ir import Decision, Derived, InputField, Meta, Outcome, Rule, Source, Workflow

S = Source(origin="expert", quote="IRS Publication 463 (2025)")


def accountable_plan() -> Workflow:
    r = lambda id_, when, out, why: Rule(id=id_, when=when, output=out, explanation=why, certainty="confirmed", source=S)  # noqa: E731
    return Workflow(
        meta=Meta(name="Accountable plan expense check",
                  purpose="Decide, for each employee expense line, whether it is reimbursed tax-free under the IRS "
                          "accountable plan rules, sent back for documents, or reported as wages.",
                  final_decision="final_decision"),
        inputs=[
            InputField(id="expense_type", type="enum", allowed_values=["lodging", "meals", "transportation", "other"],
                       follows_general_rules=["meals", "other"], description="Kind of expense", certainty="confirmed", source=S),
            InputField(id="amount", type="decimal", unit="USD", description="Amount of the expense line", certainty="confirmed", source=S),
            InputField(id="has_receipt", type="boolean", description="A receipt or bill is attached", certainty="confirmed", source=S),
            InputField(id="receipt_obtainable", type="boolean", certainty="confirmed", source=S,
                       description="A receipt could reasonably have been obtained (taxis, tolls, parking often have none)"),
            InputField(id="has_business_purpose", type="boolean", description="A written business purpose is on the line",
                       certainty="confirmed", source=S),
            InputField(id="expense_date", type="date", description="Date the expense was paid or incurred", certainty="confirmed", source=S),
            InputField(id="report_date", type="date", description="Date the employee submitted it", certainty="confirmed", source=S),
        ],
        derived=[Derived(id="days_to_report", type="integer", expression="days_between(expense_date, report_date)",
                         description="Days between the expense and the report", certainty="confirmed", source=S)],
        decisions=[
            Decision(id="documentation", question="Is the expense properly documented?", hit_policy="first",
                     outputs=["complete", "incomplete"], certainty="confirmed", source=S,
                     precedence=["no_purpose>transport_exception", "transport_exception>receipt_75"], rules=[
                         r("no_purpose", ["not has_business_purpose"], "incomplete", "A written business purpose is always required"),
                         r("lodging_receipt", ["expense_type == 'lodging'", "not has_receipt"], "incomplete",
                           "Lodging always needs a receipt, whatever the amount"),
                         r("transport_exception", ["expense_type == 'transportation'", "not has_receipt", "not receipt_obtainable"],
                           "complete", "Transportation with no receipt readily available is accepted without one"),
                         r("receipt_75", ["amount >= 75", "not has_receipt"], "incomplete", "A receipt is needed for $75 or more"),
                         r("documented", [], "complete", "Everything required is there"),
                     ]),
            Decision(id="final_decision", question="What happens to the expense line?", hit_policy="first",
                     outputs=["reimburse_tax_free", "request_documentation", "report_as_wages"], certainty="confirmed", source=S,
                     precedence=["late>missing_docs"], rules=[
                         r("late", ["days_to_report > 60"], "report_as_wages", "Accounted for more than 60 days after the expense"),
                         r("missing_docs", ["documentation == 'incomplete'"], "request_documentation", "Something required is missing"),
                         r("ok", [], "reimburse_tax_free", "Meets the accountable plan rules"),
                     ]),
        ],
        outcomes=[
            Outcome(id="reimburse_tax_free", action="approve", meaning="Reimburse; not included in wages", certainty="confirmed", source=S),
            Outcome(id="request_documentation", action="request_info", meaning="Send back to the employee for the missing receipt or purpose",
                    certainty="confirmed", source=S),
            Outcome(id="report_as_wages", action="other", meaning="Reimburse through payroll as taxable wages (W-2 box 1)",
                    certainty="confirmed", source=S),
        ],
    )

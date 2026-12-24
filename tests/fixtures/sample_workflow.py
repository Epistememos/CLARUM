"""A small hand-written workflow used by the tests (no LLM needed)."""
from clarum.rulebook.ir import Decision, Derived, InputField, Meta, Outcome, Rule, Source, Term, Workflow

S = Source(origin="expert", quote="test")


def expense_workflow() -> Workflow:
    return Workflow(
        meta=Meta(name="Expense report check", purpose="Check employee expense reports", final_decision="final_decision"),
        inputs=[
            InputField(id="amount", type="decimal", description="Amount in EUR", certainty="confirmed", source=S),
            InputField(id="has_receipt", type="boolean", certainty="confirmed", source=S),
            InputField(id="category", type="enum", allowed_values=["travel", "meals", "entertainment"],
                       follows_general_rules=["travel", "meals"], certainty="confirmed", source=S),
            InputField(id="expense_date", type="date", certainty="confirmed", source=S),
            InputField(id="submission_date", type="date", certainty="confirmed", source=S),
        ],
        terms=[Term(id="late_submission", name="Late submission", definition="Submitted more than 30 days after the expense", maps_to=["days_late"], certainty="confirmed", source=S)],
        derived=[Derived(id="days_late", type="integer", expression="days_between(expense_date, submission_date)", certainty="confirmed", source=S)],
        decisions=[
            Decision(
                id="receipt_check", question="Is the receipt situation acceptable?", hit_policy="first",
                outputs=["ok", "missing_receipt"], certainty="confirmed", source=S,
                rules=[
                    Rule(id="receipt_needed", when=["amount > 50", "not has_receipt"], output="missing_receipt", certainty="confirmed", source=S, explanation="Receipts are mandatory above 50 EUR"),
                    Rule(id="receipt_ok", when=[], output="ok", certainty="confirmed", source=S, explanation="Otherwise fine"),
                ],
            ),
            Decision(
                id="final_decision", question="What happens to the report?", hit_policy="first",
                precedence=["reject_late>flag_entertainment", "reject_no_receipt>flag_entertainment",
                            "reject_no_receipt>approve_rest", "flag_entertainment>approve_rest"],
                outputs=["approve", "reject", "flag"], certainty="confirmed", source=S,
                rules=[
                    Rule(id="reject_late", when=["days_late > 30"], output="reject", certainty="confirmed", source=S, explanation="Late submissions are rejected"),
                    Rule(id="reject_no_receipt", when=["receipt_check == 'missing_receipt'"], output="reject", certainty="confirmed", source=S),
                    Rule(id="flag_entertainment", when=["category == 'entertainment'", "amount >= 200"], output="flag", certainty="confirmed", source=S),
                    Rule(id="approve_rest", when=["days_late <= 30"], output="approve", certainty="confirmed", source=S),
                ],
            ),
        ],
        outcomes=[
            Outcome(id="approve", action="approve", certainty="confirmed", source=S),
            Outcome(id="reject", action="reject", certainty="confirmed", source=S),
            Outcome(id="flag", action="flag", certainty="confirmed", source=S),
        ],
    )

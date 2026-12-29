import pytest

from clarum.rulebook import analysis, compiler
from clarum.rulebook import expr as X
from clarum.rulebook.ir import InputField, Rule, Source

from fixtures.sample_workflow import expense_workflow


def test_expr_whitelist():
    assert X.names("amount > 50 and not has_receipt") == {"amount", "has_receipt"}
    assert X.to_python("amount > 50.5") == "V('amount') > Decimal('50.5')"
    assert X.to_python("kind == 'a'") == "_v(V('kind')) == 'a'"
    assert X.to_python("kind == None") == "V('kind') == None"
    for bad in ["__import__('os')", "amount.real", "x[0]", "open('f')", "lambda: 1", "x is 3"]:
        with pytest.raises(X.ExprError):
            X.parse(bad)


def test_compiled_workflow_runs():
    m = compiler.load(compiler.compile_workflow(expense_workflow()))
    base = {"amount": "120.00", "has_receipt": "yes", "category": "travel", "expense_date": "2025-01-01", "submission_date": "2025-01-10"}
    assert m.run(base)["outcome"] == "approve"
    assert m.run({**base, "has_receipt": "no"})["outcome"] == "reject"
    assert m.run({**base, "submission_date": "2025-03-01"})["outcome"] == "reject"
    r = m.run({**base, "category": "entertainment", "amount": "250"})
    assert r["outcome"] == "flag" and "flag_entertainment" in r["reason"]
    bad = m.run({**base, "category": "gifts"})
    assert bad["outcome"] == "INVALID_INPUT"
    assert m.run({**base, "amount": None})["status"] == "invalid_input"


def test_compilation_is_deterministic():
    assert compiler.compile_workflow(expense_workflow()) == compiler.compile_workflow(expense_workflow())


def test_clean_workflow_has_no_blocking_issues():
    issues, stats = analysis.analyze(expense_workflow())
    assert analysis.blocking(issues) == [], [i.message for i in issues]
    assert stats["samples"] > 0


def test_gap_detected():
    wf = expense_workflow()
    # remove the catch-all rules: now some cases have no answer
    wf.decisions[1].rules = [r for r in wf.decisions[1].rules if r.id != "approve_rest"]
    codes = {i.code for i in analysis.blocking(analysis.analyze(wf)[0])}
    assert "gap" in codes


def test_overlap_detected():
    wf = expense_workflow()
    wf.decisions[1].hit_policy = "unique"
    issues = analysis.blocking(analysis.analyze(wf)[0])
    assert any(i.code == "overlap" for i in issues)


def test_unconfirmed_and_undefined_names_block():
    wf = expense_workflow()
    wf.decisions[1].rules.insert(0, Rule(id="vip", when=["is_vip"], output="approve", certainty="inferred", source=Source()))
    codes = {i.code for i in analysis.blocking(analysis.analyze(wf)[0])}
    assert {"undefined_name", "unconfirmed"} <= codes


def test_missing_optional_data_escalates():
    wf = expense_workflow()
    wf.inputs[1].required = False  # has_receipt optional
    m = compiler.load(compiler.compile_workflow(wf))
    r = m.run({"amount": "120", "category": "travel", "expense_date": "2025-01-01", "submission_date": "2025-01-02"})
    # a missing optional value must never be silently read as "false"
    assert r["outcome"] == "ESCALATE" and r["status"] == "missing_data"


def test_model_text_cannot_inject_code():
    wf = expense_workflow()
    wf.meta.name = 'x"""\nimport os\n"""'
    wf.meta.purpose = 'p\\ """ q'
    wf.decisions[0].question = "q\nraise SystemExit"
    wf.decisions[0].rules[0].explanation = "e\nraise SystemExit"
    wf.inputs[0].description = "d\nraise SystemExit"
    m = compiler.load(compiler.compile_workflow(wf))
    assert "os" not in vars(m)
    compile(compiler.compile_tests(wf, "m"), "t", "exec")


def test_threshold_on_derived_date_value_is_covered():
    # days_late is computed from two dates; "days_late > 30" must still be exercised
    issues, stats = analysis.analyze(expense_workflow())
    assert stats["fired"]["reject_late"] > 0
    assert not any(i.code == "never_fires" for i in issues), [i.message for i in issues]


def test_null_source_fields_are_accepted():
    from clarum.rulebook.ir import InputField
    i = InputField(id="x", type="integer", source={"origin": "expert", "quote": None, "url": None})
    assert i.source.url == "" and i.source.quote == ""


def test_choice_no_rule_mentions_blocks_until_settled():
    wf = expense_workflow()
    cat = next(i for i in wf.inputs if i.id == "category")
    cat.follows_general_rules = ["travel"]  # 'meals' is in no rule and not settled
    issues, stats = analysis.analyze(wf)
    open_ = [i for i in issues if i.code == "unmentioned_values"]
    assert len(open_) == 1 and "'meals'" in open_[0].message and "'travel'" not in open_[0].message
    assert open_[0].severity == "blocking"
    assert stats.get("samples")  # coverage still runs while the question is open

    cat.follows_general_rules = ["travel", "MEALS"]  # settled, case does not matter
    assert not [i for i in analysis.analyze(wf)[0] if i.code == "unmentioned_values"]


def test_choice_counts_as_mentioned_in_a_list():
    wf = expense_workflow()
    cat = next(i for i in wf.inputs if i.id == "category")
    cat.follows_general_rules = []
    wf.decisions[1].rules[2].when = ["category in ['entertainment', 'travel']", "amount >= 200"]
    issues = [i for i in analysis.analyze(wf)[0] if i.code == "unmentioned_values"]
    assert len(issues) == 1 and "'meals'" in issues[0].message and "'travel'" not in issues[0].message


def test_competing_rules_block_until_the_expert_says_which_wins():
    wf = expense_workflow()
    fd = wf.decisions[1]
    fd.precedence.remove("reject_late>flag_entertainment")
    issues = [i for i in analysis.analyze(wf)[0] if i.code == "precedence"]
    assert len(issues) == 1 and issues[0].element_ids[:2] == ["reject_late", "flag_entertainment"]
    assert issues[0].example and issues[0].severity == "blocking"  # a concrete late entertainment case

    fd.precedence.append("flag_entertainment>reject_late")  # the expert said the flag wins, but the order disagrees
    issues = [i for i in analysis.analyze(wf)[0] if i.code == "precedence"]
    assert len(issues) == 1 and "Move flag_entertainment before reject_late" in issues[0].message


def test_competing_rules_are_asked_one_question_per_rule():
    wf = expense_workflow()
    fd = wf.decisions[1]
    fd.precedence = []
    issues = [i for i in analysis.analyze(wf)[0] if i.code == "precedence"]
    # reject_no_receipt competes with two rules: one question for both
    grouped = [i for i in issues if i.element_ids[0] == "reject_no_receipt"]
    assert len(grouped) == 1 and set(grouped[0].element_ids[1:-1]) == {"flag_entertainment", "approve_rest"}
    fd.precedence = ["reject_no_receipt>*", "reject_late>*", "flag_entertainment>approve_rest"]
    assert not [i for i in analysis.analyze(wf)[0] if i.code == "precedence"]


@pytest.mark.parametrize("rule", ["note == 'x'", "note != 'x'", "note in ['x']", "note not in ['x']", "contains(note, 'x')", "note > 'x'"])
def test_a_missing_value_escalates_in_every_comparison_unless_the_rule_asks_for_it(rule):
    wf = expense_workflow()
    wf.inputs.append(InputField(id="note", type="string", required=False))
    record = {"amount": "20", "has_receipt": "yes", "category": "meals", "expense_date": "2025-03-01", "submission_date": "2025-03-05"}
    first = wf.decisions[1].rules
    first.insert(0, Rule(id="noted", when=[rule], output="flag"))
    assert compiler.load(compiler.compile_workflow(wf)).run(record)["status"] == "missing_data"
    first[0].when = ["not is_missing(note)", rule]
    assert compiler.load(compiler.compile_workflow(wf)).run(record)["outcome"] == "approve"

"""The simulated expert's answer key encodes IRS Publication 463 correctly, and the scorer works (no API calls)."""
from clarum.interview import Session
from clarum.rulebook import analysis, compiler

from simulated_expert.answer_key import accountable_plan
from simulated_expert.expert import BASE, GAPS
from simulated_expert.run import score

# what the IRS rules (plus the company's stated policy choices) require for each planted gap's records
EXPECTED = {
    "$75 boundary": ["request_documentation", "reimburse_tax_free"],
    "60-day boundary": ["reimburse_tax_free", "report_as_wages"],
    "lodging always needs a receipt": ["request_documentation"],
    "transportation exception": ["reimburse_tax_free", "request_documentation"],
    "exception is for transportation only": ["request_documentation"],
    "business purpose is always required": ["request_documentation"],
    "lateness wins": ["report_as_wages"],
}


def test_answer_key_matches_the_irs_rules():
    key = accountable_plan()
    assert not analysis.blocking(analysis.analyze(key)[0])  # complete by CLARUM's own checklist
    code = compiler.load(compiler.compile_workflow(key))
    for name, _, records in GAPS:
        got = [code.run({**BASE, **r})["outcome"] for r in records]
        assert got == EXPECTED[name], name


def test_scorer_gives_full_marks_to_the_answer_key_itself():
    s = Session()
    s.workflow = accountable_plan()
    sc = score(s)
    assert sc["agreement"] == 1.0 and sc["gaps_caught"] == sc["gaps_total"] == 7 and sc["inputs_match"]

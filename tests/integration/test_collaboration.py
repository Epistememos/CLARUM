"""Several experts on one workflow: who said what, held changes, settling them, and saving side by side."""
import json

import pytest

from clarum import storage, users
from clarum.deployment.checks import run_checks
from clarum.interview import (Expert, Message, Question, Session, add_expert, apply_changes, deciders, differences, pass_question,
                              refresh_analysis, remove_expert, settle, waiting_for, withdraw)
from clarum.interview.context import interviewer_message

from integration.test_deploy import approved_workflow

PETER, ALEX, CARA = Expert(id="peter_thiel", name="Peter Thiel", area="travel policy"), Expert(id="alex_karp", name="Alex Karp"), Expert(id="cara", name="Cara")


def says(s, who, text):
    s.speaker = who.id
    s.turn += 1
    s.transcript.append(Message(role="expert", text=text, turn=s.turn, author=who.id))


def decision(s, **rule_changes):
    """The final decision as the model would send it back, with some rules changed (rule id -> new `when`)."""
    d = next(d for d in s.workflow.decisions if d.id == "final_decision").model_dump()
    for r in d["rules"]:
        if r["id"] in rule_changes:
            r["when"] = rule_changes[r["id"]]
            r["certainty"], r["source"] = "confirmed", {"origin": "expert", "quote": "after 60 days"}
    return {"op": "upsert", "kind": "decision", "id": "final_decision", "data_json": json.dumps(d), "reason": "asked"}


def team():
    """Peter Thiel owns the workflow and confirmed every rule; Alex Karp joined."""
    s = Session(id="w1", workflow=approved_workflow(), phase="clarify", owner="peter_thiel", people=[PETER], speaker="peter_thiel")
    for _, e in s.workflow.elements():
        e.certainty, e.source.expert = "confirmed", "peter_thiel"
    add_expert(s, ALEX, by=PETER)
    refresh_analysis(s)
    return s


def late(s):
    return next(r for d in s.workflow.decisions for r in d.rules if r.id == "reject_late")


def test_a_rule_records_the_expert_who_said_it_whatever_the_model_claims():
    s = Session(people=[PETER, ALEX])
    says(s, PETER, "receipts are mandatory above fifty euros")
    says(s, ALEX, "the limit applies to every trip")
    term = {"name": "receipt", "definition": "x", "certainty": "stated"}
    for i, quote in (("receipt", "mandatory above fifty euros"), ("trip", "applies to every trip")):
        data = {**term, "source": {"origin": "expert", "quote": quote, "expert": "somebody"}}
        assert apply_changes(s, [{"op": "upsert", "kind": "term", "id": i, "data_json": json.dumps(data)}], set())[1] == []
    assert [t.source.expert for t in s.workflow.terms] == ["peter_thiel", "alex_karp"]
    assert s.changelog[-1].who == "alex_karp"


def test_changing_what_another_expert_settled_is_held_and_blocks():
    s = team()
    says(s, ALEX, "expenses are late only after 60 days")
    version, before = s.workflow.version, late(s).when
    applied, errors = apply_changes(s, [decision(s, reject_late=["days_late > 60"])], {"reject_late"})
    assert (applied, errors) == (0, []) and late(s).when == before and s.workflow.version == version
    d = s.workflow.disagreements[0]
    assert (d.by, d.against, d.contested) == ("alex_karp", ["peter_thiel"], ["reject_late"]) and "60 days" in d.words
    assert differences(d.before, d.after) == [f"reject_late, when: {before[0]} → days_late > 60"]
    refresh_analysis(s)
    assert [i["code"] for i in s.issues if i["severity"] == "blocking"] == ["disagreement"]
    assert run_checks(s.workflow).problems == ["1 blocking item in the checklist"]
    assert waiting_for(s) == {"peter_thiel"}
    apply_changes(s, [decision(s, reject_late=["days_late > 90"])], {"reject_late"})  # asking again replaces the first ask
    assert len(s.workflow.disagreements) == 1 and "90" in s.workflow.disagreements[0].change["data_json"]


def test_an_expert_changes_their_own_rule_freely_and_new_rules_are_not_held():
    s = team()
    says(s, PETER, "expenses are late only after 60 days")
    assert apply_changes(s, [decision(s, reject_late=["days_late > 60"])], {"reject_late"}) == (1, [])
    assert late(s).when == ["days_late > 60"] and not s.workflow.disagreements


def test_removing_or_reordering_another_experts_rules_is_held_too():
    s = team()
    says(s, ALEX, "drop the late rule, and check receipts first")
    ch = decision(s)
    data = json.loads(ch["data_json"])
    data["rules"] = [r for r in data["rules"] if r["id"] != "reject_late"]
    apply_changes(s, [{**ch, "data_json": json.dumps(data)}], {"final_decision", "reject_late"})
    assert "reject_late: removed" in differences(s.workflow.disagreements[0].before, s.workflow.disagreements[0].after)
    data = json.loads(ch["data_json"])
    data["rules"].reverse()
    apply_changes(s, [{**ch, "data_json": json.dumps(data)}], {"final_decision"})
    assert any(x.startswith("order: ") for x in differences(s.workflow.disagreements[0].before, s.workflow.disagreements[0].after))
    apply_changes(s, [{"op": "delete", "kind": "outcome", "id": "flag"}], {"flag"})
    assert any(o.id == "flag" for o in s.workflow.outcomes) and s.workflow.disagreements[-1].after is None


def held():
    s = team()
    says(s, ALEX, "expenses are late only after 60 days")
    apply_changes(s, [decision(s, reject_late=["days_late > 60"])], {"reject_late"})
    return s, s.workflow.disagreements[0].id


def test_only_the_other_expert_or_the_owner_settles_it():
    s, d = held()
    settle(s, d, True)  # Alex Karp cannot accept his own change
    assert s.workflow.disagreements and late(s).when != ["days_late > 60"]
    s.speaker = "peter_thiel"
    settle(s, d, True)
    assert late(s).when == ["days_late > 60"] and late(s).certainty == "confirmed" and late(s).source.expert == "peter_thiel"
    assert not s.workflow.disagreements and not [i for i in s.issues if i["code"] == "disagreement"]
    others = [r for x in s.workflow.decisions for r in x.rules if r.id != "reject_late"]
    assert all(r.source.quote != "after 60 days" for r in others)

    s, d = held()
    s.speaker = "peter_thiel"
    settle(s, d, False)
    assert late(s).when != ["days_late > 60"] and not s.workflow.disagreements
    s, d = held()
    withdraw(s, d)
    assert not s.workflow.disagreements


def test_a_change_is_not_applied_over_a_rule_that_moved_since():
    s, d = held()
    says(s, PETER, "late means after 45 days")
    apply_changes(s, [decision(s, reject_late=["days_late > 45"])], {"reject_late"})
    settle(s, d, True)
    assert late(s).when == ["days_late > 45"] and "changed since" in s.transcript[-1].text


def test_someone_can_always_decide_and_a_question_can_be_passed_on():
    s, _ = held()
    d = s.workflow.disagreements[0]
    s.owner = "alex_karp"
    assert deciders(s, d) == {"peter_thiel", "alex_karp"}  # the owner has the last word
    remove_expert(s, "peter_thiel")
    assert deciders(s, d) == {"alex_karp"}
    s = team()
    s.question = Question(text="Is 30 days exact?")
    pass_question(s, "alex_karp")
    assert waiting_for(s) == {"alex_karp"} and "Peter Thiel passed this question to Alex Karp" in s.transcript[-1].text
    remove_expert(s, "alex_karp")
    assert s.question.asked_to == ""
    remove_expert(s, "peter_thiel")
    assert [p.id for p in s.people] == ["peter_thiel"]  # the owner stays


def test_the_model_knows_who_speaks_only_when_there_are_several():
    s = team()
    says(s, ALEX, "hello there")
    text = interviewer_message(s, "hello there")
    assert "EXPERT (Alex Karp): hello there" in text and "Peter Thiel: knows travel policy" in text and "Alex Karp is speaking now" in text
    alone = Session(people=[PETER], speaker="peter_thiel")
    says(alone, PETER, "hello there")
    assert "<experts>" not in interviewer_message(alone, "x") and '"expert"' not in Session().workflow.model_dump_json()


@pytest.fixture
def tmp_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(users, "USERS_FILE", tmp_path / "users.json")


def test_a_save_never_erases_somebody_elses(tmp_sessions):
    s = team()
    storage.save(s)
    a, b = storage.load("w1"), storage.load("w1")
    says(a, PETER, "from peter")
    storage.save(a)
    says(b, ALEX, "from alex")
    with pytest.raises(storage.Stale):
        storage.save(b)
    assert storage.load("w1").transcript[-1].text == "from peter"
    assert storage.load("w1").speaker == ""
    with storage.editing("w1", "Peter Thiel"):
        with pytest.raises(storage.Busy, match="Peter Thiel"):
            with storage.editing("w1", "Alex Karp"):
                pass
        assert storage.editor("w1") == "Peter Thiel"
    assert storage.editor("w1") == ""


def test_accounts(tmp_sessions):
    peter, alex = users.create("Peter  Thiel", "travel", "secret"), users.create("Alex Karp")
    assert peter.id == "peter_thiel" and "secret" not in users.USERS_FILE.read_text(encoding="utf-8")
    for bad in ("", "  ", "peter thiel"):
        with pytest.raises(ValueError):
            users.create(bad)
    assert users.sign_in(peter.id, "wrong") is None and users.sign_in("nobody") is None
    token = users.sign_in(peter.id, "secret")
    assert users.by_token(token).id == peter.id and users.by_token("") is None
    assert users.by_token(users.sign_in(alex.id)).id == "alex_karp"  # no password: none asked
    users.sign_out(token)
    assert users.by_token(token) is None

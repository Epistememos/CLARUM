"""A live call from start to rulebook, with stand-ins for the sound, Whisper and the model."""
import json
import threading
import time

import numpy as np
import pytest

from clarum import lifecycle, storage
from clarum.call import audio, board, coach, handover, live, meaning, whisper
from clarum import files
from clarum.config import Settings
from clarum.interview import Expert, Session
from clarum.llm.client import LLM, CallRecord, LLMError

SAID = {"you": ["What starts it?", "And above five hundred?"],
        "expert": ["An employee sends an expense.", "Above five hundred it is refused."]}


@pytest.fixture
def stand_ins(tmp_path, monkeypatch):
    monkeypatch.setattr(board, "CALLS_DIR", tmp_path)
    monkeypatch.setattr(live, "ENOUGH", 1)
    monkeypatch.setattr(live, "_current", None)
    heard = {}

    def blocks(device, stop):
        """Loud for each sentence, quiet between; the loudness says which sentence it is."""
        for k in range(len(SAID["you"])):
            time.sleep(0.15 if device.playback else 0)
            for i in range(35):
                yield np.full(1600, (0.2 + k / 10 + (0.05 if device.playback else 0)) if i < 25 else 0.0, "float32")
            time.sleep(0.3)
        while not stop.is_set():
            time.sleep(0.01)
            yield np.zeros(1600, "float32")

    def transcribe(sound, language, hint):
        code = round(float(sound.max()), 2)
        who = "expert" if round(code * 100) % 10 == 5 else "you"
        return [(0.0, SAID[who][int(round((code - 0.2) * 10 - (0.5 if who == "expert" else 0)))])]

    def call(self, *, purpose, user, **kw):
        self.ledger.calls.append(CallRecord(purpose=purpose, model="x", cost=0.01))
        heard.setdefault(purpose, []).append(user)
        return heard["model"](purpose, user)

    monkeypatch.setattr(audio, "blocks", blocks)
    monkeypatch.setattr(whisper, "load", lambda: None)
    monkeypatch.setattr(meaning, "load", lambda: None)
    monkeypatch.setattr(whisper, "transcribe", transcribe)
    monkeypatch.setattr(LLM, "__init__", lambda self, settings, ledger: setattr(self, "ledger", ledger))
    monkeypatch.setattr(LLM, "call", call)
    return heard


def wait(until, seconds=8):
    end = time.monotonic() + seconds
    while not until():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.02)


def test_a_call_is_written_down_and_its_cards_follow(stand_ins):
    def model(purpose, user):
        line = next((x for x in user.splitlines() if "EXPERT: An employee" in x), None)
        card = next((x for x in user.splitlines() if "What starts this workflow" in x and x.startswith("- ") and "(must)" in x), None)
        return {"answered": [{"card": card.split()[1], "line": int(line.split()[0]), "words": "sends an expense"}] if line and card else [],
                "new": [{"text": "Is five hundred itself refused?", "why": "boundary", "importance": "must"}]}

    stand_ins["model"] = model
    call = board.Call(session_id="w", expert="Jane")
    now = live.LiveCall(call, Settings(), {"you": audio.Device("m", "mic", False), "expert": audio.Device("s", "speakers", True)})
    live.start(now)
    with pytest.raises(live.AlreadyRunning):
        live.start(live.LiveCall(board.Call(session_id="other", expert="Ben"), Settings(), {}))
    wait(lambda: len(call.lines) == 4 and call.closed)
    assert not now.problems
    now.end()
    wait(lambda: call.ended)
    assert sorted(x.text for x in call.said() if x.who == "expert") == sorted(SAID["expert"])
    assert call.cards[call.closed[0]].text.startswith("What starts") and call.line(call.cards[call.closed[0]].answer).who == "expert"
    assert any("five hundred itself" in c.text for c in call.open_cards())
    assert live.running() is None and board.of_session("w")[0].said() == call.said()


def test_the_transcript_goes_on_when_the_model_fails(stand_ins):
    def model(purpose, user):
        raise LLMError("no answer")

    stand_ins["model"] = model
    call = board.Call(session_id="w", expert="Jane", mode="phone")
    now = live.LiveCall(call, Settings(), {"room": audio.Device("m", "mic", False)})
    live.start(now)
    wait(lambda: len(call.lines) == 2 and "questions" in now.problems)
    now.end()
    wait(lambda: call.ended)
    assert len(call.open_cards()) + len(call.waiting()) == len(board.STARTING_QUESTIONS) and all(x.who == "room" for x in call.lines)


def test_the_model_settles_what_the_words_leave_open(stand_ins, monkeypatch):
    near = {"when is it late?": 0.7, "who signs it?": 0.6}
    monkeypatch.setattr(board, "closeness", lambda a, b: near.get(a, 0.0) if b == "how many days?" else 0.0)
    call = board.Call(session_id="w", expert="Jane")
    card = call.add_card("how many days?", importance="should")
    asks = lambda: {"answered": [], "new": [{"text": t, "importance": "must"} for t in near]}
    stand_ins["model"] = lambda purpose, user: asks() if purpose == "call questions" else {"same": [{"new": 0, "card": card.id}, {"new": 1, "card": "none"}]}
    llm = LLM(Settings(), call.ledger)
    coach.apply(call, coach.listen(call, llm, ""))
    assert [c.text for c in call.open_cards()] == ["how many days?", "who signs it?"] and card.importance == "must"

    def fails(purpose, user):
        if purpose == "call repeats":
            raise LLMError("no answer")
        return asks()

    stand_ins["model"] = fails
    other = board.Call(session_id="w", expert="Jane")
    other.add_card("how many days?")
    coach.apply(other, coach.listen(other, llm, ""))
    assert len(other.open_cards()) == 3  # a doubt never loses a question


def talk(*lines, session="w") -> board.Call:
    call = board.Call(session_id=session, expert="Jane", ended=True, seconds=60)
    for i, (who, text) in enumerate(lines):
        call.add_line(i * 5, who, text)
    return call


def rule(quote):
    return {"op": "upsert", "kind": "term", "id": "late", "reason": "said on the call", "data_json": json.dumps(
        {"name": "late", "definition": "after 60 days", "certainty": "stated", "source": {"origin": "expert", "quote": quote}})}


def answer(*changes, question="Which day counts as the first one?"):
    return {"changes": list(changes), "message_to_expert": "", "phase_signal": "continue", "question": {"text": question, "options": [], "targets": []}}


def test_only_the_experts_words_are_stated_in_the_rulebook(stand_ins):
    owner = Expert(id="me", name="Me")
    call = talk(("you", "so it is late after thirty days, right?"), ("expert", "No. It is late after sixty days."))
    for quote, certainty in (("late after sixty days", "stated"), ("late after thirty days", "inferred")):
        stand_ins["model"] = lambda purpose, user: answer(rule(quote))
        s = Session(id="w", owner="me", people=[owner], speaker="me")
        assert handover.build(s, call) == []
        term = s.workflow.terms[0]
        assert term.certainty == certainty and s.speaker == "me" and s.calls[call.id].done
        assert s.question.text.startswith("Which day")
    assert "so it is late after thirty days" in stand_ins["interview"][-1]  # the model sees both sides
    s = Session(id="w", owner="me", people=[owner], speaker="me")
    stand_ins["model"] = lambda purpose, user: answer(rule("late after sixty days"))
    handover.build(s, call)
    assert s.workflow.terms[0].source.expert == "Jane"


def test_a_long_call_is_built_in_parts_and_carries_on_after_a_failure(stand_ins, monkeypatch):
    monkeypatch.setattr(handover, "PART", 8)
    call = talk(*[x for k in range(3) for x in (("you", f"question {k}?"), ("expert", f"answer number {k} has quite a few words in it"))])
    call.ledger.calls.append(CallRecord(purpose="call questions", model="x", cost=0.25))
    fail = {"at": 2}

    def model(purpose, user):
        n = len(stand_ins["interview"])
        if n == fail["at"]:
            raise LLMError("network")
        return answer(question=f"question after step {n}")

    stand_ins["model"] = model
    s = Session(id="w", speaker="me")
    with pytest.raises(LLMError):
        handover.build(s, call)
    said = lambda: [m.text for m in s.transcript if m.role == "expert"]
    assert s.calls[call.id].built == 1 and not s.calls[call.id].done and len(said()) == 1
    assert handover.build(s, call) == [] and s.calls[call.id].done
    assert said() == [f"answer number {k} has quite a few words in it" for k in range(3)]
    assert s.question.text == "question after step 4" and sum(m.text.startswith("question after") for m in s.transcript) == 1
    assert s.ledger.total == pytest.approx(0.25 + 0.04)  # the call's own cost once, and the four tries


def test_one_microphone_is_told_apart_before_building(stand_ins):
    call = talk(("room", "what starts it?"), ("room", "an employee sends an expense"))
    stand_ins["model"] = lambda purpose, user: {"interviewer": [0]} if purpose == "call speakers" else answer()
    s = Session(id="w", speaker="me")
    assert handover.build(s, call) == []
    assert [x.who for x in call.lines] == ["you", "expert"] and [m.text for m in s.transcript if m.role == "expert"] == ["an employee sends an expense"]
    assert handover.build(Session(id="w"), talk(("you", "hello?"))) != []


def test_a_call_leaves_with_its_workflow(stand_ins):
    board.save(talk(("expert", "hello there"), session="gone")), board.save(talk(("expert", "hello there"), session="kept"))
    board.delete_of("gone")
    assert not board.of_session("gone") and board.of_session("kept")


def test_a_part_is_processed_while_the_call_goes_on(stand_ins, tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    storage.save(Session(id="w", title="t"))
    monkeypatch.setattr(coach, "background", lambda s: f"terms: {[t.name for t in s.workflow.terms]}. ")
    call = board.Call(session_id="w", expert="Jane")
    for who, text in (("you", "when is it late?"), ("expert", "it is late after sixty days"), ("you", "and who signs?")):
        call.add_line(len(call.lines), who, text)
    now = live.LiveCall(call, Settings(), {}, process=lifecycle.process_call)
    going, fail = threading.Event(), [True]

    def model(purpose, user):
        going.wait(5)
        if fail:
            fail.pop()
            raise LLMError("network")
        return answer(rule("late after sixty days"))

    stand_ins["model"] = model
    now.process_so_far(), now.process_so_far()  # a second click does nothing
    assert now.processing and call.marks == [2]  # the question without its answer stays for the next part
    call.add_line(9, "expert", "the manager signs")  # the call goes on meanwhile
    going.set()
    wait(lambda: not now.processing)
    assert "network" in now.problems["part"] and call.marks == [] and not storage.load("w").workflow.terms

    going.clear()
    now.process_so_far()
    assert call.marks == [4]
    with pytest.raises(storage.Busy), storage.editing("w", "somebody"):
        pass
    going.set()
    wait(lambda: not now.processing)
    s = storage.load("w")
    assert not now.problems and "late" in now.about and "before line 4" in now.about and now.revision == s.revision
    assert s.calls[call.id].taken == 4 and not s.calls[call.id].done and s.workflow.terms[0].certainty == "stated"
    assert now.unprocessed() == 0

    call.add_line(20, "you", "still sixty?"), call.add_line(22, "expert", "no, make it ninety days")
    changed = rule("make it ninety days")
    changed["data_json"] = changed["data_json"].replace("after 60 days", "after 90 days")
    stand_ins["model"] = lambda purpose, user: answer(changed)
    assert handover.build(s, call) == [] and s.calls[call.id].done
    assert s.workflow.terms[0].definition == "after 90 days"  # what is said last counts
    last = stand_ins["interview"][-1]
    assert "said_just_before" in last and [m.text for m in s.transcript if m.role == "expert"] == ["it is late after sixty days\nthe manager signs", "no, make it ninety days"]


def test_a_call_processed_to_the_end_needs_no_more_building(stand_ins):
    call, s = talk(("expert", "it is late after sixty days")), Session(id="w")
    stand_ins["model"] = lambda purpose, user: answer(rule("late after sixty days"))
    assert handover.build(s, call, ended=False) == [] and s.phase == "clarify" and s.question
    assert not s.calls[call.id].done and handover.build(s, call, ended=False) != []
    assert handover.build(s, call) == [] and s.calls[call.id].done and len(stand_ins["interview"]) == 1


def test_a_file_that_is_being_read_is_still_replaced(tmp_path):
    path = tmp_path / "x.json"
    files.write(path, "old")
    reader = path.open()
    threading.Timer(0.1, reader.close).start()
    files.write(path, "new")
    assert path.read_text() == "new"

"""The question board of a live call, and cutting sound into speech."""
import numpy as np

from clarum.call import meaning
from clarum.call.audio import BLOCK, Chunker
from clarum.call.board import MAX_OPEN, STARTING_QUESTIONS, Call
from clarum.call.coach import apply

ANIMALS = ["ant", "bear", "cat", "dog", "eel", "fox", "goat", "hare", "ibis"]


def board(n: int = MAX_OPEN) -> tuple[Call, list[str]]:
    call = Call(session_id="w", expert="Jane")
    return call, [call.add_card(f"what about the {a}?").id for a in ANIMALS[:n]]


def rows(call: Call, ids: list[str]) -> str:
    """The board as it is read, by question number; _ is an empty place."""
    depth = max(map(len, call.columns))
    return " / ".join(" ".join(str(ids.index(c[r]) + 1) if r < len(c) else "_" for c in call.columns) for r in range(depth))


def test_an_answered_card_is_replaced_by_the_one_below_it():
    call, q = board()
    assert rows(call, q) == "1 2 3 / 4 5 6"
    call.close_card(q[1])
    assert rows(call, q) == "1 5 3 / 4 _ 6"
    call.reopen_card(q[1])
    assert rows(call, q) == "1 2 3 / 4 5 6"


def test_waiting_questions_fill_the_free_places_and_undo_makes_room():
    call, q = board(9)
    assert rows(call, q) == "1 2 3 / 4 5 6" and [c.id for c in call.waiting()] == q[6:]
    call.close_card(q[1])
    assert rows(call, q) == "1 5 3 / 4 7 6"
    call.reopen_card(q[1])
    assert rows(call, q) == "1 2 3 / 4 5 6" and [c.id for c in call.waiting()] == q[6:]
    call.close_card(q[1])
    call.rank(q[3], "nice")  # question 8 takes its place at once
    call.reopen_card(q[1])
    assert len(call.open_cards()) == MAX_OPEN and [len(c) for c in call.columns] == [2, 2, 2] and call.columns[1][0] == q[1]


def test_only_the_experts_words_close_a_card():
    call, q = board()
    call.add_line(1, "you", "what about the ant?")
    call.add_line(3, "expert", "it is refused above five hundred")
    apply(call, {"new": [], "answered": [
        {"card": q[0], "line": 0, "words": "the ant"}, {"card": q[1], "line": 7, "words": "refused"}, {"card": "none", "line": 1, "words": "refused"},
        {"card": q[3], "line": 1, "words": "refused above six hundred"}, {"card": q[4], "line": 1, "words": ""},
        {"card": q[2], "line": 1, "words": "Refused above five hundred"}]})
    assert call.closed == [q[2]] and call.cards[q[2]].answer == 1
    call.reopen_card(q[2])
    apply(call, {"answered": [{"card": q[2], "line": 1, "words": "it is refused"}], "new": []})
    assert call.cards[q[2]].status == "open"  # brought back: the same words do not close it again
    call.add_line(9, "expert", "the cat is always approved")
    apply(call, {"answered": [{"card": q[2], "line": 2, "words": "always approved"}], "new": []})
    assert call.cards[q[2]].status == "answered"


def test_an_important_question_replaces_a_less_important_card_in_its_place():
    call, q = board()
    call.rank(q[4], "nice")
    assert call.add_card("background?", importance="nice").id in [c.id for c in call.waiting()]
    more = call.add_card("what is it called?", importance="should")
    assert call.columns[1] == [q[1], more.id] and len(call.open_cards()) == MAX_OPEN  # took the place of the only nice one
    call.rank(q[4], "must")  # a waiting question can rise too
    assert q[4] in {c.id for c in call.open_cards()} and len(call.open_cards()) == MAX_OPEN


def test_the_top_row_changes_only_for_what_matters():
    call = Call(session_id="w", expert="Jane")
    q = [call.add_card(f"what about the {a}?", importance=i).id for a, i in zip(ANIMALS, ["must", "nice", "should", "nice", "nice", "nice"])]
    assert rows(call, q) == "1 2 3 / 4 5 6"
    q.append(call.add_card("one more?", importance="should").id)
    assert rows(call, q) == "1 2 3 / 4 5 7"  # not in place of question 2: it is being read
    q.append(call.add_card("a limit?", importance="must").id)
    assert rows(call, q) == "1 8 3 / 4 5 7"  # a must know takes the least important place of the top row
    call.rank(q[3], "must")
    assert rows(call, q) == "1 8 4 / 3 5 7"  # from the row below: the two trade places
    q.append(call.add_card("another limit?", importance="must").id)
    assert rows(call, q) == "1 8 4 / 3 9 7"  # the top row holds only must knows
    q.append(call.add_card("which is right?", importance="urgent").id)
    assert rows(call, q)[:6] == "1 8 10" and q[3] in {c.id for c in call.open_cards()}
    before = rows(call, q)
    call.close_card(q[0])
    assert call.reopen_card(q[0]) and rows(call, q) == before


def test_few_cards_flash_and_they_stay_until_answered():
    call, q = board()
    urgent = [call.add_card(f"you said two things about {a}?", importance="urgent") for a in ("cost", "time", "place")]
    assert [c.importance for c in urgent] == ["urgent", "urgent", "must"]
    call.withdraw(urgent[0].id), call.rank(urgent[0].id, "nice")
    assert urgent[0].importance == "urgent" and urgent[0].status == "open"
    call.withdraw(q[0])
    assert call.cards[q[0]].status == "removed" and not call.closed


def test_the_words_that_raise_a_question_do_not_answer_it():
    call = Call(session_id="w", expert="Jane")
    call.add_line(1, "expert", "every expense needs a receipt")
    call.add_line(5, "expert", "nobody needs a receipt under 75")
    apply(call, {"new": [{"text": "Which one is right?", "importance": "urgent"}]}, seen=2)
    card = call.open_cards()[0]
    apply(call, {"answered": [{"card": card.id, "line": 1, "words": "nobody needs a receipt under 75"}]}, seen=2)
    assert card.status == "open"
    call.add_line(9, "expert", "only above 75")
    apply(call, {"answered": [{"card": card.id, "line": 2, "words": "only above 75"}]}, seen=3)
    assert card.status == "answered"


def test_new_questions_are_not_repeated():
    call, q = board()
    call.close_card(q[0])
    apply(call, {"answered": [], "new": [{"text": "What about the ant", "importance": "must"}]})
    assert len(call.cards) == MAX_OPEN
    fresh = Call(session_id="w", expert="Jane")
    assert all(fresh.add_card(text, why, level) for level, text, why in STARTING_QUESTIONS)
    assert "nice" not in {c.importance for c in fresh.open_cards()}


def test_the_same_meaning_makes_one_card(monkeypatch):
    monkeypatch.setattr("clarum.call.board.closeness", lambda a, b: 0.9 if {a, b} == {"how many days?", "when is it late?"} else 0.0)
    call = Call(session_id="w", expert="Jane")
    card = call.add_card("how many days?", importance="should")
    assert call.add_card("when is it late?", importance="must") is None
    assert [c.text for c in call.open_cards()] == ["how many days?"] and card.importance == "must"
    call.close_card(card.id)
    assert call.add_card("when is it late?") is None and not call.open_cards()


def test_nearly_the_same_words_can_ask_something_else(monkeypatch):
    monkeypatch.setattr(meaning, "_model", object())
    monkeypatch.setattr(meaning, "_vector", lambda text: np.ones(1))  # as near as can be
    for a, b in (("what happens above 500?", "what happens below 500?"), ("late and over $100?", "late but under $100?"), ("above 1000?", "above 5000?")):
        assert meaning.closeness(a, b) == 0
    assert meaning.closeness("is $75 fine?", "is exactly $75 fine?") == 1


def test_the_microphone_hearing_the_speakers_is_not_a_second_voice():
    call = Call(session_id="w", expert="Jane")
    call.add_line(10, "expert", "Anything above five hundred goes to the department head.")
    assert call.add_line(10.4, "you", "above five hundred goes to the department head") is None
    assert call.add_line(14, "you", "and what if there is no receipt?")
    assert call.add_line(15, "you", "okay")  # too short to tell
    call.add_line(30, "you", "then it is sent back to the employee")  # the echo can also arrive first
    call.add_line(29.8, "expert", "Then it is sent back to the employee.")
    assert [x.who for x in call.said()] == ["expert", "you", "you", "expert"]
    assert [x.n for x in call.lines] == list(range(len(call.lines)))


def test_sound_is_cut_at_pauses_and_silence_is_dropped():
    rng, cutter, pieces = np.random.default_rng(0), Chunker(), []

    def play(seconds, loud):
        for _ in range(round(seconds * 10)):
            if (piece := cutter.push((rng.standard_normal(BLOCK) * (0.1 if loud else 0.001)).astype("float32"))) is not None:
                pieces.append(len(piece) / 16000)

    play(3, False), play(4, True), play(1, False), play(0.1, True), play(4, False), play(3, True), play(1, False)
    assert len(pieces) == 2 and 4.5 <= pieces[0] <= 5.2 and 3.5 <= pieces[1] <= 4.8, pieces
    play(20, True)
    assert pieces[2] <= 14.1  # somebody who never pauses is still written down

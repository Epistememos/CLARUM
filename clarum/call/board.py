"""One call: what was said, and the question cards. No sound and no model here, only the rules of the board."""
from __future__ import annotations

import datetime as dt
import re
import threading
import uuid
from difflib import SequenceMatcher
from typing import Literal

from pydantic import BaseModel, Field

from ..config import CALLS_DIR
from ..interview.guard import mask_pii
from ..llm.client import Ledger

Mode = Literal["online", "in_person", "phone"]
Importance = Literal["urgent", "must", "should", "nice"]
LEVELS = ["urgent", "must", "should", "nice"]
COLUMNS, MAX_OPEN = 3, 6  # two rows: more is not read while talking
MAX_WAITING, MAX_URGENT = 8, 2

STARTING_QUESTIONS: list[tuple[Importance, str, str]] = [
    ("must", "What starts this workflow, and what do you have in front of you at that moment?", "the trigger and the case"),
    ("must", "What are all the possible results at the end?", "the closed list of outcomes"),
    ("must", "Walk me through how you decide, step by step.", "the rules, in their order"),
    ("must", "Which limits do you use: amounts, days, counts?", "exact thresholds"),
    ("should", "Which pieces of information do you look at, and what are they called in your files?", "the exact column names"),
    ("should", "When do you make an exception?", "rules that override others"),
    ("should", "What do you do when some information is missing?", "incomplete cases"),
    ("nice", "When two of your rules disagree, which one wins?", "priority between rules"),
    ("nice", "Tell me about a recent case that was hard to decide.", "what the rules forget"),
]


class Line(BaseModel):
    n: int  # in order of arrival; the lines are shown in order of t
    t: float  # seconds since the call started
    who: Literal["you", "expert", "room"]  # room: one microphone heard everybody, not told apart yet
    text: str


class Card(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    text: str
    why: str = ""
    importance: Importance = "should"
    status: Literal["open", "answered", "removed"] = "open"
    answer: int | None = None  # the line that answers it
    since: int = 0  # only a line from here on can answer it, not the words that raised the question or that it was wrongly closed on
    spot: tuple[int, int] = (0, 0)  # where it was when it was closed


class Call(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    session_id: str
    expert: str  # the name of the person who is interviewed
    expert_id: str = ""  # their account, if they have one
    mode: Mode = "online"
    language: Literal["auto", "en", "fr"] = "auto"
    started: str = Field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    ended: bool = False
    seconds: float = 0
    lines: list[Line] = Field(default_factory=list)
    cards: dict[str, Card] = Field(default_factory=dict)
    columns: list[list[str]] = Field(default_factory=lambda: [[] for _ in range(COLUMNS)])  # open cards, top to bottom
    closed: list[str] = Field(default_factory=list)  # oldest first
    ledger: Ledger = Field(default_factory=Ledger)

    # ---- the cards ----------------------------------------------------------------------------

    def open_cards(self) -> list[Card]:
        """The cards on the board, row by row, the way they are read."""
        depth = max(map(len, self.columns), default=0)
        return [self.cards[col[row]] for row in range(depth) for col in self.columns if row < len(col)]

    def waiting(self) -> list[Card]:
        """Questions without a place on the board, the most important first, then the oldest."""
        shown = {i for column in self.columns for i in column}
        return sorted((c for c in self.cards.values() if c.status == "open" and c.id not in shown), key=lambda c: LEVELS.index(c.importance))

    def add_card(self, text: str, why: str = "", importance: Importance = "should", since: int = 0) -> Card | None:
        """None when the question was already there. It gets a place if there is one, or if it matters more than a card on the board."""
        text = " ".join(text.split())
        if not text or any(_same(text, c.text) for c in self.cards.values()):
            return None
        card = Card(text=text, why=why, since=since)
        self.cards[card.id] = card
        self.rank(card.id, importance)
        for extra in self.waiting()[MAX_WAITING:]:
            extra.status = "removed"
        return card

    def rank(self, card_id: str, importance: Importance) -> None:
        """Only so many cards may flash: when everything is urgent, nothing is. An urgent card stays so until it is closed."""
        card = self.cards.get(card_id)
        if card is None or card.status != "open" or card.importance == "urgent":
            return
        urgent = sum(c.importance == "urgent" and c.status == "open" and c is not card for c in self.cards.values())
        card.importance = "must" if importance == "urgent" and urgent >= MAX_URGENT else importance
        self._fill()

    def _fill(self) -> None:
        """Give free places to the questions that wait, then let the important ones replace less important cards, in their place."""
        while (queue := self.waiting()) and len(self.open_cards()) < MAX_OPEN:
            min(self.columns, key=len).append(queue[0].id)
        while queue := self.waiting():
            last = max(reversed(self.open_cards()), key=lambda c: LEVELS.index(c.importance))
            if LEVELS.index(queue[0].importance) >= LEVELS.index(last.importance):
                return
            column = next(c for c in self.columns if last.id in c)
            column[column.index(last.id)] = queue[0].id

    def close_card(self, card_id: str, answer: int | None = None) -> bool:
        """Take a card off the board. The cards below it in its column move up; a waiting question takes the free place."""
        card = self.cards.get(card_id)
        if card is None or card.status != "open":
            return False
        for c, column in enumerate(self.columns):
            if card_id in column:
                card.spot = (c, column.index(card_id))
                column.remove(card_id)
        card.status, card.answer = "removed" if answer is None else "answered", answer
        self.closed.append(card_id)
        self._fill()
        return True

    def withdraw(self, card_id: str) -> None:
        """The model no longer finds the question useful. Not listed among the closed ones: the user did not ask it.
        An urgent one leaves only when it is answered, or by a click."""
        if card_id in self.cards and self.cards[card_id].importance != "urgent" and self.close_card(card_id):
            self.closed.remove(card_id)

    def reopen_card(self, card_id: str) -> bool:
        """Undo: the card goes back to where it was. A full board gives up its least important card for it."""
        if card_id not in self.closed:
            return False
        card = self.cards[card_id]
        self.closed.remove(card_id)
        card.status, card.answer, card.since = "open", None, len(self.lines)
        home, given = self.columns[card.spot[0]], None
        if len(self.open_cards()) >= MAX_OPEN:
            filler = home[-1:]  # between equals, the one that took the free place in this column
            last = max(reversed(self.open_cards()), key=lambda c: (LEVELS.index(c.importance), c.id in filler))
            given = next(c for c in self.columns if last.id in c)
            given.remove(last.id)
        home.insert(card.spot[1], card_id)
        if given is not None and given is not home:  # the rows stay level: the bottom card moves to the place that was given up
            given.append(home.pop())
        return True

    def can_answer(self, card_id: str, line_n: int, said: str) -> bool:
        """Whether that line may close that card: these words are in it, it is not the interviewer's, and it came since the card is up."""
        card = self.cards.get(card_id)
        line = self.line(line_n)
        if card is None or card.status != "open" or line is None or line.who == "you" or line_n < card.since:
            return False
        return bool(words(said)) and f" {' '.join(words(said))} " in f" {' '.join(words(mask_pii(line.text)))} "

    # ---- what was said ------------------------------------------------------------------------

    def line(self, n: int) -> Line | None:
        return next((x for x in self.lines if x.n == n), None)

    def add_line(self, t: float, who: str, text: str) -> Line | None:
        """None when it is only an echo: without headphones, the microphone also hears the expert from the speakers."""
        if who == "you" and any(_echo(text, x.text) for x in self.lines if x.who == "expert" and abs(x.t - t) < 15):
            return None
        if who == "expert":
            for x in [x for x in self.lines if x.who == "you" and abs(x.t - t) < 15 and _echo(x.text, text)]:
                x.text = ""  # keeps its number: the numbers are what the model refers to
        line = Line(n=len(self.lines), t=t, who=who, text=text)
        self.lines.append(line)
        return line

    def said(self) -> list[Line]:
        return sorted((x for x in self.lines if x.text.strip()), key=lambda x: (x.t, x.n))


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _same(a: str, b: str) -> bool:
    """The same words, whatever their order. One different word can be another question ("above 500", "below 500")."""
    return set(words(a)) == set(words(b))


def _echo(heard: str, said: str) -> bool:
    """True if nearly all of what the microphone heard is in what the expert said, in the same order."""
    a, b = words(heard), words(said)
    if len(a) < 3:
        return False
    return sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()) >= 0.75 * len(a)


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


# ---- on disk ------------------------------------------------------------------------------------

_LOCK = threading.Lock()


def save(call: Call) -> None:
    with _LOCK:
        CALLS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CALLS_DIR / f"{call.id}.json.tmp"
        tmp.write_text(call.model_dump_json(indent=1), encoding="utf-8")
        tmp.replace(CALLS_DIR / f"{call.id}.json")


def of_session(session_id: str) -> list[Call]:
    """The calls of a workflow, most recent first. A damaged file is left out."""
    out = []
    for p in CALLS_DIR.glob("*.json"):
        try:
            text = p.read_text(encoding="utf-8")
            if session_id in text:
                out.append(Call.model_validate_json(text))
        except (OSError, ValueError):
            continue
    return sorted((c for c in out if c.session_id == session_id), key=lambda c: c.started, reverse=True)


def delete_of(session_id: str) -> None:
    for call in of_session(session_id):
        (CALLS_DIR / f"{call.id}.json").unlink(missing_ok=True)

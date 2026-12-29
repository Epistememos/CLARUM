"""Call: start a live call, the question board while it runs, and the rulebook built from it afterwards."""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from ... import lifecycle, storage
from ...call import audio, board, coach, handover, live, whisper
from ...interview import Session
from .. import state
from ..components import call_board
from ..widgets import markup, notice, section

MODES = {"online": "online call", "in_person": "in person", "phone": "phone on speaker"}
LANGUAGES = {"auto": "detect", "en": "english", "fr": "french"}
SOMEONE = "someone without an account"
WORTH_IT = 10  # new words of the expert before a part can be processed


def render(s: Session) -> None:
    now = live.running()
    if now and now.call.session_id == s.id:
        _board()
        return
    calls = [c for c in board.of_session(s.id) if c.lines] if s.transcript else []
    _problems_of_the_last(s)
    if now:
        notice(f"a call with {now.call.expert} is being recorded for another workflow. one call at a time: they share the microphone.")
    elif not calls:
        _setup(s)
    else:
        with st.expander("start another call"):
            _setup(s)
    for i, call in enumerate(calls):
        _afterwards(s, call, first=i == 0)


def banner(s: Session) -> None:
    """On every other page, a call that is being recorded stays in sight."""
    now = live.running()
    if now is None or state.page() == state.WORKFLOW and now.call.session_id == s.id:
        return
    if now.call.session_id not in st.session_state.get("mine", ()):  # a colleague's
        return
    with st.container(key="cl_oncall", horizontal=True, vertical_alignment="center"):
        markup(f"<span class='cl-dot on'></span>the call with {html.escape(now.call.expert)} is still being recorded.")
        if st.button("back to the call", key="oncall_back"):
            state.go_to_session(now.call.session_id)


# ---- before -------------------------------------------------------------------------------------

def _setup(s: Session) -> None:
    if not (audio.available() and whisper.available()):
        st.markdown("live calls need two more libraries, once. then restart the app:")
        st.code(".venv\\Scripts\\pip install -r requirements-call.txt", language=None)
        return
    try:
        mics, speakers = audio.devices()
    except Exception as e:
        st.caption(f"the sound devices cannot be read: {e}")
        return
    if not mics:
        st.caption("no microphone found. plug one in, then reload the page.")
        return
    st.markdown("talk with the expert. what you both say is written down, and cards show what to ask next. "
                "a card leaves when its question is answered.")
    mode = st.radio("where is the expert?", list(MODES), format_func=MODES.get, horizontal=True, key="call_mode")
    a, b, c = st.columns(3)
    people = {p.id: p.name for p in s.people}
    who = a.selectbox("who is the expert?", [SOMEONE, *people], format_func=lambda i: people.get(i, i), key="call_who")
    name = b.text_input("their name", key="call_name") if who == SOMEONE else people[who]
    language = c.selectbox("language", list(LANGUAGES), format_func=LANGUAGES.get, key="call_language")
    mic = a.selectbox("your microphone" if mode == "online" else "microphone", mics, format_func=lambda d: d.name, key="call_mic")
    # online, each voice has its own source; otherwise one microphone hears both
    sources = {"you": mic} if mode == "online" else {"room": mic}
    if mode == "online" and speakers:
        sources["expert"] = b.selectbox("where you hear the expert", speakers, format_func=lambda d: d.name, key="call_speaker")
        st.caption("everything this computer plays is written down as the expert, so close other sound. with headphones, your two voices "
                   "stay apart best.")
    elif mode == "online":
        st.caption("no speakers or headphones found: the expert cannot be heard.")
    else:
        st.caption("put the " + ("phone" if mode == "phone" else "computer") + " between you. one microphone hears both of you: who said what is "
                   "worked out from the words at the end, and you can correct it.")
    st.caption("the sound stays on this computer and is not kept. the text is saved in data/calls/ and goes to claude. "
               "the first call downloads whisper (up to 1.6 GB).")
    agreed = st.checkbox("they know the call is recorded and agree", key="call_agreed")
    ready = agreed and name.strip() and ("expert" in sources or "room" in sources)
    if st.button("start the call", type="primary", disabled=not ready):
        _start(s, board.Call(session_id=s.id, expert=name.strip(), expert_id="" if who == SOMEONE else who, mode=mode, language=language), sources)


def _start(s: Session, call: board.Call, sources: dict) -> None:
    def note(work: Session) -> None:
        if not work.transcript:
            work.title = f"call with {call.expert}"
        work.say(f"Live call with {call.expert} started.", "system")

    state.change(note, spinner="starting...")
    s = state.current()
    if storage.revision(s.id) == 0:  # not saved: a notice says why
        st.rerun()
    settings = s.settings.model_copy(update={"budget_usd": max(0.0, s.settings.budget_usd - s.ledger.total)})
    names = [call.expert, *(e.id.replace("_", " ") for e in [*s.workflow.inputs, *s.workflow.outcomes])]
    # words whisper should expect, so it spells them right
    hint = f"A call about {storage.display_title(s)}. " + ", ".join(names)[:300] + "."
    try:
        live.start(live.LiveCall(call, settings, sources, about=coach.background(s), hint=hint, process=lifecycle.process_call))
    except live.AlreadyRunning as e:
        state.notify(f"{e}. end it first.")
    st.rerun()


# ---- during ---------------------------------------------------------------------------------------

@st.fragment(run_every=1)
def _board() -> None:
    now = live.latest()
    if now is None or now.call.ended:
        st.rerun(scope="app")
    if now.revision > state.current().revision:  # a part of the call is in the rulebook: the other tabs show it
        st.rerun(scope="app")
    for problem in list(now.problems.values()):
        notice(problem)
    # the threads keep writing: take one consistent picture
    with now.lock:
        call = now.call
        names = {"you": "you", "expert": call.expert, "room": "room"}
        busy = "paused" if now.paused and not now.ending else now.status
        if now.behind > 2 and not now.ending:
            busy += f" · {now.behind} pieces still to write down"
        data = {
            "time": board.clock(now.elapsed()), "recording": not (now.ending or now.paused), "status": busy, "thinking": now.thinking,
            "levels": [[names[w], 0 if now.ending else round(v, 4)] for w, v in now.levels.items()],
            "columns": [[{"id": i, "text": call.cards[i].text, "why": call.cards[i].why, "importance": call.cards[i].importance}
                         for i in column] for column in call.columns],
            "closed": [_closed(call, i) for i in reversed(call.closed[-2:])],
            "lines": _lines(call, names, now.processing),
            "waiting": len(call.waiting()),
            "empty": "preparing the questions..." if not call.cards else "nothing left on the board. new questions appear as you talk.",
        }
    clicked = call_board(data)
    if clicked.close:
        now.close_card(clicked.close)
        st.rerun(scope="fragment")
    if clicked.reopen:
        now.reopen_card(clicked.reopen)
        st.rerun(scope="fragment")
    with st.container(key="call_buttons", horizontal=True):
        if st.button("end the call", type="primary", disabled=now.ending):
            now.end()
            st.rerun(scope="fragment")
        n = len(call.marks)
        if st.button(f"processing part {n}..." if now.processing else "process so far", disabled=now.processing or now.ending or now.unprocessed() < WORTH_IT,
                     help="puts what was said until now in the rulebook, and asks about its gaps. keep talking: it takes about 20 seconds. "
                          "best when a topic is finished."):
            now.process_so_far()
            st.rerun(scope="fragment")
        if st.button("resume" if now.paused else "pause", disabled=now.ending, help="nothing is recorded while paused"):
            now.paused = not now.paused
            st.rerun(scope="fragment")


def _lines(call: board.Call, names: dict, processing: bool) -> list[list]:
    """The transcript, with a line across it where a part ends."""
    out, marks = [], list(enumerate(call.marks, 1))

    def across() -> None:
        k, _ = marks.pop(0)
        out.append(["", "part", f"part {k} " + ("is being put in the rulebook" if processing and not marks else "is in the rulebook")])

    for x in call.said():
        while marks and x.n >= marks[0][1]:
            across()
        out.append([board.clock(x.t), names[x.who], x.text])
    while marks:
        across()
    return out


def _closed(call: board.Call, card_id: str) -> dict:
    card = call.cards[card_id]
    line = call.line(card.answer) if card.answer is not None else None
    return {"id": card.id, "text": card.text, "how": card.status, "answer": line.text[:140] if line else ""}


# ---- after ----------------------------------------------------------------------------------------

def _problems_of_the_last(s: Session) -> None:
    last = live.latest()
    if last and last.call.session_id == s.id:
        for problem in list(last.problems.values()):
            notice(problem)


def _afterwards(s: Session, call: board.Call, first: bool) -> None:
    ref = s.calls.get(call.id)
    fresh = not st.session_state.get("outdated")  # if not, the next run does it
    if fresh and len(call.ledger.calls) > (ref.billed if ref else 0):
        state.change(lambda work: handover.bill(work, call), spinner="counting...")
        ref = state.current().calls.get(call.id)
    if fresh and ref and ref.built and not ref.done and not handover.parts(call, ref.taken):  # all processed during the call
        state.change(handover.build, call, spinner="counting...")
        ref = state.current().calls.get(call.id)
    done, begun = bool(ref and ref.done), bool(ref and ref.built)
    when = call.started[:16].replace("T", " ")
    section(f"call with {html.escape(call.expert)}, {when}, {board.clock(call.seconds)}")
    if done:
        st.caption("the rulebook has what was said. the chat asks about what is still open.")
    else:
        if first:
            st.markdown("read what was written down and correct what was misheard: the rulebook is built from the expert's lines, word for word.")
        if begun:
            with st.expander("already in the rulebook"):
                _correct(call, locked=True, until=ref.taken)
        _correct(call, locked=False, since=ref.taken if begun else 0)
        if st.button("add the rest to the rulebook" if begun else "build the rulebook from this call", type="primary", key=f"build_{call.id}"):
            _build(call)
    unasked = [c for c in call.cards.values() if c.status == "open"]
    if unasked:
        with st.expander(f"questions still open at the end ({len(unasked)})"):
            st.markdown("\n".join(f"- {html.escape(c.text)}" for c in unasked))
    if done:
        with st.expander("what was said"):
            _correct(call, locked=True)


def _build(call: board.Call) -> None:
    refused = state.change(handover.build, call, spinner="building the rulebook from what the expert said: up to a minute per ten minutes of call...")
    if refused:
        state.notify(refused[0] + ".")
    st.rerun()


def _correct(call: board.Call, locked: bool, since: int = 0, until: int | None = None) -> None:
    """The transcript as a table: who said it and the words can be corrected, until the rulebook is built from it."""
    lines, names = [x for x in call.said() if since <= x.n and (until is None or x.n < until)], {"you": "you", "expert": "expert", "room": "?"}
    table = pd.DataFrame({"at": [board.clock(x.t) for x in lines], "who": [names[x.who] for x in lines], "said": [x.text for x in lines]})
    height = min(340, 35 * (len(lines) + 1) + 3)
    if locked:
        st.dataframe(table, hide_index=True, width="stretch", height=height, key=f"lines_{call.id}_locked")
        return
    edited = st.data_editor(table, hide_index=True, width="stretch", height=height, disabled=["at"], key=f"lines_{call.id}", column_config={
        "at": st.column_config.TextColumn(width=60), "said": st.column_config.TextColumn(width=900),
        "who": st.column_config.SelectboxColumn(options=["you", "expert"], width=80)})
    back = {v: k for k, v in names.items()}
    changed = False
    for line, who, said in zip(lines, edited["who"], edited["said"]):
        new = (back.get(who, line.who), said or "")
        if new != (line.who, line.text):
            line.who, line.text = new
            changed = True
    if changed:
        board.save(call)

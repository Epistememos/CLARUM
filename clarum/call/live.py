"""The call that is running: one thread per sound source, one that transcribes, one that keeps the question board.

It runs apart from the page, so clicking around, or closing the tab, does not stop it. There is one at a time: the
microphone belongs to the computer.
"""
from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from ..config import Settings
from ..llm.client import LLM, BudgetExceeded, LLMError
from . import audio, coach, meaning, whisper
from .board import STARTING_QUESTIONS, Call, save, words

ENOUGH, QUIET, RETRY = 12, 4.0, 15.0  # ask the model after this many new words, or this long after a few; wait after an error


class AlreadyRunning(RuntimeError):
    pass


@dataclass(frozen=True)
class Draft:
    """What comes back when a part of the call was put in the rulebook."""

    about: str  # the rulebook, for the next questions
    revision: int  # of the saved workflow
    budget: float  # what the call may cost in all, now that the workflow has paid for this


class LiveCall:
    def __init__(self, call: Call, settings: Settings, sources: dict[str, audio.Device], about: str = "", hint: str = "",
                 process: Callable[[Call], Draft] | None = None) -> None:
        """sources: who is heard ("you", "expert" or "room") -> the device. about: the rulebook so far. hint: words to expect.
        process: puts what was said so far in the rulebook."""
        self.call, self.about, self.hint, self.sources = call, about, hint, sources
        self.settings = settings.model_copy(update={"model": settings.call_model})
        self.lock = threading.RLock()  # held for every read or change of the call
        self.levels = dict.fromkeys(sources, 0.0)
        self.problems: dict[str, str] = {}  # where -> what is wrong, shown while it lasts
        self.status = "loading whisper"
        self.thinking = self.paused = self.ending = False
        self.processing, self.revision = False, 0  # a part is being put in the rulebook; the workflow as saved by the last one
        self._process, self._part, self._fresh = process, None, False  # fresh: the cards have not seen the new rulebook yet
        self._stop, self._heard, self._pieces = threading.Event(), threading.Event(), queue.Queue()
        self._begun = time.monotonic()
        self._threads: list[threading.Thread] = []
        self._written, self._new, self._last = threading.Event(), 0, 0.0  # all is transcribed; words not shown to the model yet; last line at

    # ---- for the page -------------------------------------------------------------------------

    def start(self) -> None:
        if not self.about:
            for importance, text, why in STARTING_QUESTIONS:
                self.call.add_card(text, why, importance)
        save(self.call)
        captures = [threading.Thread(target=self._capture, args=(who, d), daemon=True) for who, d in self.sources.items()]
        writer = threading.Thread(target=self._write, daemon=True)
        board = threading.Thread(target=self._keep_board, daemon=True)
        finisher = threading.Thread(target=self._finish, args=(captures, writer, board), daemon=True)
        self._threads = [*captures, writer, board, finisher]
        for t in self._threads:
            t.start()

    def end(self) -> None:
        """Stop recording. What is left to transcribe is finished in the background, then the call is `call.ended`."""
        self.ending, self.status = True, "finishing"
        self.call.seconds = self.elapsed()
        self._stop.set()

    def elapsed(self) -> float:
        return self.call.seconds if self.ending else time.monotonic() - self._begun

    def close_card(self, card_id: str) -> None:
        with self.lock:
            self.call.close_card(card_id)
            save(self.call)

    def reopen_card(self, card_id: str) -> None:
        with self.lock:
            self.call.reopen_card(card_id)
            save(self.call)

    def unprocessed(self) -> int:
        """Words of the expert since the last cut."""
        since = self.call.marks[-1] if self.call.marks else 0
        return sum(len(words(x.text)) for x in self.call.lines if x.n >= since and x.who != "you")

    def process_so_far(self) -> None:
        """Cut the call here and put what came before in the rulebook, in the background. Recording and the cards go on."""
        with self.lock:
            if self._process is None or self.processing or self.ending or not self.unprocessed():
                return
            until = self.call.cut()
            self.call.marks.append(until)
            part = self.call.model_copy(deep=True)  # the call goes on while this copy is built
            part.lines = part.lines[:until]
            self.processing = True
            self._part = threading.Thread(target=self._process_part, args=(part, until), daemon=True)
            self._part.start()

    # ---- the threads --------------------------------------------------------------------------

    def _capture(self, who: str, device: audio.Device) -> None:
        chunker = audio.Chunker()

        def piece(sound) -> None:
            if sound is not None:
                self._pieces.put((max(0.0, time.monotonic() - self._begun - len(sound) / audio.RATE), who, sound))

        while not self._stop.is_set():
            try:
                for block in audio.blocks(device, self._stop):
                    self.problems.pop(device.name, None)
                    if self.paused:
                        piece(chunker.flush())
                        self.levels[who] = 0.0
                        continue
                    piece(chunker.push(block))
                    self.levels[who] = chunker.level
            except Exception as e:  # unplugged, or taken by another program: try again until it is back
                self.levels[who] = 0.0
                self.problems[device.name] = f"cannot hear {device.name}: {e}"
                self._stop.wait(2)
        piece(chunker.flush())

    def _write(self) -> None:
        try:
            whisper.load()
        except Exception as e:
            self.problems["whisper"] = f"whisper could not start, so nothing is written down: {e}"
            self.end()
            self._written.set()
            return
        if not self.ending:
            self.status = "listening"
        while (item := self._pieces.get()) is not None:
            t, who, sound = item
            try:
                found = whisper.transcribe(sound, self.call.language, self.hint)
                self.problems.pop("whisper", None)
            except Exception as e:
                self.problems["whisper"] = f"a few seconds could not be written down: {e}"
                continue
            if who != "room":  # one voice: one line. In a room, each sentence may be somebody else's
                found = [(0.0, " ".join(text for _, text in found))] if found else []
            with self.lock:
                for offset, text in found:
                    if self.call.add_line(round(t + offset, 1), who, text):
                        self._new += len(words(text))
                        self._last = time.monotonic()
                self.call.seconds = self.elapsed()
                save(self.call)
            self._heard.set()
        self._written.set()
        self._heard.set()

    @property
    def behind(self) -> int:
        return self._pieces.qsize()

    def _ask(self, llm: LLM, what, most: int = 2) -> bool:
        """One question to the model about a copy of the call; its answer is applied to the call as it is by then."""
        with self.lock:
            copy = self.call.model_copy(deep=True)
            new, self._new = self._new, 0
        self.thinking = True
        try:
            out = what(copy, llm, self.about)
            with self.lock:
                coach.apply(self.call, out, most, seen=len(copy.lines))
                save(self.call)
            self.problems.pop("questions", None)
            return True
        except LLMError as e:
            self._new += new  # it has not read them
            self.problems["questions"] = f"the cards do not update for the moment: {e}"
            return False
        finally:
            self.thinking = False

    def _process_part(self, part: Call, until: int) -> None:
        try:
            draft = self._process(part)
            with self.lock:
                for x in part.lines:  # one microphone: who said what is known now
                    if self.call.lines[x.n].who == "room":
                        self.call.lines[x.n].who = x.who
                self.about = (f"{draft.about}The rulebook holds what was said before line {until}. When a later line says otherwise, the later line counts.\n\n"
                              if draft.about else self.about)
                self.settings.budget_usd, self.revision, self._fresh = draft.budget, draft.revision, bool(draft.about)
            self.problems.pop("part", None)
        except Exception as e:  # what was said is still there for the next try, or for the end
            with self.lock:
                self.call.marks.remove(until)
            self.problems["part"] = f"this part is not in the rulebook yet: {e}. the call goes on; try again when you like"
        finally:
            with self.lock:
                save(self.call)
            self.processing = False
            self._heard.set()

    def _keep_board(self) -> None:
        try:
            meaning.load()
        except Exception as e:  # the cards work without it
            self.problems["meaning"] = f"cards may repeat each other, the model that compares them could not load: {e}"
        try:
            llm = LLM(self.settings, self.call.ledger)
            if self.about and not self._ask(llm, coach.prepare, len(STARTING_QUESTIONS)):
                with self.lock:
                    for importance, text, why in STARTING_QUESTIONS:
                        self.call.add_card(text, why, importance)
            while not self._written.is_set():
                self._heard.wait(1)
                self._heard.clear()
                if self._fresh and not self.ending:
                    self._fresh = False
                    if not self._ask(llm, coach.refine, 4):
                        self._fresh = True
                        self._stop.wait(RETRY)
                    continue
                if self._new >= ENOUGH or (self._new and time.monotonic() - self._last > QUIET):
                    if not self._ask(llm, coach.listen):
                        self._stop.wait(RETRY)
            if self._new:
                self._ask(llm, coach.listen)
            if any(x.who == "room" for x in self.call.lines):
                copy = self.call.model_copy(deep=True)
                coach.tell_apart(copy, llm)
                with self.lock:
                    self.call.lines = copy.lines
        except BudgetExceeded as e:
            self.problems["questions"] = f"the cards stopped updating, the transcript goes on. {e}"
        except Exception as e:  # no key, no network: the call matters more than the cards
            self.problems["questions"] = f"the cards stopped updating, the transcript goes on: {e}"

    def _finish(self, captures, writer, board) -> None:
        # in this order: no sound is lost, then no line, then no card
        for t in captures:
            t.join()
        self._pieces.put(None)
        writer.join()
        with self.lock:
            part = self._part
        if part:
            part.join()
        board.join()
        with self.lock:
            self.call.ended = True
            save(self.call)


_current: LiveCall | None = None
_starting = threading.Lock()


def running() -> LiveCall | None:
    return _current if _current is not None and not _current.call.ended else None


def latest() -> LiveCall | None:
    """The running call, or the one that ended last (its problems are still worth showing)."""
    return _current


def start(live: LiveCall) -> None:
    global _current
    with _starting:
        if running():
            raise AlreadyRunning(f"a call with {running().call.expert} is being recorded on this computer")
        live.start()
        _current = live

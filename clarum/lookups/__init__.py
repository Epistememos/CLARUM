"""Facts fetched before the rules run: each input with a lookup is filled in, then the frozen code decides as usual.

A value already in the row is kept. What cannot be looked up stays empty, with the reason, so the rules never see a guess.
"""
from __future__ import annotations

from ..rulebook.catalog import CATALOG
from ..rulebook.ir import Lookup, Workflow
from . import forecast, taf
from .answer import Answer
from .web import LookupFailed

READ = {"taf": taf.read, "forecast": forecast.read}


def fill(wf: Workflow, record: dict) -> tuple[dict, dict[str, dict]]:
    """The row with its looked-up facts, and for each of them: value, from, missing (why there is none)."""
    row, notes, answers = dict(record), {}, {}
    for i in wf.inputs:
        if i.lookup is None or not _blank(row.get(i.id)):
            continue
        key = (i.lookup.source, *sorted(i.lookup.fixed.items()), *sorted(i.lookup.given.items()))
        if key not in answers:  # several facts, one request
            answers[key] = _ask(i.lookup, record)
        answer = answers[key]
        value = answer.facts.get(i.lookup.fact)
        row[i.id] = value
        notes[i.id] = {"value": value, "from": answer.origin, "missing": answer.missing if value is None else ""}
    return row, notes


def in_words(notes: dict[str, dict]) -> str:
    """What was looked up, one line per source."""
    why: dict[str, str] = {}
    for n in notes.values():
        why[n["from"]] = why.get(n["from"]) or n["missing"]
    return "; ".join(origin + (f": {missing}" if missing else "") for origin, missing in why.items())


def _blank(v) -> bool:
    return v is None or v != v or str(v).strip() in ("", "NaT")  # v != v: an empty cell read by pandas


def _ask(look: Lookup, record: dict) -> Answer:
    try:
        settings = {}
        for name, raw in {**look.fixed, **{n: record.get(c) for n, c in look.given.items()}}.items():
            if _blank(raw):
                raise LookupFailed(f"the row has no {look.given[name]}" if name in look.given else f"no {name}")
            settings[name] = CATALOG[look.source].settings[name].read(str(raw).strip())
        return READ[look.source](settings)
    except (LookupFailed, ValueError) as e:
        return Answer(look.source, missing=str(e))
    except (KeyError, TypeError, IndexError) as e:  # the service changed the shape of its answers
        return Answer(look.source, missing=f"its answer could not be read ({type(e).__name__}: {e})")


__all__ = ["fill", "in_words"]

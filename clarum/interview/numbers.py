"""The numbers an expert said, in any of the ways people say them, to check that a rule does not use another one."""
from __future__ import annotations

import re

_DIGITS = re.compile(r"\d[\d.,']*(?: \d{3}(?!\d))*")
_WORDS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                     "sixteen seventeen eighteen nineteen".split())}
_WORDS |= {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_WORDS |= {"a": 1, "an": 1, "couple": 2, "dozen": 12}
_TIMES = {"hundred": 100, "thousand": 1000, "k": 1000, "million": 1_000_000, "m": 1_000_000}
_DAYS = {"week": (7,), "month": (30, 31), "quarter": (90, 91), "year": (365, 366, 12)}  # in days; a year also in months
FREE = {0, 1, 2, 100}  # too common in formulas to say anything


def _readings(digits: str) -> set[float]:
    """"7.500" is 7500 to some and 7.5 to others: both count."""
    d = digits.strip(".,'").replace(" ", "").replace("'", "")
    out = set()
    for text in (d.replace(",", ""), d.replace(".", "").replace(",", ".")):
        try:
            out.add(float(text))
        except ValueError:
            pass
    return out


def said(text: str) -> set[float]:
    """Every value the numbers in the text may stand for: 5k, 10%, two months, over 50 (so 51 as a whole number)."""
    text = _DIGITS.sub(lambda m: f" {m.group().replace(' ', '')} ", text.lower())
    out: set[float] = set()
    now: set[float] = set()  # the number being read
    for w in re.findall(r"\d[\d.,']*|[a-z]+|%", text):
        if w[0].isdigit():
            now = _readings(w)
        elif w in _WORDS:
            n = _WORDS[w]
            room = 10 if n < 10 else 100
            adds_up = now and all(x >= 20 and x % room == 0 for x in now) and w not in ("a", "an", "couple")
            now = {x + n for x in now} if adds_up else {float(n)}  # "twenty five" is 25, "five twenty" is not
        elif w == "and":  # two hundred and fifty
            continue
        elif w in _TIMES and now:
            now = {n * _TIMES[w] for n in now}
        elif w in ("%", "percent", "per") and now:
            now |= {f for n in now for f in (n / 100, 1 + n / 100, 1 - n / 100)}
        elif w.rstrip("s") in _DAYS and now:
            now |= {n * d for n in now for d in _DAYS[w.rstrip("s")]}
        else:
            now = set()
        out |= now
    return out


def not_said(used: set[float], text: str) -> list[float]:
    """The numbers a rule uses that the text does not support."""
    known = said(text)

    def supported(n: float) -> bool:
        step = 1 if n >= 3 else 0.0001  # "over 50" may be written >= 51
        return n in FREE or any(abs(n - k) <= step for k in known)

    return sorted(n for n in used if not supported(abs(n)))

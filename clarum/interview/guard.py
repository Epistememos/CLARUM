"""Guardrails applied by code, independent of what the LLM does."""
from __future__ import annotations

import re

_PII = [
    ("[EMAIL]", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("[IBAN]", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?\b")),
    ("[CARD]", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("[PHONE]", re.compile(r"(?<![\w-])(?:\+\d{1,3}[ .]?\d|0\d)(?:[ .]?\d{2}){4}(?![\w-])")),
]


def mask_pii(text: str) -> str:
    """Basic masking of personal data before anything is sent to the LLM.

    Regex-based: catches common formats only. Real deployments need a proper DLP step.
    """
    for label, rx in _PII:
        text = rx.sub(label, text)
    return text


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9%€$.]+", " ", s.lower()).strip()


def quote_found(quote: str, corpus: str) -> bool:
    """True if the quote is (after normalising case/punctuation) a substring of what the expert wrote.

    A quote must be at least two words and 6 characters ("60 days"): "yes" or "ok" would match almost anything.
    """
    q = _norm(quote)
    return len(q) >= 6 and len(q.split()) >= 2 and q in _norm(corpus)


_NO = re.compile(r"^\W*(no|nope|nah|not (really|quite|exactly)|wrong|incorrect|that'?s (wrong|not right))\b", re.I)


def says_no(answer: str) -> bool:
    """True if the expert's answer starts by turning the question down ("no, it's 60 days")."""
    return bool(_NO.match(answer or ""))


def wrap_expert(text: str) -> str:
    return f"<expert_message>\n{text}\n</expert_message>"


def mentions(text: str, name: str) -> bool:
    """True if `name` appears in `text` as a whole word (underscores count as part of the word)."""
    return re.search(rf"(?<![a-z0-9_]){re.escape(name)}(?![a-z0-9_])", text.lower()) is not None

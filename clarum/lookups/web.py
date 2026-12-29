"""Reading a public web service, politely: an answer is kept for a few minutes, so a hundred rows make one request."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

KEEP, KEEP_FAILURE = 600, 60  # seconds
TIMEOUT = 15
_kept: dict[str, tuple[float, Any]] = {}
_lock = threading.Lock()


class LookupFailed(Exception):
    """Nothing could be looked up; the reason is shown with the result."""


def get_json(url: str, **query) -> Any:
    url += "?" + urllib.parse.urlencode(query)
    with _lock:
        until, answer = _kept.get(url, (0.0, None))
        if time.monotonic() >= until:
            try:
                with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
                    answer, keep = json.loads(r.read() or b"null"), KEEP
            except (urllib.error.URLError, OSError, ValueError) as e:
                answer, keep = LookupFailed(f"{urllib.parse.urlsplit(url).hostname} did not answer ({e})"), KEEP_FAILURE
            _kept[url] = (time.monotonic() + keep, answer)
    if isinstance(answer, LookupFailed):
        raise LookupFailed(str(answer))
    return answer

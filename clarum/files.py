"""Reading and writing the files in data/: a write replaces the whole file at once, and both wait out Windows' short locks."""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

T = TypeVar("T")
M = TypeVar("M", bound=BaseModel)
PATIENCE = 3.0  # seconds


def _patiently(do: Callable[[], T]) -> T:
    """Windows refuses to read a file being replaced, and to replace one being read: both last a moment."""
    end = time.monotonic() + PATIENCE
    while True:
        try:
            return do()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.005)


def read(path: Path) -> str:
    return _patiently(lambda: path.read_text(encoding="utf-8"))


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")  # its own name: two writers never share one
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")  # the same bytes on every system, so a checksum holds
        _patiently(lambda: tmp.replace(path))
    finally:
        tmp.unlink(missing_ok=True)


def load(model: type[M], path: Path) -> M:
    return model.model_validate_json(read(path))


def save(path: Path, item: BaseModel) -> None:
    write(path, item.model_dump_json(indent=1))

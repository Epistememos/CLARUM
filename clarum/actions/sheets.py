"""Google Sheets as the source of a run, and the plan to write its results next to the data."""
from __future__ import annotations

import re

_SHEET_ID = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]+)")


def sheet_id(url_or_id: str) -> str:
    m = _SHEET_ID.search(url_or_id)
    return m.group(1) if m else url_or_id.strip()


def _grid(data) -> list[list]:
    """The rows of values in a get_values answer, whatever its shape."""
    if isinstance(data, list) and data and all(isinstance(r, list) for r in data):
        return data
    if isinstance(data, dict):
        for k in ("values", "rows", "data"):
            if k in data:
                got = _grid(data[k])
                if got:
                    return got
        for v in data.values():
            got = _grid(v)
            if got:
                return got
    if isinstance(data, list):
        for v in data:
            got = _grid(v)
            if got:
                return got
    return []


def read(tools, url_or_id: str) -> tuple[list[dict], dict]:
    """Rows of the first sheet as dicts (first row: column names), and what writing back needs to know.

    Blank rows are not cases, but they keep their place: `row_numbers` says which sheet row each case came from.
    """
    sid = sheet_id(url_or_id)
    grid = _grid(tools.call_with("sheets", ("get_values",), {"spreadsheet_id": sid, "range": "A1:ZZ"}))
    if not grid:
        raise RuntimeError("the sheet is empty")
    head = [str(h).strip() for h in grid[0]]
    rows, numbers = [], []
    for number, cells in enumerate(grid[1:], 2):
        if any(str(c).strip() for c in cells):
            rows.append({h: (cells[i] if i < len(cells) else "") for i, h in enumerate(head) if h})
            numbers.append(number)
    # the widest row, not the header: a value beyond the last named column must not be written over
    return rows, {"spreadsheet_id": sid, "columns": max(map(len, grid)), "row_numbers": numbers}


def _column(n: int) -> str:
    """1 -> A, 27 -> AA."""
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def writeback(sheet: dict, results: list[dict]) -> dict:
    """The one range to write: two columns right of the data, each result on the row its case came from."""
    first, last_row = sheet["columns"] + 1, max(sheet["row_numbers"], default=1)
    values = [["", ""] for _ in range(last_row)]
    values[0] = ["clarum result", "clarum reason"]
    for number, r in zip(sheet["row_numbers"], results, strict=True):
        values[number - 1] = [str(r["outcome"]), r["reason"]]
    return {"spreadsheet_id": sheet["spreadsheet_id"], "range": f"{_column(first)}1:{_column(first + 1)}{last_row}",
            "values": values, "results": len(results)}

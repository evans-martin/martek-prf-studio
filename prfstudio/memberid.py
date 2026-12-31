"""Martek PRF Studio v1.5.2 - generic Member ID import from a CSV file.

Nothing here is specific to any one club or net: the user maps one CSV column to the
call sign and one to the Member ID, entries are matched on call sign, and the IDs are
written into the profile's Member ID field (NetLogger allows digits only).
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import core

FILL = "Fill"                 # profile has no ID yet
SAME = "Same"                 # profile already has this ID
DIFF = "Differs"              # profile has another ID
CONFLICT = "Conflict"         # the CSV gives several IDs for this call sign - pick one
NOT_IN_CSV = "Not in CSV"     # no usable ID for this entry in the file
ACTIONABLE = (FILL, DIFF, CONFLICT)

_DIGITS = re.compile(r"^\d+$")
_ONE_RUN = re.compile(r"^\D*(\d+)\D*$")

CALL_HINTS = ("call sign", "callsign", "call", "cs")
ALT_HINTS = ("also known as", "aka", "a.k.a.", "alternate call", "alt call", "other call", "previous call", "old call")
ID_HINTS = ("member id", "memberid", "member number", "member no", "member", "id", "number", "num", "no", "#")


# ----------------------------------------------------------------------
def read_csv(path: str) -> Tuple[List[str], List[List[str]]]:
    """Header + rows. Handles BOM, quoted commas and quoted line breaks."""
    with open(path, "rb") as fh:
        data = fh.read()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text, newline=""), dialect) if any(c.strip() for c in r)]
    if not rows:
        raise ValueError("The file is empty.")
    header = [h.strip() for h in rows[0]]
    return header, rows[1:]


def guess_columns(header: List[str], rows: List[List[str]]) -> Tuple[int, int]:
    """Best guess (call sign column, member id column); -1 when unsure."""
    low = [h.lower() for h in header]

    def pick(hints, exclude=-1):
        for hint in hints:                       # exact header match first
            for i, h in enumerate(low):
                if i != exclude and h == hint:
                    return i
        for hint in hints:                       # then "contains" (words, so 'no' != 'notes')
            for i, h in enumerate(low):
                if i != exclude and re.search(r"\b" + re.escape(hint) + r"\b", h):
                    return i
        return -1

    call = pick(CALL_HINTS)
    if call < 0:                                 # look for a column full of call-sign-looking values
        best, best_n = -1, 0
        for i in range(len(header)):
            n = sum(1 for r in rows[:200] if i < len(r) and core.CALL_RE.match(core.norm_call(r[i])))
            if n > best_n:
                best, best_n = i, n
        call = best if best_n >= 3 else -1
    mid = pick(ID_HINTS, exclude=call)
    if mid < 0:                                  # first mostly-numeric column
        for i in range(len(header)):
            if i == call:
                continue
            vals = [r[i].strip() for r in rows[:200] if i < len(r) and r[i].strip()]
            if vals and sum(1 for v in vals if _DIGITS.match(v)) >= 0.9 * len(vals):
                mid = i
                break
    return call, mid


def guess_alt_column(header: List[str], exclude=()) -> int:
    low = [h.lower() for h in header]
    for hint in ALT_HINTS:
        for i, h in enumerate(low):
            if i not in exclude and hint in h:
                return i
    return -1


def split_calls(text: str) -> List[str]:
    return [c for c in (core.norm_call(x) for x in re.split(r"[,;\s]+", text or "")) if c]


def clean_id(value: str, digits_from_text: bool = False) -> Optional[str]:
    v = (value or "").strip().strip("#").strip()
    if _DIGITS.match(v):
        return v
    if digits_from_text:
        m = _ONE_RUN.match(v)
        if m:
            return m.group(1)
    return None


# ----------------------------------------------------------------------
@dataclass
class PlanItem:
    entry: core.Entry
    status: str
    current: str
    new_id: str = ""
    candidates: List[str] = field(default_factory=list)
    csv_rows: List[int] = field(default_factory=list)      # 2-based line numbers for reference
    via: str = ""                                          # the CSV's primary call sign, when matched through an alternate

    @property
    def actionable(self) -> bool:
        return self.status in ACTIONABLE


@dataclass
class Plan:
    items: List[PlanItem]
    csv_rows: int = 0
    csv_calls_not_in_profile: int = 0
    skipped_blank_id: int = 0
    invalid_values: List[Tuple[str, str]] = field(default_factory=list)   # (call, raw value) for matched calls

    def count(self, status: str) -> int:
        return sum(1 for i in self.items if i.status == status)


def plan_import(doc: core.Document, rows: List[List[str]], call_col: int, id_col: int,
                digits_from_text: bool = False, alt_col: int = -1) -> Plan:
    """Match on the call sign column; with alt_col, call signs listed there (e.g. "Also known as")
    are used for entries that have no direct match."""
    cands: Dict[str, List[str]] = {}
    lines: Dict[str, List[int]] = {}
    alt_cands: Dict[str, List[str]] = {}
    alt_lines: Dict[str, List[int]] = {}
    alt_via: Dict[str, str] = {}
    profile_calls = {core.norm_call(e.call) for e in doc.entries}
    plan = Plan(items=[], csv_rows=len(rows))
    seen_outside = set()
    for n, r in enumerate(rows, start=2):
        if call_col >= len(r) or id_col >= len(r):
            continue
        call = core.norm_call(r[call_col])
        raw = r[id_col].strip()
        if alt_col >= 0 and alt_col < len(r) and raw:
            v = clean_id(raw, digits_from_text)
            if v is not None:
                for a in split_calls(r[alt_col]):
                    if a in profile_calls and a != call:
                        lst = alt_cands.setdefault(a, [])
                        if v not in lst:
                            lst.append(v)
                        alt_lines.setdefault(a, []).append(n)
                        alt_via.setdefault(a, call)
        if not call:
            continue
        if call not in profile_calls:
            seen_outside.add(call)
            continue
        if not raw:
            plan.skipped_blank_id += 1
            continue
        v = clean_id(raw, digits_from_text)
        if v is None:
            plan.invalid_values.append((call, raw))
            continue
        lst = cands.setdefault(call, [])
        if v not in lst:
            lst.append(v)
        lines.setdefault(call, []).append(n)
    plan.csv_calls_not_in_profile = len(seen_outside)

    for e in doc.entries:
        key = core.norm_call(e.call)
        cur = e.member_id.strip()
        cl = cands.get(key, [])
        via = ""
        ln = lines.get(key, [])
        if not cl and key in alt_cands:
            cl, ln, via = alt_cands[key], alt_lines.get(key, []), alt_via.get(key, "")
        if not cl:
            plan.items.append(PlanItem(e, NOT_IN_CSV, cur))
        elif cur in cl:
            plan.items.append(PlanItem(e, SAME, cur, cur, cl, ln, via))
        elif len(cl) > 1:
            for c in cl:
                plan.items.append(PlanItem(e, CONFLICT, cur, c, cl, ln, via))
        else:
            plan.items.append(PlanItem(e, DIFF if cur else FILL, cur, cl[0], cl, ln, via))
    return plan

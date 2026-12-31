"""Martek PRF Studio v1.5.2 - NetLogger club profile (.prf) model.

File layout (ProfileVersion 2):

    [General]
    ProfileVersion="2"
    ProfileURL=http://example.org/CLUB.prf
    [Callsigns]
    Callsign = "|State|Remarks|QSL Info|City|Name|...|Preferred Name"
    W0ALF  = "|TN|#3101# Alfie||Alpha Valley|Alfred T Sample Sr|Northfield||||"

Design rules
  * Lines we do not understand are kept verbatim and written back in place.
  * An entry that was not edited is written back byte-for-byte (raw line).
  * Encoding and line endings of the source file are preserved.
  * The callsign is the unique key (case-insensitive).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import count
from typing import Dict, Iterable, List, Optional, Tuple, Union

_uid = count(1)

ENTRY_RE = re.compile(r'^(?P<call>[^\s=\[\]"|]+)\s*=\s*"(?P<val>.*)"\s*$')
HEADER_RE = re.compile(r'^Callsign\s*=\s*"(?P<val>.*)"\s*$', re.IGNORECASE)
MEMBER_RE = re.compile(r'^\s*#(?P<id>[^#]*)#\s?(?P<rest>.*)$')
SECTION_RE = re.compile(r'^\s*\[(?P<name>[^\]]+)\]\s*$')

DEFAULT_COLUMNS = ["State", "Remarks", "QSL Info", "City", "Name", "County", "Grid",
                   "Street", "Zip", "DXCC", "Country", "Status", "Preferred Name"]
MIN_FIELDS = 10   # real files write at least this many fields per entry


def norm_call(call: str) -> str:
    return call.strip().upper()


@dataclass
class Entry:
    call: str
    data: Dict[str, str] = field(default_factory=dict)   # keyed by column name
    raw: Optional[str] = None                             # original line, if untouched
    uid: int = field(default_factory=lambda: next(_uid))

    # -- convenience --------------------------------------------------
    def get(self, col: str) -> str:
        if col == "Callsign":
            return self.call
        if col == "Member ID":
            return self.member_id
        if col == "Remarks":
            return self.remark
        return self.data.get(col, "")

    def set(self, col: str, value: str) -> None:
        value = value.replace("|", "-").replace('"', "'").replace("\r", " ").replace("\n", " ").strip()
        if col == "Callsign":
            self.call = norm_call(value)
        elif col == "Member ID":
            self.data["Remarks"] = compose_remarks(value, self.remark)
        elif col == "Remarks":
            self.data["Remarks"] = compose_remarks(self.member_id, value)
        else:
            self.data[col] = value
        self.raw = None

    @property
    def member_id(self) -> str:
        m = MEMBER_RE.match(self.data.get("Remarks", ""))
        return m.group("id") if m else ""

    @property
    def remark(self) -> str:
        r = self.data.get("Remarks", "")
        m = MEMBER_RE.match(r)
        return m.group("rest") if m else r

    def clone(self) -> "Entry":
        return Entry(self.call, dict(self.data), self.raw)

    def same_data(self, other: "Entry") -> bool:
        keys = set(self.data) | set(other.data)
        return all(self.data.get(k, "").strip() == other.data.get(k, "").strip() for k in keys)


def compose_remarks(member_id: str, remark: str) -> str:
    member_id = (member_id or "").strip().strip("#")
    remark = (remark or "").strip()
    if member_id:
        return f"#{member_id}# {remark}".rstrip() if remark else f"#{member_id}#"
    return remark


@dataclass
class RawLine:
    text: str


Item = Union[Entry, RawLine]


@dataclass
class Document:
    preamble: List[str] = field(default_factory=list)     # lines up to and incl. [Callsigns]
    header_raw: Optional[str] = None
    columns: List[str] = field(default_factory=lambda: list(DEFAULT_COLUMNS))
    items: List[Item] = field(default_factory=list)
    tail: List[str] = field(default_factory=list)         # sections after [Callsigns]
    eol: str = "\r\n"
    encoding: str = "utf-8"
    bom: bool = False
    path: Optional[str] = None
    final_newline: bool = True

    # -- views --------------------------------------------------------
    @property
    def entries(self) -> List[Entry]:
        return [i for i in self.items if isinstance(i, Entry)]

    def general(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        sec = None
        for ln in self.preamble:
            m = SECTION_RE.match(ln)
            if m:
                sec = m.group("name").lower()
                continue
            if sec == "general" and "=" in ln:
                k, v = ln.split("=", 1)
                out[k.strip()] = v.strip().strip('"')
        return out

    @property
    def profile_url(self) -> str:
        return self.general().get("ProfileURL", "")

    def set_general(self, key: str, value: str) -> None:
        for n, ln in enumerate(self.preamble):
            if ln.split("=", 1)[0].strip().lower() == key.lower() and "=" in ln:
                self.preamble[n] = f"{key}={value}"
                return
        # insert after [General]
        for n, ln in enumerate(self.preamble):
            m = SECTION_RE.match(ln)
            if m and m.group("name").lower() == "general":
                self.preamble.insert(n + 1, f"{key}={value}")
                return

    # -- operations ---------------------------------------------------
    def find(self, call: str) -> Optional[Entry]:
        k = norm_call(call)
        for e in self.entries:
            if norm_call(e.call) == k:
                return e
        return None

    def add_entry(self, call: str, index: Optional[int] = None) -> Entry:
        e = Entry(norm_call(call), {})
        pos = len(self.items) if index is None else index
        self.items.insert(pos, e)
        return e

    def remove(self, entry: Entry) -> None:
        self.items = [i for i in self.items if i is not entry]

    def sort_by_call(self) -> None:
        ents = sorted(self.entries, key=lambda e: norm_call(e.call))
        raws = [i for i in self.items if isinstance(i, RawLine)]
        self.items = raws + ents

    def clone(self) -> "Document":
        d = Document(list(self.preamble), self.header_raw, list(self.columns), [], list(self.tail),
                     self.eol, self.encoding, self.bom, self.path, self.final_newline)
        d.items = [i.clone() if isinstance(i, Entry) else RawLine(i.text) for i in self.items]
        return d


# ----------------------------------------------------------------------
# parse
# ----------------------------------------------------------------------
def decode_bytes(data: bytes) -> Tuple[str, str, bool]:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8"), "utf-8", True
    try:
        return data.decode("utf-8"), "utf-8", False
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "cp1252", False


def parse_value(val: str, columns: List[str]) -> Dict[str, str]:
    parts = val.split("|")
    fields = parts[1:] if parts and parts[0] == "" else parts
    data = {}
    for n, col in enumerate(columns):
        data[col] = fields[n].strip() if n < len(fields) else ""
    # keep unknown extra trailing fields so we never lose data
    for n in range(len(columns), len(fields)):
        data[f"_extra{n - len(columns)}"] = fields[n]
    return data


def parse(data: bytes, path: Optional[str] = None) -> Document:
    text, enc, bom = decode_bytes(data)
    eol = "\r\n" if "\r\n" in text else "\n"
    final_nl = text.endswith("\n")
    lines = text.splitlines()
    doc = Document(eol=eol, encoding=enc, bom=bom, path=path, final_newline=final_nl)
    state = "pre"
    for ln in lines:
        if state == "pre":
            doc.preamble.append(ln)
            m = SECTION_RE.match(ln)
            if m and m.group("name").lower() == "callsigns":
                state = "calls"
            continue
        if state == "calls":
            m = SECTION_RE.match(ln)
            if m:                       # another section begins
                state = "tail"
                doc.tail.append(ln)
                continue
            h = HEADER_RE.match(ln)
            if h and doc.header_raw is None and not doc.entries:
                doc.header_raw = ln
                parts = h.group("val").split("|")
                cols = [c.strip() for c in (parts[1:] if parts and parts[0] == "" else parts) if c.strip()]
                if cols:
                    doc.columns = cols
                continue
            e = ENTRY_RE.match(ln)
            if e:
                call = e.group("call")
                ent = Entry(call, parse_value(e.group("val"), doc.columns), raw=ln)
                doc.items.append(ent)
            else:
                doc.items.append(RawLine(ln))
            continue
        doc.tail.append(ln)
    if state == "pre":
        raise ValueError("No [Callsigns] section found - this does not look like a NetLogger .prf file.")
    return doc


def load(path: str) -> Document:
    with open(path, "rb") as fh:
        return parse(fh.read(), path)


# ----------------------------------------------------------------------
# write
# ----------------------------------------------------------------------
def format_entry(entry: Entry, columns: List[str]) -> str:
    vals = [entry.data.get(c, "") for c in columns]
    extras = [entry.data[k] for k in sorted(k for k in entry.data if k.startswith("_extra"))]
    vals += extras
    while len(vals) > MIN_FIELDS and vals[-1] == "":
        vals.pop()
    call = entry.call
    left = call.ljust(8) if len(call) < 8 else call + " "
    return f'{left}= "|' + "|".join(vals) + '"'


def serialize(doc: Document) -> bytes:
    out: List[str] = list(doc.preamble)
    if doc.header_raw is not None:
        out.append(doc.header_raw)
    else:
        out.append('Callsign = "|' + "|".join(doc.columns) + '"')
    for it in doc.items:
        if isinstance(it, RawLine):
            out.append(it.text)
        else:
            out.append(it.raw if it.raw is not None else format_entry(it, doc.columns))
    out.extend(doc.tail)
    text = doc.eol.join(out) + (doc.eol if doc.final_newline else "")
    data = text.encode(doc.encoding, errors="replace")
    return (b"\xef\xbb\xbf" + data) if doc.bom else data


def save(doc: Document, path: str) -> None:
    with open(path, "wb") as fh:
        fh.write(serialize(doc))
    doc.path = path


# ----------------------------------------------------------------------
# duplicates
# ----------------------------------------------------------------------
@dataclass
class DupGroup:
    key: str
    entries: List[Entry]

    @property
    def identical(self) -> bool:
        first = self.entries[0]
        return all(first.same_data(e) for e in self.entries[1:])

    def differing_columns(self, columns: Iterable[str]) -> List[str]:
        return [c for c in columns
                if len({e.get(c).strip() for e in self.entries}) > 1]


def find_duplicates(doc: Document) -> List[DupGroup]:
    seen: Dict[str, List[Entry]] = {}
    order: List[str] = []
    for e in doc.entries:
        k = norm_call(e.call)
        if k not in seen:
            seen[k] = []
            order.append(k)
        seen[k].append(e)
    return [DupGroup(k, seen[k]) for k in order if len(seen[k]) > 1]


def completeness(e: Entry) -> int:
    return sum(1 for v in e.data.values() if v.strip())


def resolve_group(doc: Document, group: DupGroup, keep_index: int,
                  overrides: Optional[Dict[str, int]] = None) -> Entry:
    """Keep group.entries[keep_index] (optionally taking individual columns from
    other candidates via overrides {column: candidate_index}); drop the rest.
    The kept record stays at the position of the first occurrence."""
    keep = group.entries[keep_index]
    result = keep.clone()
    for col, idx in (overrides or {}).items():
        if idx != keep_index:
            src = group.entries[idx]
            if col == "Callsign":
                continue
            result.set(col, src.get(col))
    if overrides and any(i != keep_index for i in overrides.values()):
        result.raw = None
    else:
        result.raw = keep.raw
    first_pos = min(doc.items.index(e) for e in group.entries)
    for e in group.entries:
        doc.remove(e)
    doc.items.insert(min(first_pos, len(doc.items)), result)
    return result


def auto_collapse_identical(doc: Document) -> int:
    removed = 0
    for g in find_duplicates(doc):
        if g.identical:
            resolve_group(doc, g, 0)
            removed += len(g.entries) - 1
            continue
        # mixed group: drop exact copies of an earlier record, keep the differing ones
        kept: List[Entry] = []
        for e in g.entries:
            if any(e.same_data(k) for k in kept):
                doc.remove(e)
                removed += 1
            else:
                kept.append(e)
    return removed


# ----------------------------------------------------------------------
# comparing two documents (used before upload)
# ----------------------------------------------------------------------
@dataclass
class DocDiff:
    added: List[str]
    removed: List[str]
    changed: List[str]


def diff_docs(old: Document, new: Document) -> DocDiff:
    o = {norm_call(e.call): e for e in old.entries}
    n = {norm_call(e.call): e for e in new.entries}
    return DocDiff(
        added=sorted(k for k in n if k not in o),
        removed=sorted(k for k in o if k not in n),
        changed=sorted(k for k in n if k in o and not n[k].same_data(o[k])),
    )


# ----------------------------------------------------------------------
# validation
# ----------------------------------------------------------------------
CALL_RE = re.compile(r"^(?:[A-Z0-9]{1,3}/)?[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,3}[A-Z](?:/[A-Z0-9]{1,4})?$")


def validate(doc: Document) -> Dict[int, List[str]]:
    """uid -> list of problem strings."""
    probs: Dict[int, List[str]] = {}
    mids: Dict[str, List[Entry]] = {}
    for e in doc.entries:
        p = []
        if not CALL_RE.match(norm_call(e.call)):
            p.append("Callsign does not look valid")
        if e.member_id:
            mids.setdefault(e.member_id, []).append(e)
        if not e.get("Name").strip():
            p.append("Name is blank")
        if p:
            probs[e.uid] = p
    for mid, lst in mids.items():
        if len(lst) > 1:
            for e in lst:
                probs.setdefault(e.uid, []).append(f"Member ID {mid} is also used by another entry")
    return probs


# ----------------------------------------------------------------------
# preferred names that were typed into Remarks
# ----------------------------------------------------------------------
PLACEHOLDER_REMARKS = {"(no club info)"}
_SIMPLE_NAME = re.compile(r"^[A-Za-z][A-Za-z.'\-]{0,19}$")


@dataclass
class NickCandidate:
    entry: Entry
    remark: str
    action: str          # "move" (Preferred Name blank) or "clear" (already the same in Preferred Name)
    confident: bool      # looks like a plain single-word name


def find_remark_nicknames(doc: Document) -> List[NickCandidate]:
    out: List[NickCandidate] = []
    for e in doc.entries:
        rest = e.remark.strip()
        if not rest or rest.lower() in PLACEHOLDER_REMARKS:
            continue
        pref = e.get("Preferred Name").strip()
        if not pref:
            out.append(NickCandidate(e, rest, "move", bool(_SIMPLE_NAME.match(rest))))
        elif pref.lower() == rest.lower():
            out.append(NickCandidate(e, rest, "clear", True))
    return out


def move_remark_to_preferred(entry: Entry) -> None:
    """Preferred Name := remark text; remark text removed (the #member id# is kept)."""
    rest = entry.remark.strip()
    if not entry.get("Preferred Name").strip():
        entry.set("Preferred Name", rest)
    entry.set("Remarks", "")

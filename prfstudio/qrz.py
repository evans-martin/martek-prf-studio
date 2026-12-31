"""Martek PRF Studio v1.5.2 - QRZ.com XML Data client and comparison logic.

Requires a QRZ XML Data subscription. QRZ asks clients to be gentle, so lookups are
throttled (default one every 0.6 s) and the session key is reused.
"""
from __future__ import annotations

import datetime as dt
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .core import Entry, norm_call
from .tls import client_context
from .version import APP_NAME, APP_VERSION

QRZ_URL = "https://xmldata.qrz.com/xml/current/"
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}

# prf column -> function(qrz dict) -> value
ALL_COMPARE_FIELDS = ["Name", "City", "State", "County", "Grid", "Zip", "Country", "DXCC"]
COMPARE_FIELDS = ["Name", "City", "State", "County"]   # defaults: what clubs normally keep

OK, MISMATCH, NOT_FOUND, EXPIRED, ERROR, RENAMED, CAN_FILL = "OK", "Differences", "Not found", "Expired", "Error", "Call changed", "Can fill"


class QrzError(Exception):
    pass


class QrzAuthError(QrzError):
    pass


@dataclass
class Diff:
    column: str
    prf: str
    qrz: str
    kind: str = "change"        # change | fill | suggest


@dataclass
class QrzResult:
    call: str
    status: str
    diffs: List[Diff] = field(default_factory=list)
    expdate: str = ""
    message: str = ""
    qrz: Dict[str, str] = field(default_factory=dict)


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1]


def parse_xml(text: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    root = ET.fromstring(text)
    session: Dict[str, str] = {}
    callsign: Dict[str, str] = {}
    for child in root:
        name = _strip_ns(child.tag)
        target = session if name == "Session" else callsign if name == "Callsign" else None
        if target is None:
            continue
        for kid in child:
            target[_strip_ns(kid.tag)] = (kid.text or "").strip()
    return session, callsign


class QrzClient:
    def __init__(self, username: str, password: str, base_url: str = QRZ_URL, min_interval: float = 0.6):
        self.username, self.password = username, password
        self.base_url = base_url
        self.min_interval = min_interval
        self.key: Optional[str] = None
        self._last = 0.0
        self._ctx: Optional[ssl.SSLContext] = None

    def _get(self, params: Dict[str, str]) -> str:
        wait = self.min_interval - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        q = urllib.parse.urlencode(params)
        req = urllib.request.Request(f"{self.base_url}?{q}", headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
        try:
            if self._ctx is None:
                self._ctx = client_context()
            with urllib.request.urlopen(req, timeout=30, context=self._ctx) as r:
                return r.read().decode("utf-8", errors="replace")
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise QrzError(f"QRZ's security certificate could not be verified: {exc.reason.verify_message}. "
                               "Your QRZ password was not sent and is not the cause. "
                               "Check that this computer's date and time are right.") from exc
            raise QrzError(f"QRZ request failed: {exc}") from exc
        except Exception as exc:
            raise QrzError(f"QRZ request failed: {exc}") from exc
        finally:
            self._last = time.time()

    def login(self) -> None:
        text = self._get({"username": self.username, "password": self.password,
                          "agent": f"{APP_NAME}-{APP_VERSION}"})
        session, _ = parse_xml(text)
        if session.get("Error") or not session.get("Key"):
            self.key = None
            raise QrzAuthError(session.get("Error") or "QRZ login failed")
        self.key = session["Key"]

    def lookup(self, call: str, _retry: bool = True) -> Optional[Dict[str, str]]:
        if not self.key:
            self.login()
        text = self._get({"s": self.key or "", "callsign": call})
        session, data = parse_xml(text)
        err = session.get("Error", "")
        if err:
            low = err.lower()
            if "not found" in low:
                return None
            if ("session" in low or "invalid" in low or "timeout" in low) and _retry:
                self.key = None
                return self.lookup(call, _retry=False)
            raise QrzError(err)
        return data


# ----------------------------------------------------------------------
# comparison
# ----------------------------------------------------------------------
def _clean(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.lower().replace(".", " ").replace(",", " ")).strip()


def name_tokens(s: str) -> List[str]:
    toks = [t for t in _clean(s).split() if t]
    while toks and toks[-1] in SUFFIXES:
        toks.pop()
    return toks


def names_match(a: str, b: str) -> bool:
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return False
    return ta[0] == tb[0] and ta[-1] == tb[-1]


def qrz_values(d: Dict[str, str]) -> Dict[str, str]:
    name = " ".join(x for x in (d.get("fname", ""), d.get("name", "")) if x).strip()
    return {
        "Name": name,
        "City": d.get("addr2", ""),
        "State": d.get("state", ""),
        "County": d.get("county", ""),
        "Grid": d.get("grid", ""),
        "Zip": d.get("zip", ""),
        "Country": d.get("country", ""),
        "DXCC": d.get("dxcc", ""),
        "Street": d.get("addr1", ""),
        "Nickname": d.get("nickname", ""),
    }


def _same(col: str, a: str, b: str) -> bool:
    if col == "Name":
        return names_match(a, b)
    if col == "Zip":
        return a.strip()[:5] == b.strip()[:5]
    if col == "Grid":
        return a.strip().upper()[:6] == b.strip().upper()[:6] or \
            a.strip().upper()[:4] == b.strip().upper()[:4] and (len(a.strip()) < 6 or len(b.strip()) < 6)
    return _clean(a) == _clean(b)


def expired(expdate: str, today: Optional[dt.date] = None) -> bool:
    if not expdate:
        return False
    today = today or dt.date.today()
    for fmt in ("%Y/%m/%d", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(expdate, fmt).date() < today
        except ValueError:
            continue
    return False


def compare(entry: Entry, data: Optional[Dict[str, str]], fields: Optional[List[str]] = None,
            today: Optional[dt.date] = None) -> QrzResult:
    call = norm_call(entry.call)
    if data is None:
        return QrzResult(call, NOT_FOUND, message="QRZ has no record of this call sign")
    fields = fields or COMPARE_FIELDS
    vals = qrz_values(data)
    diffs: List[Diff] = []
    for col in fields:
        q = vals.get(col, "").strip()
        if not q:
            continue
        p = entry.get(col).strip()
        if not p:
            diffs.append(Diff(col, "", q, "fill"))
        elif not _same(col, p, q):
            diffs.append(Diff(col, p, q, "change"))
    nick = vals.get("Nickname", "").strip()
    if nick and not entry.get("Preferred Name").strip():
        diffs.append(Diff("Preferred Name", "", nick, "suggest"))
    exp = data.get("expdate", "")
    ret_call = norm_call(data.get("call", call))
    if expired(exp, today):
        status = EXPIRED
    elif ret_call != call:
        status = RENAMED
    elif any(d.kind == "change" for d in diffs):
        status = MISMATCH
    elif any(d.kind == "fill" for d in diffs):
        status = CAN_FILL
    else:
        status = OK
    msg = ""
    if status == RENAMED:
        msg = f"QRZ returned {ret_call}"
    if status == EXPIRED:
        msg = f"License expired {exp}"
    return QrzResult(call, status, diffs, exp, msg, vals)

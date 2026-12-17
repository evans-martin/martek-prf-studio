"""Martek PRF Studio v1.5.1 - table model and filtering."""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Set

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QBrush, QColor

from . import core, qrz
from .theme import palette

DISPLAY_ORDER = ["Callsign", "Member ID", "Name", "Preferred Name", "Remarks", "City", "State", "County",
                 "Grid", "QSL Info", "Zip", "Street", "DXCC", "Country", "Status"]
QRZ_COL = "QRZ"
EDITABLE_VIRTUAL = {"Callsign", "Member ID"}


class EntryModel(QAbstractTableModel):
    def __init__(self, doc: core.Document, dark: bool = True):
        super().__init__()
        self.dark = dark
        self.results: Dict[str, qrz.QrzResult] = {}
        self.dup_calls: Set[str] = set()
        self.problems: Dict[int, List[str]] = {}
        self.on_edit: Optional[Callable[[], None]] = None      # called before a mutation (undo snapshot)
        self.on_changed: Optional[Callable[[], None]] = None   # called after a mutation
        self.set_document(doc)

    # -- document ------------------------------------------------------
    def set_document(self, doc: core.Document) -> None:
        self.beginResetModel()
        self.doc = doc
        self._ents = doc.entries
        real = set(doc.columns) | {"Callsign", "Member ID", "Remarks"}
        self.cols: List[str] = [c for c in DISPLAY_ORDER if c in real] + [c for c in doc.columns if c not in DISPLAY_ORDER]
        self.cols.append(QRZ_COL)
        self.endResetModel()
        self.refresh_meta()

    def refresh_meta(self) -> None:
        if len(self._ents) != len(self.doc.entries):
            self.beginResetModel(); self._ents = self.doc.entries; self.endResetModel()
        self.dup_calls = {g.key for g in core.find_duplicates(self.doc)}
        self.problems = core.validate(self.doc)
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1))

    def entry(self, row: int) -> core.Entry:
        return self._ents[row]

    def row_of(self, entry: core.Entry) -> int:
        for n, e in enumerate(self._ents):
            if e is entry:
                return n
        return -1

    # -- Qt model ------------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._ents)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.cols)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal:
                return self.cols[section].upper()
            return str(section + 1)
        if role == Qt.ItemDataRole.TextAlignmentRole and orientation == Qt.Orientation.Vertical:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def flags(self, index):
        f = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        if self.cols[index.column()] != QRZ_COL:
            f |= Qt.ItemFlag.ItemIsEditable
        return f

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        e = self._ents[index.row()]
        col = self.cols[index.column()]
        c = palette(self.dark)
        key = core.norm_call(e.call)
        if col == QRZ_COL:
            r = self.results.get(key)
            if role == Qt.ItemDataRole.DisplayRole:
                if not r:
                    return ""
                n = sum(1 for d in r.diffs if d.kind != "suggest")
                if r.status in (qrz.MISMATCH, qrz.CAN_FILL) and n:
                    return f"{r.status} ({n})"
                return r.status
            if role == Qt.ItemDataRole.ForegroundRole and r:
                col_ = {qrz.OK: c["ok"], qrz.MISMATCH: c["warn"], qrz.CAN_FILL: c["info"], qrz.NOT_FOUND: c["bad"],
                        qrz.EXPIRED: c["bad"], qrz.RENAMED: c["warn"], qrz.ERROR: c["bad"]}.get(r.status, c["text"])
                return QBrush(QColor(col_))
            if role == Qt.ItemDataRole.ToolTipRole and r:
                return r.message or "\n".join(f"{d.column}: {d.prf or '(blank)'} -> {d.qrz}" for d in r.diffs) or r.status
            return None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return e.get(col)
        if role == Qt.ItemDataRole.ForegroundRole:
            if col == "Callsign":
                return QBrush(QColor(c["accent"]))
            if col in ("Member ID", "Zip", "Grid", "DXCC"):
                return QBrush(QColor(c["sub"]))
        if role == Qt.ItemDataRole.BackgroundRole:
            if key in self.dup_calls and col == "Callsign":
                return QBrush(QColor(245, 185, 66, 70))
            if e.raw is None and col == "Callsign":
                return QBrush(QColor(62, 166, 255, 55))
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == "Callsign":
                tips = []
                if key in self.dup_calls:
                    tips.append("Duplicate call sign")
                tips += self.problems.get(e.uid, [])
                if e.raw is None:
                    tips.append("Edited since load")
                return "\n".join(tips) or None
        if role == Qt.ItemDataRole.FontRole and col == "Callsign":
            from PySide6.QtGui import QFont
            f = QFont(); f.setBold(True); return f
        return None

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        e = self._ents[index.row()]
        col = self.cols[index.column()]
        new = str(value)
        if e.get(col).strip() == new.strip():
            return False
        if col == "Callsign" and not new.strip():
            return False
        if self.on_edit:
            self.on_edit()
        e.set(col, new)
        self.refresh_meta()
        if self.on_changed:
            self.on_changed()
        return True

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        pass  # sorting handled by the proxy


FILTERS = ["all", "modified", "duplicates", "problems", "qrz_diff", "qrz_bad"]


class FilterProxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.mode = "all"
        self.text = ""
        self.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.invalidate()

    def set_text(self, t: str) -> None:
        self.text = t.strip().lower()
        self.invalidate()

    def filterAcceptsRow(self, row, parent) -> bool:
        m: EntryModel = self.sourceModel()
        e = m._ents[row]
        key = core.norm_call(e.call)
        r = m.results.get(key)
        if self.mode == "modified" and e.raw is not None:
            return False
        if self.mode == "duplicates" and key not in m.dup_calls:
            return False
        if self.mode == "problems" and e.uid not in m.problems:
            return False
        if self.mode == "qrz_diff" and not (r and r.status in (qrz.MISMATCH, qrz.CAN_FILL, qrz.RENAMED)):
            return False
        if self.mode == "qrz_bad" and not (r and r.status in (qrz.NOT_FOUND, qrz.EXPIRED, qrz.ERROR)):
            return False
        if self.text:
            hay = " ".join(e.get(c) for c in m.cols if c != QRZ_COL).lower()
            return all(tok in hay for tok in self.text.split())
        return True

    def lessThan(self, a, b) -> bool:
        da, db = str(a.data(Qt.ItemDataRole.DisplayRole) or ""), str(b.data(Qt.ItemDataRole.DisplayRole) or "")
        if da.isdigit() and db.isdigit():
            return int(da) < int(db)
        return da.lower() < db.lower()

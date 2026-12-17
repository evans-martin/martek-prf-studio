"""Martek PRF Studio v1.5.1 - dialogs."""
from __future__ import annotations

import os
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QSettings, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QDialogButtonBox, QFormLayout,
                               QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QRadioButton, QSpinBox, QTabWidget, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget, QApplication)

from . import core, memberid, netio, qrz, secrets_store
from .theme import logo_pixmap, palette
from .version import APP_NAME, APP_VERSION, AUTHOR, AUTHOR_CALLSIGN, AUTHOR_EMAIL, COPYRIGHT, PROJECT_URL


def busy(fn):
    """Run fn with a wait cursor; return result."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        return fn()
    finally:
        QApplication.restoreOverrideCursor()


# ======================================================================
def approve_host_key(parent, err: "netio.HostKeyUnknown") -> bool:
    """Show a first-contact SSH fingerprint; remember it when the user approves."""
    box = QMessageBox(QMessageBox.Icon.Question, "Trust this SSH server?",
                      f"First connection to {err.host}.\n\nThe server identifies itself with this key:\n\n"
                      f"{err.key_type}\n{err.fingerprint}\n\nCompare it with the fingerprint shown by your host (or ask your "
                      "administrator). Only continue if it matches. Your password is sent only after you approve.",
                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, parent)
    box.button(QMessageBox.StandardButton.Yes).setText("Trust and continue")
    box.setDefaultButton(QMessageBox.StandardButton.Cancel)
    if box.exec() != QMessageBox.StandardButton.Yes:
        return False
    netio.trust_host_key(err)
    return True


class SettingsDialog(QDialog):
    def __init__(self, settings: QSettings, default_url: str = "", parent=None):
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("Connections & Settings")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        self.tabs = tabs
        lay.addWidget(tabs)

        # --- download
        w = QWidget(); f = QFormLayout(w); f.setContentsMargins(18, 18, 18, 18); f.setSpacing(10)
        self.dl_url = QLineEdit(settings.value("download/url", default_url))
        self.dl_url.setPlaceholderText("https://www.example.org/downloads/CLUB.prf  or  sftp://host/path/CLUB.prf")
        self.dl_user = QLineEdit(settings.value("download/user", ""))
        self.dl_pw = QLineEdit(secrets_store.get("download-password")); self.dl_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.dl_remember = QCheckBox(f"Remember password in {secrets_store.store_name()}")
        self.dl_remember.setChecked(bool(secrets_store.get("download-password")))
        f.addRow("Profile URL", self.dl_url)
        self.dl_key = QLineEdit(settings.value("download/keyfile", ""))
        self.dl_key.setPlaceholderText("sftp:// only, optional: private key file")
        hint = QLabel("https:// and ftps:// and sftp:// are encrypted. http:// and ftp:// are not: no login is ever sent over plain http://. "
                      "The login below is used for ftp, ftps, sftp and https addresses that need one.")
        hint.setObjectName("sub"); hint.setWordWrap(True); f.addRow("", hint)
        f.addRow("User", self.dl_user); f.addRow("Password", self.dl_pw); f.addRow("SSH key file", self.dl_key); f.addRow("", self.dl_remember)
        tabs.addTab(w, "Download")

        # --- upload
        w = QWidget(); f = QFormLayout(w); f.setContentsMargins(18, 18, 18, 18); f.setSpacing(10)
        self.up_proto = QComboBox()
        for key, label in netio.PROTOCOLS.items():
            self.up_proto.addItem(label, key)
        cur = str(settings.value("upload/protocol", "") or ("ftps" if settings.value("upload/tls", "false") in (True, "true") else "ftp"))
        self.up_proto.setCurrentIndex(max(0, self.up_proto.findData(cur)))
        self.up_host = QLineEdit(settings.value("upload/host", ""))
        self.up_port = QSpinBox(); self.up_port.setRange(1, 65535)
        self.up_port.setValue(int(settings.value("upload/port", netio.DEFAULT_PORTS.get(cur, 21))))
        self.up_user = QLineEdit(settings.value("upload/user", ""))
        self.up_pw = QLineEdit(secrets_store.get("upload-password")); self.up_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.up_pw_label = QLabel("Password")
        self.up_remember = QCheckBox(f"Remember password in {secrets_store.store_name()}")
        self.up_remember.setChecked(bool(secrets_store.get("upload-password")))
        self.up_dir = QLineEdit(settings.value("upload/dir", ""))
        self.up_dir.setPlaceholderText("/public_html/downloads")
        self.up_file = QLineEdit(settings.value("upload/file", ""))
        self.up_file.setPlaceholderText("WN4RC.prf")
        self.up_key = QLineEdit(settings.value("upload/keyfile", ""))
        self.up_key.setPlaceholderText("optional: private key file (the password box is then its passphrase)")
        kb = QPushButton("Browse..."); kb.clicked.connect(self.pick_key)
        keyrow = QWidget(); kl = QHBoxLayout(keyrow); kl.setContentsMargins(0, 0, 0, 0); kl.addWidget(self.up_key, 1); kl.addWidget(kb)
        self.up_url = QLineEdit(settings.value("upload/url", ""))
        self.up_url.setPlaceholderText("https://www.example.org/upload/WN4RC.prf   (end with / to add the file name)")
        self.up_method = QComboBox(); self.up_method.addItems(["PUT", "POST"])
        self.up_method.setCurrentText(str(settings.value("upload/method", "PUT")))
        self.up_auth = QComboBox()
        for k, lbl in (("basic", "User name and password"), ("bearer", "Bearer token"), ("none", "None")):
            self.up_auth.addItem(lbl, k)
        self.up_auth.setCurrentIndex(max(0, self.up_auth.findData(str(settings.value("upload/auth", "basic")))))
        self.up_token = QLineEdit(secrets_store.get("upload-token")); self.up_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.up_warn = QLabel(""); self.up_warn.setWordWrap(True); self.up_warn.setObjectName("sub")
        self.rows = {}
        def row(name, label, widget):
            lab = label if isinstance(label, QLabel) else QLabel(label)
            f.addRow(lab, widget); self.rows[name] = (lab, widget)
        f.addRow("Protocol", self.up_proto)
        f.addRow("", self.up_warn)
        row("host", "Server", self.up_host); row("port", "Port", self.up_port)
        row("url", "Upload address", self.up_url); row("method", "Send as", self.up_method)
        row("auth", "Sign in with", self.up_auth)
        row("user", "User", self.up_user); row("pw", self.up_pw_label, self.up_pw)
        row("token", "Token", self.up_token); row("remember", "", self.up_remember)
        row("key", "SSH key file", keyrow)
        row("dir", "Remote folder", self.up_dir); row("file", "Remote file name", self.up_file)
        b = QPushButton("Test connection"); b.clicked.connect(self.test_ftp); f.addRow("", b)
        self._last_proto = cur
        self.up_proto.currentIndexChanged.connect(self.proto_changed)
        self.up_auth.currentIndexChanged.connect(self.proto_changed)
        self.proto_changed(init=True)
        tabs.addTab(w, "Upload")

        # --- qrz
        w = QWidget(); f = QFormLayout(w); f.setContentsMargins(18, 18, 18, 18); f.setSpacing(10)
        self.qrz_user = QLineEdit(settings.value("qrz/user", ""))
        self.qrz_pw = QLineEdit(secrets_store.get("qrz-password")); self.qrz_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.qrz_remember = QCheckBox(f"Remember password in {secrets_store.store_name()}")
        self.qrz_remember.setChecked(bool(secrets_store.get("qrz-password")))
        f.addRow("QRZ user name", self.qrz_user); f.addRow("QRZ password", self.qrz_pw); f.addRow("", self.qrz_remember)
        note = QLabel("Needs a QRZ XML Data subscription. Lookups are throttled to be polite to QRZ.")
        note.setObjectName("sub"); note.setWordWrap(True); f.addRow("", note)
        self.qrz_rate = QSpinBox(); self.qrz_rate.setRange(200, 5000); self.qrz_rate.setSingleStep(100); self.qrz_rate.setSuffix(" ms")
        self.qrz_rate.setValue(int(settings.value("qrz/interval", 600)))
        f.addRow("Delay between lookups", self.qrz_rate)
        sel = settings.value("qrz/fields", ",".join(qrz.COMPARE_FIELDS))
        sel = sel.split(",") if isinstance(sel, str) else list(sel)
        self.field_boxes: Dict[str, QCheckBox] = {}
        grid = QGridLayout()
        for n, col in enumerate(qrz.ALL_COMPARE_FIELDS):
            cb = QCheckBox(col); cb.setChecked(col in sel); self.field_boxes[col] = cb
            grid.addWidget(cb, n // 4, n % 4)
        f.addRow("Fields to compare", grid)
        b = QPushButton("Test QRZ login"); b.clicked.connect(self.test_qrz); f.addRow("", b)
        tabs.addTab(w, "QRZ.com")

        # --- appearance
        w = QWidget(); f = QFormLayout(w); f.setContentsMargins(18, 18, 18, 18)
        self.dark = QCheckBox("Dark theme"); self.dark.setChecked(settings.value("ui/dark", "true") in (True, "true"))
        self.backups = QCheckBox("Keep a timestamped backup of the file every time it is saved or uploaded")
        self.backups.setChecked(settings.value("files/backups", "true") in (True, "true"))
        f.addRow("", self.dark); f.addRow("", self.backups)
        tabs.addTab(w, "General")

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept_save); bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        lay.addWidget(bb)

    def pick_key(self):
        p, _ = QFileDialog.getOpenFileName(self, "SSH private key file", os.path.expanduser("~"), "All files (*)")
        if p:
            self.up_key.setText(p)

    def proto(self) -> str:
        return self.up_proto.currentData()

    def proto_changed(self, *_, init=False):
        p = self.proto()
        if not init and p != self._last_proto:
            if self.up_port.value() == netio.DEFAULT_PORTS.get(self._last_proto):
                self.up_port.setValue(netio.DEFAULT_PORTS.get(p, 21))
            self._last_proto = p
        https, sftp = p == "https", p == "sftp"
        auth = self.up_auth.currentData()
        show = {"host": not https, "port": not https, "url": https, "method": https, "auth": https,
                "user": (not https) or auth == "basic", "pw": (not https) or auth == "basic",
                "remember": (not https) or auth in ("basic", "bearer"), "token": https and auth == "bearer",
                "key": sftp, "dir": not https, "file": True}
        for k, (lab, wd) in self.rows.items():
            lab.setVisible(show.get(k, True)); wd.setVisible(show.get(k, True))
        self.up_pw_label.setText("Key passphrase" if sftp and self.up_key.text().strip() else "Password")
        self.up_warn.setText({
            "ftp": "Plain FTP is NOT encrypted: your password and the file cross the internet in the clear. Use FTPS or SFTP if your host offers them.",
            "ftps": "Encrypted (TLS). The server's certificate is checked; a certificate that cannot be verified is refused.",
            "ftps-implicit": "Encrypted (TLS from the first byte, usually port 990). The server's certificate is checked.",
            "sftp": "Encrypted (SSH). The first time you connect you will be shown the server's fingerprint to approve; a changed key is refused.",
            "https": "Encrypted. The address must start with https://. 'Remote file name' is added when the address ends with /.",
        }[p])

    def ftp_target(self, filename: Optional[str] = None) -> netio.Target:
        return netio.Target(host=self.up_host.text().strip(), port=self.up_port.value(), user=self.up_user.text().strip(),
                            password=self.up_pw.text(), directory=self.up_dir.text().strip(),
                            filename=(filename or self.up_file.text()).strip(), protocol=self.proto(),
                            key_file=self.up_key.text().strip(), url=self.up_url.text().strip(),
                            method=self.up_method.currentText(), auth=self.up_auth.currentData(), token=self.up_token.text())

    def test_ftp(self):
        t = self.ftp_target()
        for _ in range(2):
            try:
                msg = busy(lambda: netio.test_connection(t))
                QMessageBox.information(self, "Connection test", msg)
                return
            except netio.HostKeyUnknown as hk:
                if not approve_host_key(self, hk):
                    return
            except netio.NetError as exc:
                QMessageBox.warning(self, "Connection test", str(exc))
                return

    def test_qrz(self):
        c = qrz.QrzClient(self.qrz_user.text().strip(), self.qrz_pw.text())
        try:
            busy(c.login)
            QMessageBox.information(self, "QRZ.com", "QRZ login succeeded.")
        except qrz.QrzError as exc:
            QMessageBox.warning(self, "QRZ.com", str(exc))

    def accept_save(self):
        s = self.s
        s.setValue("download/url", self.dl_url.text().strip()); s.setValue("download/user", self.dl_user.text().strip()); s.setValue("download/keyfile", self.dl_key.text().strip())
        secrets_store.put("download-password", self.dl_pw.text(), self.dl_remember.isChecked())
        s.setValue("upload/protocol", self.proto())
        s.setValue("upload/host", self.up_host.text().strip()); s.setValue("upload/port", self.up_port.value())
        s.setValue("upload/user", self.up_user.text().strip()); s.setValue("upload/dir", self.up_dir.text().strip())
        s.setValue("upload/file", self.up_file.text().strip()); s.remove("upload/tls")
        s.setValue("upload/keyfile", self.up_key.text().strip()); s.setValue("upload/url", self.up_url.text().strip())
        s.setValue("upload/method", self.up_method.currentText()); s.setValue("upload/auth", self.up_auth.currentData())
        secrets_store.put("upload-password", self.up_pw.text(), self.up_remember.isChecked())
        secrets_store.put("upload-token", self.up_token.text(), self.up_remember.isChecked())
        s.setValue("qrz/user", self.qrz_user.text().strip()); s.setValue("qrz/interval", self.qrz_rate.value())
        secrets_store.put("qrz-password", self.qrz_pw.text(), self.qrz_remember.isChecked())
        s.setValue("qrz/fields", ",".join(c for c, b in self.field_boxes.items() if b.isChecked()))
        s.setValue("ui/dark", self.dark.isChecked()); s.setValue("files/backups", self.backups.isChecked())
        self.accept()


# ======================================================================
class DuplicateDialog(QDialog):
    """Walks the user through every duplicate call sign whose data differs."""

    def __init__(self, doc: core.Document, groups: List[core.DupGroup], dark: bool, parent=None):
        super().__init__(parent)
        self.doc, self.groups, self.c = doc, groups, palette(dark)
        self.setWindowTitle("Resolve duplicate call signs")
        self.resize(900, 640)
        n = len(groups)
        self.keep = [max(range(len(g.entries)), key=lambda i: core.completeness(g.entries[i])) for g in groups]
        self.over: List[Dict[str, int]] = [dict() for _ in groups]
        self.decided: List[bool] = [False] * n
        self.pos = 0

        lay = QVBoxLayout(self); lay.setSpacing(10)
        top = QHBoxLayout()
        self.title = QLabel(); self.title.setObjectName("h1")
        top.addWidget(self.title); top.addStretch()
        self.progress = QLabel(); self.progress.setObjectName("sub"); top.addWidget(self.progress)
        lay.addLayout(top)
        info = QLabel("The same call sign appears more than once and the records disagree. Pick the record to keep "
                      "(its radio button), and optionally click any highlighted cell in another record to pull just "
                      "that value into the kept record. The Result column shows exactly what will be saved.")
        info.setObjectName("sub"); info.setWordWrap(True); lay.addWidget(info)

        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.cellClicked.connect(self.cell_clicked)
        lay.addWidget(self.table, 1)

        self.only_diff = QCheckBox("Show only fields that differ"); self.only_diff.setChecked(True)
        self.only_diff.toggled.connect(self.render)
        lay.addWidget(self.only_diff)

        nav = QHBoxLayout()
        self.prev_b = QPushButton("< Previous"); self.prev_b.clicked.connect(lambda: self.go(-1))
        self.next_b = QPushButton("Keep selection && next >"); self.next_b.clicked.connect(lambda: self.go(1))
        self.skip_b = QPushButton("Skip (decide later)"); self.skip_b.clicked.connect(self.skip)
        nav.addWidget(self.prev_b); nav.addWidget(self.next_b); nav.addStretch(); nav.addWidget(self.skip_b)
        lay.addLayout(nav)

        bulk = QHBoxLayout()
        for label, mode in (("Keep most complete for all remaining", "complete"), ("Keep first for all remaining", "first"),
                            ("Keep last for all remaining", "last")):
            b = QPushButton(label); b.setObjectName("ghost"); b.clicked.connect(lambda _=False, m=mode: self.bulk(m))
            bulk.addWidget(b)
        bulk.addStretch()
        lay.addLayout(bulk)

        self.bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.apply_b = self.bb.addButton("Apply decisions", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_b.setObjectName("primary")
        self.bb.accepted.connect(self.accept); self.bb.rejected.connect(self.reject)
        lay.addWidget(self.bb)
        self.render()

    # -- state ----------------------------------------------------------
    def go(self, d: int):
        if d > 0:
            self.decided[self.pos] = True        # "keep selection & next" accepts what is shown
        self.pos = max(0, min(len(self.groups) - 1, self.pos + d))
        self.render()

    def skip(self):
        self.decided[self.pos] = False
        if self.pos < len(self.groups) - 1:
            self.pos += 1
        self.render()

    def bulk(self, mode: str):
        for i in range(self.pos, len(self.groups)):
            g = self.groups[i]
            if mode == "first":
                self.keep[i] = 0
            elif mode == "last":
                self.keep[i] = len(g.entries) - 1
            else:
                self.keep[i] = max(range(len(g.entries)), key=lambda k: core.completeness(g.entries[k]))
            self.over[i] = {}
            self.decided[i] = True
        self.render()

    def set_keep(self, idx: int):
        self.keep[self.pos] = idx
        self.over[self.pos] = {c: k for c, k in self.over[self.pos].items() if k != idx}
        self.decided[self.pos] = True
        self.render()

    def cols(self, g: core.DupGroup) -> List[str]:
        every = ["Callsign", "Member ID", "Name", "Preferred Name", "Remarks", "City", "State", "County", "Grid",
                 "QSL Info", "Zip", "Street", "DXCC", "Country", "Status"]
        every = [c for c in every if c in self.doc.columns or c in ("Callsign", "Member ID", "Remarks")]
        every += [c for c in self.doc.columns if c not in every]
        diff = set(g.differing_columns(every))
        return [c for c in every if (c in diff or not self.only_diff.isChecked()) and c != "Callsign"]

    def result_value(self, g, gi, col):
        src = self.over[gi].get(col, self.keep[gi])
        return g.entries[src].get(col)

    # -- rendering ------------------------------------------------------
    def render(self):
        gi = self.pos
        g = self.groups[gi]
        n = len(g.entries)
        c = self.c
        self.title.setText(f"{g.key}  -  {n} records")
        done = sum(1 for d in self.decided if d)
        self.progress.setText(f"Group {gi + 1} of {len(self.groups)}   |   {done} decided")
        cols = self.cols(g)
        diff_cols = set(g.differing_columns(cols))
        self.table.clear()
        self.table.setColumnCount(n + 2)
        self.table.setRowCount(len(cols) + 1)
        heads = ["FIELD"] + [f"RECORD {k + 1}  (row {self.doc.entries.index(e) + 1})" for k, e in enumerate(g.entries)] + ["RESULT"]
        self.table.setHorizontalHeaderLabels(heads)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        # keep row
        it = QTableWidgetItem("Keep this record"); it.setForeground(QBrush(QColor(c["sub"])))
        self.table.setItem(0, 0, it)
        self.group_btns = QButtonGroup(self.table)
        for k in range(n):
            rb = QRadioButton(f"  Keep record {k + 1}"); rb.setChecked(k == self.keep[gi])
            rb.toggled.connect(lambda on, kk=k: on and QTimer.singleShot(0, lambda: self.set_keep(kk)))
            host = QWidget(); hl = QHBoxLayout(host); hl.setContentsMargins(10, 0, 0, 0); hl.addWidget(rb)
            self.table.setCellWidget(0, k + 1, host)
        for r, col in enumerate(cols, start=1):
            head = QTableWidgetItem(col); head.setForeground(QBrush(QColor(c["sub"])))
            self.table.setItem(r, 0, head)
            differs = col in diff_cols
            for k, e in enumerate(g.entries):
                v = e.get(col)
                cell = QTableWidgetItem(v or ("-" if differs else ""))
                taken = self.over[gi].get(col) == k
                if differs:
                    if k == self.keep[gi] and col not in self.over[gi]:
                        cell.setBackground(QBrush(QColor(62, 207, 142, 60)))
                    elif taken:
                        cell.setBackground(QBrush(QColor(62, 166, 255, 90)))
                    else:
                        cell.setBackground(QBrush(QColor(245, 185, 66, 45)))
                    cell.setToolTip("Click to use this value in the kept record")
                if not v:
                    cell.setForeground(QBrush(QColor(c["sub"])))
                self.table.setItem(r, k + 1, cell)
            res = QTableWidgetItem(self.result_value(g, gi, col))
            f = QFont(); f.setBold(True); res.setFont(f)
            self.table.setItem(r, n + 1, res)
        self.table.resizeRowsToContents()
        self.prev_b.setEnabled(gi > 0)
        self.next_b.setEnabled(True)
        self.apply_b.setText(f"Apply {done} decision{'s' if done != 1 else ''}")
        self.apply_b.setEnabled(done > 0)

    def cell_clicked(self, row, column):
        gi = self.pos
        g = self.groups[gi]
        cols = self.cols(g)
        if row == 0 or column == 0 or column > len(g.entries) or row - 1 >= len(cols):
            return
        col, k = cols[row - 1], column - 1
        if col not in g.differing_columns(cols):
            return
        if k == self.keep[gi]:
            self.over[gi].pop(col, None)
        else:
            self.over[gi][col] = k
        self.decided[gi] = True
        self.render()

    def apply(self) -> int:
        """Mutate the document. Returns number of groups resolved."""
        n = 0
        for gi, g in enumerate(self.groups):
            if self.decided[gi]:
                core.resolve_group(self.doc, g, self.keep[gi], self.over[gi])
                n += 1
        return n


# ======================================================================
class ApplyQrzDialog(QDialog):
    def __init__(self, changes: int, fills: int, suggests: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Apply QRZ updates")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Choose what to copy from QRZ.com into the profile:"))
        self.cb_change = QCheckBox(f"Replace differing values  ({changes})"); self.cb_change.setChecked(True)
        self.cb_fill = QCheckBox(f"Fill blank fields  ({fills})"); self.cb_fill.setChecked(True)
        self.cb_sug = QCheckBox(f"Set Preferred Name from QRZ nickname where blank  ({suggests})")
        for cb in (self.cb_change, self.cb_fill, self.cb_sug):
            lay.addWidget(cb)
        note = QLabel("Remarks, Member ID and QSL Info are never changed. You can undo with Ctrl+Z.")
        note.setObjectName("sub"); note.setWordWrap(True); lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        ok = bb.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole); ok.setObjectName("primary")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject); lay.addWidget(bb)

    def kinds(self):
        return {k for k, cb in (("change", self.cb_change), ("fill", self.cb_fill), ("suggest", self.cb_sug)) if cb.isChecked()}


class NicknameDialog(QDialog):
    """Preview of Remarks text that should move into the Preferred Name column."""

    def __init__(self, cands, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Move Preferred Names out of Remarks")
        self.resize(760, 520)
        self.cands = cands
        lay = QVBoxLayout(self)
        lay = lay
        msg = QLabel("These entries have text in Remarks that looks like a preferred name. Ticked rows will have it "
                     "moved to the Preferred Name column and removed from Remarks (the member ID is kept). "
                     "Rows with more than one word are left unticked - check them before moving.")
        msg.setWordWrap(True); msg.setObjectName("sub"); lay.addWidget(msg)
        self.tbl = QTableWidget(len(cands), 5)
        self.tbl.setHorizontalHeaderLabels(["MOVE", "CALL", "NAME", "REMARKS TEXT", "RESULT"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tbl.setShowGrid(False)
        h = self.tbl.horizontalHeader(); h.setStretchLastSection(True)
        for n, c in enumerate(cands):
            it = QTableWidgetItem(); it.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            it.setCheckState(Qt.CheckState.Checked if c.confident else Qt.CheckState.Unchecked)
            self.tbl.setItem(n, 0, it)
            self.tbl.setItem(n, 1, QTableWidgetItem(c.entry.call))
            self.tbl.setItem(n, 2, QTableWidgetItem(c.entry.get("Name")))
            self.tbl.setItem(n, 3, QTableWidgetItem(c.remark))
            self.tbl.setItem(n, 4, QTableWidgetItem("Preferred Name = " + c.remark if c.action == "move"
                                                    else "Remove duplicate from Remarks"))
        self.tbl.setColumnWidth(0, 60); self.tbl.setColumnWidth(1, 90); self.tbl.setColumnWidth(2, 200)
        self.tbl.setColumnWidth(3, 160)
        lay.addWidget(self.tbl, 1)
        row = QHBoxLayout()
        a = QPushButton("Tick all"); a.clicked.connect(lambda: self.set_all(True))
        b = QPushButton("Untick all"); b.clicked.connect(lambda: self.set_all(False))
        row.addWidget(a); row.addWidget(b); row.addStretch(); lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        ok = bb.addButton("Move selected", QDialogButtonBox.ButtonRole.AcceptRole); ok.setObjectName("primary")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject); lay.addWidget(bb)

    def set_all(self, on: bool):
        for n in range(self.tbl.rowCount()):
            self.tbl.item(n, 0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def selected(self):
        return [c for n, c in enumerate(self.cands) if self.tbl.item(n, 0).checkState() == Qt.CheckState.Checked]


class MemberIdImportDialog(QDialog):
    """Map two CSV columns (call sign, member id), preview the matches, import the ticked ones."""

    def __init__(self, doc, settings: QSettings, start_dir: str = "", parent=None):
        super().__init__(parent)
        self.doc, self.settings = doc, settings
        self.header: List[str] = []
        self.rows: List[List[str]] = []
        self.plan = None
        self.path = ""
        self.setWindowTitle("Import Member IDs from CSV")
        self.resize(900, 640)
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.btn_file = QPushButton("Choose CSV file...")
        self.btn_file.clicked.connect(self.pick_file)
        self.lbl_file = QLabel("No file chosen"); self.lbl_file.setObjectName("sub")
        top.addWidget(self.btn_file); top.addWidget(self.lbl_file, 1); lay.addLayout(top)

        form = QFormLayout()
        self.cb_call = QComboBox(); self.cb_id = QComboBox(); self.cb_alt = QComboBox()
        for cb in (self.cb_call, self.cb_id, self.cb_alt):
            cb.setMinimumWidth(260)
        form.addRow("Call sign column", self.cb_call)
        form.addRow("Member ID column", self.cb_id)
        form.addRow("Also-known-as column (optional)", self.cb_alt)
        lay.addLayout(form)
        self.ck_digits = QCheckBox("Take the number out of values like \"ABC123\" (NetLogger Member IDs are digits only)")
        self.ck_replace = QCheckBox("Also replace Member IDs that already exist but differ from the file")
        lay.addWidget(self.ck_digits); lay.addWidget(self.ck_replace)
        self.ck_all = QCheckBox("Show entries that need no change or are not in the file")
        lay.addWidget(self.ck_all)

        self.lbl_sum = QLabel(""); self.lbl_sum.setWordWrap(True); self.lbl_sum.setObjectName("sub"); lay.addWidget(self.lbl_sum)
        self.tbl = QTableWidget(0, 6)
        self.tbl.setHorizontalHeaderLabels(["IMPORT", "CALL", "NAME", "CURRENT ID", "NEW ID", "STATUS"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tbl.setShowGrid(False)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        for n, w in enumerate((70, 100, 230, 100, 100)):
            self.tbl.setColumnWidth(n, w)
        self.tbl.itemChanged.connect(self.on_item_changed)
        lay.addWidget(self.tbl, 1)

        row = QHBoxLayout()
        a = QPushButton("Tick all"); a.clicked.connect(lambda: self.tick_all(True))
        b = QPushButton("Untick all"); b.clicked.connect(lambda: self.tick_all(False))
        row.addWidget(a); row.addWidget(b); row.addStretch(); lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.ok = bb.addButton("Import ticked", QDialogButtonBox.ButtonRole.AcceptRole); self.ok.setObjectName("primary")
        self.ok.setEnabled(False)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject); lay.addWidget(bb)

        for w in (self.cb_call, self.cb_id, self.cb_alt):
            w.currentIndexChanged.connect(self.rebuild)
        for w in (self.ck_digits, self.ck_replace, self.ck_all):
            w.toggled.connect(self.rebuild)
        self._items = []
        self._busy = False
        self.start_dir = start_dir

    # -- loading ------------------------------------------------------
    def pick_file(self):
        self.pick_and_load()

    def pick_and_load(self) -> bool:
        p, _ = QFileDialog.getOpenFileName(self, "Choose a CSV file", self.start_dir, "CSV files (*.csv *.txt);;All files (*)")
        if p:
            self.load(p)
        return bool(p)

    def load(self, path: str):
        try:
            self.header, self.rows = memberid.read_csv(path)
        except Exception as exc:
            QMessageBox.warning(self, "Import Member IDs", f"Could not read the file:\n{exc}")
            return
        self.path = path
        self.lbl_file.setText(f"{path}   ({len(self.rows)} rows)")
        self._busy = True
        for cb in (self.cb_call, self.cb_id, self.cb_alt):
            cb.clear(); cb.addItem("(none)" if cb is self.cb_alt else "(choose)", -1)
            for i, h in enumerate(self.header):
                cb.addItem(h or f"(column {i + 1})", i)
        call, mid = memberid.guess_columns(self.header, self.rows)
        alt = memberid.guess_alt_column(self.header, exclude=(call, mid))
        key = "memberid/map/" + "|".join(self.header)
        saved = self.settings.value(key, "")
        if saved:
            try:
                parts = [int(x) for x in str(saved).split(",")]
                sc, sm = parts[0], parts[1]
                sa = parts[2] if len(parts) > 2 else -1
                if 0 <= sc < len(self.header) and 0 <= sm < len(self.header) and sa < len(self.header):
                    call, mid, alt = sc, sm, sa
            except ValueError:
                pass
        self.cb_call.setCurrentIndex(call + 1)
        self.cb_id.setCurrentIndex(mid + 1)
        self.cb_alt.setCurrentIndex(alt + 1)
        self._busy = False
        self.rebuild()

    def columns(self):
        def v(cb):
            return cb.currentData() if cb.currentData() is not None else -1
        return v(self.cb_call), v(self.cb_id)

    def alt_column(self) -> int:
        d = self.cb_alt.currentData()
        return d if d is not None else -1

    # -- preview ------------------------------------------------------
    def rebuild(self, *_):
        if self._busy or not self.rows:
            return
        c, m = self.columns()
        self._busy = True
        self.tbl.setRowCount(0)
        self._items = []
        self.ok.setEnabled(False)
        if c < 0 or m < 0 or c == m:
            self.lbl_sum.setText("Choose the call sign column and the Member ID column.")
            self._busy = False
            return
        alt = self.alt_column()
        if alt in (c, m):
            alt = -1
        self.plan = memberid.plan_import(self.doc, self.rows, c, m, self.ck_digits.isChecked(), alt)
        pl = self.plan
        show_all = self.ck_all.isChecked()
        replace = self.ck_replace.isChecked()
        items = [i for i in pl.items if i.actionable or show_all]
        self.tbl.setRowCount(len(items))
        for n, it in enumerate(items):
            chk = QTableWidgetItem(); chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            if it.actionable:
                on = it.status == memberid.FILL or (it.status == memberid.DIFF and replace)
                chk.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            else:
                chk.setFlags(Qt.ItemFlag.NoItemFlags)
            self.tbl.setItem(n, 0, chk)
            self.tbl.setItem(n, 1, QTableWidgetItem(it.entry.call))
            self.tbl.setItem(n, 2, QTableWidgetItem(it.entry.get("Name")))
            self.tbl.setItem(n, 3, QTableWidgetItem(it.current or "-"))
            self.tbl.setItem(n, 4, QTableWidgetItem(it.new_id or "-"))
            st = it.status + (f"  (via {it.via})" if it.via else "") + ("  - tick one" if it.status == memberid.CONFLICT else "")
            self.tbl.setItem(n, 5, QTableWidgetItem(st))
        self._items = items
        bits = [f"{pl.csv_rows} rows in file", f"{pl.count(memberid.FILL)} to fill", f"{pl.count(memberid.DIFF)} differ",
                f"{len({i.entry.uid for i in pl.items if i.status == memberid.CONFLICT})} conflicts",
                f"{pl.count(memberid.SAME)} already correct", f"{pl.count(memberid.NOT_IN_CSV)} entries not in the file",
                f"{pl.csv_calls_not_in_profile} file call signs not in the profile"]
        if pl.invalid_values:
            bits.append(f"{len(pl.invalid_values)} non-numeric values skipped")
        self.lbl_sum.setText("  |  ".join(bits))
        self._busy = False
        self.update_ok()

    def on_item_changed(self, item):
        if self._busy or item.column() != 0:
            return
        row = item.row()
        it = self._items[row]
        if it.status == memberid.CONFLICT and item.checkState() == Qt.CheckState.Checked:
            self._busy = True                 # one choice per call sign
            for r, other in enumerate(self._items):
                if r != row and other.entry.uid == it.entry.uid and other.status == memberid.CONFLICT:
                    self.tbl.item(r, 0).setCheckState(Qt.CheckState.Unchecked)
            self._busy = False
        self.update_ok()

    def tick_all(self, on: bool):
        self._busy = True
        seen = set()
        for r, it in enumerate(self._items):
            if not it.actionable:
                continue
            if it.status == memberid.CONFLICT:
                if not on or it.entry.uid in seen:
                    self.tbl.item(r, 0).setCheckState(Qt.CheckState.Unchecked)
                    continue
                seen.add(it.entry.uid)           # first candidate only
            self.tbl.item(r, 0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._busy = False
        self.update_ok()

    def update_ok(self):
        n = len(self.selected())
        self.ok.setEnabled(n > 0)
        self.ok.setText(f"Import {n} ticked" if n else "Import ticked")

    def selected(self):
        out = []
        for r, it in enumerate(self._items):
            w = self.tbl.item(r, 0)
            if it.actionable and w is not None and w.checkState() == Qt.CheckState.Checked:
                out.append(it)
        return out

    def accept(self):
        c, m = self.columns()
        if c >= 0 and m >= 0 and self.header:
            self.settings.setValue("memberid/map/" + "|".join(self.header), f"{c},{m},{self.alt_column()}")
        super().accept()


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        lay = QVBoxLayout(self)
        pic = QLabel(); pic.setPixmap(logo_pixmap(220)); pic.setAlignment(Qt.AlignmentFlag.AlignCenter); lay.addWidget(pic)
        t = QLabel(APP_NAME); t.setObjectName("h1"); t.setAlignment(Qt.AlignmentFlag.AlignCenter); lay.addWidget(t)
        v = QLabel(f"Version {APP_VERSION}"); v.setAlignment(Qt.AlignmentFlag.AlignCenter); lay.addWidget(v)
        l = QLabel("An editor for NetLogger club profile (.prf) files: download and upload by HTTP/FTP, find and "
                   "resolve duplicate call signs, and check every entry against QRZ.com.\n\n"
                   "Not affiliated with NetLogger or QRZ.com.")
        l.setWordWrap(True); l.setObjectName("sub"); lay.addWidget(l)
        a = QLabel(f"Author: {AUTHOR}, {AUTHOR_CALLSIGN}<br><a href=\"mailto:{AUTHOR_EMAIL}\">{AUTHOR_EMAIL}</a><br>{COPYRIGHT}<br><a href=\"{PROJECT_URL}\">{PROJECT_URL}</a>")
        a.setObjectName("about_author"); a.setTextFormat(Qt.TextFormat.RichText); a.setOpenExternalLinks(True)
        a.setAlignment(Qt.AlignmentFlag.AlignCenter); a.setWordWrap(True); lay.addWidget(a)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close); bb.rejected.connect(self.reject); bb.accepted.connect(self.accept)
        bb.button(QDialogButtonBox.StandardButton.Close).clicked.connect(self.accept); lay.addWidget(bb)

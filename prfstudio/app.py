"""Martek PRF Studio v1.5.2 - main window."""
from __future__ import annotations

import csv
import os
import sys
import webbrowser
from typing import Dict, List, Optional
from urllib.parse import urlparse

from PySide6.QtCore import QSettings, QStandardPaths, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QProgressBar, QPushButton, QSplitter, QTableView, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from . import core, netio, qrz, secrets_store
from .dialogs import (approve_host_key, AboutDialog, ApplyQrzDialog, DuplicateDialog, MemberIdImportDialog, NicknameDialog,
                      SettingsDialog)
from .models import FILTERS, QRZ_COL, EntryModel, FilterProxy
from .theme import app_icon, palette, stylesheet
from .version import APP_NAME, APP_VERSION, ORG_NAME

COL_WIDTHS = {"Callsign": 100, "Member ID": 90, "Name": 190, "Preferred Name": 130, "Remarks": 170, "City": 130,
              "State": 60, "County": 100, "Grid": 70, "QSL Info": 90, "Zip": 70, "Street": 150, "DXCC": 60,
              "Country": 100, "Status": 80, QRZ_COL: 130}


# ----------------------------------------------------------------------
# background helpers
# ----------------------------------------------------------------------
class Task(QThread):
    done = Signal(object, object)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(), None)
        except Exception as exc:  # reported to the UI thread
            self.done.emit(None, exc)


class QrzWorker(QThread):
    progress = Signal(int, int, str)
    result = Signal(str, object, object)      # key, QrzResult, raw dict | None
    finished_all = Signal(str)                # error text or ""

    def __init__(self, client: qrz.QrzClient, entries: List[core.Entry], fields: List[str], parent=None):
        super().__init__(parent)
        self.client, self.entries, self.fields = client, entries, fields
        self.cancel = False

    def run(self):
        total = len(self.entries)
        try:
            for n, e in enumerate(self.entries, 1):
                if self.cancel:
                    break
                key = core.norm_call(e.call)
                self.progress.emit(n, total, key)
                try:
                    raw = self.client.lookup(key)
                    self.result.emit(key, qrz.compare(e, raw, self.fields), raw)
                except qrz.QrzAuthError:
                    raise
                except qrz.QrzError as exc:
                    self.result.emit(key, qrz.QrzResult(key, qrz.ERROR, message=str(exc)), None)
        except qrz.QrzError as exc:
            self.finished_all.emit(str(exc))
            return
        self.finished_all.emit("")


# ----------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, path: Optional[str] = None):
        super().__init__()
        self.settings = QSettings(ORG_NAME, APP_NAME)
        self.dark = self.settings.value("ui/dark", "true") in (True, "true")
        self.undo: List[core.Document] = []
        self.redo: List[core.Document] = []
        self.dirty = False
        self.qrz_raw: Dict[str, Optional[dict]] = {}
        self.worker: Optional[QrzWorker] = None
        self.tasks: List[QThread] = []
        self.source_note = ""
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.resize(1480, 880)

        doc = core.Document(preamble=["[General]", 'ProfileVersion="2"', "ProfileURL=", "[Callsigns]"], eol="\r\n")
        self.build_ui(doc)
        self.apply_theme()
        self.restore_geometry()
        if path:
            self.open_path(path)
        else:
            self.refresh_all()

    # ------------------------------------------------------------------ UI
    def build_ui(self, doc: core.Document):
        root = QWidget(); root.setObjectName("root"); self.setCentralWidget(root)
        outer = QVBoxLayout(root); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)

        # top bar
        top = QFrame(); top.setObjectName("topbar")
        tl = QHBoxLayout(top); tl.setContentsMargins(16, 10, 16, 10); tl.setSpacing(8)
        brand = QLabel(f"{APP_NAME}"); brand.setObjectName("brand"); tl.addWidget(brand)
        ver = QLabel(f"v{APP_VERSION}"); ver.setObjectName("sub"); tl.addWidget(ver)
        tl.addSpacing(14)
        self.btn_open = self.mk_btn("Open", self.open_dialog, tl)
        self.btn_save = self.mk_btn("Save", self.save, tl, primary=True)
        tl.addSpacing(10)
        self.btn_dl = self.mk_btn("Download", self.download, tl)
        self.btn_ul = self.mk_btn("Upload", self.upload, tl)
        tl.addSpacing(10)
        self.btn_dup = self.mk_btn("Find duplicates", self.find_duplicates, tl)
        self.btn_qrz = self.mk_btn("QRZ check", self.qrz_menu, tl)
        tl.addStretch()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search call, name, city, member id...  (Ctrl+F)")
        self.search.setClearButtonEnabled(True); self.search.setMinimumWidth(320)
        tl.addWidget(self.search)
        self.mk_btn("Settings", self.open_settings, tl)
        more = QPushButton("..."); more.setFixedWidth(40); more.clicked.connect(lambda: self.more_menu(more)); tl.addWidget(more)
        outer.addWidget(top)

        # body
        split = QSplitter(Qt.Orientation.Horizontal); split.setChildrenCollapsible(False)
        outer.addWidget(split, 1)

        # sidebar
        side = QFrame(); side.setObjectName("sidebar"); side.setFixedWidth(240)
        sl = QVBoxLayout(side); sl.setContentsMargins(12, 14, 12, 12); sl.setSpacing(2)
        h = QLabel("VIEW"); h.setObjectName("h2"); sl.addWidget(h)
        self.nav_group = QButtonGroup(self); self.nav_group.setExclusive(True)
        self.nav: Dict[str, QPushButton] = {}
        names = {"all": "All entries", "modified": "Edited / new", "duplicates": "Duplicate calls",
                 "problems": "Needs attention", "qrz_diff": "QRZ differences", "qrz_bad": "QRZ not found/expired"}
        for k in FILTERS:
            b = QPushButton(names[k]); b.setObjectName("nav"); b.setCheckable(True)
            b.clicked.connect(lambda _=False, key=k: self.proxy.set_mode(key))
            self.nav_group.addButton(b); sl.addWidget(b); self.nav[k] = b
        self.nav["all"].setChecked(True)
        self.names = names
        sl.addSpacing(16)
        h = QLabel("PROFILE"); h.setObjectName("h2"); sl.addWidget(h)
        self.lbl_profile = QLabel(); self.lbl_profile.setObjectName("sub"); self.lbl_profile.setWordWrap(True)
        self.lbl_profile.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sl.addWidget(self.lbl_profile)
        sl.addStretch()
        split.addWidget(side)

        # table
        self.model = EntryModel(doc, self.dark)
        self.model.on_edit = self.snapshot
        self.model.on_changed = self.after_change
        self.proxy = FilterProxy(); self.proxy.setSourceModel(self.model)
        self.table = QTableView(); self.table.setModel(self.proxy)
        self.table.setAlternatingRowColors(True); self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
                                   | QAbstractItemView.EditTrigger.AnyKeyPressed)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setSectionsMovable(True)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.verticalHeader().setMinimumWidth(40)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.row_menu)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self.update_inspector())
        self.table.setShowGrid(False)
        self.table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        split.addWidget(self.table)
        self.search.textChanged.connect(self.proxy.set_text)

        # inspector
        self.insp = QFrame(); self.insp.setObjectName("inspector"); self.insp.setFixedWidth(380)
        il = QVBoxLayout(self.insp); il.setContentsMargins(18, 16, 18, 16); il.setSpacing(8)
        self.i_call = QLabel("Select an entry"); self.i_call.setObjectName("h1"); il.addWidget(self.i_call)
        self.i_name = QLabel(""); self.i_name.setObjectName("sub"); self.i_name.setWordWrap(True); il.addWidget(self.i_name)
        self.i_chip = QLabel(""); self.i_chip.setObjectName("chip"); self.i_chip.setAlignment(Qt.AlignmentFlag.AlignLeft); il.addWidget(self.i_chip)
        self.i_msg = QLabel(""); self.i_msg.setWordWrap(True); self.i_msg.setObjectName("sub"); il.addWidget(self.i_msg)
        h = QLabel("QRZ.COM COMPARISON"); h.setObjectName("h2"); il.addSpacing(8); il.addWidget(h)
        self.i_tbl = QTableWidget(0, 3)
        self.i_tbl.setHorizontalHeaderLabels(["FIELD", "PROFILE", "QRZ"])
        self.i_tbl.verticalHeader().setVisible(False)
        self.i_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.i_tbl.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.i_tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.i_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.i_tbl.setShowGrid(False)
        self._insp = None
        self.i_tbl.cellDoubleClicked.connect(self.insp_double)
        il.addWidget(self.i_tbl, 1)
        row = QHBoxLayout()
        self.i_apply = QPushButton("Apply to profile"); self.i_apply.setObjectName("primary"); self.i_apply.clicked.connect(self.apply_selected_diffs)
        self.i_lookup = QPushButton("Check this call"); self.i_lookup.clicked.connect(self.check_selected)
        row.addWidget(self.i_apply); row.addWidget(self.i_lookup); il.addLayout(row)
        self.i_web = QPushButton("Open on QRZ.com"); self.i_web.setObjectName("ghost"); self.i_web.clicked.connect(self.open_qrz_page); il.addWidget(self.i_web)
        h = QLabel("PROBLEMS"); h.setObjectName("h2"); il.addWidget(h)
        self.i_prob = QLabel("-"); self.i_prob.setWordWrap(True); self.i_prob.setObjectName("sub"); il.addWidget(self.i_prob)
        split.addWidget(self.insp)
        split.setStretchFactor(1, 1)
        split.setSizes([240, 860, 380])

        # status bar
        sb = self.statusBar(); sb.setSizeGripEnabled(False)
        self.lbl_status = QLabel(""); sb.addWidget(self.lbl_status)
        self.lbl_msg = QLabel(""); self.lbl_msg.setStyleSheet("font-weight:600;"); sb.addWidget(self.lbl_msg, 1)
        self._msg_timer = QTimer(self); self._msg_timer.setSingleShot(True); self._msg_timer.timeout.connect(lambda: self.lbl_msg.setText(""))
        self.bar = QProgressBar(); self.bar.setFixedWidth(240); self.bar.hide(); sb.addPermanentWidget(self.bar)
        self.btn_cancel = QPushButton("Cancel"); self.btn_cancel.hide(); self.btn_cancel.clicked.connect(self.cancel_qrz)
        sb.addPermanentWidget(self.btn_cancel)

        # shortcuts
        for seq, fn in (("Ctrl+O", self.open_dialog), ("Ctrl+S", self.save), ("Ctrl+Shift+S", self.save_as),
                        ("Ctrl+Z", self.do_undo), ("Ctrl+Y", self.do_redo), ("Ctrl+Shift+Z", self.do_redo),
                        ("Ctrl+F", lambda: (self.search.setFocus(), self.search.selectAll())),
                        ("Ctrl+N", self.new_entry), ("Ctrl+I", self.import_member_ids), ("Ctrl+D", self.find_duplicates), ("F1", self.open_guide), ("Delete", self.delete_selected)):
            QShortcut(QKeySequence(seq), self, activated=fn)

    def open_guide(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from .theme import asset_path
        p = asset_path("User_Guide.pdf")
        if not p or not QDesktopServices.openUrl(QUrl.fromLocalFile(p)):
            QMessageBox.information(self, APP_NAME, "The user guide could not be opened. It is installed as User_Guide.pdf in the program folder.")

    def mk_btn(self, text, fn, layout, primary=False):
        b = QPushButton(text)
        if primary:
            b.setObjectName("primary")
        b.clicked.connect(fn)
        layout.addWidget(b)
        return b

    def apply_theme(self):
        QApplication.instance().setStyleSheet(stylesheet(self.dark))
        self.model.dark = self.dark
        self.model.refresh_meta()
        self.update_inspector()

    def restore_geometry(self):
        g = self.settings.value("ui/geometry")
        if g:
            self.restoreGeometry(g)

    # ---------------------------------------------------------- state
    @property
    def doc(self) -> core.Document:
        return self.model.doc

    def snapshot(self):
        self.undo.append(self.doc.clone())
        del self.undo[:-60]
        self.redo.clear()

    def after_change(self):
        self.dirty = True
        self.refresh_all(light=True)

    def set_doc(self, doc: core.Document, dirty: bool = False, clear_history: bool = True):
        self.model.set_document(doc)
        hidden = self.hidden_cols()
        for col in range(self.model.columnCount()):
            name = self.model.cols[col]
            self.table.setColumnWidth(col, COL_WIDTHS.get(name, 110))
            self.table.setColumnHidden(col, name in hidden)
        if clear_history:
            self.undo.clear(); self.redo.clear()
            self.model.results.clear(); self.qrz_raw.clear()
        self.dirty = dirty
        self.refresh_all()

    def do_undo(self):
        if not self.undo:
            return
        self.redo.append(self.doc.clone())
        self.model.set_document(self.undo.pop())
        self.dirty = True
        self.refresh_all()

    def do_redo(self):
        if not self.redo:
            return
        self.undo.append(self.doc.clone())
        self.model.set_document(self.redo.pop())
        self.dirty = True
        self.refresh_all()

    def refresh_all(self, light: bool = False):
        m = self.model
        n_mod = sum(1 for e in m._ents if e.raw is None)
        n_dup = sum(1 for e in m._ents if core.norm_call(e.call) in m.dup_calls)
        n_prob = len(m.problems)
        rs = m.results.values()
        n_diff = sum(1 for r in rs if r.status in (qrz.MISMATCH, qrz.CAN_FILL, qrz.RENAMED))
        n_bad = sum(1 for r in rs if r.status in (qrz.NOT_FOUND, qrz.EXPIRED, qrz.ERROR))
        counts = {"all": len(m._ents), "modified": n_mod, "duplicates": n_dup, "problems": n_prob,
                  "qrz_diff": n_diff, "qrz_bad": n_bad}
        for k, b in self.nav.items():
            b.setText(f"{self.names[k]}   ({counts[k]})")
        self.proxy.invalidate()
        name = os.path.basename(self.doc.path) if self.doc.path else "Untitled"
        self.setWindowTitle(f"{'* ' if self.dirty else ''}{name} - {APP_NAME}")
        url = self.doc.profile_url
        self.lbl_profile.setText(f"{name}\n{len(m._ents)} entries\n{url or 'no ProfileURL set'}")
        dup_note = f"  |  {n_dup} duplicate rows" if n_dup else ""
        self.lbl_status.setText(f"{len(m._ents)} entries{dup_note}{'  |  unsaved changes' if self.dirty else ''}   {self.source_note}    ")
        self.btn_save.setEnabled(True)
        self.update_inspector()

    def say(self, text: str, ms: int = 6000):
        self.lbl_msg.setText(text)
        self._msg_timer.start(ms) if ms else self._msg_timer.stop()

    # ------------------------------------------------------------ files
    def confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, "You have unsaved changes. Discard them?",
                                 QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        return r == QMessageBox.StandardButton.Discard

    def open_dialog(self):
        if not self.confirm_discard():
            return
        start = self.settings.value("files/last_dir", "")
        p, _ = QFileDialog.getOpenFileName(self, "Open profile", start, "NetLogger profiles (*.prf);;All files (*)")
        if p:
            self.open_path(p, confirmed=True)

    def open_path(self, path: str, confirmed: bool = False):
        if not confirmed and not self.confirm_discard():
            return
        try:
            doc = core.load(path)
        except Exception as exc:
            QMessageBox.warning(self, APP_NAME, f"Could not open file:\n{exc}")
            return
        self.settings.setValue("files/last_dir", os.path.dirname(path))
        self.source_note = ""
        self.set_doc(doc)
        self.say(f"Opened {os.path.basename(path)}")

    def save(self):
        if not self.doc.path:
            return self.save_as()
        self.write_to(self.doc.path)

    def save_as(self):
        start = self.settings.value("files/last_dir", "")
        suggested = os.path.basename(self.doc.path) if self.doc.path else (self.suggested_name() or "CLUB.prf")
        p, _ = QFileDialog.getSaveFileName(self, "Save profile as", os.path.join(start, suggested),
                                           "NetLogger profiles (*.prf);;All files (*)")
        if p:
            if not p.lower().endswith(".prf") and "." not in os.path.basename(p):
                p += ".prf"
            self.write_to(p)

    def suggested_name(self) -> str:
        u = self.doc.profile_url or self.settings.value("download/url", "")
        return os.path.basename(urlparse(u).path) if u else ""

    def write_to(self, path: str):
        try:
            if self.settings.value("files/backups", "true") in (True, "true") and os.path.exists(path):
                netio.backup_file(path)
            core.save(self.doc, path)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"Could not save:\n{exc}")
            return
        self.settings.setValue("files/last_dir", os.path.dirname(path))
        self.dirty = False
        self.refresh_all()
        self.say(f"Saved {path}")

    def backup_dir(self) -> str:
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation) or os.path.expanduser("~")
        return os.path.join(base, "PRF Backups")

    # ------------------------------------------------------ net tasks
    def run_task(self, fn, on_done, busy_text: str):
        self.say(busy_text, 0)
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        t = Task(fn, self)
        self.tasks.append(t)

        def finished(res, err):
            QApplication.restoreOverrideCursor()
            self.lbl_msg.setText("")
            if t in self.tasks:
                self.tasks.remove(t)
            on_done(res, err)
        t.done.connect(finished)
        t.start()

    def download(self):
        url = self.settings.value("download/url", "") or self.doc.profile_url
        if not url:
            QMessageBox.information(self, APP_NAME, "Enter the profile URL in Settings first.")
            return self.open_settings()
        if not self.confirm_discard():
            return
        self.start_download(url)

    def start_download(self, url):
        user = self.settings.value("download/user", ""); pw = secrets_store.get("download-password")
        key = self.settings.value("download/keyfile", "")
        self.run_task(lambda: netio.download(url, user, pw, key_file=key), lambda r, e: self.downloaded(r, e, url), f"Downloading {url} ...")

    def downloaded(self, data, err, url):
        if isinstance(err, netio.HostKeyUnknown):
            if approve_host_key(self, err):
                self.start_download(url)
            return
        if err:
            QMessageBox.warning(self, "Download failed", str(err)); return
        try:
            doc = core.parse(data)
        except Exception as exc:
            QMessageBox.warning(self, "Download failed", f"The file was downloaded but is not a valid profile:\n{exc}"); return
        try:
            netio.write_backup_bytes(os.path.basename(urlparse(url).path) or "profile.prf", data, self.backup_dir())
        except OSError:
            pass
        self.source_note = f"downloaded from {url}"
        self.set_doc(doc)
        self.say(f"Downloaded {len(doc.entries)} entries. Use Save to keep a local copy.")
        QTimer.singleShot(0, lambda: self.move_nicknames(prompt=True))

    def upload_target(self) -> Optional[netio.Target]:
        s = self.settings
        fname = s.value("upload/file", "") or self.suggested_name() or (os.path.basename(self.doc.path) if self.doc.path else "")
        t = netio.target_from_settings(s, fname, secrets_store.get("upload-password"), secrets_store.get("upload-token"))
        if t.proto == "https":
            if not t.url:
                return None
        elif not t.host or not fname:
            return None
        return t

    def upload(self):
        t = self.upload_target()
        if not t:
            QMessageBox.information(self, APP_NAME, "Enter the upload server (or address) and file name in Settings first.")
            return self.open_settings()
        needs_pw = (t.auth == "basic") if t.proto == "https" else not t.key_file
        if needs_pw and not t.password:
            from PySide6.QtWidgets import QLineEdit as _LE
            pw, ok = QInputDialog.getText(self, "Password", f"Password for {t.user}@{t.host or t.url}:", _LE.EchoMode.Password)
            if not ok:
                return
            t.password = pw
            secrets_store.put("upload-password", pw, False)
        dups = core.find_duplicates(self.doc)
        if dups:
            r = QMessageBox.warning(self, "Duplicate call signs",
                                    f"{len(dups)} call sign(s) appear more than once. Upload anyway?",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return
        data = core.serialize(self.doc)
        url = self.settings.value("download/url", "") or self.doc.profile_url
        user = self.settings.value("download/user", ""); pw = secrets_store.get("download-password")

        def fetch_server():
            try:
                return netio.download(url, user, pw) if url else None
            except netio.NetError:
                return None
        self.run_task(fetch_server, lambda r, e: self.confirm_upload(r, t, data), "Comparing with the copy on the server ...")

    def confirm_upload(self, server_bytes, t: netio.FtpTarget, data: bytes):
        detail = ""
        head = f"Upload {len(self.doc.entries)} entries to\n{t.where}\nusing {netio.PROTOCOLS[t.proto]} ?"
        if t.proto == "ftp":
            head += "\n\nWARNING: plain FTP is not encrypted. Your password and the file can be read in transit."
        if server_bytes:
            try:
                d = core.diff_docs(core.parse(server_bytes), self.doc)
                def lst(label, xs):
                    return f"{label} ({len(xs)}): " + (", ".join(xs[:40]) + (" ..." if len(xs) > 40 else "")) if xs else ""
                detail = "\n".join(x for x in (lst("Added", d.added), lst("Removed", d.removed), lst("Changed", d.changed)) if x)
                head += f"\n\nCompared with the server copy: {len(d.added)} added, {len(d.removed)} removed, {len(d.changed)} changed."
                if not (d.added or d.removed or d.changed):
                    head += "\nNo differences - the server already has this data."
            except Exception:
                pass
        else:
            head += "\n\n(Could not fetch the current server copy to compare.)"
        box = QMessageBox(QMessageBox.Icon.Question, "Upload profile", head,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, self)
        if detail:
            box.setDetailedText(detail)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        if self.settings.value("files/backups", "true") in (True, "true"):
            try:
                if server_bytes:
                    netio.write_backup_bytes(f"server-{t.filename}", server_bytes, self.backup_dir())
            except OSError:
                pass
        self.start_upload(data, t)

    def start_upload(self, data, t):
        self.run_task(lambda: netio.upload(data, t), lambda r, e: self.uploaded(r, e, data, t), f"Uploading to {t.host or t.url} ...")

    def uploaded(self, msg, err, data=None, t=None):
        if isinstance(err, netio.HostKeyUnknown) and t is not None:
            if approve_host_key(self, err):
                self.start_upload(data, t)
            return
        if err:
            QMessageBox.warning(self, "Upload failed", str(err))
        else:
            self.say(msg, 10000)
            QMessageBox.information(self, "Upload complete", msg)

    # ---------------------------------------------------------- duplicates
    def find_duplicates(self):
        groups = core.find_duplicates(self.doc)
        if not groups:
            QMessageBox.information(self, "Duplicates", "No duplicate call signs found. Every call sign is unique.")
            return
        self.snapshot()
        removed = core.auto_collapse_identical(self.doc)
        groups = core.find_duplicates(self.doc)
        self.model.set_document(self.doc)
        msg = f"Removed {removed} exact duplicate record(s) automatically." if removed else ""
        if not groups:
            self.dirty = True; self.refresh_all()
            QMessageBox.information(self, "Duplicates", msg or "Done.")
            return
        dlg = DuplicateDialog(self.doc, groups, self.dark, self)
        if dlg.exec():
            n = dlg.apply()
            msg += f"  Resolved {n} conflicting call sign(s)."
        elif not removed:
            self.undo.pop()
            return
        self.model.set_document(self.doc)
        self.dirty = True
        self.refresh_all()
        left = len(core.find_duplicates(self.doc))
        self.say(msg.strip() + (f"  {left} still unresolved." if left else ""), 9000)

    # ------------------------------------------------------------ editing
    def selected_entries(self) -> List[core.Entry]:
        rows = {self.proxy.mapToSource(i).row() for i in self.table.selectionModel().selectedRows()}
        return [self.model.entry(r) for r in sorted(rows)]

    def new_entry(self):
        call, ok = QInputDialog.getText(self, "New entry", "Call sign:")
        call = core.norm_call(call) if ok else ""
        if not call:
            return
        ex = self.doc.find(call)
        if ex:
            self.select_entry(ex)
            self.say(f"{call} already exists - selected it instead.")
            return
        self.snapshot()
        e = self.doc.add_entry(call)
        e.set("Name", "")
        self.model.set_document(self.doc)
        self.dirty = True
        self.refresh_all()
        self.proxy.set_mode("all"); self.nav["all"].setChecked(True); self.search.clear()
        self.select_entry(e)

    def select_entry(self, e: core.Entry):
        r = self.model.row_of(e)
        if r < 0:
            return
        idx = self.proxy.mapFromSource(self.model.index(r, 0))
        if idx.isValid():
            self.table.selectRow(idx.row()); self.table.scrollTo(idx)

    def delete_selected(self):
        if self.table.state() == QAbstractItemView.State.EditingState or QApplication.focusWidget() is self.search:
            return
        ents = self.selected_entries()
        if not ents:
            return
        if len(ents) > 1 or True:
            r = QMessageBox.question(self, "Delete", f"Delete {len(ents)} entr{'y' if len(ents) == 1 else 'ies'}?")
            if r != QMessageBox.StandardButton.Yes:
                return
        self.snapshot()
        for e in ents:
            self.doc.remove(e)
        self.model.set_document(self.doc)
        self.dirty = True
        self.refresh_all()

    def row_menu(self, pos):
        ents = self.selected_entries()
        if not ents:
            return
        m = QMenu(self)
        m.addAction("Check on QRZ (selected)", self.check_selected)
        m.addAction("Open on QRZ.com", self.open_qrz_page)
        m.addSeparator()
        m.addAction("Copy call sign(s)", lambda: QApplication.clipboard().setText("\n".join(e.call for e in ents)))
        m.addAction("Delete", self.delete_selected)
        m.exec(self.table.viewport().mapToGlobal(pos))

    def more_menu(self, btn):
        m = QMenu(self)
        m.addAction("New entry...\tCtrl+N", self.new_entry)
        m.addAction("Save as...\tCtrl+Shift+S", self.save_as)
        m.addAction("Import Member IDs from CSV...\tCtrl+I", self.import_member_ids)
        m.addAction("Move Preferred Names out of Remarks...", self.move_nicknames)
        m.addAction("Sort by call sign", self.sort_calls)
        m.addAction("Export to CSV...", self.export_csv)
        m.addAction("Columns...", lambda: self.columns_menu(btn))
        m.addSeparator()
        m.addAction("Undo\tCtrl+Z", self.do_undo); m.addAction("Redo\tCtrl+Y", self.do_redo)
        m.addSeparator()
        m.addAction("User Guide (PDF)\tF1", self.open_guide)
        m.addAction("About", lambda: AboutDialog(self).exec())
        m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def import_member_ids(self, path: str = ""):
        dlg = MemberIdImportDialog(self.doc, self.settings, self.settings.value("files/last_dir", ""), self)
        if path:
            dlg.load(path)
        elif not dlg.pick_and_load():
            return
        if not dlg.exec():
            return
        chosen = dlg.selected()
        if not chosen:
            return
        self.snapshot()
        for it in chosen:
            it.entry.set("Member ID", it.new_id)
        self.dirty = True
        self.model.refresh_meta(); self.refresh_all()
        self.say(f"Imported {len(chosen)} Member ID(s).", 9000)

    def move_nicknames(self, prompt: bool = False):
        cands = core.find_remark_nicknames(self.doc)
        if not cands:
            if not prompt:
                QMessageBox.information(self, "Preferred Names", "No Preferred Names found in Remarks.")
            return
        if prompt:
            r = QMessageBox.question(self, "Preferred Names in Remarks",
                                     f"{len(cands)} entries have a Preferred Name typed into Remarks. "
                                     "Review and move them to the Preferred Name column?")
            if r != QMessageBox.StandardButton.Yes:
                return
        dlg = NicknameDialog(cands, self)
        if not dlg.exec():
            return
        chosen = dlg.selected()
        if not chosen:
            return
        self.snapshot()
        for c in chosen:
            core.move_remark_to_preferred(c.entry)
        self.dirty = True
        self.model.refresh_meta(); self.refresh_all()
        self.say(f"Moved {len(chosen)} Preferred Name(s) out of Remarks.", 9000)

    DEFAULT_HIDDEN = ["Street", "Zip", "DXCC", "Country", "Status", "QSL Info"]

    def hidden_cols(self):
        v = self.settings.value("ui/hidden_cols", None)
        if v is None:
            return set(self.DEFAULT_HIDDEN)
        return set(v.split(",")) if isinstance(v, str) and v else set(v or [])

    def columns_menu(self, btn):
        m = QMenu(self)
        hidden = self.hidden_cols()
        for name in self.model.cols:
            if name in ("Callsign", QRZ_COL):
                continue
            a = m.addAction(name); a.setCheckable(True); a.setChecked(name not in hidden)
            a.toggled.connect(lambda on, n=name: self.toggle_col(n, on))
        m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def toggle_col(self, name, show):
        h = self.hidden_cols()
        (h.discard if show else h.add)(name)
        self.settings.setValue("ui/hidden_cols", ",".join(sorted(h)))
        self.table.setColumnHidden(self.model.cols.index(name), not show)

    def sort_calls(self):
        self.snapshot(); self.doc.sort_by_call(); self.model.set_document(self.doc); self.dirty = True; self.refresh_all()

    def export_csv(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export CSV", self.settings.value("files/last_dir", ""), "CSV (*.csv)")
        if not p:
            return
        cols = [c for c in self.model.cols if c != QRZ_COL]
        with open(p, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh); w.writerow(cols)
            for e in self.doc.entries:
                w.writerow([e.get(c) for c in cols])
        self.say(f"Exported {len(self.doc.entries)} rows to {p}")

    # ----------------------------------------------------------- QRZ
    def qrz_client(self) -> Optional[qrz.QrzClient]:
        u = self.settings.value("qrz/user", ""); pw = secrets_store.get("qrz-password")
        if not u or not pw:
            QMessageBox.information(self, APP_NAME, "Enter your QRZ.com user name and password in Settings (QRZ.com tab).")
            self.open_settings(tab=2)
            u = self.settings.value("qrz/user", ""); pw = secrets_store.get("qrz-password")
            if not u or not pw:
                return None
        return qrz.QrzClient(u, pw, min_interval=int(self.settings.value("qrz/interval", 600)) / 1000.0)

    def qrz_fields(self) -> List[str]:
        v = self.settings.value("qrz/fields", ",".join(qrz.COMPARE_FIELDS))
        f = v.split(",") if isinstance(v, str) else list(v)
        return [x for x in f if x in qrz.ALL_COMPARE_FIELDS] or qrz.COMPARE_FIELDS

    def qrz_menu(self):
        m = QMenu(self)
        m.addAction("Check all entries", lambda: self.run_qrz(self.doc.entries))
        m.addAction("Check selected entries", self.check_selected)
        m.addAction("Check entries not yet checked", lambda: self.run_qrz(
            [e for e in self.doc.entries if core.norm_call(e.call) not in self.model.results]))
        m.addSeparator()
        m.addAction("Apply QRZ updates...", self.apply_all_dialog)
        m.exec(self.btn_qrz.mapToGlobal(self.btn_qrz.rect().bottomLeft()))

    def check_selected(self):
        ents = self.selected_entries()
        if ents:
            self.run_qrz(ents)

    def run_qrz(self, entries: List[core.Entry]):
        if self.worker:
            return
        if not entries:
            self.say("Nothing to check."); return
        client = self.qrz_client()
        if not client:
            return
        snap = [e.clone() for e in entries]
        w = QrzWorker(client, snap, self.qrz_fields(), self)
        w.progress.connect(self.qrz_progress); w.result.connect(self.qrz_result); w.finished_all.connect(self.qrz_done)
        self.worker = w
        self.bar.setRange(0, len(snap)); self.bar.setValue(0); self.bar.show(); self.btn_cancel.show()
        self.btn_qrz.setEnabled(False)
        w.start()

    def qrz_progress(self, n, total, call):
        self.bar.setValue(n); self.bar.setFormat(f"{call}   {n}/{total}")

    def qrz_result(self, key, res, raw):
        self.model.results[key] = res
        self.qrz_raw[key] = raw
        self.model.dataChanged.emit(self.model.index(0, len(self.model.cols) - 1),
                                    self.model.index(max(0, self.model.rowCount() - 1), len(self.model.cols) - 1))
        self.proxy.invalidate()

    def qrz_done(self, err):
        self.bar.hide(); self.btn_cancel.hide(); self.btn_qrz.setEnabled(True)
        if self.worker:
            self.worker.wait(); self.worker = None
        self.refresh_all()
        if err:
            QMessageBox.warning(self, "QRZ.com", err)
            return
        rs = self.model.results.values()
        ok = sum(1 for r in rs if r.status == qrz.OK)
        diff = sum(1 for r in rs if r.status in (qrz.MISMATCH, qrz.CAN_FILL, qrz.RENAMED))
        bad = sum(1 for r in rs if r.status in (qrz.NOT_FOUND, qrz.EXPIRED, qrz.ERROR))
        self.say(f"QRZ check finished: {ok} match, {diff} with differences, {bad} not found/expired/error.", 12000)
        if diff or bad:
            self.nav["qrz_diff" if diff else "qrz_bad"].click()

    def cancel_qrz(self):
        if self.worker:
            self.worker.cancel = True

    def apply_diffs(self, pairs, kinds):
        """pairs: list of (entry, [Diff])"""
        count = 0
        self.snapshot()
        for e, diffs in pairs:
            for d in diffs:
                if d.kind in kinds:
                    e.set(d.column, d.qrz); count += 1
            key = core.norm_call(e.call)
            raw = self.qrz_raw.get(key)
            if raw is not None:
                self.model.results[key] = qrz.compare(e, raw, self.qrz_fields())
        if not count:
            self.undo.pop(); return 0
        self.dirty = True
        self.model.refresh_meta(); self.refresh_all()
        return count

    def apply_all_dialog(self):
        ch = fl = sg = 0
        for e in self.doc.entries:
            r = self.model.results.get(core.norm_call(e.call))
            for d in (r.diffs if r else []):
                ch += d.kind == "change"; fl += d.kind == "fill"; sg += d.kind == "suggest"
        if not (ch or fl or sg):
            QMessageBox.information(self, "QRZ", "No QRZ differences to apply. Run a QRZ check first.")
            return
        dlg = ApplyQrzDialog(ch, fl, sg, self)
        if dlg.exec():
            kinds = dlg.kinds()
            pairs = [(e, self.model.results[core.norm_call(e.call)].diffs) for e in self.doc.entries
                     if core.norm_call(e.call) in self.model.results]
            n = self.apply_diffs(pairs, kinds)
            self.say(f"Applied {n} value(s) from QRZ.", 9000)

    def apply_selected_diffs(self):
        ents = self.selected_entries()
        pairs = []
        for e in ents:
            r = self.model.results.get(core.norm_call(e.call))
            if r:
                pairs.append((e, r.diffs))
        n = self.apply_diffs(pairs, {"change", "fill", "suggest"})
        self.say(f"Applied {n} value(s) from QRZ.")

    def apply_one(self, entry: core.Entry, diff: qrz.Diff):
        self.apply_diffs([(entry, [diff])], {diff.kind})

    def insp_double(self, row, _col):
        if self._insp and 0 <= row < len(self._insp[1].diffs):
            self.apply_one(self._insp[0], self._insp[1].diffs[row])

    def open_qrz_page(self):
        ents = self.selected_entries()
        if ents:
            webbrowser.open(f"https://www.qrz.com/db/{ents[0].call}")

    # ------------------------------------------------------- inspector
    def update_inspector(self):
        c = palette(self.dark)
        ents = self.selected_entries() if hasattr(self, "table") else []
        self.i_tbl.setRowCount(0)
        self._insp = None
        if not ents:
            self.i_call.setText("Select an entry"); self.i_name.setText("Click a row to compare it with QRZ.com")
            self.i_chip.hide(); self.i_msg.setText(""); self.i_prob.setText("-")
            for b in (self.i_apply, self.i_lookup, self.i_web):
                b.setEnabled(False)
            return
        e = ents[0]
        key = core.norm_call(e.call)
        r = self.model.results.get(key)
        self.i_call.setText(e.call if len(ents) == 1 else f"{len(ents)} entries")
        self.i_name.setText((e.get("Name") + (f'   "{e.get("Preferred Name")}"' if e.get("Preferred Name") else "")) if len(ents) == 1 else "")
        self.i_lookup.setEnabled(True); self.i_web.setEnabled(True)
        self.i_apply.setEnabled(bool(r and r.diffs))
        if r:
            colr = {qrz.OK: c["ok"], qrz.MISMATCH: c["warn"], qrz.CAN_FILL: c["info"], qrz.NOT_FOUND: c["bad"],
                    qrz.EXPIRED: c["bad"], qrz.RENAMED: c["warn"], qrz.ERROR: c["bad"]}.get(r.status, c["text"])
            self.i_chip.setText(r.status); self.i_chip.setStyleSheet(f"color:{colr}; border:1px solid {colr};"); self.i_chip.show()
            self.i_msg.setText(r.message)
            self.i_tbl.setRowCount(len(r.diffs))
            for n, d in enumerate(r.diffs):
                self.i_tbl.setItem(n, 0, QTableWidgetItem(d.column))
                self.i_tbl.setItem(n, 1, QTableWidgetItem(d.prf or "(blank)"))
                it = QTableWidgetItem(d.qrz)
                self.i_tbl.setItem(n, 2, it)
            if not r.diffs and r.status == qrz.OK:
                self.i_msg.setText("Profile matches QRZ.com for the compared fields.")
            self.i_tbl.resizeRowsToContents()
            self._insp = (e, r)
            if r.diffs:
                self.i_msg.setText((r.message + "  " if r.message else "") + "Double-click a row to apply just that value.")
        else:
            self.i_chip.hide(); self.i_msg.setText("Not checked yet. Use QRZ check or the button below.")
        probs = []
        if key in self.model.dup_calls:
            probs.append("Duplicate call sign")
        probs += self.model.problems.get(e.uid, [])
        self.i_prob.setText("\n".join(probs) or "None")

    # ---------------------------------------------------------- misc
    def open_settings(self, tab: int = 0):
        dlg = SettingsDialog(self.settings, self.doc.profile_url, self)
        dlg.tabs.setCurrentIndex(tab)
        if dlg.exec():
            self.dark = self.settings.value("ui/dark", "true") in (True, "true")
            self.apply_theme()

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        for u in ev.mimeData().urls():
            p = u.toLocalFile()
            if p:
                self.open_path(p); break

    def closeEvent(self, ev):
        if not self.confirm_discard():
            ev.ignore(); return
        if self.worker:
            self.worker.cancel = True; self.worker.wait(3000)
        self.settings.setValue("ui/geometry", self.saveGeometry())
        ev.accept()


def selftest(path: str) -> int:
    """`--selftest file.prf`: checks that a packaged build has everything it needs (no window is shown)."""
    import importlib
    from .theme import asset_path, logo_pixmap
    problems = []
    for mod in ("paramiko", "keyring", "ssl", "ftplib"):
        try:
            importlib.import_module(mod)
        except Exception as exc:
            problems.append(f"missing module {mod}: {exc}")
    try:
        from .tls import client_context
        if not client_context().cert_store_stats()["x509_ca"]:
            problems.append("no trusted root certificates")
    except Exception as exc:
        problems.append(f"TLS settings: {exc}")
    app = QApplication.instance() or QApplication([])
    if logo_pixmap().isNull():
        problems.append("logo missing")
    if not asset_path("User_Guide.pdf"):
        problems.append("User_Guide.pdf missing")
    try:
        doc = core.load(path)
        if core.serialize(doc) != open(path, "rb").read():
            problems.append("round trip differs")
        n = len(doc.entries)
    except Exception as exc:
        problems.append(f"profile: {exc}"); n = 0
    print("SELFTEST", APP_VERSION, "entries:", n, "FAIL: " + "; ".join(problems) if problems else "OK")
    return 1 if problems else 0


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if len(argv) > 2 and argv[1] == "--selftest":
        return selftest(argv[2])
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName(APP_NAME); app.setOrganizationName(ORG_NAME); app.setApplicationVersion(APP_VERSION)
    app.setWindowIcon(app_icon())
    win = MainWindow(argv[1] if len(argv) > 1 and os.path.exists(argv[1]) else None)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

import os, sys, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings, Qt
from prfstudio import app as A, core, qrz
from prfstudio.dialogs import DuplicateDialog, SettingsDialog, ApplyQrzDialog

HERE = os.path.dirname(__file__)
SAMPLE = os.path.join(HERE, "sample.prf")


@pytest.fixture(scope="module")
def qapp():
    QSettings("Martek", "Martek PRF Studio").clear()
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def win(qapp, tmp_path):
    p = tmp_path / "t.prf"; shutil.copy(SAMPLE, p)
    w = A.MainWindow(str(p)); w.show()
    return w


def col(w, name):
    return w.model.cols.index(name)


def test_edit_undo_save_roundtrip(win):
    m = win.model
    idx = m.index(10, col(win, "Preferred Name"))   # W0LMA
    assert m.entry(10).call == "W0LMA"
    assert m.setData(idx, "Lee")
    assert win.dirty and m.entry(10).get("Preferred Name") == "Lee"
    win.do_undo()
    assert win.model.entry(10).get("Preferred Name") == ""
    win.do_redo()
    assert win.model.entry(10).get("Preferred Name") == "Lee"
    win.save()
    again = core.load(win.doc.path)
    assert again.find("W0LMA").get("Preferred Name") == "Lee"
    assert not win.dirty


def test_member_id_virtual_column_edit(win):
    m = win.model
    assert m.setData(m.index(0, col(win, "Member ID")), "3999")
    assert m.entry(0).data["Remarks"] == "#3999# Alfie"


def test_filters_and_search(win):
    win.search.setText("hartsville")
    assert win.proxy.rowCount() == 2
    win.search.setText("")
    win.proxy.set_mode("modified"); assert win.proxy.rowCount() == 0
    win.proxy.set_mode("all"); assert win.proxy.rowCount() == 21


def test_duplicate_dialog_flow(win):
    d = win.doc
    a = d.find("W0ALF")
    b = a.clone(); b.set("City", "Bravotown"); b.set("Preferred Name", "Alfie B")
    c = a.clone(); c.raw = None
    d.items.extend([b, c]); win.model.set_document(d)
    assert "W0ALF" in win.model.dup_calls
    core.auto_collapse_identical(d)
    groups = core.find_duplicates(d)
    assert len(groups) == 1 and len(groups[0].entries) == 2
    dlg = DuplicateDialog(d, groups, True)
    dlg.show()
    # most-complete default should be the record that has Preferred Name
    assert dlg.keep[0] == 1
    dlg.cell_clicked(1 + dlg.cols(groups[0]).index("City") - 1 + 1 - 1 + 0 + 0 if False else 1, 1) if False else None
    cols = dlg.cols(groups[0])
    row = cols.index("City") + 1
    dlg.cell_clicked(row, 1)                           # pull record 1's City into the kept record
    assert dlg.over[0] == {"City": 0}
    dlg.go(1)
    assert dlg.decided[0]
    n = dlg.apply()
    assert n == 1
    k = d.find("W0ALF")
    assert k.get("City") == "Alpha Valley" and k.get("Preferred Name") == "Alfie B"
    assert core.find_duplicates(d) == []
    dlg.grab().save(os.path.join(HERE, "shot_dup.png"))


def test_apply_qrz_updates(win):
    e = win.doc.find("W0BRV")
    raw = {"call": "W0BRV", "fname": "Gavin", "name": "Testerman", "addr2": "Charlieville", "state": "TN", "county": "Southfield", "expdate": "2030/01/01"}
    win.qrz_raw["W0BRV"] = raw
    win.qrz_result("W0BRV", qrz.compare(e, raw, qrz.COMPARE_FIELDS), raw)
    assert win.model.results["W0BRV"].status == qrz.MISMATCH
    pairs = [(e, win.model.results["W0BRV"].diffs)]
    n = win.apply_diffs(pairs, {"change"})
    assert n == 2 and e.get("Name") == "Gavin Testerman" and e.get("County") == "Southfield"
    assert win.model.results["W0BRV"].status == qrz.OK
    win.do_undo()
    assert win.doc.find("W0BRV").get("Name") == "Gaven Testerman"


def test_new_and_delete_entry(win):
    d = win.doc
    win.snapshot(); e = d.add_entry("w1aw"); e.set("Name", "Hiram"); win.model.set_document(d)
    assert win.model.rowCount() == 22
    win.select_entry(e)
    assert win.selected_entries() == [e]


def test_light_theme_and_settings_dialog(win):
    s = QSettings("Martek", "Martek PRF Studio")
    dlg = SettingsDialog(s, "http://x/y.prf"); dlg.show()
    dlg.grab().save(os.path.join(HERE, "shot_settings.png"))
    win.dark = False; win.apply_theme(); win.select_entry(win.doc.find("W0CHR"))
    win.grab().save(os.path.join(HERE, "shot_light.png"))


def test_move_remark_nicknames(win):
    cands = core.find_remark_nicknames(win.doc)
    calls = {c.entry.call: c for c in cands}
    assert "W0ALF" in calls and calls["W0ALF"].remark == "Alfie" and calls["W0ALF"].confident
    assert "W0KLO" not in calls                      # placeholder remark ignored
    win.snapshot()
    core.move_remark_to_preferred(calls["W0ALF"].entry)
    e = win.doc.find("W0ALF")
    assert e.get("Preferred Name") == "Alfie" and e.remark == "" and e.member_id == "3101"
    assert e.data["Remarks"] == "#3101#"
    assert not any(c.entry.call == "W0ALF" for c in core.find_remark_nicknames(win.doc))
    # same text already in Preferred Name -> just clear
    k = win.doc.find("W0GLF"); k.set("Preferred Name", "Bud")
    assert [c.action for c in core.find_remark_nicknames(win.doc) if c.entry.call == "W0GLF"] == ["clear"]
    # a different Preferred Name is a conflict and is left alone
    k.set("Preferred Name", "Will")
    assert not any(c.entry.call == "W0GLF" for c in core.find_remark_nicknames(win.doc))
    from prfstudio.dialogs import NicknameDialog
    d = NicknameDialog(core.find_remark_nicknames(win.doc)); d.show()
    assert len(d.selected()) >= 1
    d.grab().save(os.path.join(HERE, "shot_nick.png"))


# ---------------------------------------------------------------- member id import
from prfstudio import memberid

ROSTER = os.path.join(HERE, "sample_roster.csv")


def test_memberid_read_and_guess():
    h, rows = memberid.read_csv(ROSTER)
    assert h[:3] == ["OCN", "Preferred Name", "Call Sign"]
    assert len(rows) == 15                                  # the quoted line break did not split a row
    assert memberid.guess_columns(h, rows) == (2, 0)
    assert memberid.clean_id("0123") == "0123" and memberid.clean_id("OCN123") is None
    assert memberid.clean_id("OCN123", True) == "123" and memberid.clean_id("12-34", True) is None
    assert memberid.clean_id(" #77# ") == "77"


def test_memberid_plan_statuses():
    d = core.load(SAMPLE)
    d.find("W0BRV").set("Member ID", "")                    # -> fill
    d.find("W0ALF").set("Member ID", "999")                 # -> differs
    d.add_entry("W0DLT")                                      # file has 3 ids -> conflict
    n = d.add_entry("W0FOX"); n.set("Member ID", "3106")      # one of two ids already set -> same
    h, rows = memberid.read_csv(ROSTER)
    plan = memberid.plan_import(d, rows, 2, 0)
    by = {}
    for i in plan.items:
        by.setdefault(i.entry.call, []).append(i)
    assert [i.status for i in by["W0BRV"]] == [memberid.FILL] and by["W0BRV"][0].new_id == "3102"
    assert [i.status for i in by["W0ALF"]] == [memberid.DIFF] and by["W0ALF"][0].current == "999"
    assert [i.status for i in by["W0CHR"]] == [memberid.SAME]
    assert sorted(i.new_id for i in by["W0DLT"]) == ["3203", "3204", "3205"]
    assert {i.status for i in by["W0DLT"]} == {memberid.CONFLICT}
    assert [i.status for i in by["W0FOX"]] == [memberid.SAME]
    assert [i.status for i in by["W0JUL"]] == [memberid.NOT_IN_CSV]
    assert plan.csv_calls_not_in_profile >= 2                 # NONHAM, RETFOR911 are not in the profile


def test_memberid_dialog_and_apply(win):
    from prfstudio.dialogs import MemberIdImportDialog
    win.doc.find("W0BRV").set("Member ID", "")
    win.doc.find("W0ALF").set("Member ID", "999")
    win.doc.add_entry("W0DLT")
    win.model.set_document(win.doc)
    s = QSettings("Martek", "Martek PRF Studio")
    dlg = MemberIdImportDialog(win.doc, s)
    dlg.load(ROSTER); dlg.show()
    assert (dlg.cb_call.currentData(), dlg.cb_id.currentData()) == (2, 0)
    sel = {i.entry.call: i.new_id for i in dlg.selected()}
    assert sel == {"W0BRV": "3102"}                          # fill only; differing + conflicts start unticked
    dlg.ck_replace.setChecked(True)
    assert {i.entry.call for i in dlg.selected()} == {"W0BRV", "W0ALF"}
    # conflict rows: ticking one unticks the others for that call
    rows = [r for r, it in enumerate(dlg._items) if it.entry.call == "W0DLT"]
    assert len(rows) == 3
    dlg.tbl.item(rows[0], 0).setCheckState(Qt.CheckState.Checked)
    dlg.tbl.item(rows[1], 0).setCheckState(Qt.CheckState.Checked)
    ks = [i for i in dlg.selected() if i.entry.call == "W0DLT"]
    assert [i.new_id for i in ks] == ["3204"]
    dlg.grab().save(os.path.join(HERE, "shot_import.png"))
    # apply the way the main window does
    win.snapshot()
    for it in dlg.selected():
        it.entry.set("Member ID", it.new_id)
    assert win.doc.find("W0BRV").member_id == "3102" and win.doc.find("W0ALF").member_id == "3101"
    assert win.doc.find("W0DLT").member_id == "3204"
    assert win.doc.find("W0BRV").data["Remarks"].startswith("#3102#")
    dlg.accept()
    assert s.value("memberid/map/" + "|".join(dlg.header)) == "2,0,8"


def test_memberid_alternate_call_column():
    d = core.load(SAMPLE)
    d.add_entry("W0ECH")                                     # W0LMA's old call, listed under "Also Known As"
    d.add_entry("W0IND")                                     # alt of W0FOX, which has two numbers -> conflict
    h, rows = memberid.read_csv(ROSTER)
    assert memberid.guess_alt_column(h, exclude=(2, 0)) == 8
    off = memberid.plan_import(d, rows, 2, 0)
    assert [i.status for i in off.items if i.entry.call == "W0ECH"] == [memberid.NOT_IN_CSV]
    on = memberid.plan_import(d, rows, 2, 0, alt_col=8)
    k = [i for i in on.items if i.entry.call == "W0ECH"]
    assert [(i.status, i.new_id, i.via) for i in k] == [(memberid.FILL, "3107", "W0LMA")]
    assert memberid.split_calls("W0ECH, w1aw; N0CALL/p") == ["W0ECH", "W1AW", "N0CALL/P"]
    e = [i for i in on.items if i.entry.call == "W0IND"]
    assert [(i.status, i.new_id) for i in e] == [(memberid.FILL, "1041")]   # only the 1041 row lists it
    # a direct match always wins over an alternate
    d2 = core.load(SAMPLE)
    d2.find("W0LMA").set("Member ID", "")
    d2.add_entry("W0ECH")
    on2 = memberid.plan_import(d2, rows, 2, 0, alt_col=8)
    assert [(i.status, i.new_id) for i in on2.items if i.entry.call == "W0LMA"] == [(memberid.FILL, "3107")]


def test_settings_protocol_switching(tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from prfstudio import dialogs, netio
    app = QApplication.instance() or QApplication([])
    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    s.setValue("upload/tls", "true")                       # setting saved by an older version
    d = dialogs.SettingsDialog(s, "")
    assert d.proto() == "ftps"
    d.up_proto.setCurrentIndex(d.up_proto.findData("sftp"))
    assert d.up_port.value() == 22
    assert d.rows["url"][1].isHidden() and not d.rows["key"][1].isHidden()
    d.up_proto.setCurrentIndex(d.up_proto.findData("https"))
    assert not d.rows["url"][1].isHidden() and d.rows["key"][1].isHidden() and d.rows["host"][1].isHidden()
    d.up_url.setText("https://x.example/up/"); d.up_host.setText("h"); d.up_file.setText("A.prf")
    d.accept_save()
    t = netio.target_from_settings(s, "", "pw")
    assert t.proto == "https" and t.url == "https://x.example/up/" and s.value("upload/tls") is None
    d2 = dialogs.SettingsDialog(s, ""); assert d2.proto() == "https"


def test_logo_branding():
    from PySide6.QtWidgets import QApplication
    from prfstudio import dialogs, theme
    app = QApplication.instance() or QApplication([])
    assert not theme.logo_pixmap().isNull() and not theme.app_icon().isNull()
    d = dialogs.AboutDialog(); d.show(); app.processEvents(); d.grab().save("/tmp/about.png")
    from PySide6.QtWidgets import QLabel
    from prfstudio.version import AUTHOR, AUTHOR_CALLSIGN, AUTHOR_EMAIL, PROJECT_URL
    a = d.findChild(QLabel, "about_author")
    assert a is not None and AUTHOR in a.text() and AUTHOR_CALLSIGN in a.text() and AUTHOR_EMAIL in a.text() and PROJECT_URL in a.text() and a.openExternalLinks()


def test_user_guide_bundled():
    from prfstudio import theme
    import os
    p = theme.asset_path("User_Guide.pdf")
    assert p and open(p, "rb").read(5) == b"%PDF-"


def test_selftest_and_store_name(capsys):
    from prfstudio import app, secrets_store
    assert app.selftest("tests/sample.prf") == 0
    assert "OK" in capsys.readouterr().out and secrets_store.store_name()

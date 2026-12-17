import datetime as dt, http.server, threading, os, shutil, tempfile, time
import pytest
from prfstudio import core, netio, qrz

HERE = os.path.dirname(__file__)
SAMPLE = os.path.join(HERE, "sample.prf")


def test_roundtrip_exact():
    raw = open(SAMPLE, "rb").read()
    assert core.serialize(core.parse(raw)) == raw


def test_fields_and_member_id():
    d = core.load(SAMPLE)
    assert len(d.entries) == 21
    e = d.find("ku9try")
    assert (e.member_id, e.remark, e.get("City"), e.get("County")) == ("3101", "Alfie", "Alpha Valley", "Northfield")
    assert d.profile_url.endswith("WN4RC.prf")


def test_edit_only_touches_that_line():
    raw = open(SAMPLE, "rb").read().decode().split("\r\n")
    d = core.load(SAMPLE)
    d.find("W0LMA").set("Preferred Name", "Lee")
    new = core.serialize(d).decode().split("\r\n")
    changed = [i for i, (a, b) in enumerate(zip(raw, new)) if a != b]
    assert len(changed) == 1 and new[changed[0]].startswith("W0LMA   = ")
    assert new[changed[0]].endswith("|Lee\"")
    assert d.find("W0LMA").member_id == "3107"


def test_pipe_and_quote_sanitised():
    d = core.load(SAMPLE)
    e = d.find("W0LMA")
    e.set("Name", 'Li|ma "M" Demo')
    assert "|" not in e.data["Name"] and '"' not in e.data["Name"]


def test_new_entry_formats_like_existing():
    d = core.load(SAMPLE)
    e = d.add_entry("w1aw")
    e.set("State", "CT"); e.set("Name", "Hiram Maxim"); e.set("Member ID", "1")
    line = core.format_entry(e, d.columns)
    assert line == 'W1AW    = "|CT|#1#||||Hiram Maxim||||||||"'.replace('||||||||"', '||||"') or line.startswith('W1AW    = "|CT|#1#')
    assert core.parse(core.serialize(d)).find("W1AW").get("Name") == "Hiram Maxim"


def make_dupes():
    d = core.load(SAMPLE)
    a = d.find("W0ALF")
    same = a.clone(); same.raw = None
    diff = a.clone(); diff.set("City", "Bravotown"); diff.set("Preferred Name", "Alfie B")
    n = d.find("W0LMA")
    d.items.insert(5, same)
    d.items.append(diff)
    d.items.append(core.Entry("n9elm", dict(n.data)))   # lower-case duplicate, identical
    return d


def test_duplicates_detected_case_insensitive():
    d = make_dupes()
    g = {x.key: x for x in core.find_duplicates(d)}
    assert set(g) == {"W0ALF", "W0LMA"}
    assert g["W0LMA"].identical
    assert not g["W0ALF"].identical
    assert set(g["W0ALF"].differing_columns(d.columns + ["Member ID"])) == {"City", "Preferred Name"}


def test_auto_collapse_and_resolve_with_override():
    d = make_dupes()
    removed = core.auto_collapse_identical(d)
    assert removed == 2                                 # W0LMA copy + W0ALF exact copy
    g = [x for x in core.find_duplicates(d)][0]
    assert len(g.entries) == 2                           # W0ALF: original + differing record
    kept = core.resolve_group(d, g, 0, {"City": 1})
    assert kept.get("City") == "Bravotown"
    assert [e.call for e in d.entries].count("W0ALF") == 1
    assert core.find_duplicates(d) == []
    assert len(d.entries) == 21


def test_resolve_keep_other_candidate_keeps_position():
    d = make_dupes()
    core.auto_collapse_identical(d)
    first_idx = [i for i, it in enumerate(d.items) if isinstance(it, core.Entry) and it.call == "W0ALF"][0]
    g = core.find_duplicates(d)[0]
    kept = core.resolve_group(d, g, len(g.entries) - 1)
    assert kept.get("City") == "Bravotown"
    assert d.items[first_idx] is kept


def test_diff_docs_and_validate():
    a = core.load(SAMPLE); b = a.clone()
    b.remove(b.find("W0CHR")); b.find("W0LMA").set("Name", "X Y"); b.add_entry("K1ABC")
    df = core.diff_docs(a, b)
    assert df.removed == ["W0CHR"] and df.added == ["K1ABC"] and df.changed == ["W0LMA"]
    probs = core.validate(b)
    assert any("Name is blank" in p for ps in probs.values() for p in ps)


# ---------------- network -----------------
class _H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/WN4RC.prf"):
            body = open(SAMPLE, "rb").read()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        elif self.path.startswith("/xml"):
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            if "username" in q:
                body = b'<?xml version="1.0"?><QRZDatabase xmlns="http://xmldata.qrz.com"><Session><Key>KEY123</Key></Session></QRZDatabase>' \
                    if q["password"][0] == "good" else b'<QRZDatabase xmlns="http://xmldata.qrz.com"><Session><Error>Incorrect password</Error></Session></QRZDatabase>'
            else:
                call = q["callsign"][0].upper()
                recs = {
                    "W0ALF": '<call>W0ALF</call><fname>Alfred T</fname><name>Sample Sr</name><addr2>Alpha Valley</addr2><state>TN</state><county>Northfield</county><expdate>2035/01/01</expdate><nickname>Alfie</nickname>',
                    "W0BRV": '<call>W0BRV</call><fname>Gavin</fname><name>Testerman</name><addr2>Charlieville</addr2><state>TN</state><county>Southfield</county><expdate>2030/01/01</expdate>',
                    "W0CHR": '<call>W0CHR</call><fname>Charles R</fname><name>Placeholder</name><addr2>Deltaburg</addr2><state>TN</state><county>Eastfield</county><expdate>2001/01/01</expdate>',
                }
                if call in recs:
                    body = f'<QRZDatabase xmlns="http://xmldata.qrz.com"><Callsign>{recs[call]}</Callsign><Session><Key>KEY123</Key></Session></QRZDatabase>'.encode()
                else:
                    body = b'<QRZDatabase xmlns="http://xmldata.qrz.com"><Session><Error>Not found: %s</Error></Session></QRZDatabase>' % call.encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()


@pytest.fixture(scope="module")
def http_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_http_download(http_server):
    data = netio.download(http_server + "/WN4RC.prf")
    assert data == open(SAMPLE, "rb").read()
    with pytest.raises(netio.NetError):
        netio.download(http_server + "/missing.prf")


@pytest.fixture()
def ftp_server():
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.servers import ThreadedFTPServer
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "downloads"))
    shutil.copy(SAMPLE, os.path.join(root, "downloads", "WN4RC.prf"))
    auth = DummyAuthorizer(); auth.add_user("club", "pw", root, perm="elradfmwMT")
    h = FTPHandler; h.authorizer = auth
    srv = ThreadedFTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.address[1], root
    srv.close_all()


def test_ftp_download_and_atomic_upload_overwrite(ftp_server):
    port, root = ftp_server
    data = netio.download(f"ftp://club:pw@127.0.0.1:{port}/downloads/WN4RC.prf")
    assert data == open(SAMPLE, "rb").read()
    d = core.parse(data); d.find("W0LMA").set("Preferred Name", "Lee")
    new = core.serialize(d)
    t = netio.FtpTarget("127.0.0.1", port, "club", "pw", "downloads", "WN4RC.prf")
    msg = netio.upload_ftp(new, t)
    assert "Uploaded" in msg
    assert open(os.path.join(root, "downloads", "WN4RC.prf"), "rb").read() == new
    assert not [f for f in os.listdir(os.path.join(root, "downloads")) if f.endswith(".part")]
    with pytest.raises(netio.NetError):
        netio.upload_ftp(new, netio.FtpTarget("127.0.0.1", port, "club", "WRONG", "downloads", "WN4RC.prf"))


def test_qrz_client_and_compare(http_server):
    c = qrz.QrzClient("u", "good", base_url=http_server + "/xml", min_interval=0)
    d = core.load(SAMPLE)
    r = qrz.compare(d.find("W0ALF"), c.lookup("W0ALF"), today=dt.date(2026, 12, 15))
    assert r.status == qrz.MISMATCH or r.status == qrz.OK or r.status == qrz.CAN_FILL
    assert [x.column for x in r.diffs] == ["Preferred Name"] and r.diffs[0].kind == "suggest"
    assert r.status == qrz.OK                           # name matches ignoring suffix/middle initial
    r2 = qrz.compare(d.find("W0BRV"), c.lookup("W0BRV"), today=dt.date(2026, 12, 15))
    cols = {x.column: x for x in r2.diffs}
    assert r2.status == qrz.MISMATCH and cols["Name"].qrz == "Gavin Testerman" and cols["County"].prf == "Westfield"
    r3 = qrz.compare(d.find("W0CHR"), c.lookup("W0CHR"), today=dt.date(2026, 12, 15))
    assert r3.status == qrz.EXPIRED
    assert qrz.compare(d.find("W0HTL"), c.lookup("W0HTL"), today=dt.date(2026, 12, 15)).status == qrz.NOT_FOUND
    with pytest.raises(qrz.QrzAuthError):
        qrz.QrzClient("u", "bad", base_url=http_server + "/xml", min_interval=0).login()


def test_names_match():
    assert qrz.names_match("Franklin L Example Iii", "Franklin Example")
    assert not qrz.names_match("Gaven Testerman", "Gavin Testerman")

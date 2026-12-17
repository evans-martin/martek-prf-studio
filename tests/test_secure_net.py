import os, threading
import pytest
from prfstudio import netio
from tests import servers

DATA = b'[General]\r\nProfileVersion="2"\r\n[Callsigns]\r\nW0LMA   = "|TN|#3107# Lee||Echo Springs|Lima M Demo|||||"\r\n'


@pytest.fixture(scope="module")
def cert(tmp_path_factory):
    d = str(tmp_path_factory.mktemp("cert"))
    key, crt = servers.make_cert(d)
    return key, crt, servers.client_ctx(crt)


# ------------------------------------------------------------------ HTTPS
def test_https_put_post_download_and_auth(tmp_path, cert):
    key, crt, ctx = cert
    srv = servers.HttpsServer(str(tmp_path), key, crt)
    try:
        base = f"https://localhost:{srv.port}"
        t = netio.Target(protocol="https", url=f"{base}/up/WN4RC.prf", method="PUT", auth="basic", user="u", password="p", ssl_context=ctx)
        assert "HTTP 201" in netio.upload(DATA, t)
        assert srv.files["WN4RC.prf"] == DATA
        # folder-style address: file name appended
        t2 = netio.Target(protocol="https", url=f"{base}/up/", filename="B.prf", method="PUT", auth="bearer", token="tok", ssl_context=ctx)
        netio.upload(DATA, t2); assert srv.files["B.prf"] == DATA
        # multipart POST
        t3 = netio.Target(protocol="https", url=f"{base}/upload", filename="C.prf", method="POST", auth="basic", user="u", password="p", ssl_context=ctx)
        netio.upload(DATA, t3); assert srv.files["C.prf"] == DATA
        # wrong password -> clear error, nothing stored
        bad = netio.Target(protocol="https", url=f"{base}/up/X.prf", auth="basic", user="u", password="nope", ssl_context=ctx)
        with pytest.raises(netio.NetError, match="401"):
            netio.upload(DATA, bad)
        assert "X.prf" not in srv.files
        # plain http refused before anything is sent
        with pytest.raises(netio.NetError, match="https://"):
            netio.upload(DATA, netio.Target(protocol="https", url="http://localhost/up/x.prf"))
        # download with a login, and the test button
        assert netio.download(f"{base}/private/WN4RC.prf", "u", "p", ssl_context=ctx) == DATA
        assert "securely" in netio.test_connection(t)
        # certificate not trusted by the default store -> refuses
        with pytest.raises(netio.NetError, match="certificate"):
            netio.download(f"{base}/WN4RC.prf")
    finally:
        srv.stop()


# ------------------------------------------------------------------ FTPS (explicit)
def test_ftps_explicit_upload_download(tmp_path, cert):
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers.ftps.control import TLS_FTPHandler
    from pyftpdlib.servers import FTPServer
    key, crt, ctx = cert
    root = tmp_path / "ftp"; root.mkdir()
    a = DummyAuthorizer(); a.add_user("u", "p", str(root), perm="elradfmw")
    class H(TLS_FTPHandler): pass
    H.authorizer = a; H.certfile = crt; H.keyfile = key; H.tls_control_required = True; H.tls_data_required = True
    srv = FTPServer(("127.0.0.1", 0), H)
    port = srv.address[1]
    th = threading.Thread(target=lambda: srv.serve_forever(timeout=0.2, handle_exit=False), daemon=True); th.start()
    try:
        t = netio.Target(host="localhost", port=port, user="u", password="p", filename="WN4RC.prf", protocol="ftps", ssl_context=ctx)
        netio.upload(DATA, t)
        netio.upload(DATA + b"x", t)                                    # overwrite works
        assert (root / "WN4RC.prf").read_bytes() == DATA + b"x"
        assert not (root / ".WN4RC.prf.part").exists()
        assert "encrypted" in netio.test_connection(t)
        assert netio.download(f"ftps://u:p@localhost:{port}/WN4RC.prf", ssl_context=ctx) == DATA + b"x"
        # a server whose certificate we don't trust is refused
        t_bad = netio.Target(host="localhost", port=port, user="u", password="p", filename="Z.prf", protocol="ftps")
        with pytest.raises(netio.NetError, match="certificate"):
            netio.upload(DATA, t_bad)
    finally:
        srv.close_all()


# ------------------------------------------------------------------ SFTP
def test_sftp_upload_download_hostkey(tmp_path, monkeypatch):
    monkeypatch.setattr(netio, "KNOWN_HOSTS_PATH", str(tmp_path / "known_hosts"))
    root = tmp_path / "sftp"; (root / "public_html").mkdir(parents=True)
    srv = servers.SftpServer(str(root))
    try:
        t = netio.Target(host="127.0.0.1", port=srv.port, user="u", password="p", directory="/public_html",
                         filename="WN4RC.prf", protocol="sftp")
        # first contact: must stop and report the fingerprint, sending nothing
        with pytest.raises(netio.HostKeyUnknown) as ei:
            netio.upload(DATA, t)
        assert ei.value.fingerprint.startswith("SHA256:")
        assert not (root / "public_html" / "WN4RC.prf").exists()
        netio.trust_host_key(ei.value)
        assert "SFTP" in netio.upload(DATA, t)
        netio.upload(DATA + b"y", t)                                    # replace existing
        assert (root / "public_html" / "WN4RC.prf").read_bytes() == DATA + b"y"
        assert not (root / "public_html" / ".WN4RC.prf.part").exists()
        assert "logged in" in netio.test_connection(t)
        assert netio.download(f"sftp://u:p@127.0.0.1:{srv.port}/public_html/WN4RC.prf") == DATA + b"y"
        # wrong password
        bad = netio.Target(host="127.0.0.1", port=srv.port, user="u", password="no", filename="a", protocol="sftp")
        with pytest.raises(netio.NetError, match="login failed"):
            netio.upload(DATA, bad)
    finally:
        srv.stop()
    # a server that presents a DIFFERENT key than the one approved for its address must be refused loudly
    srv2 = servers.SftpServer(str(root))
    try:
        t2 = netio.Target(host="127.0.0.1", port=srv2.port, user="u", password="p", directory="/public_html", filename="W.prf", protocol="sftp")
        # pretend the user approved some other key for this very address earlier
        other = servers.paramiko.RSAKey.generate(2048)
        netio.trust_host_key(netio.HostKeyUnknown("127.0.0.1", srv2.port, "ssh-rsa", "x", other.get_base64()))
        with pytest.raises(netio.NetError, match="CHANGED"):
            netio.upload(DATA, t2)
        assert not (root / "public_html" / "W.prf").exists()
    finally:
        srv2.stop()

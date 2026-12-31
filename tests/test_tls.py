"""The Windows certificate stores as PRF Studio sees them: stale entries must not block a valid server."""
import datetime as dt
import http.server
import ssl
import threading

import certifi
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from prfstudio import netio, qrz, tls

NOW = dt.datetime.now(dt.timezone.utc)
KEY_XML = b'<QRZDatabase xmlns="http://xmldata.qrz.com"><Session><Key>K1</Key></Session></QRZDatabase>'


def _cert(subject, key, issuer, issuer_key, end=30, ca=True, host="localhost"):
    name = lambda n: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, n)])
    b = (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name(issuer))
         .public_key(key.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(NOW - dt.timedelta(days=60)).not_valid_after(NOW + dt.timedelta(days=end))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False))
    if ca:
        b = b.add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), critical=True)
    else:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
    return b.sign(issuer_key, hashes.SHA256())


def _der(c): return c.public_bytes(serialization.Encoding.DER)
def _pem(c): return c.public_bytes(serialization.Encoding.PEM)


class Pki:
    """Shaped like QRZ's real chain: leaf < YE < X2, with X2 cross-signed by X1 and sent by the server."""

    def __init__(self):
        self.x1, self.x2, self.ye, self.leaf = (ec.generate_private_key(ec.SECP256R1()) for _ in range(4))
        self.x1_root = _cert("Test X1", self.x1, "Test X1", self.x1)
        self.x2_cross = _cert("Test X2", self.x2, "Test X1", self.x1)
        self.x2_cross_expired = _cert("Test X2", self.x2, "Test X1", self.x1, end=-1)
        self.ye_cert = _cert("Test YE", self.ye, "Test X2", self.x2)


@pytest.fixture(scope="module")
def pki():
    return Pki()


@pytest.fixture
def serve(tmp_path, pki):
    running = []

    def start(**leaf):
        cert = _cert("leaf", pki.leaf, "Test YE", pki.ye, ca=False, **leaf)
        chain = tmp_path / "chain.pem"
        chain.write_bytes(pki.leaf.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                 serialization.NoEncryption())
                          + b"".join(map(_pem, (cert, pki.ye_cert, pki.x2_cross))))

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                srv.seen.append(self.path)
                self.send_response(200); self.end_headers(); self.wfile.write(KEY_XML)

        class S(http.server.ThreadingHTTPServer):
            def handle_error(self, *a): pass        # refused handshakes are expected here

        srv = S(("127.0.0.1", 0), H)
        srv.seen = []
        sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        sctx.load_cert_chain(chain)
        srv.socket = sctx.wrap_socket(srv.socket, server_side=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        running.append(srv)
        return srv, f"https://localhost:{srv.server_port}/"

    yield start
    for s in running:
        s.shutdown(); s.server_close()


@pytest.fixture
def windows(monkeypatch):
    """Pretend to be Windows with the given store contents."""
    def use(ca=(), root=()):
        stores = {"CA": ca, "ROOT": root}
        monkeypatch.setattr(tls.sys, "platform", "win32")
        monkeypatch.setattr(ssl, "enum_certificates",
                            lambda s: [(_der(c), "x509_asn", True) for c in stores[s]], raising=False)
    return use


def test_expired_copy_in_windows_store_reproduces_the_old_error(pki, serve):
    """What Python does by default on Windows: load everything, expired or not."""
    _, url = serve()
    old = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    for c in (pki.x2_cross_expired, pki.x1_root):
        old.load_verify_locations(cadata=_der(c))
    with pytest.raises(netio.NetError, match="certificate has expired"):
        netio.download(url, ssl_context=old)


def test_expired_copy_in_windows_store_is_ignored(pki, serve, windows):
    _, url = serve()
    windows(ca=[pki.x2_cross_expired], root=[pki.x1_root])
    qrz.QrzClient("u", "p", base_url=url).login()
    assert netio.download(url) == KEY_XML


def test_root_missing_from_windows_comes_from_the_bundled_list(pki, serve, windows, monkeypatch, tmp_path):
    _, url = serve()
    bundle = tmp_path / "bundle.pem"
    bundle.write_bytes(_pem(pki.x1_root))
    monkeypatch.setattr(certifi, "where", lambda: str(bundle))
    windows(ca=[pki.x2_cross_expired])
    qrz.QrzClient("u", "p", base_url=url).login()


@pytest.mark.parametrize("leaf, trusted, reason", [
    ({"end": -1}, True, "certificate has expired"),
    ({"host": "elsewhere.example"}, True, "Hostname mismatch"),
    ({}, False, "unable to get local issuer|self-signed certificate"),
])
def test_bad_servers_are_still_refused_and_get_no_password(pki, serve, windows, leaf, trusted, reason):
    srv, url = serve(**leaf)
    windows(root=[pki.x1_root] if trusted else [])
    with pytest.raises(qrz.QrzError, match=reason) as e:
        qrz.QrzClient("u", "secret", base_url=url).login()
    assert "password was not sent" in str(e.value) and "secret" not in str(e.value)
    with pytest.raises(netio.NetError, match="could not be verified"):
        netio.download(url)
    assert srv.seen == []


def test_context_always_verifies():
    ctx = tls.client_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname

"""Local test servers: HTTPS (PUT/POST/GET), FTPS (pyftpdlib) and SFTP (paramiko)."""
import base64, http.server, os, socket, ssl, subprocess, threading
import paramiko


def make_cert(tmp):
    key, crt = os.path.join(tmp, "k.pem"), os.path.join(tmp, "c.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", crt,
                    "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
                   check=True, capture_output=True)
    return key, crt


def client_ctx(crt):
    return ssl.create_default_context(cafile=crt)


# ------------------------------------------------------------------ HTTPS
class HttpsServer:
    def __init__(self, tmp, key, crt, user="u", password="p", token="tok"):
        self.files, self.log = {}, []
        outer = self
        want_basic = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _ok_auth(self):
                a = self.headers.get("Authorization", "")
                outer.log.append(a)
                return a == want_basic or a == f"Bearer {token}"

            def _deny(self):
                self.send_response(401); self.end_headers()

            def do_GET(self):
                if not self._ok_auth() and self.path.startswith("/private"):
                    return self._deny()
                body = outer.files.get(self.path.split("/")[-1], b"")
                self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body)

            def do_HEAD(self):
                self.send_response(200); self.end_headers()

            def do_PUT(self):
                if not self._ok_auth(): return self._deny()
                n = int(self.headers["Content-Length"]); outer.files[self.path.split("/")[-1]] = self.rfile.read(n)
                self.send_response(201); self.send_header("Content-Length", "0"); self.end_headers()

            def do_POST(self):
                if not self._ok_auth(): return self._deny()
                n = int(self.headers["Content-Length"]); raw = self.rfile.read(n)
                head, _, rest = raw.partition(b"\r\n\r\n")
                name = head.split(b'filename="')[1].split(b'"')[0].decode()
                outer.files[name] = rest.rsplit(b"\r\n--", 1)[0]
                self.send_response(200); self.send_header("Content-Length", "0"); self.end_headers()

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(crt, key)
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()


# ------------------------------------------------------------------ SFTP
class _Handle(paramiko.SFTPHandle):
    def stat(self):
        return paramiko.SFTPAttributes.from_stat(os.fstat(self.readfile.fileno() if self.readfile else self.writefile.fileno()))

    def chattr(self, attr):
        return paramiko.SFTP_OK


class _SFTP(paramiko.SFTPServerInterface):
    ROOT = "/"

    def _p(self, path):
        return os.path.join(self.ROOT, path.lstrip("/"))

    def list_folder(self, path):
        out = []
        for n in os.listdir(self._p(path)):
            a = paramiko.SFTPAttributes.from_stat(os.stat(os.path.join(self._p(path), n))); a.filename = n; out.append(a)
        return out

    def stat(self, path):
        try: return paramiko.SFTPAttributes.from_stat(os.stat(self._p(path)))
        except OSError as e: return paramiko.SFTPServer.convert_errno(e.errno)

    lstat = stat

    def open(self, path, flags, attr):
        p = self._p(path)
        try:
            fd = os.open(p, flags, 0o666)
        except OSError as e:
            return paramiko.SFTPServer.convert_errno(e.errno)
        if flags & os.O_WRONLY: mode = "ab" if flags & os.O_APPEND else "wb"
        elif flags & os.O_RDWR: mode = "a+b" if flags & os.O_APPEND else "r+b"
        else: mode = "rb"
        f = os.fdopen(fd, mode)
        h = _Handle(flags); h.filename = p
        h.readfile = f if "r" in mode or "+" in mode else None
        h.writefile = f if ("w" in mode or "a" in mode or "+" in mode) else None
        if h.readfile is None: h.readfile = None
        return h

    def remove(self, path):
        try: os.remove(self._p(path))
        except OSError as e: return paramiko.SFTPServer.convert_errno(e.errno)
        return paramiko.SFTP_OK

    def rename(self, old, new):
        if os.path.exists(self._p(new)): return paramiko.SFTP_FAILURE
        os.rename(self._p(old), self._p(new)); return paramiko.SFTP_OK

    def posix_rename(self, old, new):
        os.replace(self._p(old), self._p(new)); return paramiko.SFTP_OK

    def mkdir(self, path, attr):
        os.mkdir(self._p(path)); return paramiko.SFTP_OK

    def canonicalize(self, path):
        return "/" + os.path.normpath("/" + path).lstrip("/")


class SftpServer:
    def __init__(self, root, user="u", password="p"):
        self.host_key = paramiko.RSAKey.generate(2048)
        self.user, self.password = user, password
        _SFTP.ROOT = root
        self.sock = socket.socket(); self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0)); self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self.running = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        outer = self

        class Auth(paramiko.ServerInterface):
            def check_auth_password(self, u, p):
                return paramiko.AUTH_SUCCESSFUL if (u, p) == (outer.user, outer.password) else paramiko.AUTH_FAILED
            def get_allowed_auths(self, u): return "password"
            def check_channel_request(self, kind, chanid): return paramiko.OPEN_SUCCEEDED

        while self.running:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            t = paramiko.Transport(c)
            t.add_server_key(self.host_key)
            t.set_subsystem_handler("sftp", paramiko.SFTPServer, _SFTP)
            try: t.start_server(server=Auth())
            except Exception: pass

    def stop(self):
        self.running = False; self.sock.close()

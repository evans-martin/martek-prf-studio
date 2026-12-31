"""Martek PRF Studio v1.5.2 - file transfers.

Download:  http(s)://  ftp://  ftps:// (explicit TLS)  sftp:// (SSH)
Upload:    FTP, FTPS (explicit or implicit TLS), SFTP (SSH) and HTTPS (PUT or POST).

Every upload goes to a temporary name first and is renamed after a size check, so a dropped
connection can never leave a half-written profile on the server (FTP/FTPS/SFTP). Passwords are
only ever sent over an encrypted channel unless the user explicitly picked plain FTP.
"""
from __future__ import annotations

import base64
import ftplib
import io
import os
import shutil
import ssl
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import quote, unquote, urlparse

from .tls import client_context
from .version import APP_NAME, APP_VERSION

USER_AGENT = f"{APP_NAME}/{APP_VERSION}"
TIMEOUT = 30

PROTOCOLS = {
    "ftp": "FTP (not encrypted)",
    "ftps": "FTPS - FTP over TLS (explicit)",
    "ftps-implicit": "FTPS - FTP over TLS (implicit)",
    "sftp": "SFTP - SSH file transfer",
    "https": "HTTPS - PUT or POST to a web address",
}
DEFAULT_PORTS = {"ftp": 21, "ftps": 21, "ftps-implicit": 990, "sftp": 22, "https": 443}

# where SSH host keys the user has approved are kept (set by the app at start-up)
KNOWN_HOSTS_PATH = os.path.join(os.path.expanduser("~"), ".prfstudio_known_hosts")


class NetError(Exception):
    pass


class HostKeyUnknown(NetError):
    """First contact with an SSH server: the user must confirm the fingerprint before we trust it."""

    def __init__(self, host: str, port: int, key_type: str, fingerprint: str, key_b64: str):
        super().__init__(f"The SSH server {host} is not known yet. Fingerprint {fingerprint} ({key_type}).")
        self.host, self.port, self.key_type, self.fingerprint, self.key_b64 = host, port, key_type, fingerprint, key_b64


@dataclass
class Target:
    host: str = ""
    port: int = 0
    user: str = ""
    password: str = ""
    directory: str = ""
    filename: str = ""
    tls: bool = False                 # legacy flag: explicit FTPS when protocol is not set
    protocol: str = ""                # one of PROTOCOLS; "" = ftp / ftps from `tls`
    key_file: str = ""                # SFTP private key (password field then = key passphrase)
    url: str = ""                     # HTTPS upload address
    method: str = "PUT"               # PUT or POST (multipart, field "file")
    auth: str = "basic"               # none / basic / bearer
    token: str = ""                   # bearer token
    ssl_context: Optional[ssl.SSLContext] = field(default=None, repr=False)   # tests only

    @property
    def proto(self) -> str:
        return self.protocol or ("ftps" if self.tls else "ftp")

    @property
    def where(self) -> str:
        if self.proto == "https":
            return self.url
        return f"{self.host}/{self.directory.strip('/')}/{self.filename}".replace("//", "/")


FtpTarget = Target        # older name


# ----------------------------------------------------------------------------- FTP / FTPS
class _ImplicitFTP_TLS(ftplib.FTP_TLS):
    """FTP over implicit TLS (the control connection is TLS from the first byte, port 990)."""

    @property
    def sock(self):
        return self._sock

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value, server_hostname=self.host)
        self._sock = value


def _ftp_connect(t: Target) -> ftplib.FTP:
    proto = t.proto
    port = t.port or DEFAULT_PORTS.get(proto, 21)
    try:
        if proto in ("ftps", "ftps-implicit"):
            ctx = t.ssl_context or client_context()
            cls = _ImplicitFTP_TLS if proto == "ftps-implicit" else ftplib.FTP_TLS
            ftp: ftplib.FTP = cls(context=ctx, timeout=TIMEOUT)
        else:
            ftp = ftplib.FTP(timeout=TIMEOUT)
        ftp.connect(t.host, port)
        ftp.login(t.user or "anonymous", t.password or "")
        if proto in ("ftps", "ftps-implicit"):
            ftp.prot_p()
        ftp.set_pasv(True)
        return ftp
    except ssl.SSLCertVerificationError as exc:
        raise NetError(f"The server's TLS certificate could not be verified: {exc.verify_message}. "
                       "The connection was not made.") from exc
    except ftplib.all_errors as exc:
        raise NetError(f"FTP connection failed: {exc}") from exc


_connect = _ftp_connect       # older name


def _ftp_upload(data: bytes, t: Target) -> str:
    ftp = _ftp_connect(t)
    tmp = f".{t.filename}.part"
    try:
        if t.directory:
            ftp.cwd(t.directory)
        ftp.storbinary(f"STOR {tmp}", io.BytesIO(data))
        try:
            size = ftp.size(tmp)
        except ftplib.all_errors:
            size = None
        if size is not None and size != len(data):
            try:
                ftp.delete(tmp)
            except ftplib.all_errors:
                pass
            raise NetError(f"Size check failed: sent {len(data)} bytes, server has {size}. Upload cancelled.")
        try:
            ftp.rename(tmp, t.filename)
        except ftplib.error_perm:
            try:
                ftp.delete(t.filename)
            except ftplib.all_errors:
                pass
            ftp.rename(tmp, t.filename)
        return f"Uploaded {len(data):,} bytes to {t.where}"
    except NetError:
        raise
    except ftplib.all_errors as exc:
        raise NetError(f"FTP upload failed: {exc}") from exc
    finally:
        try:
            ftp.quit()
        except Exception:
            pass


# ----------------------------------------------------------------------------- SFTP
def _paramiko():
    try:
        import paramiko
        return paramiko
    except ImportError as exc:                                    # pragma: no cover
        raise NetError("SFTP needs the 'paramiko' package (pip install paramiko).") from exc


def _host_label(host: str, port: int) -> str:
    return host if port == 22 else f"[{host}]:{port}"


def trust_host_key(err: HostKeyUnknown) -> None:
    """Remember a server key the user has approved."""
    paramiko = _paramiko()
    hk = paramiko.HostKeys()
    if os.path.exists(KNOWN_HOSTS_PATH):
        hk.load(KNOWN_HOSTS_PATH)
    key = paramiko.PKey.from_type_string(err.key_type, base64.b64decode(err.key_b64)) \
        if hasattr(paramiko.PKey, "from_type_string") else None
    if key is None:                                               # older paramiko
        cls = {"ssh-rsa": paramiko.RSAKey, "ssh-ed25519": paramiko.Ed25519Key}.get(err.key_type, paramiko.ECDSAKey)
        key = cls(data=base64.b64decode(err.key_b64))
    hk.add(_host_label(err.host, err.port), err.key_type, key)
    os.makedirs(os.path.dirname(os.path.abspath(KNOWN_HOSTS_PATH)), exist_ok=True)
    hk.save(KNOWN_HOSTS_PATH)


def _fingerprint(key) -> str:
    import hashlib
    return "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")


def _sftp_open(t: Target):
    """Returns (transport, sftp). Verifies the server's host key against the approved list."""
    paramiko = _paramiko()
    port = t.port or 22
    try:
        tr = paramiko.Transport((t.host, port))
        tr.banner_timeout = TIMEOUT
        tr.start_client(timeout=TIMEOUT)
    except Exception as exc:
        raise NetError(f"SFTP connection failed: {exc}") from exc
    try:
        key = tr.get_remote_server_key()
        hk = paramiko.HostKeys()
        if os.path.exists(KNOWN_HOSTS_PATH):
            hk.load(KNOWN_HOSTS_PATH)
        known = hk.lookup(_host_label(t.host, port))
        if known is None:
            raise HostKeyUnknown(t.host, port, key.get_name(), _fingerprint(key), key.get_base64())
        if known.get(key.get_name()) != key:
            raise NetError(f"WARNING: the SSH key of {t.host} has CHANGED since you approved it. "
                           "This can mean someone is intercepting the connection. Nothing was sent. "
                           "If the server was really reinstalled, remove its line from the known-hosts file "
                           f"({KNOWN_HOSTS_PATH}) and connect again.")
        user = t.user or "anonymous"
        if t.key_file:
            try:
                pk = paramiko.PKey.from_path(t.key_file, passphrase=t.password.encode() if t.password else None)
            except Exception as exc:
                raise NetError(f"Could not read the SSH key file: {exc}") from exc
            tr.auth_publickey(user, pk)
        else:
            tr.auth_password(user, t.password or "")
        return tr, paramiko.SFTPClient.from_transport(tr)
    except paramiko.AuthenticationException as exc:
        tr.close()
        raise NetError("SFTP login failed: user name, password or key was refused.") from exc
    except NetError:
        tr.close()
        raise
    except Exception as exc:
        tr.close()
        raise NetError(f"SFTP connection failed: {exc}") from exc


def _sftp_upload(data: bytes, t: Target) -> str:
    tr, sftp = _sftp_open(t)
    tmp = f".{t.filename}.part"
    try:
        if t.directory:
            sftp.chdir(t.directory)
        sftp.putfo(io.BytesIO(data), tmp)
        size = sftp.stat(tmp).st_size
        if size != len(data):
            try:
                sftp.remove(tmp)
            except OSError:
                pass
            raise NetError(f"Size check failed: sent {len(data)} bytes, server has {size}. Upload cancelled.")
        try:
            sftp.posix_rename(tmp, t.filename)           # atomic replace (OpenSSH)
        except (OSError, IOError):
            try:
                sftp.remove(t.filename)
            except OSError:
                pass
            sftp.rename(tmp, t.filename)
        return f"Uploaded {len(data):,} bytes to {t.where} (SFTP)"
    except NetError:
        raise
    except Exception as exc:
        raise NetError(f"SFTP upload failed: {exc}") from exc
    finally:
        try:
            sftp.close(); tr.close()
        except Exception:
            pass


def _sftp_download(u, user: str, password: str, key_file: str = "") -> bytes:
    t = Target(host=u.hostname or "", port=u.port or 22, protocol="sftp", key_file=key_file,
               user=unquote(u.username) if u.username else user,
               password=unquote(u.password) if u.password else password)
    path = unquote(u.path)
    if path.startswith("/~/"):                                    # sftp://host/~/file = relative to the login folder
        path = path[3:]
    tr, sftp = _sftp_open(t)
    try:
        buf = io.BytesIO()
        sftp.getfo(path, buf)
        return buf.getvalue()
    except Exception as exc:
        raise NetError(f"SFTP download failed: {exc}") from exc
    finally:
        try:
            sftp.close(); tr.close()
        except Exception:
            pass


# ----------------------------------------------------------------------------- HTTPS
def _auth_header(auth: str, user: str, password: str, token: str) -> Optional[str]:
    if auth == "bearer" and token:
        return f"Bearer {token}"
    if auth == "basic" and user:
        return "Basic " + base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    return None


def _open(req: urllib.request.Request, ctx: Optional[ssl.SSLContext]):
    try:
        return urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx or client_context())
    except urllib.error.HTTPError as exc:
        raise NetError(f"The server answered {exc.code} {exc.reason}.") from exc
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise NetError(f"The server's TLS certificate could not be verified: {reason.verify_message}. "
                           "The connection was not made.") from exc
        raise NetError(f"Connection failed: {reason}") from exc
    except OSError as exc:
        raise NetError(f"Connection failed: {exc}") from exc


def _https_upload(data: bytes, t: Target) -> str:
    u = urlparse(t.url.strip())
    if u.scheme != "https" or not u.hostname:
        raise NetError("The upload address must start with https:// (uploads are never sent unencrypted).")
    url = t.url.strip()
    headers = {"User-Agent": USER_AGENT}
    if (t.method or "PUT").upper() == "POST":
        boundary = "----PRFStudio" + uuid.uuid4().hex
        name = t.filename or "profile.prf"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                "Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        method = "POST"
    else:
        if url.endswith("/") and t.filename:
            url += quote(t.filename)
        body, method = data, "PUT"
        headers["Content-Type"] = "application/octet-stream"
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    h = _auth_header(t.auth, t.user, t.password, t.token)
    if h:
        req.add_unredirected_header("Authorization", h)           # never forwarded to another host
    with _open(req, t.ssl_context) as resp:
        if not 200 <= resp.status < 300:
            raise NetError(f"The server answered {resp.status}.")
        return f"Uploaded {len(data):,} bytes to {url} ({method}, HTTP {resp.status})"


# ----------------------------------------------------------------------------- public API
def download(url: str, user: str = "", password: str = "", tls: bool = False,
             key_file: str = "", ssl_context: Optional[ssl.SSLContext] = None) -> bytes:
    """Download a profile from http(s)://, ftp://, ftps:// (explicit TLS) or sftp://."""
    u = urlparse(url.strip())
    if u.scheme in ("http", "https"):
        req = urllib.request.Request(url.strip(), headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
        if u.scheme == "https":                                   # credentials never go over plain http
            h = _auth_header("basic", unquote(u.username) if u.username else user,
                             unquote(u.password) if u.password else password, "")
            if h:
                req.add_unredirected_header("Authorization", h)
        with _open(req, ssl_context) as resp:
            return resp.read()
    if u.scheme in ("ftp", "ftps"):
        path = unquote(u.path)
        t = Target(host=u.hostname or "", port=u.port or 21,
                   user=unquote(u.username) if u.username else (user or "anonymous"),
                   password=unquote(u.password) if u.password else password,
                   protocol="ftps" if (tls or u.scheme == "ftps") else "ftp", ssl_context=ssl_context)
        ftp = _ftp_connect(t)
        buf = io.BytesIO()
        try:
            ftp.retrbinary(f"RETR {path}", buf.write)
        except ftplib.all_errors as exc:
            raise NetError(f"FTP download failed: {exc}") from exc
        finally:
            try:
                ftp.quit()
            except Exception:
                pass
        return buf.getvalue()
    if u.scheme == "sftp":
        return _sftp_download(u, user, password, key_file)
    raise NetError("The address must start with http://, https://, ftp://, ftps:// or sftp://")


def upload(data: bytes, t: Target) -> str:
    """Upload using t.proto. Returns a human readable report."""
    p = t.proto
    if p == "https":
        return _https_upload(data, t)
    if not t.host or not t.filename:
        raise NetError("The server and the remote file name are required.")
    if p == "sftp":
        return _sftp_upload(data, t)
    return _ftp_upload(data, t)


upload_ftp = upload       # older name


def test_connection(t: Target) -> str:
    """Log in (or reach the address) without sending anything. Returns a short report."""
    p = t.proto
    if p == "https":
        u = urlparse(t.url.strip())
        if u.scheme != "https" or not u.hostname:
            raise NetError("The upload address must start with https://")
        req = urllib.request.Request(t.url.strip(), method="HEAD", headers={"User-Agent": USER_AGENT})
        h = _auth_header(t.auth, t.user, t.password, t.token)
        if h:
            req.add_unredirected_header("Authorization", h)
        try:
            with _open(req, t.ssl_context) as resp:
                return f"Reached {u.hostname} securely (HTTP {resp.status})."
        except NetError as exc:
            if "405" in str(exc) or "501" in str(exc):             # HEAD not allowed: the server is there
                return f"Reached {u.hostname} securely (it does not allow HEAD, which is fine)."
            raise
    if p == "sftp":
        tr, sftp = _sftp_open(t)
        try:
            if t.directory:
                sftp.chdir(t.directory)
            return "Connected over SSH and logged in" + (f"; folder {t.directory} exists." if t.directory else ".")
        except Exception as exc:
            raise NetError(f"Logged in, but the folder could not be opened: {exc}") from exc
        finally:
            sftp.close(); tr.close()
    ftp = _ftp_connect(t)
    try:
        if t.directory:
            ftp.cwd(t.directory)
        return "Connected and logged in" + (" (encrypted)." if p != "ftp" else " (NOT encrypted).")
    except ftplib.all_errors as exc:
        raise NetError(f"Logged in, but the folder could not be opened: {exc}") from exc
    finally:
        try:
            ftp.quit()
        except Exception:
            pass


def target_from_settings(s, filename: str = "", password: str = "", token: str = "") -> Target:
    """Build an upload Target from QSettings-like storage (s.value(key, default))."""
    proto = str(s.value("upload/protocol", "") or "")
    if not proto:                                                  # settings saved by version 1.3 and older
        proto = "ftps" if s.value("upload/tls", "false") in (True, "true") else "ftp"
    default_port = DEFAULT_PORTS.get(proto, 21)
    try:
        port = int(s.value("upload/port", default_port))
    except (TypeError, ValueError):
        port = default_port
    return Target(host=str(s.value("upload/host", "")), port=port, user=str(s.value("upload/user", "")),
                  password=password, directory=str(s.value("upload/dir", "")),
                  filename=filename or str(s.value("upload/file", "")), protocol=proto,
                  key_file=str(s.value("upload/keyfile", "")), url=str(s.value("upload/url", "")),
                  method=str(s.value("upload/method", "PUT")), auth=str(s.value("upload/auth", "basic")),
                  token=token)


# ----------------------------------------------------------------------------- local backups
def backup_file(path: str, backup_dir: Optional[str] = None) -> Optional[str]:
    if not path or not os.path.exists(path):
        return None
    d = backup_dir or os.path.join(os.path.dirname(os.path.abspath(path)), "PRF Backups")
    os.makedirs(d, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(d, f"{os.path.basename(path)}.{stamp}.bak")
    shutil.copy2(path, dest)
    return dest


def write_backup_bytes(name: str, data: bytes, backup_dir: str) -> str:
    os.makedirs(backup_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(backup_dir, f"{name}.{stamp}.bak")
    with open(dest, "wb") as fh:
        fh.write(data)
    return dest

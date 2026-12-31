"""Martek PRF Studio v1.5.2 - TLS settings shared by every encrypted connection.

Certificates and host names are always checked. What this module changes is which certificates the
check starts from. Python on Windows trusts everything in the Windows "ROOT" and "CA" stores, expired
or not, and that breaks valid sites in two ways:

* An expired copy of a cross-signed certificate left in the "CA" store is chosen over the current copy
  that the server sends, so the connection fails with "certificate has expired".
* Windows adds some roots only when one of its own programs first needs them, so a root may be missing.

So expired certificates in the Windows stores are skipped, and Mozilla's root list (certifi, shipped
with the app) is trusted as well as the computer's own list.
"""
from __future__ import annotations

import datetime as dt
import ssl
import sys

import certifi
from cryptography import x509

SERVER_AUTH = ssl.Purpose.SERVER_AUTH.oid


def _expired(der: bytes) -> bool:
    try:
        return x509.load_der_x509_certificate(der).not_valid_after_utc < dt.datetime.now(dt.timezone.utc)
    except ValueError:          # an odd old certificate we cannot read: leave the decision to OpenSSL
        return False


def _load_windows_stores(ctx: ssl.SSLContext) -> None:
    for store in ("CA", "ROOT"):
        try:
            certs = ssl.enum_certificates(store)
        except OSError:
            continue
        for der, encoding, trust in certs:
            if encoding != "x509_asn" or not (trust is True or SERVER_AUTH in trust) or _expired(der):
                continue
            try:
                ctx.load_verify_locations(cadata=der)
            except ssl.SSLError:
                pass            # one unusable certificate must not block the others


def client_context() -> ssl.SSLContext:
    """A verifying client context (certificate and host name are required to be valid)."""
    # naming a cafile keeps create_default_context from loading the Windows stores itself
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.set_default_verify_paths()
    if sys.platform == "win32":
        _load_windows_stores(ctx)
    return ctx

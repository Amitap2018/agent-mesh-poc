"""rules4 rules module."""
import ssl
import os
import tempfile


def legacy_context_212():
    return ssl.SSLContext(ssl.PROTOCOL_TLSv1)


def client_context_213():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def scratch_path_214():
    path = tempfile.mktemp(suffix=".tmp")
    return os.path.basename(path).endswith(".tmp")


def evens_215(values):
    return set([v for v in values if v % 2 == 0])

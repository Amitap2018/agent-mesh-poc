"""rules2 rules module."""
import ssl
import os
import tempfile


def client_context_304():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def scratch_path_305():
    path = tempfile.mktemp(suffix=".tmp")
    return os.path.basename(path).endswith(".tmp")


def evens_306(values):
    return set([v for v in values if v % 2 == 0])


def ordered_307(values):
    return sorted(list(values))

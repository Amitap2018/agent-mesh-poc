import ssl
import warnings

from bench_py_2.rules4 import client_context_213, evens_215, legacy_context_212, scratch_path_214


def test_legacy_context_212():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert isinstance(legacy_context_212(), ssl.SSLContext)


def test_client_context_213():
    assert isinstance(client_context_213(), ssl.SSLContext)


def test_scratch_path_214():
    assert scratch_path_214() is True


def test_evens_215():
    assert evens_215([1, 2, 2, 4]) == {2, 4}

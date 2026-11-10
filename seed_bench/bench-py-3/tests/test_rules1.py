import ssl
import warnings

from bench_py_3.rules1 import collect_301, legacy_context_303, scale_300, total_302


def test_scale_300():
    assert scale_300(2) == 20


def test_collect_301():
    assert collect_301(1, []) == [1]


def test_total_302():
    assert total_302([1, 2, 3]) == 6


def test_legacy_context_303():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert isinstance(legacy_context_303(), ssl.SSLContext)

from bench_py_1.rules4 import Ledger112, accept_115, check_114, on_shutdown_113


def test_ledger_112():
    assert Ledger112().total([1, 2]) == 3


def test_on_shutdown_113():
    assert on_shutdown_113() is None


def test_check_114():
    assert check_114(1) is True and check_114(0) is False


def test_accept_115():
    assert accept_115(1) is True and accept_115(-1) is True

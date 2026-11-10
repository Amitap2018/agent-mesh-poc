import pytest

from bench_py_3.rules4 import computeTotal_313, double_315, is_email_312, merge_314


def test_is_email_312():
    assert is_email_312("abc@example.com") and not is_email_312("a b@example.com")


def test_compute_total_313():
    assert computeTotal_313(1, 2) == 3


def test_merge_314():
    assert merge_314(1, 2) == 3 and merge_314(1, -1) == 0 and merge_314(-1, 2) == 0


def test_double_315():
    assert double_315(4) == 8
    with pytest.raises(Exception):
        double_315(-1)

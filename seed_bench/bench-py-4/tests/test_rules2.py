import pytest

from bench_py_4.rules2 import bump_407, computeTotal_404, double_406, merge_405


def test_compute_total_404():
    assert computeTotal_404(1, 2) == 3


def test_merge_405():
    assert merge_405(1, 2) == 3 and merge_405(1, -1) == 0 and merge_405(-1, 2) == 0


def test_double_406():
    assert double_406(4) == 8
    with pytest.raises(Exception):
        double_406(-1)


def test_bump_407():
    assert bump_407(1) == 2

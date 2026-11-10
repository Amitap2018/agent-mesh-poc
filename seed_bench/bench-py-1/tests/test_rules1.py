import pytest

from bench_py_1.rules1 import bump_102, double_101, merge_100, size_label_103


def test_merge_100():
    assert merge_100(1, 2) == 3 and merge_100(1, -1) == 0 and merge_100(-1, 2) == 0


def test_double_101():
    assert double_101(4) == 8
    with pytest.raises(Exception):
        double_101(-1)


def test_bump_102():
    assert bump_102(1) == 2


def test_size_label_103():
    assert size_label_103(50) == "large" and size_label_103(1) == "large"

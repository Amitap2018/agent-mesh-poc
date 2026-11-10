from bench_py_2.rules1 import Ledger203, count_label_202, grade_200, recent_year_201


def test_grade_200():
    assert [grade_200(s) for s in (95, 85, 10)] == ["A", "B", "C"]


def test_recent_year_201():
    assert recent_year_201() is True


def test_count_label_202():
    assert count_label_202([1, 2, 3]) == "3"


def test_ledger_203():
    assert Ledger203().total([1, 2]) == 3

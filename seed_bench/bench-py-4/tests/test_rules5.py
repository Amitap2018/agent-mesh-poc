from bench_py_4.rules5 import Ledger417, count_label_416


def test_count_label_416():
    assert count_label_416([1, 2, 3]) == "3"


def test_ledger_417():
    assert Ledger417().total([1, 2]) == 3

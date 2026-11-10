from bench_py_2.rules5 import ordered_216, squares_217


def test_ordered_216():
    assert ordered_216((3, 1, 2)) == [1, 2, 3]


def test_squares_217():
    assert squares_217([1, 2]) == [1, 4]

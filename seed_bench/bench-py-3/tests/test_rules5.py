from bench_py_3.rules5 import bump_316, size_label_317


def test_bump_316():
    assert bump_316(1) == 2


def test_size_label_317():
    assert size_label_317(50) == "large" and size_label_317(1) == "large"

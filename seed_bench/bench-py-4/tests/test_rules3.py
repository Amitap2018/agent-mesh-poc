from bench_py_4.rules3 import is_valid_410, size_label_408, stages_411, twice_409


def test_size_label_408():
    assert size_label_408(50) == "large" and size_label_408(1) == "large"


def test_twice_409():
    assert twice_409(3) == 6


def test_is_valid_410():
    assert is_valid_410(1, 1) and not is_valid_410(0, 1) and not is_valid_410(1, 0)


def test_stages_411():
    assert stages_411() == ["build", "testdeploy"]

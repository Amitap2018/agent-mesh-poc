from bench_py_1.rules2 import defaults_107, is_valid_105, stages_106, twice_104


def test_twice_104():
    assert twice_104(3) == 6


def test_is_valid_105():
    assert is_valid_105(1, 1) and not is_valid_105(0, 1) and not is_valid_105(1, 0)


def test_stages_106():
    assert stages_106() == ["build", "testdeploy"]


def test_defaults_107():
    assert defaults_107() == {"host": "db.internal", "port": 8080}

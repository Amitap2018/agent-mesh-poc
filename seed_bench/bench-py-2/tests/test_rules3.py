from bench_py_2.rules3 import banner_208, collect_210, scale_209, total_211


def test_banner_208():
    assert banner_208() == "service ready"


def test_scale_209():
    assert scale_209(2) == 20


def test_collect_210():
    assert collect_210(1, []) == [1]


def test_total_211():
    assert total_211([1, 2, 3]) == 6

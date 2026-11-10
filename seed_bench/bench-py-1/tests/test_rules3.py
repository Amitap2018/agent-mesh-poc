from bench_py_1.rules3 import count_label_111, grade_109, hypot_108, recent_year_110


def test_hypot_108():
    assert hypot_108(3, 4) == 5.0


def test_grade_109():
    assert [grade_109(s) for s in (95, 85, 10)] == ["A", "B", "C"]


def test_recent_year_110():
    assert recent_year_110() is True


def test_count_label_111():
    assert count_label_111([1, 2, 3]) == "3"

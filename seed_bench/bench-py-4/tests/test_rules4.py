from bench_py_4.rules4 import defaults_412, grade_414, hypot_413, recent_year_415


def test_defaults_412():
    assert defaults_412() == {"host": "db.internal", "port": 8080}


def test_hypot_413():
    assert hypot_413(3, 4) == 5.0


def test_grade_414():
    assert [grade_414(s) for s in (95, 85, 10)] == ["A", "B", "C"]


def test_recent_year_415():
    assert recent_year_415() is True

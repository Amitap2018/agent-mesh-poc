from bench_py_3.rules3 import flagged_311, has_code_309, squares_308, vowel_start_310


def test_squares_308():
    assert squares_308([1, 2]) == [1, 4]


def test_has_code_309():
    assert has_code_309("ABC-12") and not has_code_309("12-ABC")


def test_vowel_start_310():
    assert vowel_start_310("apple") and not vowel_start_310("pear")


def test_flagged_311():
    assert flagged_311("ERROR x") and flagged_311("x WARN") and flagged_311("x ERROR WARN")
    assert not flagged_311("x ERROR y")

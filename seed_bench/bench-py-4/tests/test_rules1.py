from bench_py_4.rules1 import flagged_402, has_code_400, is_email_403, vowel_start_401


def test_has_code_400():
    assert has_code_400("ABC-12") and not has_code_400("12-ABC")


def test_vowel_start_401():
    assert vowel_start_401("apple") and not vowel_start_401("pear")


def test_flagged_402():
    assert flagged_402("ERROR x") and flagged_402("x WARN") and flagged_402("x ERROR WARN")
    assert not flagged_402("x ERROR y")


def test_is_email_403():
    assert is_email_403("abc@example.com") and not is_email_403("a b@example.com")

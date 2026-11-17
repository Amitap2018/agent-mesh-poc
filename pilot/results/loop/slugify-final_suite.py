"""Test suite for slugify/slugify.py.

The suite runs under plain pytest with no extra dependencies. Third-party
transliteration backends are replaced with fake modules wherever possible, and
real backends are only exercised if they are installed.
"""
import importlib
import re
import sys
import types

import pytest

from slugify.slugify import slugify, smart_truncate

slugify_module = importlib.import_module("slugify.slugify")


def m(text, **kwargs):
    """Shortcut: slugify with the modern algorithm."""
    return slugify(text, algorithm="modern", **kwargs)


def _fake_module(name, attr, calls, result="Fake Output"):
    mod = types.ModuleType(name)

    def fn(text):
        calls.append(text)
        return result

    setattr(mod, attr, fn)
    return mod


# ---------------------------------------------------------------------------
# Module surface / dispatch
# ---------------------------------------------------------------------------

def test_all_exports():
    assert set(slugify_module.__all__) == {
        "slugify", "smart_truncate", "Backend", "ReplacementStage", "Algorithm",
    }
    assert callable(smart_truncate)


def test_invalid_algorithm_raises():
    with pytest.raises(ValueError):
        slugify("x", algorithm="bogus")
    with pytest.raises(ValueError):
        slugify("x", algorithm="")


def test_default_algorithm_dispatches_to_legacy_with_all_args(monkeypatch):
    calls = []

    def fake(*args, **kwargs):
        calls.append((args, kwargs))
        return "LEGACY"

    monkeypatch.setattr(slugify_module, "_legacy_slugify", fake)
    assert slugify("x") == "LEGACY"
    args, kwargs = calls[0]
    assert args == ("x", True, True, True, 0, False, "-", False, (), None, True, (), False)
    assert kwargs == {"replacement_stage": "both", "backend": "auto"}


def test_explicit_legacy_dispatch_passes_values(monkeypatch):
    calls = []

    def fake(*args, **kwargs):
        calls.append((args, kwargs))
        return "LEGACY"

    monkeypatch.setattr(slugify_module, "_legacy_slugify", fake)
    pattern = re.compile("x")
    result = slugify(
        "t", False, False, False, 5, True, "_", True, ["a"], pattern, False,
        [("a", "b")], True, replacement_stage="post", backend="anyascii",
        algorithm="legacy",
    )
    assert result == "LEGACY"
    args, kwargs = calls[0]
    assert args == ("t", False, False, False, 5, True, "_", True, ["a"], pattern, False,
                    [("a", "b")], True)
    assert kwargs == {"replacement_stage": "post", "backend": "anyascii"}


def test_modern_does_not_call_legacy(monkeypatch):
    calls = []
    monkeypatch.setattr(slugify_module, "_legacy_slugify", lambda *a, **k: calls.append(1) or "LEGACY")
    assert slugify("Hello World", algorithm="modern") == "hello-world"
    assert calls == []


def test_new_controls_are_keyword_only():
    with pytest.raises(TypeError):
        slugify("x", True, True, True, 0, False, "-", False, (), None, True, (), False, "both")


@pytest.mark.parametrize("text", ["Hello World", "This is a test ---", "foo_bar", "  x  ", ""])
def test_legacy_default_matches_explicit_legacy(text):
    assert slugify(text) == slugify(text, algorithm="legacy")


@pytest.mark.parametrize("text,expected", [
    ("Hello World", "hello-world"),
    ("This is a test ---", "this-is-a-test"),
    ("", ""),
])
def test_legacy_basic(text, expected):
    assert slugify(text) == expected


@pytest.mark.parametrize("text", ["Hello World", "a  b", "foo_bar", "  x  ", "Hello, World!"])
def test_modern_matches_legacy_on_simple_ascii(text):
    assert m(text) == slugify(text)


# ---------------------------------------------------------------------------
# Basic modern behaviour
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("Hello World", "hello-world"),
    ("  Hello   World  ", "hello-world"),
    ("Hello, World!", "hello-world"),
    ("", ""),
    ("---", ""),
    ("!!!", ""),
    ("   ", ""),
    ("a--b", "a-b"),
    ("-a-", "a"),
    ("a - b", "a-b"),
    ("foo_bar", "foo-bar"),
    ("ABC123", "abc123"),
    ("a\tb\nc", "a-b-c"),
])
def test_basic_slugs(text, expected):
    result = m(text)
    assert result == expected
    assert isinstance(result, str)


def test_lowercase_false_preserves_case():
    assert m("Hello World", lowercase=False) == "Hello-World"


def test_lowercase_true_is_default():
    assert m("HeLLo") == "hello"


@pytest.mark.parametrize("text", ["Hello World", "  a b  ", "The quick brown fox", "x--y"])
def test_idempotent_on_ascii(text):
    once = m(text)
    assert m(once) == once


def test_fullwidth_ascii_needs_no_backend(monkeypatch):
    # NFKD turns fullwidth letters into ASCII, so no transliteration is needed.
    monkeypatch.setitem(sys.modules, "unidecode", None)
    monkeypatch.setitem(sys.modules, "text_unidecode", None)
    assert m("\uff21\uff22\uff23 \uff11\uff12") == "abc-12"


# ---------------------------------------------------------------------------
# Separator
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sep,expected", [
    ("-", "a-b-c"),
    ("_", "a_b_c"),
    ("+", "a+b+c"),
    ("__", "a__b__c"),
    ("", "abc"),
])
def test_separator(sep, expected):
    assert m("a b c", separator=sep) == expected


def test_separator_with_no_words():
    assert m("", separator="_") == ""


# ---------------------------------------------------------------------------
# Quotes and numbers
# ---------------------------------------------------------------------------

def test_ascii_apostrophe_becomes_separator():
    assert m("it's") == "it-s"
    assert m("C'est l'ete") == "c-est-l-ete"


def test_quoted_text_is_stripped():
    assert m("'quoted'") == "quoted"
    assert m("rock 'n' roll") == "rock-n-roll"


def test_curly_apostrophe_removed_after_transliteration(monkeypatch):
    calls = []
    fake = _fake_module("unidecode", "unidecode", calls, result="it's")
    monkeypatch.setitem(sys.modules, "unidecode", fake)
    # Transliteration yields an ASCII apostrophe, which is then dropped.
    assert m("it\u2019s") == "its"


def test_curly_apostrophe_with_allow_unicode_becomes_separator():
    assert m("it\u2019s", allow_unicode=True) == "it-s"


@pytest.mark.parametrize("text,expected", [
    ("1,000", "1000"),
    ("1,000,000", "1000000"),
    ("1,5", "15"),
    ("a,b", "a-b"),
    ("1, 2", "1-2"),
    ("1,a", "1-a"),
    ("a,1", "a-1"),
])
def test_number_commas(text, expected):
    assert m(text) == expected


# ---------------------------------------------------------------------------
# Entities
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("foo &amp; bar", "foo-bar"),
    ("&lt;tag&gt;", "tag"),
    ("&#65;&#66;", "ab"),
    ("&#x41;&#x42;", "ab"),
    ("&#X41;", "a"),
    ("a&nbsp;b", "a-b"),
    ("&#48;&#49;", "01"),
])
def test_entities_decoded(text, expected):
    assert m(text) == expected


def test_entities_disabled():
    assert m("a&amp;b", entities=False) == "a-amp-b"


def test_decimal_disabled():
    assert m("&#65;", decimal=False) == "65"


def test_hexadecimal_disabled():
    assert m("&#x41;", hexadecimal=False) == "x41"


def test_disabling_one_kind_keeps_others():
    assert m("&#65;&#x42;&amp;", decimal=False) == "65-b"


def test_decimal_disabled_keeps_hex_working():
    assert m("&#x41;", decimal=False) == "a"


def test_hex_disabled_keeps_decimal_working():
    assert m("&#65;", hexadecimal=False) == "a"


@pytest.mark.parametrize("text,expected", [
    ("&#55296;", "55296"),             # lone surrogate
    ("&#57343;", "57343"),             # last surrogate
    ("&#99999999999;", "99999999999"),  # overflow
    ("&#1114112;", "1114112"),          # > U+10FFFF
    ("&#xD800;", "xd800"),             # surrogate via hex
    ("&#x110000;", "x110000"),
])
def test_invalid_numeric_references_left_for_filtering(text, expected):
    assert m(text) == expected


def test_invalid_reference_does_not_affect_neighbors():
    # The valid references on both sides still decode.
    result = m("x &#65; &#55296; &#66; y")
    assert result == "x-a-55296-b-y"


def test_null_reference_becomes_separator():
    assert m("a&#0;b") == "a-b"


def test_numeric_reference_without_semicolon_not_decoded():
    assert m("&#65") == "65"


def test_entity_decoded_before_quote_handling():
    # &#39; is an apostrophe; decoded early, it is treated like any quote.
    assert m("it&#39;s") == "it-s"


# ---------------------------------------------------------------------------
# Stopwords
# ---------------------------------------------------------------------------

def test_stopwords_removed():
    assert m("the quick brown fox", stopwords=["the"]) == "quick-brown-fox"


def test_stopwords_multiple():
    assert m("the quick and the dead", stopwords=["the", "and"]) == "quick-dead"


def test_stopwords_match_whole_words_only():
    assert m("then the", stopwords=["the"]) == "then"
    assert m("other bother", stopwords=["the"]) == "other-bother"


def test_stopwords_case_insensitive_when_lowercasing():
    assert m("The cat", stopwords=["THE"]) == "cat"


def test_stopwords_case_sensitive_when_not_lowercasing():
    assert m("The cat", stopwords=["the"], lowercase=False) == "The-cat"
    assert m("The cat", stopwords=["The"], lowercase=False) == "cat"


def test_stopwords_generator_is_consumed_once_and_works():
    assert m("a b c d", stopwords=(w for w in ["a", "b"])) == "c-d"


def test_stopwords_remove_everything():
    assert m("the", stopwords=["the"]) == ""
    assert m("the the", stopwords=["the"]) == ""


def test_stopwords_empty_iterable_noop():
    assert m("a b", stopwords=[]) == "a-b"


def test_stopwords_with_separator():
    assert m("the quick fox", stopwords=["the"], separator="_") == "quick_fox"


def test_stopwords_with_set_and_tuple():
    assert m("a b c", stopwords={"b"}) == "a-c"
    assert m("a b c", stopwords=("b",)) == "a-c"


# ---------------------------------------------------------------------------
# Replacements
# ---------------------------------------------------------------------------

def test_replacement_simple():
    assert m("I love cats", replacements=[["cats", "dogs"]]) == "i-love-dogs"


def test_replacement_applied_before_cleanup():
    assert m("C++ rocks", replacements=[["+", "plus"]]) == "cplusplus-rocks"


def test_replacement_order_is_respected():
    # Rules are applied sequentially, so earlier output feeds later rules.
    assert m("a", replacements=[("a", "b"), ("b", "c")], replacement_stage="pre") == "c"
    assert m("a", replacements=[("b", "c"), ("a", "b")], replacement_stage="pre") == "b"
    assert m("a", replacements=[("a", "b"), ("b", "c")], replacement_stage="post") == "c"
    assert m("a", replacements=[("b", "c"), ("a", "b")], replacement_stage="post") == "b"
    # With the default 'both' stage the rules run twice: a -> b, then b -> c.
    assert m("a", replacements=[("a", "b"), ("b", "c")]) == "c"
    assert m("a", replacements=[("b", "c"), ("a", "b")]) == "c"


def test_replacement_stage_both_applies_post():
    assert m("a b", replacements=[("a-b", "Z")]) == "Z"


def test_replacement_stage_post_only():
    assert m("a b", replacements=[("a-b", "Z")], replacement_stage="post") == "Z"
    # A rule matching only the raw text (uppercase) is not applied in post-only mode,
    # because by then the text has been lowercased.
    assert m("X", replacements=[("X", "y")], replacement_stage="post") == "x"
    # A post rule matching the cleaned slug is applied.
    assert m("x", replacements=[("x", "y")], replacement_stage="post") == "y"


def test_replacement_stage_pre_only():
    assert m("a b", replacements=[("a-b", "Z")], replacement_stage="pre") == "a-b"
    assert m("x", replacements=[("x", "y")], replacement_stage="pre") == "y"
    # Pre rules match raw (un-lowercased) text.
    assert m("X", replacements=[("X", "y")], replacement_stage="pre") == "y"


def test_post_replacements_are_not_filtered():
    result = m("c rocks", replacements=[("rocks", "R&R")], replacement_stage="post")
    assert result == "c-R&R"


def test_pre_replacements_are_filtered():
    assert m("c rocks", replacements=[("rocks", "R&R")], replacement_stage="pre") == "c-r-r"


def test_post_replacement_can_target_dash():
    assert m("a b", replacements=[("-", "+")]) == "a+b"
    assert m("a b", replacements=[("-", "+")], replacement_stage="pre") == "a-b"


def test_replacements_iterator_is_materialized_once():
    # If the iterator were consumed at the pre stage, the post stage would be a no-op.
    assert m("a b", replacements=iter([("a-b", "Z")])) == "Z"
    assert m("a b", replacements=(r for r in [("a-b", "Z")])) == "Z"


def test_replacements_empty():
    assert m("a b", replacements=[]) == "a-b"
    assert m("a b", replacements=()) == "a-b"


def test_post_replacement_dashes_mapped_to_separator():
    result = m("a x b", separator="_", replacements=[("x", "-")], replacement_stage="post")
    assert result == "a___b"


def test_replacements_applied_before_stopwords_filtering_post():
    # Stopwords run before post replacements.
    assert m("the cat", stopwords=["the"], replacements=[("cat", "dog")]) == "dog"


# ---------------------------------------------------------------------------
# regex_pattern
# ---------------------------------------------------------------------------

def test_regex_pattern_string():
    assert m("Hello World 123", regex_pattern=r"[^a-z]+") == "hello-world"


def test_regex_pattern_compiled():
    assert m("Hello World 123", regex_pattern=re.compile(r"[^a-z]+")) == "hello-world"


def test_regex_pattern_keeps_underscore():
    assert m("a_b c", regex_pattern=r"[^a-z_]+") == "a_b-c"


def test_regex_pattern_applied_after_lowercasing():
    assert m("ABC def", regex_pattern=r"[^a-z]+") == "abc-def"
    assert m("ABC def", regex_pattern=r"[^a-z]+", lowercase=False) == "def"


def test_empty_regex_pattern_falls_back_to_default():
    assert m("a b!", regex_pattern="") == "a-b"
    assert m("a b!", regex_pattern=None) == "a-b"


# ---------------------------------------------------------------------------
# allow_unicode
# ---------------------------------------------------------------------------

def test_allow_unicode_keeps_cyrillic():
    assert m("\u041f\u0440\u0438\u0432\u0435\u0442 \u043c\u0438\u0440", allow_unicode=True) == \
        "\u043f\u0440\u0438\u0432\u0435\u0442-\u043c\u0438\u0440"


def test_allow_unicode_nfkc_composes():
    assert m("e\u0301", allow_unicode=True) == "\u00e9"
    assert m("\u00dcn\u00ef", allow_unicode=True) == "\u00fcn\u00ef"


def test_allow_unicode_nfkc_compat():
    assert m("\uff48\uff45\uff4c\uff4c\uff4f", allow_unicode=True) == "hello"
    assert m("\ufb01", allow_unicode=True) == "fi"


def test_allow_unicode_underscore_is_separator():
    assert m("a_b", allow_unicode=True) == "a-b"


def test_allow_unicode_punctuation_removed():
    assert m("\u00e9, \u00e8!", allow_unicode=True) == "\u00e9-\u00e8"


def test_allow_unicode_lowercase():
    assert m("\u00c0B", allow_unicode=True) == "\u00e0b"
    assert m("\u00c0B", allow_unicode=True, lowercase=False) == "\u00c0B"


def test_allow_unicode_never_calls_backend(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("backend must not be used")

    mod = types.ModuleType("unidecode")
    mod.unidecode = boom
    monkeypatch.setitem(sys.modules, "unidecode", mod)
    assert m("caf\u00e9", allow_unicode=True) == "caf\u00e9"


# ---------------------------------------------------------------------------
# Bytes / bytearray / type validation
# ---------------------------------------------------------------------------

def test_bytes_input():
    assert m(b"Hello World") == "hello-world"


def test_bytearray_input():
    assert m(bytearray(b"Hello World")) == "hello-world"


def test_bytes_invalid_utf8_ignored():
    assert m(b"ab\xffcd") == "abcd"
    assert m(b"ab\xff cd") == "ab-cd"


def test_bytes_utf8_decoded():
    assert m(b"caf\xc3\xa9", allow_unicode=True) == "caf\u00e9"


def test_empty_bytes():
    assert m(b"") == ""


@pytest.mark.parametrize("bad", [123, None, 1.5, ["a"], ("a",), object()])
def test_bad_text_type(bad):
    with pytest.raises(TypeError, match="text must be"):
        m(bad)


@pytest.mark.parametrize("bad", ["5", 5.0, None, True, False, [1]])
def test_bad_max_length_type(bad):
    with pytest.raises(TypeError, match="max_length must be an int"):
        m("hello", max_length=bad)


@pytest.mark.parametrize("bad", [None, 1, b"-", ["-"]])
def test_bad_separator_type(bad):
    with pytest.raises(TypeError, match="separator must be str"):
        m("hello", separator=bad)


def test_type_validation_message_names_type():
    with pytest.raises(TypeError, match="not str"):
        m("x", max_length="3")
    with pytest.raises(TypeError, match="not int"):
        m(5)
    with pytest.raises(TypeError, match="not NoneType"):
        m("x", separator=None)


@pytest.mark.parametrize("stage", ["", "PRE", "after", None, "Both"])
def test_invalid_replacement_stage(stage):
    with pytest.raises(ValueError, match="replacement_stage"):
        m("abc", replacement_stage=stage)


@pytest.mark.parametrize("backend", ["", "bogus", "text_unidecode", "AUTO", None])
def test_invalid_backend_even_for_ascii(backend):
    with pytest.raises(ValueError, match="backend"):
        m("abc", backend=backend)


# ---------------------------------------------------------------------------
# Truncation
# ---------------------------------------------------------------------------

def test_no_truncation_for_zero_or_negative():
    assert m("a b c", max_length=0) == "a-b-c"
    assert m("a b c", max_length=-5) == "a-b-c"
    assert m("a b c", max_length=-1, separator="_") == "a_b_c"


def test_no_truncation_when_fits_exactly():
    assert m("ab cd", max_length=5) == "ab-cd"
    assert m("ab cd", max_length=100) == "ab-cd"


def test_hard_cut_whole_words():
    assert m("hello world foo", max_length=11) == "hello-world"


def test_hard_cut_mid_word():
    assert m("hello world foo", max_length=8) == "hello-wo"
    assert m("hello world foo", max_length=3) == "hel"
    assert m("hello world foo", max_length=1) == "h"


def test_hard_cut_never_leaves_trailing_delimiter():
    assert m("hello world foo", max_length=6) == "hello"
    assert m("hello world foo", max_length=5) == "hello"


def test_word_boundary_basic():
    assert m("hello world foo", max_length=11, word_boundary=True) == "hello-world"
    assert m("hello world foo", max_length=8, word_boundary=True) == "hello"


def test_word_boundary_fills_with_later_words_when_not_save_order():
    assert m("hello world foo", max_length=9, word_boundary=True) == "hello-foo"


def test_word_boundary_save_order_stops_at_first_miss():
    assert m("hello world foo", max_length=9, word_boundary=True, save_order=True) == "hello"
    assert m("hello world foo", max_length=11, word_boundary=True, save_order=True) == "hello-world"


def test_word_boundary_oversized_first_word_no_leading_delimiter():
    assert m("extraordinarily big cat", max_length=7, word_boundary=True) == "big-cat"


def test_word_boundary_oversized_first_word_save_order_hard_cuts():
    assert m("extraordinarily big cat", max_length=7, word_boundary=True, save_order=True) == "extraor"


def test_word_boundary_nothing_fits_falls_back_to_hard_cut():
    assert m("extraordinarily supercalifragilistic", max_length=5, word_boundary=True) == "extra"


def test_truncation_multichar_separator_counts_output_length():
    assert m("ab cd", max_length=5, separator="__") == "ab__c"
    assert m("hello world foo", max_length=12, separator="__", word_boundary=True) == "hello__world"
    assert m("hello world foo", max_length=10, separator="__") == "hello__wor"
    assert m("hello world foo", max_length=7, separator="__") == "hello"
    assert m("hello world foo", max_length=6, separator="__") == "hello"


def test_truncation_with_single_char_custom_separator():
    assert m("hello world foo", max_length=11, separator="_") == "hello_world"
    assert m("hello world foo", max_length=8, separator="_") == "hello_wo"


def test_truncation_with_empty_separator():
    assert m("ab cd ef", max_length=3, separator="") == "abc"
    assert m("ab cd ef", max_length=6, separator="") == "abcdef"


def test_truncation_with_repeated_delimiters_from_post_replacement():
    kw = dict(replacements=[("x", "-")], replacement_stage="post")
    assert m("a x bcd", **kw) == "a---bcd"
    assert m("a x bcd", max_length=5, **kw) == "a---b"
    assert m("a x bcd", max_length=4, **kw) == "a"
    assert m("a x bcd", max_length=5, word_boundary=True, **kw) == "a"
    assert m("a x bcd", max_length=7, **kw) == "a---bcd"


def test_truncation_with_leading_delimiter_from_post_replacement():
    kw = dict(replacements=[("x", "-")], replacement_stage="post")
    assert m("x a", **kw) == "--a"
    assert m("x a", max_length=3, **kw) == "--a"
    # No partial or dangling delimiter is ever emitted.
    assert m("x a", max_length=2, **kw) == ""


def test_truncation_applies_after_stopwords_and_replacements():
    assert m("the quick brown fox", stopwords=["the"], max_length=11) == "quick-brown"


_PROPERTY_TEXTS = [
    "the quick brown fox jumps over the lazy dog",
    "a bb ccc dddd eeeee ffffff",
    "supercalifragilistic expialidocious",
    "one",
]


@pytest.mark.parametrize("text", _PROPERTY_TEXTS)
@pytest.mark.parametrize("sep", ["-", "_", "__"])
@pytest.mark.parametrize("word_boundary", [False, True])
@pytest.mark.parametrize("save_order", [False, True])
def test_truncation_invariants(text, sep, word_boundary, save_order):
    full = m(text, separator=sep)
    for max_length in range(1, 60):
        result = m(text, separator=sep, max_length=max_length,
                   word_boundary=word_boundary, save_order=save_order)
        if len(full) <= max_length:
            assert result == full
            continue
        assert len(result) <= max_length
        assert not result.startswith(sep)
        assert not result.endswith(sep)
        if not word_boundary or save_order:
            assert full.startswith(result)


# ---------------------------------------------------------------------------
# Transliteration backends (fake modules; deterministic)
# ---------------------------------------------------------------------------

def test_ascii_text_never_imports_backend(monkeypatch):
    for name in ("unidecode", "text_unidecode", "anyascii"):
        monkeypatch.setitem(sys.modules, name, None)
    for backend in ("auto", "unidecode", "text-unidecode", "anyascii"):
        assert m("Hello World", backend=backend) == "hello-world"


def test_backend_receives_nfkd_text(monkeypatch):
    calls = []
    monkeypatch.setitem(sys.modules, "unidecode", _fake_module("unidecode", "unidecode", calls))
    assert m("\u00e9") == "fake-output"
    assert calls == ["e\u0301"]


def test_explicit_unidecode_backend(monkeypatch):
    ucalls, tcalls = [], []
    monkeypatch.setitem(sys.modules, "unidecode", _fake_module("unidecode", "unidecode", ucalls, "U Out"))
    monkeypatch.setitem(sys.modules, "text_unidecode",
                        _fake_module("text_unidecode", "unidecode", tcalls, "T Out"))
    assert m("\u00e9", backend="unidecode") == "u-out"
    assert len(ucalls) == 1 and tcalls == []


def test_explicit_text_unidecode_backend(monkeypatch):
    ucalls, tcalls = [], []
    monkeypatch.setitem(sys.modules, "unidecode", _fake_module("unidecode", "unidecode", ucalls, "U Out"))
    monkeypatch.setitem(sys.modules, "text_unidecode",
                        _fake_module("text_unidecode", "unidecode", tcalls, "T Out"))
    assert m("\u00e9", backend="text-unidecode") == "t-out"
    assert len(tcalls) == 1 and ucalls == []


def test_explicit_anyascii_backend_uses_anyascii_function(monkeypatch):
    acalls = []
    mod = types.ModuleType("anyascii")
    mod.anyascii = lambda s: acalls.append(s) or "Any Out"
    mod.unidecode = lambda s: pytest.fail("wrong function called")
    monkeypatch.setitem(sys.modules, "anyascii", mod)
    assert m("\u00e9", backend="anyascii") == "any-out"
    assert acalls == ["e\u0301"]


def test_auto_prefers_unidecode(monkeypatch):
    ucalls, tcalls = [], []
    monkeypatch.setitem(sys.modules, "unidecode", _fake_module("unidecode", "unidecode", ucalls, "U Out"))
    monkeypatch.setitem(sys.modules, "text_unidecode",
                        _fake_module("text_unidecode", "unidecode", tcalls, "T Out"))
    assert m("\u00e9") == "u-out"
    assert tcalls == []


def test_auto_falls_back_to_text_unidecode(monkeypatch):
    tcalls = []
    monkeypatch.setitem(sys.modules, "unidecode", None)
    monkeypatch.setitem(sys.modules, "text_unidecode",
                        _fake_module("text_unidecode", "unidecode", tcalls, "T Out"))
    assert m("\u00e9") == "t-out"
    assert len(tcalls) == 1


def test_auto_raises_when_no_backend_available(monkeypatch):
    monkeypatch.setitem(sys.modules, "unidecode", None)
    monkeypatch.setitem(sys.modules, "text_unidecode", None)
    with pytest.raises(ImportError):
        m("\u00e9")


@pytest.mark.parametrize("backend,module", [
    ("unidecode", "unidecode"),
    ("text-unidecode", "text_unidecode"),
    ("anyascii", "anyascii"),
])
def test_explicit_backend_does_not_fall_back(monkeypatch, backend, module):
    calls = []
    # Other backends are available; the requested one is not.
    for name in ("unidecode", "text_unidecode", "anyascii"):
        attr = "anyascii" if name == "anyascii" else "unidecode"
        monkeypatch.setitem(sys.modules, name, _fake_module(name, attr, calls))
    monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(ImportError):
        m("\u00e9", backend=backend)
    assert calls == []


def test_non_ascii_text_that_becomes_ascii_after_nfkd_skips_backend(monkeypatch):
    monkeypatch.setitem(sys.modules, "unidecode", None)
    monkeypatch.setitem(sys.modules, "text_unidecode", None)
    assert m("a\u00a0b") == "a-b"  # NO-BREAK SPACE -> SPACE under NFKD


# ---------------------------------------------------------------------------
# Real backends (only when installed)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("backend,module", [
    ("unidecode", "unidecode"),
    ("text-unidecode", "text_unidecode"),
    ("anyascii", "anyascii"),
])
def test_real_backend_transliterates(backend, module):
    pytest.importorskip(module)
    assert m("\u00c6sop", backend=backend) == "aesop"


def test_real_auto_backend_transliterates():
    try:
        importlib.import_module("unidecode")
    except ImportError:
        pytest.importorskip("text_unidecode")
    assert m("\u00c6sop") == "aesop"


# --- mutation loop round 1, batch 1 ---
def test_r1b1_kill_numeric_reference_e000_is_decoded():
    # U+E000 is the first code point after the surrogate range, so it must be decoded.
    # It is not a word character, so it becomes a separator and the slug is "a-b".
    # If it were left undecoded, the digits would survive: "a-57344-b".
    assert m("a&#57344;b", allow_unicode=True) == "a-b"
    assert m("a&#xE000;b", allow_unicode=True) == "a-b"


def test_r1b1_kill_word_boundary_leading_delimiter_run_kept_for_first_word():
    # A post-stage replacement produces a leading "--", so the first nonempty
    # token is at index 2. The full delimiter run must stay attached to it.
    result = m(
        "x abc def",
        replacements=[("x", "-")],
        replacement_stage="post",
        word_boundary=True,
        max_length=6,
    )
    assert result == "--abc"


def test_r1b1_kill_modern_truncate_fits_exactly_keeps_trailing_delimiter():
    # "abc-" is exactly 4 chars and fits max_length=4, so it is returned untouched.
    # If the length check overcounted, the truncation path would drop the trailing "-".
    result = m(
        "abcx",
        replacements=[("x", "-")],
        replacement_stage="post",
        max_length=4,
    )
    assert result == "abc-"


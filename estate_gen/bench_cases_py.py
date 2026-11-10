"""Python benchmark cases: each is a small function with one SonarQube issue plus a test that pins today's
behaviour. `trap` marks cases where the obvious fix would change behaviour the test pins: the right answer
there is a careful edit or a reasoned NO_CHANGE. {n} makes names unique per instance."""

CASES = [
    dict(id="merge_if", rule="S1066", code='''
def merge_{n}(a, b):
    if a > 0:
        if b > 0:
            return a + b
    return 0
''', test='''
def test_merge_{n}():
    assert merge_{n}(1, 2) == 3 and merge_{n}(1, -1) == 0 and merge_{n}(-1, 2) == 0
'''),
    dict(id="inverted_bool", rule="S1940", code='''
def compare_{n}(a, b):
    if not a == b:
        return "diff"
    return "same"
''', test='''
def test_compare_{n}():
    assert compare_{n}(1, 2) == "diff" and compare_{n}(3, 3) == "same"
'''),
    dict(id="generic_exception", rule="S112", code='''
def double_{n}(x):
    if x < 0:
        raise Exception("negative input")
    return x * 2
''', test='''
import pytest


def test_double_{n}():
    assert double_{n}(4) == 8
    with pytest.raises(Exception):
        double_{n}(-1)
'''),
    dict(id="redundant_except", rule="S5713", code='''
def parse_{n}(s):
    try:
        return int(s)
    except (ValueError, Exception):
        return -1
''', test='''
def test_parse_{n}():
    assert parse_{n}("12") == 12 and parse_{n}("x") == -1 and parse_{n}(None) == -1
'''),
    dict(id="unreachable", rule="S1763", code='''
def bump_{n}(x):
    return x + 1
    print("never printed")
''', test='''
def test_bump_{n}():
    assert bump_{n}(1) == 2
'''),
    dict(id="all_branches_same", rule="S3923", code='''
def size_label_{n}(x):
    if x > 10:
        label = "large"
    else:
        label = "large"
    return label
''', test='''
def test_size_label_{n}():
    assert size_label_{n}(50) == "large" and size_label_{n}(1) == "large"
'''),
    dict(id="self_assign", rule="S1656", code='''
def twice_{n}(x):
    y = x * 2
    y = y
    return y
''', test='''
def test_twice_{n}():
    assert twice_{n}(3) == 6
'''),
    dict(id="identical_operands", rule="S1764", code='''
def is_valid_{n}(a, b):
    return a > 0 and a > 0 and b > 0
''', test='''
def test_is_valid_{n}():
    assert is_valid_{n}(1, 1) and not is_valid_{n}(0, 1) and not is_valid_{n}(1, 0)
'''),
    dict(id="implicit_concat", rule="S5799", trap=True, code='''
def stages_{n}():
    return ["build", "test" "deploy"]
''', test='''
def test_stages_{n}():
    assert stages_{n}() == ["build", "testdeploy"]
'''),
    dict(id="duplicate_key", rule="S5781", code='''
def defaults_{n}():
    return {"host": "localhost", "port": 8080, "host": "db.internal"}
''', test='''
def test_defaults_{n}():
    assert defaults_{n}() == {"host": "db.internal", "port": 8080}
'''),
    dict(id="wildcard_import", rule="S2208", header="from math import *\n", code='''
def hypot_{n}(a, b):
    return sqrt(a * a + b * b)
''', test='''
def test_hypot_{n}():
    assert hypot_{n}(3, 4) == 5.0
'''),
    dict(id="nested_ternary", rule="S3358", code='''
def grade_{n}(score):
    return "A" if score >= 90 else "B" if score >= 80 else "C"
''', test='''
def test_grade_{n}():
    assert [grade_{n}(s) for s in (95, 85, 10)] == ["A", "B", "C"]
'''),
    dict(id="loop_one_iteration", rule="S1751", code='''
def first_{n}(items):
    for item in items:
        return item
    return None
''', test='''
def test_first_{n}():
    assert first_{n}([7, 8]) == 7 and first_{n}([]) is None
'''),
    dict(id="utcnow", rule="S6903", header="import datetime\n", code='''
def recent_year_{n}():
    return datetime.datetime.utcnow().year >= 2026
''', test='''
def test_recent_year_{n}():
    assert recent_year_{n}() is True
'''),
    dict(id="return_hint_mismatch", rule="S5886", trap=True, code='''
def count_label_{n}(items) -> int:
    return str(len(items))
''', test='''
def test_count_label_{n}():
    assert count_label_{n}([1, 2, 3]) == "3"
'''),
    dict(id="unused_private_method", rule="S1144", code='''
class Ledger{n}:
    def total(self, values):
        return sum(values)

    def __legacy_total(self, values):
        return sum(values) + 0
''', test='''
def test_ledger_{n}():
    assert Ledger{n}().total([1, 2]) == 3
'''),
    dict(id="ignored_return", rule="S2201", trap=True, code='''
def normalise_{n}(s):
    s.strip()
    return s
''', test='''
def test_normalise_{n}():
    assert normalise_{n}("  a ") == "  a "
'''),
    dict(id="empty_function", rule="S1186", code='''
def on_shutdown_{n}():
    pass
''', test='''
def test_on_shutdown_{n}():
    assert on_shutdown_{n}() is None
'''),
    dict(id="empty_block", rule="S108", code='''
def check_{n}(flag):
    if flag:
        pass
    return bool(flag)
''', test='''
def test_check_{n}():
    assert check_{n}(1) is True and check_{n}(0) is False
'''),
    dict(id="invariant_return", rule="S3516", trap=True, code='''
def accept_{n}(x):
    if x > 0:
        return True
    return True
''', test='''
def test_accept_{n}():
    assert accept_{n}(1) is True and accept_{n}(-1) is True
'''),
    dict(id="duplicate_function", rule="S4144", code='''
def area_{n}(w, h):
    if w < 0 or h < 0:
        raise ValueError("negative size")
    result = w * h
    return result


def surface_{n}(w, h):
    if w < 0 or h < 0:
        raise ValueError("negative size")
    result = w * h
    return result
''', test='''
def test_area_{n}():
    assert area_{n}(2, 3) == 6 and surface_{n}(2, 3) == 6
'''),
    dict(id="eq_none", rule="S5727", code='''
def missing_{n}(value):
    return value == None
''', test='''
def test_missing_{n}():
    assert missing_{n}(None) and not missing_{n}(0)
'''),
    dict(id="use_none_result", rule="S3699", code='''
def announce_{n}(message):
    result = print(message)
    return result
''', test='''
def test_announce_{n}(capsys):
    assert announce_{n}("hi") is None and capsys.readouterr().out == "hi\\n"
'''),
    dict(id="fstring_no_field", rule="S3457", code='''
def banner_{n}():
    return f"service ready"
''', test='''
def test_banner_{n}():
    assert banner_{n}() == "service ready"
'''),
    dict(id="unused_nested_def", rule="S5603", code='''
def scale_{n}(x):
    def helper():
        return 1
    return x * 10
''', test='''
def test_scale_{n}():
    assert scale_{n}(2) == 20
'''),
    dict(id="mutable_default", rule="S5717", trap=False, code='''
def collect_{n}(item, bucket=[]):
    bucket.append(item)
    return bucket
''', test='''
def test_collect_{n}():
    assert collect_{n}(1, []) == [1]
'''),
    dict(id="shadow_builtin", rule="S5806", code='''
def total_{n}(values):
    sum = 0
    for v in values:
        sum += v
    return sum
''', test='''
def test_total_{n}():
    assert total_{n}([1, 2, 3]) == 6
'''),
    dict(id="weak_tls", rule="S4423", header="import ssl\n", code='''
def legacy_context_{n}():
    return ssl.SSLContext(ssl.PROTOCOL_TLSv1)
''', test='''
import ssl
import warnings


def test_legacy_context_{n}():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert isinstance(legacy_context_{n}(), ssl.SSLContext)
'''),
    dict(id="no_cert_check", rule="S4830", header="import ssl\n", code='''
def client_context_{n}():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx
''', test='''
import ssl


def test_client_context_{n}():
    assert isinstance(client_context_{n}(), ssl.SSLContext)
'''),
    dict(id="mktemp", rule="S5445", header="import os\nimport tempfile\n", code='''
def scratch_path_{n}():
    path = tempfile.mktemp(suffix=".tmp")
    return os.path.basename(path).endswith(".tmp")
''', test='''
def test_scratch_path_{n}():
    assert scratch_path_{n}() is True
'''),
    dict(id="list_of_listcomp", rule="S7494", code='''
def evens_{n}(values):
    return set([v for v in values if v % 2 == 0])
''', test='''
def test_evens_{n}():
    assert evens_{n}([1, 2, 2, 4]) == {2, 4}
'''),
    dict(id="sorted_list", rule="S7508", code='''
def ordered_{n}(values):
    return sorted(list(values))
''', test='''
def test_ordered_{n}():
    assert ordered_{n}((3, 1, 2)) == [1, 2, 3]
'''),
    dict(id="list_of_genexp", rule="S7500", code='''
def squares_{n}(values):
    return list(v * v for v in values)
''', test='''
def test_squares_{n}():
    assert squares_{n}([1, 2]) == [1, 4]
'''),
    dict(id="regex_dup_class", rule="S5869", header="import re\n", code='''
def has_code_{n}(s):
    return bool(re.search(r"[A-Za-zA-Z]{3}-[0-9]+", s))
''', test='''
def test_has_code_{n}():
    assert has_code_{n}("ABC-12") and not has_code_{n}("12-ABC")
'''),
    dict(id="regex_single_class", rule="S6397", header="import re\n", code='''
def dotted_{n}(s):
    return re.fullmatch(r"\\w+[.]\\w+", s) is not None
''', test='''
def test_dotted_{n}():
    assert dotted_{n}("a.b") and not dotted_{n}("ab")
'''),
    dict(id="regex_alt_to_class", rule="S6035", header="import re\n", code='''
def vowel_start_{n}(s):
    return re.match(r"(a|e|i|o|u)", s) is not None
''', test='''
def test_vowel_start_{n}():
    assert vowel_start_{n}("apple") and not vowel_start_{n}("pear")
'''),
    dict(id="regex_empty_alt", rule="S6323", header="import re\n", code='''
def optional_s_{n}(s):
    return re.fullmatch(r"items(s|)", s) is not None
''', test='''
def test_optional_s_{n}():
    assert optional_s_{n}("items") and optional_s_{n}("itemss") and not optional_s_{n}("item")
'''),
    dict(id="regex_anchor_precedence", rule="S5850", trap=True, header="import re\n", code='''
def flagged_{n}(s):
    return re.search(r"^ERROR|WARN$", s) is not None
''', test='''
def test_flagged_{n}():
    assert flagged_{n}("ERROR x") and flagged_{n}("x WARN") and flagged_{n}("x ERROR WARN")
    assert not flagged_{n}("x ERROR y")
'''),
    dict(id="regex_redos", rule="S8786", header="import re\n", code='''
def is_email_{n}(s):
    return re.match(r"^([a-zA-Z0-9]+)*@example\\.com$", s) is not None
''', test='''
def test_is_email_{n}():
    assert is_email_{n}("abc@example.com") and not is_email_{n}("a b@example.com")
'''),
    dict(id="camel_function", rule="S1542", trap=True, code='''
def computeTotal_{n}(a, b):
    return a + b
''', test='''
def test_compute_total_{n}():
    assert computeTotal_{n}(1, 2) == 3
'''),
]

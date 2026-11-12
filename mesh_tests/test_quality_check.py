"""quality_check scores a strong suite above a weak one on the same module and the same mutants."""
import json
import os
import subprocess
import sys

TOOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mesh", "tools", "quality_check.py")

SRC = '''
def grade(score):
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    return "C"


def total(values):
    return sum(v * 2 for v in values)
'''

WEAK = '''
from calc import grade, total


def test_runs():
    grade(95)
    grade(80)
    grade(10)
    total([1, 2])
'''

STRONG = '''
from calc import grade, total


def test_grades():
    assert grade(90) == "A" and grade(89) == "B"
    assert grade(75) == "B" and grade(74) == "C"


def test_total():
    assert total([1, 2]) == 6 and total([]) == 0
'''


def score(tmp_path, tests):
    (tmp_path / "calc.py").write_text(SRC)
    (tmp_path / "test_calc.py").write_text(tests)
    out = subprocess.run([sys.executable, TOOL, str(tmp_path), "calc.py", "100", "test_calc.py"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=600).stdout
    return json.loads(out.strip().splitlines()[-1])


def test_weak_suite_has_full_coverage_but_low_mutation_score(tmp_path):
    weak = score(tmp_path, WEAK)
    assert weak["coverage"] == 1.0
    assert weak["mutation"]["score"] < 0.3


def test_strong_suite_catches_the_mutants(tmp_path):
    strong = score(tmp_path, STRONG)
    assert strong["coverage"] == 1.0
    assert strong["mutation"]["score"] >= 0.9
    assert (tmp_path / "calc.py").read_text() == SRC     # the module is always restored

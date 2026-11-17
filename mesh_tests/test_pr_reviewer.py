"""PR Reviewer: plants bugs only in the lines a PR changed, reports which ones the tests miss and which
changed lines no test runs, and posts it as advice. Helpers, plus one review of a real (temporary) repo."""
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.agents.base import Context  # noqa: E402
from mesh.agents.pr_reviewer import PRReviewerAgent, changed_lines, is_source, ranges, render  # noqa: E402


def test_changed_lines_from_a_diff():
    diff = ("diff --git a/pkg/m.py b/pkg/m.py\n--- a/pkg/m.py\n+++ b/pkg/m.py\n@@ -3,0 +4,2 @@ def f():\n+x\n+y\n"
            "@@ -10 +12 @@\n-a\n+b\n@@ -20,3 +22,0 @@\n-gone\n"
            "diff --git a/old.py b/old.py\n--- a/old.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-x\n")
    assert changed_lines(diff) == {"pkg/m.py": {4, 5, 12}}


def test_source_filter_and_ranges():
    assert is_source("pkg/m.py", "tests") and not is_source("tests/test_m.py", "tests")
    assert not is_source("pkg/test_m.py", "tests") and not is_source("conftest.py", None)
    assert ranges([3, 4, 5, 9]) == "3-5, 9"


def test_render_lists_survivors():
    f = [{"file": "m.py", "changed": 4, "uncovered": [7], "mutants": 4, "caught": 3,
          "survivors": [{"line": 5, "function": "f", "mutation": "cmp", "code": "if x < 3:"}]}]
    text = render(f, "a" * 40)
    assert "3 of 4 planted bugs caught (75%)" in text and "line 5 in `f`: comparison flipped" in text
    assert "| `m.py` | 4 | 7 | 4 | 3 (75%) |" in text
    assert "No changed Python source lines" in render([], "a" * 40)


# ------------------------------------------------------------------ a real repo
BASE = '''def price(qty):
    return qty * 10
'''
CHANGED = '''def price(qty):
    if qty >= 100:
        return qty * 8
    return qty * 10


def shipping(weight):
    if weight > 20:
        return 15
    return 5
'''
TESTS = '''from shop import price


def test_price():
    assert price(1) == 10
    assert price(99) == 990
    assert price(100) == 800
'''


class DirectSandbox:
    def run(self, cmd, cwd, timeout=600, offline=True, env=None, egress=None):
        r = subprocess.run(["bash", "-c", cmd], cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout + r.stderr


class CloneSCM:
    def __init__(self, origin):
        self.origin, self.comments = origin, []

    def clone(self, repo, branch="main"):
        dest = self.origin + "-clone"
        shutil.rmtree(dest, ignore_errors=True)
        subprocess.run(["git", "clone", "-q", "--branch", branch, self.origin, dest], check=True)
        return dest

    def comment(self, pr, body):
        self.comments.append(body)


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="t",
                            GIT_COMMITTER_EMAIL="t@x"))


def test_reviews_a_real_pr(tmp_path):
    repo = str(tmp_path / "shop")
    os.makedirs(os.path.join(repo, "tests"))
    open(os.path.join(repo, "shop.py"), "w").write(BASE)
    open(os.path.join(repo, "tests", "__init__.py"), "w").close()
    open(os.path.join(repo, "tests", "test_shop.py"), "w").write(TESTS.replace(
        "\n    assert price(100) == 800", ""))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    git(repo, "checkout", "-q", "-b", "feature")
    open(os.path.join(repo, "shop.py"), "w").write(CHANGED)          # bulk discount tested, shipping not at all
    open(os.path.join(repo, "tests", "test_shop.py"), "w").write(TESTS)
    git(repo, "commit", "-qam", "bulk discount and shipping")
    git(repo, "checkout", "-q", "main")

    scm = CloneSCM(repo)
    ctx = Context({}, type("St", (), {"audit": lambda *a, **k: None})(), scm, {"reader": None}, None,
                  DirectSandbox(), lambda *a, **k: type("R", (), {"run": lambda *a, **k: {"ok": True}})(), None)
    body, findings, head = PRReviewerAgent(ctx).review({"id": 1, "repo": "shop", "branch": "feature"})
    f = findings[0]
    assert f["file"] == "shop.py"
    assert f["uncovered"] == [8, 9, 10]                       # shipping(): no test runs it
    assert f["mutants"] > 0 and 0 < f["caught"] < f["mutants"]
    missed = {(s["function"], s["line"]) for s in f["survivors"]}
    assert any(fn == "shipping" for fn, _ in missed)           # bugs in shipping() go unnoticed
    assert ("price", 2) in missed or f["caught"] >= 2           # qty >= 100 boundary is tested (100 -> 800)
    assert scm.comments == [body] and "Bugs the tests let through" in body

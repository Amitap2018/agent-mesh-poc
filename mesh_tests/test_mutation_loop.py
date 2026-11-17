"""Mutation loop: survivors carry the exact change, killmap proves which test catches which bug, and the loop
keeps only new tests that pass on the real code and are proven to catch a bug they were written for."""
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.agents.mutation_loop import MutationLoop, suite_head  # noqa: E402

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mesh", "tools")
CODE = '''def price(qty):
    if qty >= 100:
        return qty * 8
    return qty * 10
'''
SUITE = '''import pytest

from shop import price


@pytest.fixture
def big():
    return 150


def test_small():
    assert price(1) == 10
'''


class DirectSandbox:
    def run(self, cmd, cwd, timeout=600, offline=True, env=None, egress=None):
        r = subprocess.run(["bash", "-c", cmd], cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout + r.stderr


class FakeLLM:
    """Writes one good test (boundary at 100, using the suite's fixture), one shallow test and one failing test,
    and calls one bug equivalent."""
    enabled = True

    def __init__(self):
        self.prompts = []

    def complete(self, agent, system, prompt, max_tokens=0):
        self.prompts.append(prompt)
        return ("```python\n"
                "def test_kill_boundary(big):\n    assert price(100) == 800\n    assert price(99) == 990\n"
                "    assert price(big) == 1200\n\n\n"
                "def test_kill_shallow():\n    price(5)\n\n\n"
                "def test_kill_wrong():\n    assert price(2) == 21\n"
                "```\nEQUIVALENT price:99: not a real id\n")


def make_repo(tmp):
    repo = os.path.join(tmp, "shop")
    os.makedirs(os.path.join(repo, "tests"))
    open(os.path.join(repo, "shop.py"), "w").write(CODE)
    open(os.path.join(repo, "tests", "__init__.py"), "w").close()
    open(os.path.join(repo, "tests", "test_shop.py"), "w").write(SUITE)
    return repo


def test_survivors_carry_the_change_and_killmap_names_the_test(tmp_path):
    repo = make_repo(str(tmp_path))
    out = subprocess.run([sys.executable, os.path.join(TOOLS, "pymutate.py"), repo, "shop.py", "price", "100", "--",
                          "tests/test_shop.py"], capture_output=True, text=True).stdout
    res = json.loads(out.strip().splitlines()[-1])
    s = next(x for x in res["survivors"] if x["mutation"] == "cmp")
    assert s["id"].startswith("price:") and s["source_line"] == "if qty >= 100:" and any(">" in c for c in s["change"])
    out = subprocess.run([sys.executable, os.path.join(TOOLS, "killmap.py"), repo, "shop.py", s["id"], "--",
                          "tests/test_shop.py"], capture_output=True, text=True).stdout
    assert json.loads(out) == {s["id"]: []}                       # nothing catches the boundary bug yet
    assert open(os.path.join(repo, "shop.py")).read() == CODE          # always restored


def test_split_halves_are_disjoint_and_complete(tmp_path):
    repo = make_repo(str(tmp_path))

    def ids(split):
        env = dict(os.environ, PYMUTATE_SPLIT=split) if split else dict(os.environ)
        out = subprocess.run([sys.executable, os.path.join(TOOLS, "pymutate.py"), repo, "shop.py", "price", "100",
                              "--", "tests/test_shop.py"], capture_output=True, text=True, env=env).stdout
        return json.loads(out.strip().splitlines()[-1])["total"]
    assert ids("train") + ids("test") == ids(None)


def test_loop_keeps_only_proven_tests(tmp_path):
    repo = make_repo(str(tmp_path))
    llm = FakeLLM()
    ctx = type("C", (), {"cfg": {"mutation_loop": {"rounds": 1}}, "llm": llm, "sandbox": DirectSandbox()})()
    rep = MutationLoop(ctx).run(repo, "shop.py", "tests/test_shop.py", ["price"], log=lambda *a: None)
    final = open(os.path.join(repo, "tests", "test_shop.py")).read()
    assert "def test_r1b1_kill_boundary(big)" in final                 # proven: catches the >= -> > bug
    assert "kill_shallow" not in final and "kill_wrong" not in final  # catches nothing / fails on real code
    r = rep["rounds"][0]
    assert r["tests_kept"] == 1 and r["tests_dropped"] == 2 and r["proved_killed"] >= 1
    assert "if qty >= 100:" in llm.prompts[0] and "def big()" in llm.prompts[0]   # exact change + fixtures shown
    assert rep["equivalent"] == {}                                     # unknown ids are ignored
    assert suite_head(SUITE).rstrip().endswith("return 150")

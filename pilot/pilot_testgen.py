"""Pilot harness: the mesh's Test Generator writes a test suite for one module from scratch.

Steps (all agent-written code runs in the no-egress sandbox):
  1. copy the repo, delete its existing tests, build a private .venv with the package installed
  2. round 1: Test Generator on every function/method (search engine, plus the model for what the
     search engine cannot reach, plus mutation-guided strengthening when a model is configured)
  3. rounds 2..N (model only): re-measure coverage and ask the model for tests of what is still uncovered
  4. score the result with tools/quality_check.py (coverage + the same seeded mutants as everyone else)

usage: python pilot/pilot_testgen.py <repo_dir> <module_rel> <tests_to_delete,...> <out_dir> [config.yaml]
The config is a mesh config; only its llm, test_generator and verifier sections are used.
Without a config (or with llm.provider offline) only the search engine runs: the "mesh without AI" column.
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from mesh.adapters.llm import LLMGateway, GatewayError  # noqa: E402
from mesh.adapters.sandbox import Sandbox            # noqa: E402
from mesh.adapters.secrets import FileVault          # noqa: E402
from mesh.agents.base import Context                 # noqa: E402
from mesh.agents.test_generator import TestGeneratorAgent  # noqa: E402

DEFAULT_CFG = {"llm": {"provider": "offline"},
               "test_generator": {"max_targets": 400, "search_budget": 400, "mutation_guided": True},
               "verifier": {"max_mutants_per_file": 60}}


class State:
    def __init__(self, path):
        self.path = path

    def audit(self, actor, action, **kw):
        with open(self.path, "a") as f:
            f.write(json.dumps({"actor": actor, "action": action, **kw}, default=str) + "\n")


def unit_ranges(src):
    tree = ast.parse(src)
    out = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            out.append((n.name, n.lineno, n.end_lineno))
        elif isinstance(n, ast.ClassDef):
            out += [("%s.%s" % (n.name, m.name), m.lineno, m.end_lineno) for m in n.body
                    if isinstance(m, ast.FunctionDef)]
    return out


def uncovered_targets(wd, module, test_files):
    """Coverage of the module under the given tests -> [{file, unit, uncovered}] for units with gaps."""
    py = os.path.join(wd, ".venv", "bin", "python")
    src = open(os.path.join(wd, module)).read()
    missing = None
    if test_files:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, COVERAGE_FILE=os.path.join(tmp, "c"))
            subprocess.run([py, "-m", "coverage", "run", "--include", module, "-m", "pytest", "-q",
                            "-p", "no:cacheprovider", *test_files], cwd=wd, env=env, capture_output=True)
            rep = os.path.join(tmp, "c.json")
            subprocess.run([py, "-m", "coverage", "json", "-o", rep, "--include", module], cwd=wd, env=env,
                           capture_output=True)
            if os.path.exists(rep):
                files = json.load(open(rep))["files"]
                missing = set(next(iter(files.values()))["missing_lines"]) if files else None
    targets = []
    for unit, a, b in unit_ranges(src):
        lines = list(range(a, b + 1)) if missing is None else sorted(l for l in missing if a <= l <= b)
        if lines:
            targets.append({"file": module, "unit": unit, "uncovered": lines})
    return targets


def main():
    repo, module, delete, out_dir = sys.argv[1:5]
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    if len(sys.argv) > 5:
        import yaml
        user = yaml.safe_load(open(sys.argv[5]))
        for k in ("llm", "test_generator", "verifier"):
            cfg[k].update(user.get(k) or {})
    rounds = cfg["test_generator"].get("pilot_rounds", 3)
    os.makedirs(out_dir, exist_ok=True)
    wd = os.path.join(out_dir, "work")
    shutil.rmtree(wd, ignore_errors=True)
    shutil.copytree(repo, wd, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "*.egg-info", "mutants"))
    for d in [p for p in delete.split(",") if p]:
        p = os.path.join(wd, d)
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    # private environment: the package, pytest and coverage (network allowed here: this is the install step)
    subprocess.run([sys.executable, "-m", "venv", os.path.join(wd, ".venv")], check=True)
    pip = os.path.join(wd, ".venv", "bin", "pip")
    # .git is not copied, so projects versioned by setuptools-scm get a fixed version instead
    subprocess.run([pip, "install", "-q", "-e", wd, "pytest", "coverage", *os.environ.get("PILOT_EXTRA_PIP", "").split()], check=True,
                   env=dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION="0.0.0+pilot"))

    state = State(os.path.join(out_dir, "audit.jsonl"))
    llm = LLMGateway(cfg["llm"], audit=state.audit, vault=FileVault(os.path.join(ROOT, "vault")))
    ctx = Context(cfg, state, None, {"reader": None}, llm, Sandbox(enforce_no_egress=True), None, None)
    agent = TestGeneratorAgent(ctx)
    report = {"files": [], "skipped": [], "engines": {}}

    first = uncovered_targets(wd, module, [])
    budget_hit = False
    try:
        for i in range(0, len(first), 8):           # the search engine has a 15-minute limit per call
            agent.python_file(wd, module, first[i:i + 8], report)
    except GatewayError:                            # token budget spent: score what was written so far
        budget_hit = True
    for _ in range(rounds - 1):
        if not llm.enabled or budget_hit:
            break
        tests = [f["test_file"] for f in report["files"]] + \
                [x for f in report["files"] for x in f.get("extra_test_files", [])]
        gaps = uncovered_targets(wd, module, [t for t in tests if os.path.exists(os.path.join(wd, t))])
        if not gaps:
            break
        src = open(os.path.join(wd, module)).read()
        try:
            agent.llm_tests(wd, module, src, gaps, report)
        except GatewayError:
            budget_hit = True

    tests = sorted({t for f in report["files"] for t in [f["test_file"]] + f.get("extra_test_files", [])
                    if os.path.exists(os.path.join(wd, t))})
    tests = agent.validate_together(wd, tests, report)
    py = os.path.join(wd, ".venv", "bin", "python")
    code, txt = ctx.sandbox.run("%s %s . %s 1000 %s" % (py, os.path.join(ROOT, "mesh", "tools", "quality_check.py"),
                                                         module, " ".join(tests)), wd, timeout=14400, offline=True)
    try:
        score = json.loads(txt.strip().splitlines()[-1])
    except (ValueError, IndexError):
        score = {"error": txt[-500:]}
    result = {"module": module, "engines": report["engines"], "test_files": tests,
              "tests": sum(f["tests"] for f in report["files"]), "skipped": len(report["skipped"]),
              "dropped_in_company": sum(1 for x in report["skipped"] if x["reason"] == "fails when run with the other tests"),
              "skip_reasons": sorted({x["reason"] for x in report["skipped"]}),
              "llm_tokens": llm.used_tokens, "token_budget_hit": budget_hit, "quality": score}
    json.dump(result, open(os.path.join(out_dir, "result.json"), "w"), indent=1)
    print(json.dumps(result))


if __name__ == "__main__":
    main()

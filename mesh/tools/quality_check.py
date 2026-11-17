"""Test-quality check for any test suite, whoever wrote it (a person, Copilot, the mesh).

Reports two numbers for one source module:
  coverage  - share of the module's statements the tests execute (coverage.py)
  mutation  - share of deliberately injected bugs the tests catch (pymutate.py; same seeded
              sample of mutants every time, so two suites for the same module face the same bugs)

usage: python quality_check.py <repo_root> <module_rel_path> <max_mutants> <tests...>
prints JSON {module, tests, coverage, mutation:{total, killed, invalid, score}}
Run it inside the sandbox: it executes the repo's code and tests.
"""
import ast
import json
import re
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def units(path):
    tree = ast.parse(open(path).read())
    out = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            out.append(n.name)
        elif isinstance(n, ast.ClassDef):
            out += ["%s.%s" % (n.name, m.name) for m in n.body if isinstance(m, ast.FunctionDef)]
    return out


def coverage(root, module, tests):
    with tempfile.TemporaryDirectory() as tmp:
        data, rep = os.path.join(tmp, "cov"), os.path.join(tmp, "cov.json")
        env = dict(os.environ, COVERAGE_FILE=data)
        subprocess.run([sys.executable, "-m", "coverage", "run", "--include", module,
                        "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests],
                       cwd=root, env=env, capture_output=True, text=True, timeout=1800)
        # projects that set `parallel = true` write one data file per process: merge them first
        subprocess.run([sys.executable, "-m", "coverage", "combine"], cwd=root, env=env, capture_output=True)
        r = subprocess.run([sys.executable, "-m", "coverage", "json", "-o", rep, "--include", module,
                            "--fail-under=0"],
                           cwd=root, env=env, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(rep):
            return None
        totals = json.load(open(rep))["totals"]
        return round(totals["percent_covered"] / 100, 3)


def failing_on_unchanged_code(root, tests):
    """Tests that already fail before any bug is planted. Left in, they would make every planted bug look
    caught, so they are deselected for both measurements and reported."""
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", *tests],
                       cwd=root, capture_output=True, text=True, timeout=1800)
    if r.returncode in (0, 5):
        return []
    return sorted(set(re.findall(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?$", re.sub(r"\x1b\[[0-9;]*m", "", r.stdout), re.M)))


def main():
    root, module, max_mut, *tests = sys.argv[1:]
    bad = failing_on_unchanged_code(root, tests)
    tests = tests + ["--deselect=%s" % t for t in bad]
    cov = coverage(root, module, tests)
    r = subprocess.run([sys.executable, os.path.join(HERE, "pymutate.py"), root, module,
                        ",".join(units(os.path.join(root, module))), max_mut, "--", *tests],
                       cwd=root, capture_output=True, text=True, timeout=7200)
    try:
        mut = json.loads(r.stdout.strip().splitlines()[-1])
        mut.pop("survivors", None)
    except (ValueError, IndexError):
        mut = {"score": None, "error": (r.stdout + r.stderr)[-300:]}
    print(json.dumps({"module": module, "tests": [t for t in tests if not t.startswith("--deselect=")],
                      "deselected_failing": bad, "coverage": cov, "mutation": mut}))


if __name__ == "__main__":
    main()

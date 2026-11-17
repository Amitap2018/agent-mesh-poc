"""PR Reviewer - "would your tests catch a bug here?" on pull requests people open.

For each changed Python source file it:
  1. finds the lines the PR added or changed,
  2. runs the repo's own test suite with coverage and lists changed lines no test executes,
  3. plants small bugs (the Verifier's mutation operators) in ONLY the changed lines and runs the suite
     against each one, listing every bug the tests let through, with the line and what was changed.

The result is one comment on the PR. It is advice: the reviewer never approves, rejects or edits anything.
PR code runs only in the no-egress sandbox. Re-reviews only when the PR gets new commits.
"""
import json
import os
import re
import subprocess
import tempfile

from .base import Agent, cleanup
from .projects import python_project
from .test_generator import TestGeneratorAgent
from .test_maintainer import units_of, unit_lines
from .test_generator import failed_ids

WHAT = {"cmp": "comparison flipped (e.g. < to <=)", "bin": "arithmetic operator swapped",
        "bool": "and/or swapped", "const": "number changed by 1", "ret": "returns None instead",
        "neg": "if-condition negated"}


def changed_lines(diff_text):
    """{file: set of new-file line numbers added or changed} from `git diff -U0`."""
    out, cur = {}, None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@") and cur:
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
            start, n = int(m.group(1)), int(m.group(2) or 1)
            out.setdefault(cur, set()).update(range(start, start + n))
    return {f: l for f, l in out.items() if l}


def is_source(path, tests_dir):
    name = os.path.basename(path)
    return (path.endswith(".py") and not name.startswith("test") and not name.endswith("_test.py")
            and name not in ("conftest.py", "setup.py", "noxfile.py")
            and not (tests_dir and path.startswith(tests_dir.rstrip("/") + "/")))


def all_tests(wd):
    """Every place the repo keeps tests: test directories AND test files at the top level (a repo can have
    both, e.g. its own test_x.py at the root and generated tests in tests/)."""
    out = [d for d in ("tests", "test", "testing") if os.path.isdir(os.path.join(wd, d))]
    out += sorted(f for f in os.listdir(wd) if f.endswith(".py") and os.path.isfile(os.path.join(wd, f))
                  and (f in ("test.py", "tests.py") or f.startswith("test_") or f.endswith("_test.py")))
    return out


def ranges(lines):
    """[3,4,5,9] -> '3-5, 9'"""
    out, lines = [], sorted(lines)
    for x in lines:
        if out and x == out[-1][1] + 1:
            out[-1][1] = x
        else:
            out.append([x, x])
    return ", ".join("%d" % a if a == b else "%d-%d" % (a, b) for a, b in out)


def render(findings, head, health=None):
    """The PR comment."""
    lines = ["**agent-mesh test check** for `%s`: would the tests catch a bug in the changed code?" % head[:12], ""]
    if health and not health["passed"]:
        return "\n".join(lines + ["The tests could not run on this PR, so nothing was measured: `%s`" % (
            health.get("error") or "no test passed")])
    if health and health["failing"]:
        lines += ["%d test(s) already fail on this PR without any planted bug and were left out: %s" % (
            len(health["failing"]), ", ".join("`%s`" % t for t in health["failing"][:5])), ""]
    if not findings:
        return "\n".join(lines + ["No changed Python source lines to check."])
    total = sum(f["mutants"] for f in findings)
    caught = sum(f["caught"] for f in findings)
    lines.append("| File | Changed lines | Not run by any test | Bugs planted in changed lines | Caught |")
    lines.append("|---|---|---|---|---|")
    for f in findings:
        lines.append("| `%s` | %d | %s | %d | %s |" % (
            f["file"], f["changed"], ranges(f["uncovered"]) or "none", f["mutants"],
            "%d (%d%%)" % (f["caught"], round(100 * f["caught"] / f["mutants"])) if f["mutants"] else "n/a"))
    lines.append("")
    if total:
        lines.append("**%d of %d planted bugs caught (%d%%).**" % (caught, total, round(100 * caught / total)))
    missed = [(f["file"], s) for f in findings for s in sorted(f["survivors"], key=lambda s: s["line"])]
    if missed:
        lines += ["", "Bugs the tests let through (each would ship unnoticed):", ""]
        for file, s in missed[:20]:
            lines.append("- `%s` line %d in `%s`: %s, `%s`" % (file, s["line"], s["function"],
                                                             WHAT.get(s["mutation"], s["mutation"]), s["code"]))
        if len(missed) > 20:
            lines.append("- ... and %d more" % (len(missed) - 20))
        lines += ["", "A test that fails on these changes would close the gap. This comment is advice only; "
                  "it does not block the merge."]
    return "\n".join(lines)


class PRReviewerAgent(Agent):
    name = "pr-reviewer"
    sonar_role = "reader"
    __test__ = False

    def _py(self, wd):
        py = os.path.join(wd, ".venv", "bin", "python")
        return py if os.path.exists(py) else "python3"

    def checkout(self, pr):
        wd = self.ctx.scm.clone(pr["repo"])
        base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wd, capture_output=True, text=True).stdout.strip()
        for ref in ("pull/%d/head" % pr["id"], pr.get("branch") or ""):     # GitHub (incl. forks), then a branch
            if ref and subprocess.run(["git", "fetch", "-q", "origin", ref], cwd=wd, capture_output=True).returncode == 0:
                subprocess.run(["git", "checkout", "-q", "FETCH_HEAD"], cwd=wd, check=True, capture_output=True)
                break
        else:
            raise RuntimeError("cannot fetch PR #%d" % pr["id"])
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wd, capture_output=True, text=True).stdout.strip()
        mb = subprocess.run(["git", "merge-base", base, head], cwd=wd, capture_output=True, text=True).stdout.strip()
        return wd, mb or base, head

    def _coverage(self, wd, files, tests):
        """{file: set of executed lines} under the repo's own suite."""
        with tempfile.TemporaryDirectory() as tmp:
            os.chmod(tmp, 0o777)
            env = "COVERAGE_FILE=%s/cov" % tmp
            self.ctx.sandbox.run("%s %s -m coverage run --include=%s -m pytest -q -p no:cacheprovider %s; "
                                 "%s %s -m coverage combine; %s %s -m coverage json --fail-under=0 -o %s/c.json" % (
                                     env, self._py(wd), ",".join(files), tests, env, self._py(wd), env, self._py(wd), tmp),
                                 wd, timeout=1800, offline=True)
            rep = os.path.join(tmp, "c.json")
            if not os.path.exists(rep):
                return {}
            data = json.load(open(rep))["files"]
        return {f: set(d.get("executed_lines", [])) for f, d in data.items()}

    def review(self, pr):
        """-> (comment text, findings). Posts the comment."""
        wd, base, head = self.checkout(pr)
        self._stmt_cache = {}
        try:
            proj = python_project(wd)
            tests = " ".join(all_tests(wd))
            diff = subprocess.run(["git", "diff", "-U0", base, head, "--", "*.py"], cwd=wd,
                                  capture_output=True, text=True).stdout
            changed = {f: l for f, l in changed_lines(diff).items()
                       if is_source(f, proj["tests"]) and os.path.exists(os.path.join(wd, f))}
            findings, health = [], None
            if changed:
                TestGeneratorAgent(self.ctx).python_env(wd, {})
                # the PR's own tests, before any bug is planted: tests that already fail would make every
                # planted bug look caught, and a suite that cannot load would make every bug look missed
                code, out = self.ctx.sandbox.run("%s -m pytest -q -p no:cacheprovider -rfE %s" % (
                    self._py(wd), tests), wd, timeout=1800, offline=True)
                clean = re.sub(r"\x1b\[[0-9;]*m", "", out)
                passed = int((re.search(r"(\d+) passed", clean) or [0, 0])[1])
                bad = failed_ids(clean) if code not in (0, 5) else []
                health = {"passed": passed, "failing": bad,
                          "error": None if passed else (clean.strip().splitlines() or ["no output"])[-1][:200]}
                tests = " ".join([tests] + ["--deselect=%s" % b for b in bad]).strip()
            if changed and health["passed"]:
                ran = self._coverage(wd, sorted(changed), tests)
                for f, lines in sorted(changed.items()):
                    src = open(os.path.join(wd, f)).read()
                    code_lines = {i for i, l in enumerate(src.splitlines(), 1)
                                  if l.strip() and not l.strip().startswith("#")}
                    lines = lines & code_lines
                    spans = {u: unit_lines(src, {u}) for u in units_of(src)}
                    units = sorted(u for u, s in spans.items() if s & lines)
                    # only executable lines count as "not run": coverage knows which those are
                    executed = ran.get(f, set())
                    uncovered = sorted(l for l in lines if l not in executed and self._executable(wd, f, l))
                    res = {"total": 0, "killed": 0, "survivors": []}
                    if units:
                        code, out = self.ctx.sandbox.run(
                            "PYMUTATE_LINES=%s %s %s . %s %s %d -- %s" % (
                                ",".join(map(str, sorted(lines))), self._py(wd),
                                os.path.join(self.ctx.mesh_dir, "tools", "pymutate.py"), f, ",".join(units),
                                self.ctx.cfg.get("pr_review", {}).get("max_mutants", 60), tests),
                            wd, timeout=3600, offline=True)
                        try:
                            res = json.loads(out.strip().splitlines()[-1])
                        except (ValueError, IndexError):
                            pass
                    src_lines = src.splitlines()
                    findings.append({"file": f, "changed": len(lines), "uncovered": uncovered,
                                     "mutants": res.get("total") or 0, "caught": res.get("killed") or 0,
                                     "survivors": [dict(s, code=src_lines[s["line"] - 1].strip()[:80])
                                                   for s in res.get("survivors", [])]})
            body = render(findings, head, health)
            self.ctx.scm.comment(pr, body)
            self.audit("pr_review.posted", repo=pr["repo"], pr=pr["id"], head=head,
                       files=len(findings), planted=sum(f["mutants"] for f in findings),
                       caught=sum(f["caught"] for f in findings))
            return body, findings, head
        finally:
            cleanup(wd)

    def _executable(self, wd, f, line):
        if not hasattr(self, "_stmt_cache"):
            self._stmt_cache = {}
        if f not in self._stmt_cache:
            import ast
            tree = ast.parse(open(os.path.join(wd, f)).read())
            self._stmt_cache[f] = {n.lineno for n in ast.walk(tree) if isinstance(n, ast.stmt)
                                   and not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                                   and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))}
        return line in self._stmt_cache[f]

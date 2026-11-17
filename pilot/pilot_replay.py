"""Pilot: Test Maintainer and PR Reviewer on a library's REAL history.

  1. go back to just before the last N real commits that changed <module>;
  2. the mesh writes a test suite for the module there (search engine only - no model, no cost) and it
     is committed next to the project's own tests;
  3. each real commit is then replayed in order, as a pull request:
       - the PR Reviewer comments on it (planted bugs in the changed lines, untested changed lines);
       - it lands on main, and the Test Maintainer checks the mesh's tests against it; a maintenance PR
         it opens is merged (standing in for a person approving it), so the next commit starts clean.
Every comment, finding and timing goes to <out_dir>/replay.json.

usage: python pilot/pilot_replay.py <full_clone> <module_rel> <n_commits> <out_dir> [max_mutants]
Extra pytest plugins: PILOT_EXTRA_PIP, as for the other harnesses.
"""
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from mesh.adapters.sandbox import Sandbox                    # noqa: E402
from mesh.adapters.scm import LocalGitSCM, git               # noqa: E402
from mesh.agents.base import Context                         # noqa: E402
from mesh.agents.pr_reviewer import PRReviewerAgent          # noqa: E402
from mesh.agents.test_generator import TestGeneratorAgent    # noqa: E402
from mesh.agents.test_maintainer import TestMaintainerAgent  # noqa: E402

IDENT = ["-c", "user.name=replay", "-c", "user.email=replay@pilot.example"]


class ReplaySCM(LocalGitSCM):
    """Local git, with clones the no-egress sandbox user can read."""

    def __init__(self, root, clones):
        super().__init__(root)
        self.clones = clones

    def clone(self, repo, branch="main", dest=None):
        dest = dest or tempfile.mkdtemp(prefix=repo + "-", dir=self.clones)
        os.chmod(dest, 0o755)
        return super().clone(repo, branch, dest)


class VenvRunner:
    """Stands in for the pipeline's install step: a private .venv with the package, pytest and coverage."""

    def run(self, wd, name, only=None):
        try:
            subprocess.run([sys.executable, "-m", "venv", os.path.join(wd, ".venv")], check=True)
            subprocess.run([os.path.join(wd, ".venv", "bin", "pip"), "install", "-q", "-e", wd, "pytest", "coverage",
                            *os.environ.get("PILOT_EXTRA_PIP", "").split()], check=True, capture_output=True,
                           env=dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION="0.0.0+pilot"))
            # the project's test dependencies, as its CI would install them; one by one, so an old pin that
            # no longer installs (e.g. a 2020 black) does not block the rest
            pip = os.path.join(wd, ".venv", "bin", "pip")
            for req in ("requirements-dev.txt", "dev.requirements.txt", "requirements-test.txt",
                        "requirements_test.txt", "test-requirements.txt", "requirements/test.txt"):
                p = os.path.join(wd, req)
                if os.path.exists(p):
                    for line in open(p):
                        line = line.split("#")[0].strip()
                        low = line.lower()
                        if line and not line.startswith(("-", "git+")) and not any(
                                x in low for x in ("flake8", "black", "mypy", "sphinx", "docutils", "pylint", "isort",
                                                   "pre-commit", "coveralls", "pytest-cov", "twine", "tox")):
                            subprocess.run([pip, "install", "-q", line], capture_output=True)
            for extra in ("test", "tests", "testing"):
                subprocess.run([pip, "install", "-q", "-e", "%s[%s]" % (wd, extra)], capture_output=True,
                               env=dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION="0.0.0+pilot"))
            return {"ok": True}
        except subprocess.CalledProcessError as e:
            return {"ok": False, "log": (e.stderr or b"")[-500:].decode(errors="replace") if e.stderr else str(e)}


class Offline:
    enabled = False
    used_tokens = 0


class State:
    def __init__(self, path):
        self.path = path

    def audit(self, actor, action, **kw):
        with open(self.path, "a") as f:
            f.write(json.dumps({"actor": actor, "action": action, **kw}, default=str) + "\n")


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def main():
    # the sandbox runs as another user and may own files in the clones; git must still work on them here
    os.environ.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory", GIT_CONFIG_VALUE_0="*")
    full, module, n, out_dir = sys.argv[1:5]
    max_mut = int(sys.argv[5]) if len(sys.argv) > 5 else 30
    name = os.path.basename(full.rstrip("/"))
    out_dir = os.path.abspath(out_dir)
    shutil.rmtree(out_dir, ignore_errors=True)
    for d in ("scm", "clones", "work"):
        os.makedirs(os.path.join(out_dir, d))
        os.chmod(os.path.join(out_dir, d), 0o755)
    os.chmod(out_dir, 0o755)
    reverse_from = os.environ.get("REPLAY_REVERSE_FROM")   # walk BACK from this commit, undoing real commits
    if reverse_from:
        commits = run(["git", "log", "--no-merges", "--format=%H", "-%d" % int(n), reverse_from, "--", module],
                      full).stdout.split()
        start = run(["git", "rev-parse", reverse_from], full).stdout.strip()
    else:
        commits = run(["git", "log", "--no-merges", "--format=%H", "-%d" % int(n), "--", module],
                      full).stdout.split()[::-1]
        start = run(["git", "rev-parse", commits[0] + "^"], full).stdout.strip()

    # origin: a bare repo whose main is the project just before the window
    work = os.path.join(out_dir, "work", name)
    subprocess.run(["git", "clone", "-q", full, work], check=True)
    git(work, "checkout", "-q", "-B", "main", start)
    origin = os.path.join(out_dir, "scm", name + ".git")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    git(work, "remote", "set-url", "origin", origin)
    scm = ReplaySCM(os.path.join(out_dir, "scm"), os.path.join(out_dir, "clones"))
    state = State(os.path.join(out_dir, "audit.jsonl"))
    cfg = {"test_generator": {"max_targets": 400, "search_budget": 400, "mutation_guided": False},
           "pr_review": {"max_mutants": max_mut}}
    ctx = Context(cfg, state, scm, {"reader": None}, Offline(), Sandbox(enforce_no_egress=True),
                  lambda *_: VenvRunner(), None)

    # the mesh's starting suite, written at `start` and committed next to the project's tests
    t0 = time.time()
    gen = TestGeneratorAgent(ctx)
    gen.python_env(work, {})
    os.chmod(work, 0o755)
    report = {"files": [], "skipped": [], "engines": {}}
    sys.path.insert(0, HERE)
    from pilot_testgen import uncovered_targets
    suite = os.environ.get("REPLAY_SUITE")                 # start from an existing mesh suite instead
    if suite:
        rel = "tests_mesh/test_mesh_suite.py"
        os.makedirs(os.path.join(work, "tests_mesh"), exist_ok=True)
        body = open(suite).read()
        with open(os.path.join(work, rel), "w") as f:
            f.write('"""Generated by agent-mesh test-generator (mutation loop). Assertions pin current behaviour.\n'
                    'Target: %s"""\n%s' % (module, body))
        tests = len(re.findall(r"^\s*(?:async )?def test_", body, re.M))
        new = [rel]
    else:
        targets = uncovered_targets(work, module, [])
        for i in range(0, len(targets), 8):
            gen.python_file(work, module, targets[i:i + 8], report)
        tests = sum(f["tests"] for f in report["files"])
        new = sorted({t for f in report["files"] for t in [f["test_file"]] + f.get("extra_test_files", [])
                      if os.path.exists(os.path.join(work, t))})
    if new:
        git(work, "add", "-f", "--", *new)          # only the mesh's test files (projects may ignore other paths)
    git(work, *IDENT, "commit", "-q", "--allow-empty", "-m", "agent-mesh: starting suite (search engine)")
    git(work, "push", "-q", "-f", "origin", "main")
    result = {"library": name, "module": module, "window": [c[:10] for c in commits], "start": start[:10],
              "starting_suite": {"tests": tests, "skipped": report["skipped"][:40], "env_errors": report.get("env_errors"), "engine_errors": report.get("engine_errors"), "files": new, "reverse": bool(reverse_from),
                                 "seconds": round(time.time() - t0)}, "steps": []}
    print("starting suite: %d tests at %s" % (tests, start[:10]), flush=True)

    reviewer, maintainer = PRReviewerAgent(ctx), TestMaintainerAgent(ctx)
    prev = start
    for i, c in enumerate(commits, 1):
        step = {"commit": c[:10], "subject": run(["git", "log", "-1", "--format=%s", c], full).stdout.strip()}
        base = git(work, "rev-parse", "HEAD").strip()
        # everything upstream changed since the previous replayed commit, applied on top of our tests
        target = run(["git", "rev-parse", c + "^"], full).stdout.strip() if reverse_from else c
        if reverse_from:
            step["subject"] = "UNDO: " + step["subject"]
        patch = subprocess.run(["git", "diff", "--binary", prev, target], cwd=full, capture_output=True).stdout
        r = subprocess.run(["git", "apply", "--index", "--binary", "-"], cwd=work, input=patch, capture_output=True)
        clash = re.findall(r"error: (\S+): already exists in (?:working directory|index)", r.stderr.decode(errors="replace"))
        if r.returncode != 0 and clash and all(os.path.basename(p) == "__init__.py" for p in clash):
            # upstream later adds a tests package file the mesh had created: theirs wins
            for c_ in clash:                            # tracked or not: remove ours
                subprocess.run(["git", "rm", "-q", "-f", "--cached", "--", c_], cwd=work, capture_output=True)
                if os.path.exists(os.path.join(work, c_)):
                    os.remove(os.path.join(work, c_))
            r = subprocess.run(["git", "apply", "--index", "--binary", "-"], cwd=work, input=patch, capture_output=True)
        if r.returncode != 0:
            step["skipped"] = "does not apply: " + r.stderr.decode(errors="replace")[-300:]
            result["steps"].append(step)
            continue
        prev = target
        git(work, *IDENT, "commit", "-q", "--allow-empty", "-m", "replay %s: %s" % (c[:10], step["subject"]))
        branch = "replay-%d" % i
        git(work, "push", "-q", "-f", "origin", "HEAD:refs/heads/" + branch)
        # 1) PR Reviewer on the commit, as a pull request
        t = time.time()
        try:
            if os.environ.get("REPLAY_NO_REVIEW"):
                raise RuntimeError("review not run in this replay")
            body, findings, head = reviewer.review({"id": i, "repo": name, "branch": branch})
            step["review"] = {"seconds": round(time.time() - t), "comment": body, "findings": findings}
        except Exception as e:
            step["review"] = {"error": str(e)[:300]}
        # 2) it lands; the Test Maintainer checks the mesh's tests against it
        git(work, "push", "-q", "origin", "HEAD:main")
        t = time.time()
        try:
            pr, found = maintainer.run({"repo": name, "build": "python"}, base)
            step["maintenance"] = {"seconds": round(time.time() - t), "findings": found,
                                   "pr": pr and {"title": pr["title"], "body": pr["body"], "labels": pr["labels"]}}
            if pr:
                scm.merge_pr(pr, "replay-approver")           # stands in for a person approving it
                git(work, "pull", "-q", "--no-rebase", "origin", "main")
        except Exception as e:
            step["maintenance"] = {"error": str(e)[:300]}
        result["steps"].append(step)
        cases = {}
        for f in (step.get("maintenance") or {}).get("findings") or []:
            cases[f["case"]] = cases.get(f["case"], 0) + 1
        rv = step.get("review") or {}
        print("%d/%d %s: review %s, maintenance %s" % (
            i, len(commits), c[:10],
            "error" if "error" in rv else "%d files, %d/%d bugs caught" % (
                len(rv.get("findings", [])), sum(x["caught"] for x in rv.get("findings", [])),
                sum(x["mutants"] for x in rv.get("findings", []))),
            "error" if "error" in (step.get("maintenance") or {}) else (cases or "clean")), flush=True)
        json.dump(result, open(os.path.join(out_dir, "replay.json"), "w"), indent=1)
    json.dump(result, open(os.path.join(out_dir, "replay.json"), "w"), indent=1)


if __name__ == "__main__":
    main()

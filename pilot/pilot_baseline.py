"""Pilot baseline: score a repo's own (human-written) tests exactly like every generated suite.

usage: python pilot/pilot_baseline.py <repo_dir> <module_rel> <out_dir> <pytest args...>
Extra packages the project's pytest config needs (plugins) come from PILOT_EXTRA_PIP, as for the other harnesses.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from mesh.adapters.sandbox import Sandbox            # noqa: E402


def main():
    repo, module, out_dir = sys.argv[1:4]
    args = sys.argv[4:]
    os.makedirs(out_dir, exist_ok=True)
    wd = os.path.join(out_dir, "work")
    shutil.rmtree(wd, ignore_errors=True)
    shutil.copytree(repo, wd, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "*.egg-info", "mutants"))
    subprocess.run([sys.executable, "-m", "venv", os.path.join(wd, ".venv")], check=True)
    subprocess.run([os.path.join(wd, ".venv", "bin", "pip"), "install", "-q", "-e", wd, "pytest", "coverage",
                    *os.environ.get("PILOT_EXTRA_PIP", "").split()], check=True,
                   env=dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION="0.0.0+pilot"))
    py = os.path.join(wd, ".venv", "bin", "python")
    split = os.environ.get("PYMUTATE_SPLIT")          # score only one fixed half of the planted bugs
    prefix = "PYMUTATE_SPLIT=%s " % split if split else ""
    code, out = Sandbox(enforce_no_egress=True).run(prefix + "%s %s . %s 1000 %s" % (
        py, os.path.join(ROOT, "mesh", "tools", "quality_check.py"), module, " ".join(args)), wd, timeout=14400,
        offline=True)
    try:
        score = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        score = {"error": out[-800:]}
    result = {"module": module, "approach": "project's own tests", "quality": score}
    json.dump(result, open(os.path.join(out_dir, "result.json"), "w"), indent=1)
    print(json.dumps(result))


if __name__ == "__main__":
    main()

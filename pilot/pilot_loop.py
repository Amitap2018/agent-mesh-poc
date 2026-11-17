"""Pilot: the mesh's mutation loop on top of an existing suite (the plain-AI suite, so the loop's own
contribution is isolated), then every suite scored three ways.

  full     all planted bugs (as in the earlier pilot rounds)
  unseen   only the half of the bugs the loop never saw (PYMUTATE_SPLIT=test): the honest measure
  seen     the half the loop worked on

usage: python pilot/pilot_loop.py <repo_dir> <module_rel> <tests_to_delete,...> <start_suite.py> <out_dir> <config.yaml>
       [--score-only <name>=<repo_dir_with_suite>:<pytest args> ...]
"""
import ast
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from mesh.adapters.llm import LLMGateway            # noqa: E402
from mesh.adapters.sandbox import Sandbox            # noqa: E402
from mesh.adapters.secrets import FileVault          # noqa: E402
from mesh.agents.mutation_loop import MutationLoop  # noqa: E402
from mesh.tools.pymutate import units as mut_units   # noqa: E402

SUITE = "tests_plain/test_suite.py"


def score(sandbox, wd, module, tests, split=None):
    py = os.path.join(wd, ".venv", "bin", "python")
    env = "PYMUTATE_SPLIT=%s " % split if split else ""
    code, out = sandbox.run("%s%s %s . %s 1000 %s" % (env, py, os.path.join(ROOT, "mesh", "tools", "quality_check.py"),
                                                      module, tests), wd, timeout=14400, offline=True)
    try:
        q = json.loads(out.strip().splitlines()[-1])
        return {"coverage": q["coverage"], "killed": q["mutation"]["killed"], "total": q["mutation"]["total"],
                "invalid": q["mutation"]["invalid"], "score": q["mutation"]["score"],
                "deselected_failing": q.get("deselected_failing", [])}
    except (ValueError, IndexError, KeyError, TypeError):
        return {"error": out[-500:]}


def main():
    repo, module, delete, start, out_dir, cfg_path = sys.argv[1:7]
    import yaml
    cfg = yaml.safe_load(open(cfg_path))
    os.makedirs(out_dir, exist_ok=True)
    wd = os.path.join(out_dir, "work")
    shutil.rmtree(wd, ignore_errors=True)
    shutil.copytree(repo, wd, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "*.egg-info", "mutants"))
    for d in [p for p in delete.split(",") if p]:
        p = os.path.join(wd, d)
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    subprocess.run([sys.executable, "-m", "venv", os.path.join(wd, ".venv")], check=True)
    subprocess.run([os.path.join(wd, ".venv", "bin", "pip"), "install", "-q", "-e", wd, "pytest", "coverage",
                    *os.environ.get("PILOT_EXTRA_PIP", "").split()], check=True,
                   env=dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION="0.0.0+pilot"))
    os.makedirs(os.path.join(wd, "tests_plain"), exist_ok=True)
    shutil.copy(start, os.path.join(wd, SUITE))
    sandbox = Sandbox(enforce_no_egress=True)

    audit_path = os.path.join(out_dir, "audit.jsonl")

    def audit(actor, action, **kw):
        with open(audit_path, "a") as f:
            f.write(json.dumps({"actor": actor, "action": action, **kw}, default=str) + "\n")

    def log(msg):
        print(msg, flush=True)

    skip_before = os.environ.get("PILOT_SKIP_BEFORE")    # resuming: the start suite was scored in an earlier run
    before = {s: ({} if skip_before else score(sandbox, wd, module, SUITE, s)) for s in ("test", None)}
    log("start suite: unseen %s, full %s" % (before["test"].get("score"), before[None].get("score")))
    llm = LLMGateway(cfg["llm"], audit=audit, vault=FileVault(cfg.get("vault_path", os.path.join(ROOT, "vault"))))
    cfg.setdefault("mutation_loop", {})["debug_dir"] = out_dir
    ctx = type("Ctx", (), {"cfg": cfg, "llm": llm, "sandbox": sandbox})()
    units = [q for q, _ in mut_units(ast.parse(open(os.path.join(wd, module)).read()))]
    loop_report = MutationLoop(ctx).run(wd, module, SUITE, units, log=log)
    splits = os.environ.get("PILOT_AFTER_SPLITS", "test,train,full").split(",")
    after = {s: score(sandbox, wd, module, SUITE, None if s == "full" else s)
             for s in ("test", "train", "full") if s in splits}
    result = {"module": module, "start_suite": start, "before": {"unseen": before["test"], "full": before[None]},
              "after": {"unseen": after.get("test"), "seen": after.get("train"), "full": after.get("full")},
              "loop": loop_report, "llm_tokens": llm.used_tokens}
    json.dump(result, open(os.path.join(out_dir, "result.json"), "w"), indent=1)
    shutil.copy(os.path.join(wd, SUITE), os.path.join(out_dir, "final_suite.py"))
    print(json.dumps({k: result[k] for k in ("before", "after", "llm_tokens")}))


if __name__ == "__main__":
    main()

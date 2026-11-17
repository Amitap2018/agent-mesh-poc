"""Pilot baseline: the same model used the way most people use an AI assistant for tests.

One prompt ("write a pytest suite for this module"), then up to N rounds of "the tests fail, fix them",
then scored with tools/quality_check.py exactly like every other suite. No search engine, no coverage
gap-filling, no mutation-guided strengthening: the difference to pilot_testgen.py is the mesh's method.

Tests still failing after the last round are deselected before scoring (a failing test would otherwise
count every injected bug as caught), and the count is reported.

usage: python pilot/pilot_plainai.py <repo_dir> <module_rel> <tests_to_delete,...> <out_dir> <config.yaml>
"""
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from mesh.adapters.llm import LLMGateway, GatewayError  # noqa: E402
from mesh.adapters.sandbox import Sandbox            # noqa: E402
from mesh.adapters.secrets import FileVault          # noqa: E402
from mesh.agents.test_generator import extract_code  # noqa: E402

TEST_FILE = "tests_plain/test_suite.py"
ASK = ("Write a pytest test suite for `{module}` in a new file `{test_file}`. Aim for high coverage and tests "
       "that would catch real bugs. Do not change any source code. Do not add dependencies other than pytest. "
       "Make sure the tests all pass. Return ONLY the complete test file as one ```python code block.")
FIX = ("I ran the tests and some fail. Here is the pytest output:\n```\n{output}\n```\n"
       "Current test file:\n```python\n{tests}\n```\nFix the failing tests. Do not change any source code. "
       "Return ONLY the complete corrected test file as one ```python code block.")


def code_block(text):
    return extract_code(text, "python")       # a reply cut off at its length limit keeps its complete tests


def run_tests(sandbox, wd):
    py = os.path.join(wd, ".venv", "bin", "python")
    return sandbox.run("%s -m pytest -q -p no:cacheprovider -rf %s" % (py, TEST_FILE), wd, timeout=900, offline=True)


def failing_ids(output):
    output = re.sub(r"\x1b\[[0-9;]*m", "", output)          # some projects force colour
    return sorted(set(re.findall(r"^FAILED (\S+)", output, re.M)) |
                  set(re.findall(r"^ERROR (\S+)", output, re.M)))


def main():
    repo, module, delete, out_dir, cfg_path = sys.argv[1:6]
    import yaml
    cfg = yaml.safe_load(open(cfg_path))
    llm_cfg = cfg["llm"]
    rounds = cfg.get("pilot", {}).get("fix_rounds", 3)
    os.makedirs(out_dir, exist_ok=True)
    wd = os.path.join(out_dir, "work")
    shutil.rmtree(wd, ignore_errors=True)
    shutil.copytree(repo, wd, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "*.egg-info", "mutants"))
    for d in [p for p in delete.split(",") if p]:
        p = os.path.join(wd, d)
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    subprocess.run([sys.executable, "-m", "venv", os.path.join(wd, ".venv")], check=True)
    subprocess.run([os.path.join(wd, ".venv", "bin", "pip"), "install", "-q", "-e", wd, "pytest", "coverage", *os.environ.get("PILOT_EXTRA_PIP", "").split()],
                   check=True, env=dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION="0.0.0+pilot"))

    audit_path = os.path.join(out_dir, "audit.jsonl")

    def audit(actor, action, **kw):
        with open(audit_path, "a") as f:
            f.write(json.dumps({"actor": actor, "action": action, **kw}, default=str) + "\n")

    vault = FileVault(cfg.get("vault_path", os.path.join(ROOT, "vault")))
    llm = LLMGateway(llm_cfg, audit=audit, vault=vault)
    sandbox = Sandbox(enforce_no_egress=True)
    src = open(os.path.join(wd, module)).read()
    system = "You are a careful software engineer."
    prompt = ASK.format(module=module, test_file=TEST_FILE) + "\n\nFile `%s`:\n```python\n%s\n```" % (module, src)
    reply = llm.complete("plain-ai", system, prompt, max_tokens=64000)
    open(os.path.join(out_dir, "reply1.txt"), "w").write(reply)    # kept so a failed parse can be inspected
    tests = code_block(reply)
    if not tests:
        raise SystemExit("the model returned no test file")
    os.makedirs(os.path.join(wd, "tests_plain"), exist_ok=True)
    fix_rounds = 0
    for i in range(rounds + 1):
        open(os.path.join(wd, TEST_FILE), "w").write(tests)
        code, out = run_tests(sandbox, wd)
        if code == 0 or i == rounds:
            break
        try:
            fixed = code_block(llm.complete("plain-ai", system, prompt + "\n\n" + FIX.format(
                output=out[-6000:], tests=tests), max_tokens=64000))
        except GatewayError:                        # token budget spent: score the last version
            break
        if not fixed:
            break
        tests, fix_rounds = fixed, fix_rounds + 1

    code, out = run_tests(sandbox, wd)
    dropped = failing_ids(out) if code != 0 else []
    collected = re.search(r"(\d+) passed", out)
    py = os.path.join(wd, ".venv", "bin", "python")
    args = " ".join([TEST_FILE] + ["--deselect=%s" % d for d in dropped])
    qc_code, qc_out = sandbox.run("%s %s . %s 1000 %s" % (py, os.path.join(ROOT, "mesh", "tools", "quality_check.py"),
                                                          module, args), wd, timeout=14400, offline=True)
    try:
        score = json.loads(qc_out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        score = {"error": qc_out[-500:]}
    result = {"module": module, "approach": "plain AI (one prompt + fix rounds)", "fix_rounds_used": fix_rounds,
              "tests_passing": int(collected.group(1)) if collected else 0, "tests_dropped_failing": len(dropped),
              "llm_tokens": llm.used_tokens, "quality": score}
    json.dump(result, open(os.path.join(out_dir, "result.json"), "w"), indent=1)
    print(json.dumps(result))


if __name__ == "__main__":
    main()

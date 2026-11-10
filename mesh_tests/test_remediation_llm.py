"""The model-backed fix path and the HTTPS fixer, with a scripted model (no network, no key)."""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.agents.fixers_more import http_to_https  # noqa: E402
from mesh.agents.remediation import RemediationAgent  # noqa: E402

SRC = 'import re\n\nPATTERN = re.compile(r"(a+)+b")\n\n\ndef match(s):\n    return bool(PATTERN.match(s))\n'
FIXED = SRC.replace('r"(a+)+b"', 'r"a+b"')


class Fake:
    def __init__(self, reply):
        self.reply, self.audits, self.opened = reply, [], []
        self.enabled, self.provider = True, "scripted"
        self.repo = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.repo, "pkg"))
        open(os.path.join(self.repo, "pkg", "m.py"), "w").write(SRC)

    # ctx
    cfg = {"remediation": {"llm_max_prs_per_repo": 2}}

    @property
    def llm(self):
        return self

    @property
    def scm(self):
        return self

    @property
    def state(self):
        return self

    def sonar(self, role):
        return self

    # llm
    def complete(self, agent, system, prompt, max_tokens=0):
        return self.reply

    # sonar
    def rule(self, key):
        return {"name": "Regex has super-linear runtime", "htmlDesc": "<p>Avoid nested quantifiers.</p>"}

    # scm
    def clone(self, repo):
        d = tempfile.mkdtemp()
        shutil.copytree(self.repo, d, dirs_exist_ok=True, symlinks=True)   # as git does
        return d

    def open_pr(self, repo, wd, branch, title, body, author, labels=()):
        self.opened.append({"labels": list(labels), "src": open(os.path.join(wd, "pkg", "m.py")).read()})
        return {"id": 1, "labels": list(labels)}

    # state
    def audit(self, actor, action, **kw):
        self.audits.append((action, kw))


ISSUE = [{"component": "r:pkg/m.py", "line": 3, "message": "Simplify this regular expression"}]


def run(reply):
    f = Fake(reply)
    pr = RemediationAgent(f).llm_fix({"repo": "r"}, "python:S8786", ISSUE)
    outcome = [kw for a, kw in f.audits if a == "llm.fix.outcome"]
    return pr, f, outcome[0] if outcome else None


def test_model_fix_becomes_a_pr_that_needs_review():
    pr, f, out = run("```python\n%s```" % FIXED)
    assert pr and out["outcome"] == "pr"
    assert "needs-human-review" in f.opened[0]["labels"] and 'r"a+b"' in f.opened[0]["src"]


def test_decline_is_recorded_with_its_reason():
    pr, _, out = run("NO_CHANGE: the simpler pattern would accept different input")
    assert pr is None and out["reason"].startswith("model declined: the simpler pattern")


def test_unchanged_file_and_broken_code_and_broad_edits_are_refused():
    assert run("```python\n%s```" % SRC)[2]["reason"] == "model returned the file unchanged"
    assert run("```python\ndef match(:\n```")[2]["reason"] == "syntax error"
    broad = FIXED + "".join("\ndef f%d():\n    return %d\n" % (i, i) for i in range(20))
    assert run("```python\n%s```" % broad)[2]["reason"].startswith("edit too broad")


def test_http_to_https():
    line = ['URL = "http://api.partner.example/v1"']
    assert http_to_https(line, {"line": 1}) == ['URL = "https://api.partner.example/v1"']
    assert http_to_https(['U = "http://localhost:8080"'], {"line": 1}) is None
    assert http_to_https(['U = ("http://a.example", "http://b.example")'], {"line": 1}) is None


def test_fence_inside_file_and_far_edits_and_symlinks():
    with_fence = FIXED + '\nDOC = """\n```\nexample\n```\n"""\n'
    pr, f, out = run("```python\n%s```" % with_fence)
    assert out["outcome"] == "pr" and "example" in f.opened[0]["src"]
    long_src = SRC + "".join("\n\ndef keep%d():\n    return %d\n" % (i, i) for i in range(8))
    far = long_src.replace('r"(a+)+b"', 'r"a+b"').replace("return 7", "return 70")
    f0 = Fake("```python\n%s```" % far)
    open(os.path.join(f0.repo, "pkg", "m.py"), "w").write(long_src)
    out = RemediationAgent(f0).llm_fix({"repo": "r"}, "python:S8786", ISSUE)
    assert out is None and [kw for a, kw in f0.audits if a == "llm.fix.outcome"][0]["reason"].startswith(
        "edit away from the flagged lines")
    f = Fake("unused")
    os.remove(os.path.join(f.repo, "pkg", "m.py"))
    os.symlink("/etc/hostname", os.path.join(f.repo, "pkg", "m.py"))
    assert RemediationAgent(f).llm_fix({"repo": "r"}, "python:S8786", ISSUE) is None
    assert [kw for a, kw in f.audits if a == "llm.fix.outcome"][0]["reason"].startswith("file is a symlink")


def test_http_to_https_keeps_private_and_namespace_urls():
    for u in ("http://10.0.3.4/x", "http://192.168.1.9", "http://172.20.0.1", "http://billing",
              "http://svc.ns.svc.cluster.local", "http://www.w3.org/2001/XMLSchema"):
        assert http_to_https(['U = "%s"' % u], {"line": 1}) is None, u
    assert http_to_https(['U = "http://" + host'], {"line": 1}) is None


def test_commented_code_keeps_prose_and_pragmas():
    from mesh.agents.fixers_more import commented_code
    lines = ["#!/usr/bin/env python", "# -*- coding: utf-8 -*-", "# Explains the module.", "# x = compute(1)",
             "# y = x + 1", "VALUE = 1"]
    out = commented_code(lines, {"line": 4, "rule": "python:S125"})
    assert out == ["#!/usr/bin/env python", "# -*- coding: utf-8 -*-", "# Explains the module.", "VALUE = 1"]


def test_parser_feature_names_are_not_rewritten():
    line = ['f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);']
    assert http_to_https(line, {"line": 1}) is None
    assert http_to_https(['f.setFeature("http://xml.org/sax/features/external-general-entities", false);'],
                         {"line": 1}) is None


def test_prose_with_brackets_is_kept():
    from mesh.agents.fixers_more import commented_code
    lines = ["# Retries (see docs) are capped.", "# result = call(x)", "VALUE = 1"]
    assert commented_code(lines, {"line": 2, "rule": "python:S125"}) == ["# Retries (see docs) are capped.", "VALUE = 1"]


def test_retry_feeds_verifier_findings_back_and_updates_the_same_pr():
    pr, f, _ = run("```python\n%s```" % SRC.replace('r"(a+)+b"', 'r"(a|a)+b"'))   # first attempt: still flagged
    prompts, updates = [], []
    f.reply = "```python\n%s```" % FIXED
    f.complete = lambda agent, system, prompt, max_tokens=0: prompts.append(prompt) or f.reply
    f.update_pr = lambda p, wd, msg, author: updates.append((p["id"], msg, open(os.path.join(wd, "pkg", "m.py")).read()))
    ev = {"checks": [{"check": "all 1 targeted issues gone", "ok": False}], "still_open": [("pkg/m.py", "Simplify")],
          "new_issues": [("python:S5843", "pkg/m.py", 3, "Too complex")]}
    out = RemediationAgent(f).llm_retry({"repo": "r"}, pr, ev)
    assert out["attempt"] == 2 and updates and 'r"a+b"' in updates[0][2]
    assert "REJECTED" in prompts[0] and "Still flagged" in prompts[0] and "python:S5843 pkg/m.py:3" in prompts[0]
    f.complete = lambda *a, **k: "NO_CHANGE: cannot be done safely"
    assert RemediationAgent(f).llm_retry({"repo": "r"}, out, ev) is None
    assert [kw["outcome"] for a, kw in f.audits if a == "llm.fix.retry"] == ["pushed", "gave-up"]


def test_generated_tests_that_inspect_internals_are_dropped():
    from mesh.agents.test_generator import drop_introspection_tests
    code = ('import types\nfrom m import scale\n\n\ndef _get_helper():\n    return [c for c in scale.__code__.co_consts]\n\n\n'
            'def test_scale_value():\n    assert scale(2) == 20\n\n\n'
            'def test_inner_helper():\n    assert len(_get_helper()) == 1\n')
    out, removed = drop_introspection_tests(code)
    assert removed == ["test_inner_helper"] and "def test_scale_value" in out and "co_consts" not in out
    compile(out, "t.py", "exec")

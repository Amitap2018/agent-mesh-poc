"""A run never opens a second PR, or moves the branch, for something a person is already reviewing."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.adapters.scm import GitHubRepoSCM, LocalGitSCM  # noqa: E402


def test_local_reuses_the_open_pr(tmp_path):
    scm = LocalGitSCM(str(tmp_path))
    held = {"id": 7, "repo": "r", "branch": "agent/fix-s2068", "status": "awaiting-human", "title": "t"}
    json.dump(held, open(os.path.join(scm.pr_dir, "7.json"), "w"))
    out = scm.open_pr("r", "/nonexistent", "agent/fix-s2068", "t", "b", "remediation")   # no git call happens
    assert out["existing"] and out["id"] == 7
    assert len(os.listdir(scm.pr_dir)) == 1
    json.dump(dict(held, status="merged"), open(os.path.join(scm.pr_dir, "7.json"), "w"))
    assert scm.find_open_pr("r", "agent/fix-s2068") is None


def test_github_reuses_the_open_pr():
    s = GitHubRepoSCM("acme", ["r"])
    calls = []
    s._call = lambda m, p, b=None: calls.append((m, p)) or [{"number": 9, "title": "t", "labels": [{"name": "x"}]}]
    out = s.open_pr("r", "/nonexistent", "agent/fix", "t", "b", "remediation")
    assert out["existing"] and out["id"] == 9 and all(m == "GET" for m, _ in calls)

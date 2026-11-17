"""Auto-merge: an approved PR merges only when every check on the approved commit is green and GitHub
reports it mergeable; the per-repo switch can turn merging off. Against a fake REST API."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.adapters.scm import GitHubRepoSCM  # noqa: E402
from mesh.orchestrator import Orchestrator  # noqa: E402

SHA = "f" * 40


def gh(runs=(), statuses=(), head=SHA, mergeable=True, state="clean"):
    s = GitHubRepoSCM("acme", ["r"])

    def call(method, path, body=None):
        if path.endswith("/check-runs?per_page=100"):
            return {"check_runs": list(runs)}
        if path.endswith("/status"):
            return {"statuses": list(statuses)}
        if path.endswith("/pulls/7"):
            return {"head": {"sha": head}, "mergeable": mergeable, "mergeable_state": state}
        raise AssertionError(path)
    s._call = call
    return s


PR = {"id": 7, "repo": "r", "head_sha": SHA}
ok = {"name": "build", "status": "completed", "conclusion": "success"}


def test_ready_only_when_all_checks_green_and_mergeable():
    assert gh([ok], [{"context": "sonar", "state": "success"}]).merge_readiness(dict(PR)) == ("ready", "")


def test_failed_or_running_checks_hold_the_merge():
    bad = dict(ok, conclusion="failure")
    assert gh([ok, bad]).merge_readiness(dict(PR))[0] == "blocked"
    assert gh([dict(ok, status="in_progress", conclusion=None)]).merge_readiness(dict(PR))[0] == "waiting"
    assert gh(statuses=[{"context": "ci/jenkins", "state": "error"}]).merge_readiness(dict(PR))[0] == "blocked"
    assert gh(statuses=[{"context": "ci/jenkins", "state": "pending"}]).merge_readiness(dict(PR))[0] == "waiting"


def test_github_merge_state_is_respected():
    assert gh([ok], state="dirty").merge_readiness(dict(PR)) == ("blocked", "merge conflict with the base branch")
    assert gh([ok], state="blocked").merge_readiness(dict(PR))[0] == "blocked"
    assert gh([ok], state="behind").merge_readiness(dict(PR))[0] == "blocked"
    assert gh([ok], mergeable=None, state="unknown").merge_readiness(dict(PR))[0] == "waiting"
    assert gh([ok], head="0" * 40).merge_readiness(dict(PR)) == ("blocked", "new commits since approval")
    assert gh([ok]).merge_readiness({"id": 7, "repo": "r"})[0] == "blocked"     # never without an approved sha


class FakeSCM:
    def __init__(self, readiness=("ready", "")):
        self.merged, self.readiness = [], readiness

    def open_prs(self):
        return [{"id": 1, "repo": "svc-a", "title": "t"}, {"id": 2, "repo": "payments-api", "title": "t"}]

    def review_state(self, pr):
        pr["head_sha"] = SHA
        return "approved", "alice", ""

    def merge_readiness(self, pr):
        return self.readiness

    def merge_pr(self, pr, who):
        self.merged.append(pr["id"])


def orch(auto_merge, readiness=("ready", "")):
    o = Orchestrator.__new__(Orchestrator)
    o.cfg = {"approvals": {"auto_merge": auto_merge}}
    o.ctx = type("C", (), {"scm": FakeSCM(readiness)})()
    o.agents = {"discovery": type("D", (), {"run": lambda self: []})()}
    o.state = type("S", (), {"data": {}, "save": lambda self: None})()
    o.audit = lambda *a, **k: None
    return o


def test_switch_and_exclusions():
    o = orch({"enabled": True, "repos": ["*"], "exclude": ["payments-*"]})
    res = o.reconcile()
    assert o.ctx.scm.merged == [1]
    assert res[1]["state"].startswith("approved, merge by hand")
    o = orch(False)
    o.reconcile()
    assert o.ctx.scm.merged == []
    o = orch(True)                     # the old behaviour: on everywhere
    o.reconcile()
    assert o.ctx.scm.merged == [1, 2]


def test_not_ready_is_reported_not_merged():
    o = orch(True, ("waiting", "checks still running: build"))
    res = o.reconcile()
    assert o.ctx.scm.merged == [] and res[0]["state"] == "approved, waiting: checks still running: build"

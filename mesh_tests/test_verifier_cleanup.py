"""The verifier's per-PR token and throwaway project are removed even when something fails."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.agents.verifier import VerifierAgent  # noqa: E402


class Sonar:
    def __init__(self, fail_at):
        self.fail_at, self.calls = fail_at, []

    def create_project(self, key, name):
        self.calls.append(("create", key))

    def generate_project_token(self, name, key):
        self.calls.append(("token", name))
        if self.fail_at == "token":
            raise RuntimeError("token api down")
        return "squ_x"

    def wait_for_ce(self, key):
        raise ValueError("unexpected CE payload")

    def post(self, path, **kw):
        self.calls.append(("revoke", kw["name"]))

    def delete_project(self, key):
        self.calls.append(("delete", key))


class Runner:
    def __init__(self, fail):
        self.fail = fail

    def run(self, wd, label):
        if self.fail:
            raise OSError("pod could not be scheduled")
        return {"ok": True, "steps": [], "log": None}


@pytest.mark.parametrize("fail_at", ["token", "runner", "ce"])
def test_cleanup_on_every_failure_path(fail_at):
    sonar = Sonar(fail_at)

    class V(VerifierAgent):          # a subclass, so the real class is left untouched
        pass
    V.sonar = property(lambda self: sonar)
    v = V.__new__(V)
    v.ctx = type("C", (), {"runner_factory": staticmethod(lambda var, parameters: Runner(fail_at == "runner"))})()
    v.audit = lambda *a, **k: None
    with pytest.raises(Exception):
        v._analyse_branch({"id": 5}, {"sonar_key": "k", "repo": "r"}, "/tmp")
    assert ("revoke", "verify-k-verify-pr5") in sonar.calls and ("delete", "k-verify-pr5") in sonar.calls

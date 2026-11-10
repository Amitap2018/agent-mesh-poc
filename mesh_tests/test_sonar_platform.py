"""The shared SonarQube platform setup (local bootstrap and AKS pilot), against a fake SonarQube."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from mesh.adapters.secrets import FileVault  # noqa: E402
from sonar_platform import GATE, configure  # noqa: E402


class FakeSonar:
    def __init__(self):
        self.posts, self.conditions = [], []

    def post(self, path, **kw):
        self.posts.append((path, kw))
        if path == "/api/user_tokens/generate":
            return {"token": "squ_" + kw["login"]}
        if path == "/api/qualitygates/create_condition":
            self.conditions.append({"metric": kw["metric"], "op": kw["op"], "error": kw["error"], "id": len(self.conditions)})
        return {}

    def get(self, path, **kw):
        return {"qualitygates": []}

    def gate_conditions(self, gate):
        return self.conditions


def test_configure_creates_identities_gate_and_defaults(tmp_path):
    a, vault = FakeSonar(), FileVault(str(tmp_path))
    configure(a, vault)
    for role in ("reader", "onboarding", "verifier"):
        assert vault.get("sonar-agent-" + role) == "squ_agent-" + role
    paths = [p for p, _ in a.posts]
    assert ("/api/qualitygates/create", {"name": GATE}) in a.posts and "/api/qualitygates/set_as_default" in paths
    assert {c["metric"] for c in a.conditions} >= {"coverage", "new_coverage", "security_rating"}
    reader_perms = [kw["permission"] for p, kw in a.posts if p == "/api/permissions/add_user" and kw["login"] == "agent-reader"]
    assert reader_perms == []                       # the read-only agents get no global permission

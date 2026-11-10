"""Kubernetes job-per-step sandbox, against a fake API server."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.adapters.sandbox_k8s import KubernetesJobSandbox  # noqa: E402


class FakeAPI:
    def __init__(self, exit_code=0, finish=True):
        self.calls, self.exit_code, self.finish = [], exit_code, finish

    def call(self, method, path, body=None, raw=False):
        self.calls.append((method, path, body))
        if method == "POST" and path.endswith("/jobs"):
            return {"metadata": {"uid": "uid-1"}}
        if method == "GET" and "/jobs/" in path:
            return {"status": {"succeeded": 1} if self.finish and self.exit_code == 0 else
                    {"failed": 1} if self.finish else {}}
        if method == "GET" and path.endswith("/log"):
            return "step output"
        if method == "GET" and "/pods?" in path:
            return {"items": [{"metadata": {"name": "p1"}, "status": {"containerStatuses": [
                {"state": {"terminated": {"exitCode": self.exit_code}}}]}}]}
        return {}


def sandbox(tmp_path, api):
    return KubernetesJobSandbox({"image": "registry.example/agent-mesh:1.0.0", "work_root": str(tmp_path),
                                 "poll_seconds": 0, "grace_seconds": 0}, api=api)


def test_token_goes_through_a_step_secret_never_the_job(tmp_path):
    (tmp_path / "w1").mkdir()
    api = FakeAPI()
    code, out = sandbox(tmp_path, api).run("pysonar ...", str(tmp_path / "w1"), offline=False,
                                           env={"SONAR_TOKEN": "squ_SECRET", "SONAR_SCANNER_SKIP_JRE_PROVISIONING": "true"},
                                           egress="sonar")
    assert (code, out) == (0, "step output")
    posts = [c for c in api.calls if c[0] == "POST"]
    job, secret = posts[0][2], posts[1][2]
    assert secret["kind"] == "Secret" and secret["stringData"] == {"SONAR_TOKEN": "squ_SECRET"}
    assert secret["metadata"]["ownerReferences"][0]["uid"] == "uid-1"
    assert "squ_SECRET" not in json.dumps(job)
    env = job["spec"]["template"]["spec"]["containers"][0]["env"]
    assert {"name": "SONAR_TOKEN", "valueFrom": {"secretKeyRef": {"name": secret["metadata"]["name"],
                                                                  "key": "SONAR_TOKEN"}}} in env
    assert job["spec"]["template"]["metadata"]["labels"]["mesh.acme.example/egress"] == "sonar"
    deletes = [c[1] for c in api.calls if c[0] == "DELETE"]
    assert any("/jobs/" in d for d in deletes) and any("/secrets/" in d for d in deletes)


def test_offline_step_is_hardened_and_has_no_egress(tmp_path):
    (tmp_path / "w2").mkdir()
    api = FakeAPI(exit_code=3)
    code, _ = sandbox(tmp_path, api).run("pytest", str(tmp_path / "w2"), offline=True)
    assert code == 3
    job = [c for c in api.calls if c[0] == "POST"][0][2]
    pod = job["spec"]["template"]["spec"]
    c = pod["containers"][0]
    assert job["spec"]["template"]["metadata"]["labels"]["mesh.acme.example/egress"] == "none"
    assert pod["automountServiceAccountToken"] is False and pod["runtimeClassName"] == "gvisor"
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert c["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                    "capabilities": {"drop": ["ALL"]}}
    assert c["volumeMounts"][0] == {"name": "work", "mountPath": "/workspace", "subPath": "w2"}
    assert c["volumeMounts"][2]["readOnly"] is True                  # shared Maven cache: read-only tail
    assert "maven.repo.local.tail=/deps/repository" in [e["value"] for e in c["env"] if e["name"] == "MAVEN_ARGS"][0]
    assert not [x for x in api.calls if "/secrets" in x[1]]          # no secret for a step without one


def test_workdir_outside_the_shared_volume_is_refused(tmp_path):
    api = FakeAPI()
    code, out = sandbox(tmp_path / "work", api).run("id", "/etc", offline=True)
    assert code == 126 and not api.calls


def test_timeout_reports_124_and_still_cleans_up(tmp_path):
    (tmp_path / "w3").mkdir()
    api = FakeAPI(finish=False)
    code, out = sandbox(tmp_path, api).run("sleep 999", str(tmp_path / "w3"), timeout=0, offline=True)
    assert code == 124 and "TIMEOUT" in out
    assert any(c[0] == "DELETE" for c in api.calls)


def test_only_package_steps_write_the_shared_cache(tmp_path):
    (tmp_path / "w4").mkdir()
    api = FakeAPI()
    sandbox(tmp_path, api).run("mvn dependency:go-offline", str(tmp_path / "w4"), offline=False, egress="packages")
    c = [x for x in api.calls if x[0] == "POST"][0][2]["spec"]["template"]["spec"]["containers"][0]
    assert c["volumeMounts"][2]["readOnly"] is False


def test_secret_is_deleted_even_if_the_job_delete_fails(tmp_path):
    (tmp_path / "w5").mkdir()

    class Flaky(FakeAPI):
        def call(self, method, path, body=None, raw=False):
            if method == "DELETE" and "/jobs/" in path:
                self.calls.append((method, path, body))
                raise TimeoutError("api server slow")
            return super().call(method, path, body, raw)
    api = Flaky()
    sandbox(tmp_path, api).run("x", str(tmp_path / "w5"), offline=False, env={"SONAR_TOKEN": "t"}, egress="sonar")
    assert any(c[0] == "DELETE" and "/secrets/" in c[1] for c in api.calls)


def test_steps_can_be_pinned_to_the_sandbox_node_pool(tmp_path):
    (tmp_path / "w6").mkdir()
    api = FakeAPI()
    sb = KubernetesJobSandbox({"image": "x", "work_root": str(tmp_path), "poll_seconds": 0, "grace_seconds": 0,
                               "runtime_class": "kata-vm-isolation",
                               "node_selector": {"kubernetes.azure.com/agentpool": "sandbox"},
                               "tolerations": [{"key": "sandbox", "operator": "Equal", "value": "true",
                                                "effect": "NoSchedule"}]}, api=api)
    sb.run("id", str(tmp_path / "w6"), offline=True)
    pod = [c for c in api.calls if c[0] == "POST"][0][2]["spec"]["template"]["spec"]
    assert pod["runtimeClassName"] == "kata-vm-isolation"
    assert pod["nodeSelector"] == {"kubernetes.azure.com/agentpool": "sandbox"} and pod["tolerations"][0]["key"] == "sandbox"

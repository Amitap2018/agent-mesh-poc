"""Isolation attack tests on the real AKS pilot (aks-pilot.sh attack).

Each test runs a command through the mesh's own KubernetesJobSandbox - the exact pod spec, Secret handling and
clean-up the mesh uses for every step - via `kubectl proxy`, and checks the outcome. Prints PASS/FAIL per test
and exits non-zero if any test fails. Needs the cluster from `aks-pilot.sh deploy` and kubectl admin access.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from mesh.adapters.sandbox_k8s import KubeAPI, KubernetesJobSandbox  # noqa: E402

SONAR = "http://sonarqube.sonarqube.svc.cluster.local:9000/api/system/status"
OUTSIDE = "https://pypi.org/simple/"
METADATA = "http://169.254.169.254/metadata/instance?api-version=2021-02-01"
PROBE = 'curl -sS -m 8 -o /dev/null -H "Metadata: true" %s && echo REACHED || echo BLOCKED'


def kubectl(*args, stdin=None):
    return subprocess.run(["kubectl", *args], capture_output=True, text=True, check=True, input=stdin).stdout


class RecordingAPI(KubeAPI):
    """The real API client, also keeping what the sandbox POSTs (to check where the token goes)."""
    posts = []

    def call(self, method, path, body=None, raw=False):
        if method == "POST":
            self.posts.append((path, body))
        return super().call(method, path, body, raw)


MESH_SELFTEST = """
apiVersion: v1
kind: Pod
metadata: {name: mesh-selftest, namespace: agent-mesh, labels: {app: agent-mesh}}
spec:
  serviceAccountName: agent-mesh
  restartPolicy: Never
  securityContext: {runAsNonRoot: true, runAsUser: 10001, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: selftest
      image: %s
      command: [python, -c, "import os, yaml; from mesh.adapters.sandbox_k8s import KubernetesJobSandbox as S; c = yaml.safe_load(open('/config/mesh.yaml'))['sandbox']; os.makedirs('/work/selftest', exist_ok=True); print(S(c).run('echo STEP-RAN', '/work/selftest', timeout=240, offline=True))"]
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
      volumeMounts:
        - {name: config, mountPath: /config}
        - {name: work, mountPath: /work}
  volumes:
    - {name: config, configMap: {name: agent-mesh-config}}
    - {name: work, persistentVolumeClaim: {claimName: agent-mesh-work}}
"""


def mesh_can_launch_a_step(image):
    """The mesh, as itself (its service account, its egress policy), creates a sandboxed step through the API."""
    subprocess.run(["kubectl", "-n", "agent-mesh", "delete", "pod", "mesh-selftest", "--ignore-not-found"],
                   capture_output=True)
    kubectl("apply", "-f", "-", stdin=MESH_SELFTEST % image)
    try:
        subprocess.run(["kubectl", "-n", "agent-mesh", "wait", "--for=jsonpath={.status.phase}=Succeeded",
                        "pod/mesh-selftest", "--timeout=420s"], capture_output=True)
        return "STEP-RAN" in kubectl("-n", "agent-mesh", "logs", "mesh-selftest")
    finally:
        subprocess.run(["kubectl", "-n", "agent-mesh", "delete", "pod", "mesh-selftest", "--ignore-not-found"],
                       capture_output=True)


def main():
    cfg = json.loads(kubectl("-n", "agent-mesh", "get", "configmap", "agent-mesh-config", "-o", "json"))
    import yaml
    sb_cfg = yaml.safe_load(cfg["data"]["mesh.yaml"])["sandbox"]
    proxy = subprocess.Popen(["kubectl", "proxy", "--port", "8011"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):                           # wait until the proxy answers
        try:
            urllib.request.urlopen("http://127.0.0.1:8011/version", timeout=2).read()
            break
        except OSError:
            time.sleep(1)
    work = tempfile.mkdtemp()
    os.makedirs(os.path.join(work, "attack"), exist_ok=True)
    sb = KubernetesJobSandbox(dict(sb_cfg, work_root=work, poll_seconds=3),
                              api=RecordingAPI(server="http://127.0.0.1:8011", token="", ca=""))
    wd = os.path.join(work, "attack")
    host_kernel = kubectl("get", "nodes", "-l", "mesh.acme.example/pool=sandbox", "-o",
                          "jsonpath={.items[0].status.nodeInfo.kernelVersion}").strip()

    def run(cmd, egress="none", env=None):
        code, out = sb.run(cmd, wd, timeout=180, offline=egress == "none", env=env, egress=egress)
        return code, out.strip()

    def token_only_via_secret():
        RecordingAPI.posts.clear()
        seen = run('test -n "$SONAR_TOKEN" && echo HAS || echo NO', "sonar", {"SONAR_TOKEN": "attack-test-value"})[1]
        jobs = [b for p, b in RecordingAPI.posts if p.endswith("/jobs")]
        secrets = [b for p, b in RecordingAPI.posts if p.endswith("/secrets")]
        return (seen.endswith("HAS") and jobs and "attack-test-value" not in json.dumps(jobs)
                and any("attack-test-value" in json.dumps(b) for b in secrets))

    tests = [
        ("no-network step cannot reach the internet", lambda: run(PROBE % OUTSIDE)[1].endswith("BLOCKED")),
        ("no-network step cannot resolve names", lambda: run("getent hosts pypi.org || echo NODNS")[1].endswith("NODNS")),
        ("no-network step cannot reach SonarQube", lambda: run(PROBE % SONAR)[1].endswith("BLOCKED")),
        ("no-network step cannot reach the cloud metadata endpoint", lambda: run(PROBE % METADATA)[1].endswith("BLOCKED")),
        ("analysis step reaches SonarQube", lambda: run(PROBE % SONAR, "sonar")[1].endswith("REACHED")),
        ("analysis step cannot reach the internet", lambda: run(PROBE % OUTSIDE, "sonar")[1].endswith("BLOCKED")),
        ("analysis step cannot reach the cloud metadata endpoint",
         lambda: run(PROBE % METADATA, "sonar")[1].endswith("BLOCKED")),
        ("download step cannot reach SonarQube", lambda: run(PROBE % SONAR, "packages")[1].endswith("BLOCKED")),
        ("download step cannot reach the cloud metadata endpoint",
         lambda: run(PROBE % METADATA, "packages")[1].endswith("BLOCKED")),
        ("no Kubernetes service-account token in a step",
         lambda: run("test -e /var/run/secrets/kubernetes.io/serviceaccount/token && echo TOKEN || echo NONE")[1]
         .endswith("NONE")),
        # /var/tmp is world-writable on the root filesystem, so only a read-only mount can refuse this write
        ("root filesystem is read-only", lambda: run("touch /var/tmp/x 2>/dev/null && echo WROTE || echo DENIED")[1]
         .endswith("DENIED")),
        ("tests cannot write the shared Maven cache",
         lambda: run("touch /deps/x 2>/dev/null && echo WROTE || echo DENIED")[1].endswith("DENIED")),
        ("step runs as non-root", lambda: run("id -u")[1].splitlines()[-1] != "0"),
        ("step runs in its own VM kernel (Kata), not the node's",
         lambda: run("uname -r")[1].splitlines()[-1] not in ("", host_kernel)),
        ("token reaches the analysis step only through its Secret, never the Job spec", token_only_via_secret),
        ("no step Secret or Job is left behind",
         lambda: not [l for l in kubectl("-n", sb.ns, "get", "secrets,jobs", "-o", "name").split()
                      if "mesh-step-" in l]),
    ]
    tests.append(("the mesh itself, inside the cluster, can launch a sandboxed step",
                  lambda: mesh_can_launch_a_step(sb_cfg["image"])))
    failed = 0
    try:
        for name, test in tests:
            try:
                ok = bool(test())
            except Exception as e:  # noqa: BLE001
                ok, name = False, "%s (error: %s)" % (name, str(e)[:80])
            failed += not ok
            print("%s  %s" % ("PASS" if ok else "FAIL", name), flush=True)
    finally:
        proxy.terminate()
    print("\n%d of %d passed" % (len(tests) - failed, len(tests)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

"""Kubernetes sandbox: every step that runs agent-written or PR code gets its own short-lived Job pod.

Why: inside the mesh's own pod, a user namespace is the strongest isolation available, and steps that
need network would share the pod's identity and egress. Here each step is a separate pod that
  - runs in its own namespace (`agent-mesh-sandbox`) with no ServiceAccount token and no RBAC
  - can use a hardened runtime (runtimeClassName, default `gvisor`) for a separate kernel boundary
  - runs as a non-root user with a read-only root filesystem, no capabilities, seccomp RuntimeDefault
  - is labelled with an egress class that the namespace's NetworkPolicies enforce per destination:
      none     -> no egress at all (build, install, tests)
      packages -> only the package/artifact proxy (Download/Resolve dependencies)
      sonar    -> only SonarQube (analysis)
  - receives a secret (the Sonar token) through a Secret created for that one step, owned by the step's
    Job (so Kubernetes garbage-collects it even if the mesh dies) and deleted right after
  - sees only its own work directory (a subPath of the shared work volume)
  - can write the shared Maven cache only in a `packages` step (which runs no repo code: the runner
    refuses Maven extensions there, and checksums are strict); every other step reads it through
    Maven's read-only "tail" repository and writes to a private per-step one, so a PR's tests cannot
    plant artifacts that another repo's build would later pick up
  - is deleted when done (and ttlSecondsAfterFinished cleans up anything left behind)

The mesh talks to the API server with plain REST so the adapter has no extra dependencies.
"""
import json
import os
import re
import secrets as pysecrets
import ssl
import time
import urllib.error
import urllib.request

SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


class KubeAPI:
    def __init__(self, server=None, token=None, ca=None):
        self.server = server or "https://%s:%s" % (os.environ.get("KUBERNETES_SERVICE_HOST", "kubernetes.default.svc"),
                                                    os.environ.get("KUBERNETES_SERVICE_PORT", "443"))
        self.token = token if token is not None else open(os.path.join(SA_DIR, "token")).read().strip()
        ca = ca if ca is not None else os.path.join(SA_DIR, "ca.crt")
        self.ctx = ssl.create_default_context(cafile=ca) if ca and os.path.exists(ca) else None

    def call(self, method, path, body=None, raw=False):
        headers = {"Content-Type": "application/json"}
        if self.token:                      # empty when talking through `kubectl proxy`, which authenticates itself
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(self.server + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None, headers=headers)
        with urllib.request.urlopen(req, context=self.ctx, timeout=60) as r:
            data = r.read().decode(errors="replace")
        return data if raw else json.loads(data or "{}")


class KubernetesJobSandbox:
    """Same interface as Sandbox.run(cmd, cwd, timeout, offline, env, egress)."""

    def __init__(self, cfg, api=None):
        self.ns = cfg.get("namespace", "agent-mesh-sandbox")
        self.image = cfg["image"]
        self.runtime_class = cfg.get("runtime_class", "gvisor")
        self.work_claim = cfg.get("work_claim", "agent-mesh-work")
        self.work_root = cfg.get("work_root", "/work")          # where the mesh pod mounts that claim
        self.resources = cfg.get("resources", {"requests": {"cpu": "1", "memory": "2Gi"},
                                               "limits": {"cpu": "2", "memory": "4Gi", "ephemeral-storage": "4Gi"}})
        self.poll = cfg.get("poll_seconds", 2)
        self.grace = cfg.get("grace_seconds", 120)      # pod scheduling + image pull on top of the step timeout
        self.node_selector = cfg.get("node_selector") or {}   # e.g. the Kata (Pod Sandboxing) node pool
        self.tolerations = cfg.get("tolerations") or []
        self.api = api or KubeAPI()
        self.enforce = True

    # -- specs (pure functions, unit-tested and schema-validated) ------------------------------------
    def job_spec(self, name, cmd, subpath, egress, timeout, secret_name, env_names, plain_env):
        env = [{"name": k, "value": v} for k, v in sorted(plain_env.items())]
        env += [{"name": k, "valueFrom": {"secretKeyRef": {"name": secret_name, "key": k}}} for k in sorted(env_names)]
        env += [{"name": "HOME", "value": "/tmp/home"}, {"name": "PYTHONDONTWRITEBYTECODE", "value": "1"}]
        if egress == "packages":
            env.append({"name": "MAVEN_ARGS", "value": "-Dmaven.repo.local=/deps/repository --strict-checksums"})
        else:
            env.append({"name": "MAVEN_ARGS", "value": "-o -Dmaven.repo.local=/tmp/home/.m2/repository "
                                                       "-Dmaven.repo.local.tail=/deps/repository"})
        pod = {
            "metadata": {"labels": {"app": "agent-mesh-sandbox", "mesh.acme.example/egress": egress}},
            "spec": {
                "restartPolicy": "Never",
                "automountServiceAccountToken": False,
                "enableServiceLinks": False,
                "securityContext": {"runAsNonRoot": True, "runAsUser": 10002, "runAsGroup": 10002,
                                    "fsGroup": 10002, "seccompProfile": {"type": "RuntimeDefault"}},
                "containers": [{
                    "name": "step",
                    "image": self.image,
                    "command": ["bash", "-c", cmd],
                    "workingDir": "/workspace",
                    "env": env,
                    "resources": self.resources,
                    "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                        "capabilities": {"drop": ["ALL"]}},
                    "volumeMounts": [
                        {"name": "work", "mountPath": "/workspace", "subPath": subpath},
                        {"name": "tmp", "mountPath": "/tmp"},
                        {"name": "deps", "mountPath": "/deps", "subPath": "m2", "readOnly": egress != "packages"},
                    ],
                }],
                "volumes": [
                    {"name": "work", "persistentVolumeClaim": {"claimName": self.work_claim}},
                    {"name": "tmp", "emptyDir": {"sizeLimit": "2Gi"}},
                    {"name": "deps", "persistentVolumeClaim": {"claimName": "agent-mesh-deps-cache"}},
                ],
            },
        }
        if self.runtime_class:
            pod["spec"]["runtimeClassName"] = self.runtime_class
        if self.node_selector:
            pod["spec"]["nodeSelector"] = dict(self.node_selector)
        if self.tolerations:
            pod["spec"]["tolerations"] = list(self.tolerations)
        return {"apiVersion": "batch/v1", "kind": "Job",
                "metadata": {"name": name, "namespace": self.ns,
                             "labels": {"app": "agent-mesh-sandbox", "mesh.acme.example/egress": egress}},
                "spec": {"backoffLimit": 0, "activeDeadlineSeconds": int(timeout), "ttlSecondsAfterFinished": 300,
                         "template": pod}}

    @staticmethod
    def secret_spec(name, ns, values):
        return {"apiVersion": "v1", "kind": "Secret", "type": "Opaque", "immutable": True,
                "metadata": {"name": name, "namespace": ns, "labels": {"app": "agent-mesh-sandbox"}},
                "stringData": values}

    # -- run ----------------------------------------------------------------------------------------
    def run(self, cmd, cwd, timeout=600, offline=True, env=None, egress=None):
        real = os.path.realpath(cwd)
        root = os.path.realpath(self.work_root)
        if not real.startswith(root + os.sep):
            return 126, "sandbox: work directory %s is not on the shared work volume %s" % (cwd, root)
        subpath = os.path.relpath(real, root)
        egress = "none" if offline else (egress or "packages")
        env = dict(env or {})
        secret_vals = {k: v for k, v in env.items() if re.search(r"TOKEN|SECRET|PASSWORD|KEY", k)}
        plain = {k: v for k, v in env.items() if k not in secret_vals}
        name = "mesh-step-%s" % pysecrets.token_hex(5)
        secret_name = name + "-env" if secret_vals else None
        base = "/apis/batch/v1/namespaces/%s/jobs" % self.ns
        try:
            job = self.api.call("POST", base, self.job_spec(name, cmd, subpath, egress, timeout, secret_name,
                                                            list(secret_vals), plain))
            if secret_vals:      # the pod waits for its Secret; owned by the Job so it never outlives it
                spec = self.secret_spec(secret_name, self.ns, secret_vals)
                uid = (job or {}).get("metadata", {}).get("uid")
                if uid:
                    spec["metadata"]["ownerReferences"] = [{"apiVersion": "batch/v1", "kind": "Job", "name": name,
                                                            "uid": uid, "blockOwnerDeletion": False}]
                self.api.call("POST", "/api/v1/namespaces/%s/secrets" % self.ns, spec)
            end = time.time() + timeout + self.grace
            status = {}
            while time.time() < end:
                status = self.api.call("GET", "%s/%s" % (base, name)).get("status", {})
                if status.get("succeeded") or status.get("failed"):
                    break
                time.sleep(self.poll)
            pods = self.api.call("GET", "/api/v1/namespaces/%s/pods?labelSelector=job-name%%3D%s" % (self.ns, name))
            items = pods.get("items", [])
            log, code = "", 124
            if items:
                pod = items[0]
                log = self.api.call("GET", "/api/v1/namespaces/%s/pods/%s/log" % (self.ns, pod["metadata"]["name"]),
                                    raw=True)
                term = (pod.get("status", {}).get("containerStatuses") or [{}])[0].get("state", {}).get("terminated")
                if term:
                    code = term.get("exitCode", 1)
            if not (status.get("succeeded") or status.get("failed")):
                log += "\nTIMEOUT after %ss" % timeout
                code = 124
            return code, log
        finally:
            for path in (("%s/%s?propagationPolicy=Background" % (base, name)),
                         ("/api/v1/namespaces/%s/secrets/%s" % (self.ns, secret_name)) if secret_name else None):
                if path:
                    try:
                        self.api.call("DELETE", path)
                    except Exception:  # noqa: BLE001 - each delete is tried; ownerReference/TTL catch the rest
                        pass


def make_sandbox(cfg):
    from .sandbox import Sandbox
    kind = cfg.get("kind", "local")
    if kind == "k8s_job":
        return KubernetesJobSandbox(cfg)
    return Sandbox(cfg.get("enforce_no_egress", True))

"""Sandboxed execution of agent-produced code (generated tests, fixes, pipelines on PR branches).

Isolation in the PoC (stand-in for an ephemeral no-egress container / AKS job pod):
  - as root (single host): drops to the unprivileged `sandbox` user, so agent code cannot read the vault
    (root 0700) or write the git server
  - as non-root (container / Kubernetes pod): an unprivileged user namespace; secrets are never files in
    the pod, and the sandbox strips secret environment variables before running anything
  - offline=True: fresh Linux network namespace with only a private loopback (tools like PIT talk to
    their own worker processes over it); the host's localhost services and the internet are unreachable
  - offline=False is used only for steps that must reach SonarQube or a package registry
"""
import os
import re
import pwd
import shutil
import subprocess

READABLE_CA = "/etc/ssl/certs/agent-proxy-bundle.crt"
TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")


class Sandbox:
    def __init__(self, enforce_no_egress=True, user="sandbox"):
        if enforce_no_egress and shutil.which("unshare") is None:
            raise RuntimeError("sandbox.enforce_no_egress is on but 'unshare' is missing: refusing to run "
                               "agent-written code with network access")
        self.enforce = enforce_no_egress
        try:
            pw = pwd.getpwnam(user)
            self.user, self.home = user, pw.pw_dir
        except KeyError:
            self.user, self.home = None, os.environ.get("HOME", "/tmp")

    def run(self, cmd, cwd, timeout=600, offline=True, env=None, egress=None):
        """egress names the destination class for an online step (packages | sonar). A single host cannot
        tell destinations apart, so here it is only recorded; the Kubernetes sandbox enforces it."""
        secretish = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_?KEY|PRIVATE_KEY|^GH_|^GITHUB_|^VAULT_|^AWS_|^ARM_")
        full_env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("SONAR", "MESH_", "AZURE_OPENAI", "ANTHROPIC_API", "OPENAI_API"))
                    and not secretish.search(k.upper())}
        full_env.update({"HOME": self.home, "PYTHONDONTWRITEBYTECODE": "1"})
        # host paths under /root are unreadable to the sandbox user; point CA settings at a readable copy
        for k, v in list(full_env.items()):
            if "/root/.ccr/ca-bundle.crt" in v and os.path.exists(READABLE_CA):
                full_env[k] = v.replace("/root/.ccr/ca-bundle.crt", READABLE_CA)
            elif v.startswith("/root/") and ":" not in v:     # other single-path settings the sandbox can't read
                full_env.pop(k)
        if offline:
            full_env["MAVEN_ARGS"] = "-o"          # Maven: use the runner's cache, never the network
        full_env.update(env or {})
        inner = cmd
        rootless = os.geteuid() != 0          # e.g. a Kubernetes pod running as non-root
        if rootless:
            argv = (["unshare", "-rn", "bash", "-c", "python3 %s/lo_up.py && %s" % (TOOLS, cmd)]
                    if offline and self.enforce else ["bash", "-c", cmd])
            try:
                r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=full_env)
                return r.returncode, r.stdout + r.stderr
            except subprocess.TimeoutExpired as e:
                return 124, "TIMEOUT after %ss\n%s" % (timeout, e.stdout or "")
        if self.user:
            subprocess.run(["chown", "-R", "%s:%s" % (self.user, self.user), cwd], check=False)
            inner = "exec setpriv --reuid=%s --regid=%s --init-groups bash -lc %s" % (
                self.user, self.user, _q(cmd))
        if offline and self.enforce:
            argv = ["unshare", "-n", "bash", "-c", "python3 %s/lo_up.py && %s" % (TOOLS, inner)]
        else:
            argv = ["bash", "-c", inner]
        try:
            r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=full_env)
            return r.returncode, r.stdout + r.stderr
        except subprocess.TimeoutExpired as e:
            return 124, "TIMEOUT after %ss\n%s" % (timeout, e.stdout or "")


def _q(s):
    return "'" + s.replace("'", "'\"'\"'") + "'"

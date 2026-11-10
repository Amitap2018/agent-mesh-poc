import os
import re
import shutil


class Context:
    """Everything an agent may touch. Each agent gets the Sonar client for *its own* identity."""

    def __init__(self, cfg, state, scm, sonar_clients, llm, sandbox, runner_factory, vault):
        self.cfg, self.state, self.scm, self.llm = cfg, state, scm, llm
        self.sonar_clients, self.sandbox, self.runner_factory, self.vault = sonar_clients, sandbox, runner_factory, vault
        self.mesh_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def sonar(self, role):
        return self.sonar_clients[role]


class Agent:
    name = "agent"
    sonar_role = "reader"

    def __init__(self, ctx):
        self.ctx = ctx
        self.sonar = ctx.sonar(self.sonar_role)

    def audit(self, action, **kw):
        return self.ctx.state.audit(self.name, action, **kw)


def read_props(text):
    props = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            props[k.strip()] = v.strip()
    return props


def python_packages(workdir):
    return sorted(d for d in os.listdir(workdir)
                  if os.path.isfile(os.path.join(workdir, d, "__init__.py")) and d != "tests")


def cleanup(path):
    shutil.rmtree(path, ignore_errors=True)


def coverage_output_path(pipeline_text):
    m = re.search(r"--cov-report=xml:(\S+)", pipeline_text or "")
    return m.group(1) if m else None

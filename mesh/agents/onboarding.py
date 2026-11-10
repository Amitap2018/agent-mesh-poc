"""Onboarding agent - wires a repo into SonarQube using approved org templates only.

Writes: sonar-project.properties (Python) or the JaCoCo plugin (Maven), the org pipeline
template, the Sonar project + quality gate, and a project-scoped analysis token stored in the
vault (never in the repo). Output is a pull request.
"""
import os
import re

from .base import Agent, cleanup, read_props
from .projects import maven_add_plugin, maven_project, python_project


class OnboardingAgent(Agent):
    name = "onboarding"
    sonar_role = "onboarding"

    def template(self, name):
        with open(os.path.join(self.ctx.mesh_dir, "templates", name)) as f:
            return f.read()

    def run(self, item):
        repo, key = item["repo"], item["sonar_key"]
        wd = self.ctx.scm.clone(repo)
        changes = []
        try:
            if item["build"] == "python":
                proj = python_project(wd)
                if not proj["source_dirs"]:
                    self.audit("onboarding.skipped", repo=repo, reason="no importable package or module found")
                    return None
                tests = proj["tests"]
                if not tests:
                    tests = "tests"
                    os.makedirs(os.path.join(wd, tests))
                    with open(os.path.join(wd, tests, "__init__.py"), "w") as f:
                        f.write("")
                    changes.append("created tests/ package so test and source code are analysed separately")
                pfile = os.path.join(wd, "sonar-project.properties")
                props_text = open(pfile).read() if os.path.exists(pfile) else ""
                props = read_props(props_text)
                wanted = {"sonar.projectKey": key, "sonar.projectName": repo,
                          "sonar.sources": ",".join(proj["source_dirs"]), "sonar.tests": tests,
                          "sonar.python.version": self.ctx.cfg["python_version"],
                          "sonar.python.coverage.reportPaths": "coverage.xml"}
                lines = props_text.splitlines()
                for k, v in wanted.items():
                    if props.get(k) == v:
                        continue
                    if k in props:
                        lines = [("%s=%s" % (k, v)) if l.strip().startswith(k + "=") else l for l in lines]
                        changes.append("%s: '%s' -> '%s'" % (k, props[k], v))
                    else:
                        lines.append("%s=%s" % (k, v))
                        changes.append("%s=%s" % (k, v))
                with open(pfile, "w") as f:
                    f.write("\n".join(lines) + "\n")
                install = proj["install"] or "-r requirements.txt"
                pipe = (self.template("azure-pipelines-python.yml")
                        .replace("{{DEPS}}", proj["download"] or "-r requirements.txt")
                        .replace("{{INSTALL}}", install)
                        .replace("{{COV}}", " ".join("--cov=%s" % d for d in proj["source_dirs"]))
                        .replace("{{TESTS}}", tests).replace("{{PROJECT_KEY}}", key))
                changes.append("dependencies downloaded as wheels only (no repo code runs with network), then `pip install %s` "
                               "offline in an isolated virtualenv" % install)
            elif item["build"] == "maven":
                pom_path = os.path.join(wd, "pom.xml")
                pom = open(pom_path).read()
                mp = maven_project(wd)
                if mp["multi_module"]:
                    self.audit("onboarding.skipped", repo=repo, reason="multi-module Maven builds need the "
                               "aggregate JaCoCo template (not in this PoC)")
                    return None
                if not mp["has_jacoco"]:
                    pom = maven_add_plugin(pom, self.template("jacoco-plugin.xml"))
                    changes.append("pom.xml: added JaCoCo to <build><plugins> so coverage is measured in `mvn verify`")
                if "<sonar.projectKey>" not in pom:
                    if "</properties>" in pom:
                        pom = pom.replace("</properties>",
                                          "  <sonar.projectKey>%s</sonar.projectKey>\n  </properties>" % key, 1)
                    changes.append("pom.xml: sonar.projectKey=%s" % key)
                with open(pom_path, "w") as f:
                    f.write(pom)
                pipe = self.template("azure-pipelines-maven.yml").replace("{{PROJECT_KEY}}", key)
            else:
                self.audit("onboarding.skipped", repo=repo, reason="build tool %s has no org template yet"
                           % item["build"])
                return None
            ppath = os.path.join(wd, "azure-pipelines.yml")
            old = open(ppath).read() if os.path.exists(ppath) else None
            if old != pipe:
                with open(ppath, "w") as f:
                    f.write(pipe)
                changes.append("azure-pipelines.yml: %s org template (tests + coverage + analysis)"
                               % ("replaced with" if old else "added"))
            # Sonar side: project, gate, scoped token in the vault
            self.sonar.create_project(key, repo)
            self.sonar.set_gate(key, self.ctx.cfg["quality_gate"])
            token = self.sonar.generate_project_token("pipeline-" + key, key)
            self.ctx.vault.put("sonar-token-" + key, token)
            self.audit("sonar.project.ready", repo=repo, key=key, gate=self.ctx.cfg["quality_gate"],
                       token="stored in vault as sonar-token-" + key)
            from ..adapters.scm import LocalGitSCM, git
            if not git(wd, "status", "--porcelain", "--", ".", *LocalGitSCM.JUNK).strip():
                # main already has exactly these files (e.g. a run stopped after merging this PR but before
                # main's first analysis): nothing to propose; the orchestrator runs main's pipeline instead
                self.audit("onboarding.already-on-main", repo=repo)
                item["main_ready"] = True
                return None
            body = ("Onboards `%s` to SonarQube.\n\nChanges:\n%s\n\nPipeline secrets come from the "
                    "`sonarqube` variable group (vault); nothing secret is committed."
                    % (repo, "\n".join("- " + c for c in changes)))
            pr = self.ctx.scm.open_pr(repo, wd, "agent/onboarding", "[agent-mesh] Onboard %s to SonarQube" % repo,
                                      body, self.name, labels=["ai-generated", "onboarding"])
            pr["changes"] = changes
            self.audit("pr.opened", repo=repo, pr=pr["id"], changes=changes)
            return pr
        finally:
            cleanup(wd)

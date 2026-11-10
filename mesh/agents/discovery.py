"""Discovery agent - read-only. Builds the inventory of every repo and its Sonar status."""
import concurrent.futures as cf
import os
import re

from .base import Agent, coverage_output_path, read_props

LANG_EXT = {".py": "python", ".java": "java", ".cs": "csharp", ".ts": "typescript", ".js": "javascript",
            ".go": "go", ".kt": "kotlin", ".tf": "terraform"}
TEST_FILE = re.compile(r"(^|/)test_\w+\.py$|_test\.py$|Tests?\.java$|\.spec\.[jt]s$")
SUPPORT = re.compile(r"(^|/)(tests?|testing|src/test)/")


def current_template_versions():
    """{'python-sonar': 4, 'maven-sonar': 4} read from the org templates this mesh ships."""
    out = {}
    tdir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")
    for f in (x for x in os.listdir(tdir) if x.startswith("azure-pipelines-")):
        m = re.search(r"org template: ([\w-]+) v(\d+)", open(os.path.join(tdir, f)).read())
        if m:
            out[m.group(1)] = int(m.group(2))
    return out


class DiscoveryAgent(Agent):
    name = "discovery"
    sonar_role = "reader"

    def run(self):
        repos = self.ctx.scm.list_repos()
        with cf.ThreadPoolExecutor(8) as pool:
            inventory = [i for i in pool.map(self.classify, repos) if i]
        self.ctx.state.data["inventory"] = inventory
        self.ctx.state.save()
        return inventory

    def classify(self, repo):
        files = self.ctx.scm.list_files(repo)
        langs = {}
        for f in files:
            lang = LANG_EXT.get(os.path.splitext(f)[1])
            if lang:
                langs[lang] = langs.get(lang, 0) + 1
        build = ("maven" if "pom.xml" in files else "gradle" if "build.gradle" in files
                 else "python" if any(f in files for f in ("requirements.txt", "pyproject.toml", "setup.py"))
                 else "npm" if "package.json" in files else None)
        ci = ("azure_pipelines" if "azure-pipelines.yml" in files
              else "github_actions" if any(f.startswith(".github/workflows/") for f in files)
              else "jenkins" if "Jenkinsfile" in files else None)
        test_files = [f for f in files if TEST_FILE.search(f)]
        support = [f for f in files if SUPPORT.search(f) and f not in test_files]
        item = {"repo": repo, "languages": langs, "build": build, "ci": ci,
                "source_files": sum(langs.values()) - len(test_files) - len([f for f in support
                                                                               if os.path.splitext(f)[1] in LANG_EXT]),
                "test_files": len(test_files), "findings": []}
        props = read_props(self.ctx.scm.read_file(repo, "sonar-project.properties"))
        key = props.get("sonar.projectKey", repo)
        item["sonar_key"] = key
        if not langs:
            item["status"] = "no-code"
            self.audit("repo.classified", repo=repo, status="no-code")
            return item
        if build is None:
            item["status"] = "unsupported"
            item["findings"].append("no recognised build file (pom.xml, pyproject.toml, setup.py, requirements.txt)")
            self.audit("repo.classified", repo=repo, status="unsupported")
            return item
        exists = self.sonar.project_exists(key)
        analysed = self.sonar.last_analysis(key) if exists else None
        item["sonar_project"], item["last_analysis"] = exists, analysed
        if not analysed:
            item["status"] = "unscanned"
            item["findings"].append("no SonarQube analysis exists for this repo")
        else:
            m = self.sonar.measures(key, ["coverage", "lines_to_cover", "ncloc"])
            item["coverage"] = m.get("coverage")
            pipeline = self.ctx.scm.read_file(repo, "azure-pipelines.yml") or ""
            produced = coverage_output_path(pipeline)
            expected = props.get("sonar.python.coverage.reportPaths")
            if expected and produced and expected != produced:
                item["findings"].append("coverage report written to '%s' but Sonar reads '%s'" % (produced, expected))
            if test_files and not m.get("coverage"):
                item["findings"].append("repo has %d test files but Sonar shows 0%% coverage" % len(test_files))
            if "sonar" not in pipeline:
                item["findings"].append("pipeline has no SonarQube step")
            elif "Managed by agent-mesh onboarding" not in pipeline:
                item["findings"].append("pipeline is hand-written, not the org template (cannot be verified per PR)")
            else:
                m = re.search(r"org template: ([\w-]+) v(\d+)", pipeline)
                cur = current_template_versions().get(m.group(1)) if m else None
                if m and cur and int(m.group(2)) < cur:
                    item["findings"].append("pipeline uses org template %s v%s; current is v%d"
                                            % (m.group(1), m.group(2), cur))
            item["status"] = "misconfigured" if item["findings"] else "scanned"
        self.audit("repo.classified", repo=repo, status=item["status"], findings=item["findings"])
        return item

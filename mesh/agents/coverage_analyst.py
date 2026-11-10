"""Coverage Analyst - read-only. Ranks uncovered code by risk, not by how easy it is to cover.

risk = uncovered_lines x (1 + complexity/10) x (1 + churn) x criticality
Uncovered lines come from SonarQube; churn from git history; criticality from the org's config.
"""
import ast
import fnmatch
import re

from .base import Agent


def python_functions(source):
    tree = ast.parse(source)
    out = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            out.append((n.name, n.lineno, n.end_lineno, "function"))
        elif isinstance(n, ast.ClassDef):
            for m in n.body:
                if isinstance(m, ast.FunctionDef):
                    out.append(("%s.%s" % (n.name, m.name), m.lineno, m.end_lineno, "method"))
    return out


JAVA_METHOD = re.compile(r"^\s*(public|protected|private)\s+[\w<>\[\], ]+\s+(\w+)\s*\([^)]*\)\s*(throws [\w, ]+)?\s*\{")


def java_methods(source):
    lines = source.splitlines()
    out = []
    for i, line in enumerate(lines):
        m = JAVA_METHOD.match(line)
        if not m:
            continue
        depth, j = 0, i
        while j < len(lines):
            depth += lines[j].count("{") - lines[j].count("}")
            if depth == 0 and j > i:
                break
            j += 1
        out.append((m.group(2), i + 1, j + 1, "method"))
    return out


class CoverageAnalystAgent(Agent):
    name = "coverage-analyst"
    sonar_role = "reader"

    def criticality(self, path):
        for pattern, weight in self.ctx.cfg.get("criticality", {}).items():
            if fnmatch.fnmatch(path, pattern):
                return weight
        return 1.0

    def run(self, item):
        repo, key = item["repo"], item["sonar_key"]
        churn = self.ctx.scm.churn(repo)
        targets = []
        for f in self.sonar.file_measures(key):
            m = f["measures"]
            no_coverage_data = "coverage" not in m and m.get("ncloc")   # e.g. Java repo with no tests yet
            if not m.get("uncovered_lines") and not no_coverage_data:
                continue
            path = f["path"]
            if "/test" in path or path.startswith("test"):
                continue
            src = self.ctx.scm.read_file(repo, path) or ""
            units = python_functions(src) if path.endswith(".py") else java_methods(src)
            uncovered = set(self.sonar.uncovered_lines(f["key"]))
            if no_coverage_data:     # nothing has ever run: every line of every unit is uncovered
                uncovered = {l for _, s0, e0, _ in units for l in range(s0, e0 + 1)}
            for name, start, end, kind in units:
                miss = sorted(l for l in uncovered if start <= l <= end)
                if not miss:
                    continue
                risk = (len(miss) * (1 + m.get("complexity", 0) / 10) * (1 + churn.get(path, 0))
                        * self.criticality(path))
                targets.append({"file": path, "unit": name, "kind": kind, "lines": [start, end],
                                "uncovered": miss, "file_coverage": m.get("coverage"),
                                "risk": round(risk, 1)})
        targets.sort(key=lambda t: -t["risk"])
        self.audit("targets.ranked", repo=repo, count=len(targets),
                   top=["%s::%s risk=%s" % (t["file"], t["unit"], t["risk"]) for t in targets[:5]])
        return targets

"""Verifier - independently checks every agent PR. It can reject; it cannot edit.

For each PR it checks out the branch, runs the repo's *own* pipeline (build, tests, coverage,
analysis) into a throwaway SonarQube project, and compares the result with main:
  onboarding  : pipeline green, analysis succeeded, coverage report actually imported
  tests       : full suite green twice (no flakes), mutation score of the new tests >= threshold,
                coverage strictly higher than main, no new issues
  remediation : full suite green, every targeted issue gone, no new issues introduced
SonarQube Community Build has no branch/PR analysis, hence the throwaway project per PR; on
Developer edition and above the same check uses native PR analysis instead.
"""
import json
import os
import re
import xml.etree.ElementTree as ET

from ..adapters.sonar import SonarError
from .base import Agent, cleanup

PIT_PLUGIN = """      <plugin>
        <groupId>org.pitest</groupId>
        <artifactId>pitest-maven</artifactId>
        <version>1.17.0</version>
        <dependencies>
          <dependency>
            <groupId>org.pitest</groupId>
            <artifactId>pitest-junit5-plugin</artifactId>
            <version>1.2.1</version>
          </dependency>
        </dependencies>
      </plugin>
"""


class VerifierAgent(Agent):
    name = "verifier"
    sonar_role = "verifier"

    def _analyse_branch(self, pr, item, wd):
        tmp_key = "%s-verify-pr%d" % (item["sonar_key"], pr["id"])
        # The branch under test gets a token that can only analyse its own throwaway project, and that
        # token is revoked with the project: if PR code ever reached it, it could do nothing else.
        token_name = "verify-" + tmp_key
        self.sonar.create_project(tmp_key, tmp_key)
        try:
            return self._analyse_in(pr, item, wd, tmp_key, token_name)
        except BaseException:
            # whatever failed - token generation, the pipeline, the Sonar API - the token and the throwaway
            # project are removed before the error goes any further
            self._cleanup({"tmp_key": tmp_key, "token_name": token_name})
            raise

    def _analyse_in(self, pr, item, wd, tmp_key, token_name):
        token = self.sonar.generate_project_token(token_name, tmp_key)
        runner = self.ctx.runner_factory({"SONAR_TOKEN": token}, parameters={"sonarProjectKey": tmp_key})
        try:
            run = runner.run(wd, "%s-pr%d-verify" % (item["repo"], pr["id"]))
        finally:
            token = None
        result = {"pipeline_ok": run["ok"], "steps": run["steps"], "log": run.get("log"), "tmp_key": tmp_key,
                  "token_name": token_name}
        if run["ok"]:
            try:
                result["ce"] = self.sonar.wait_for_ce(tmp_key)
            except SonarError:      # the pipeline ignored the project-key parameter: no analysis to compare
                result["pipeline_ok"], result["ce"] = False, "MISSING"
                return result
            result["measures"] = self.sonar.measures(tmp_key)
            result["issues"] = [(i["rule"], i["component"].split(":", 1)[1], i.get("line"), i["message"])
                                for i in self.sonar.issues(tmp_key)]
        return result

    def _cleanup(self, result):
        try:
            self.sonar.post("/api/user_tokens/revoke", name=result.get("token_name", ""))
        except Exception:  # noqa: BLE001 - deleting the project below also invalidates it
            pass
        try:
            self.sonar.delete_project(result["tmp_key"])
        except Exception as e:  # noqa: BLE001
            self.audit("cleanup.failed", key=result["tmp_key"], error=str(e)[:100])

    def _main_state(self, item):
        reader = self.ctx.sonar("reader")
        key = item["sonar_key"]
        if not reader.project_exists(key) or not reader.last_analysis(key):
            return {"measures": {}, "issues": []}
        return {"measures": reader.measures(key),
                "issues": [(i["rule"], i["component"].split(":", 1)[1], i["message"]) for i in reader.issues(key)]}

    def verify(self, pr, item, kind):
        wd = self.ctx.scm.clone(item["repo"], branch=pr["branch"])
        checks, evidence, res = [], {}, None
        try:
            main = self._main_state(item)
            res = self._analyse_branch(pr, item, wd)
            evidence.update({"pipeline_steps": res["steps"], "pipeline_log": res["log"]})
            checks.append(("pipeline green on PR branch", res["pipeline_ok"]))
            if res["pipeline_ok"]:
                checks.append(("SonarQube analysis succeeded", res.get("ce") == "SUCCESS"))
                m = res["measures"]
                evidence["pr_measures"] = {k: m.get(k) for k in ("coverage", "ncloc", "lines_to_cover", "tests")}
                evidence["main_measures"] = {k: main["measures"].get(k) for k in ("coverage", "ncloc", "lines_to_cover")}
                new_issues = self._new_issues(main["issues"], res["issues"])
                evidence["new_issues"] = new_issues
                if kind == "onboarding":
                    log = open(res["log"]).read()
                    report = ("target/site/jacoco/jacoco.xml" if item["build"] == "maven" else "coverage.xml")
                    produced = os.path.exists(os.path.join(wd, report))
                    if item["build"] == "maven" and not item.get("test_files"):
                        # JaCoCo writes no report when no test ran; the plugin is wired and will report once
                        # the Test Generator's tests land. Require the analysis itself instead.
                        checks.append(("no tests yet: JaCoCo wired, report appears with the first tests",
                                       "jacoco-maven-plugin" in open(os.path.join(wd, "pom.xml")).read()))
                    else:
                        checks.append(("pipeline wrote coverage report %s" % report, produced))
                    checks.append(("SonarQube found the report (no 'No report was found' warning)",
                                   "No report was found" not in log))
                    if item["build"] != "maven" or item.get("test_files"):
                        checks.append(("coverage measured (lines_to_cover > 0)", (m.get("lines_to_cover") or 0) > 0))
                    if item.get("test_files"):
                        checks.append(("existing tests show up as coverage (%.1f%%)" % (m.get("coverage") or 0),
                                       (m.get("coverage") or 0) > 0))
                elif kind == "tests":
                    before, after = main["measures"].get("coverage") or 0.0, m.get("coverage") or 0.0
                    evidence["coverage_before_after"] = [before, after]
                    checks.append(("coverage increased (%.1f%% -> %.1f%%)" % (before, after), after > before))
                    checks.append(("no new issues introduced", not new_issues))
                    checks.append(("suite green twice (no flaky tests)", self._stable(wd, item)))
                    mut = self._mutation(wd, item, pr)
                    evidence["mutation"] = mut
                    thr = self.ctx.cfg["verifier"]["min_mutation_score"]
                    for f, r in mut.items():
                        checks.append(("mutation score %s: %s (min %.0f%%)" % (
                            f, "n/a" if r.get("score") is None else "%.0f%%" % (100 * r["score"]), 100 * thr),
                            r.get("score") is not None and r["score"] >= thr))
                elif kind == "test-maintenance":
                    # repaired suites need not raise coverage (an out-of-date test is replaced, a flaky one
                    # parked), but the suite must be green and stable, and any regenerated test must catch bugs
                    before, after = main["measures"].get("coverage") or 0.0, m.get("coverage") or 0.0
                    evidence["coverage_before_after"] = [before, after]
                    checks.append(("suite green twice (no flaky tests)", self._stable(wd, item)))
                    checks.append(("no new issues introduced", not new_issues))
                    checks.append(("coverage not lower by more than 1 point (%.1f%% -> %.1f%%)" % (before, after),
                                   after >= before - 1.0))
                    mut = self._mutation(wd, item, pr)
                    evidence["mutation"] = mut
                    thr = self.ctx.cfg["verifier"]["min_mutation_score"]
                    for f, r in mut.items():
                        checks.append(("mutation score of regenerated tests %s: %s (min %.0f%%)" % (
                            f, "n/a" if r.get("score") is None else "%.0f%%" % (100 * r["score"]), 100 * thr),
                            r.get("score") is not None and r["score"] >= thr))
                elif kind == "governance":
                    a, b = main["measures"].get("ncloc") or 0, m.get("ncloc") or 0
                    evidence["coverage_before_after"] = [main["measures"].get("coverage"), m.get("coverage")]
                    checks.append(("previously hidden code is now analysed (%d -> %d lines)" % (a, b), b > a))
                elif kind == "remediation":
                    targeted = [(f["file"], f["message"]) for f in pr.get("fixed", [])]
                    still = [t for t in targeted if any(i[1] == t[0] and i[3] == t[1] for i in res["issues"])]
                    evidence["still_open"] = still
                    checks.append(("all %d targeted issues gone" % len(targeted), not still))
                    checks.append(("no new issues introduced", not new_issues))
                    checks.append(("suite green twice", self._stable(wd, item)))
        finally:
            if res:            # also when a check above raised: the PR's token never outlives verification
                self._cleanup(res)
            cleanup(wd)
        verdict = "pass" if all(ok for _, ok in checks) else "fail"
        evidence["checks"] = [{"check": c, "ok": ok} for c, ok in checks]
        self.ctx.scm.add_review(pr, self.name, verdict, evidence)
        self.audit("pr.verified", repo=item["repo"], pr=pr["id"], verdict=verdict,
                   failed=[c for c, ok in checks if not ok])
        return verdict, evidence

    @staticmethod
    def _new_issues(main_issues, pr_issues):
        before = {(r, f, msg) for r, f, msg in main_issues}
        return [i for i in pr_issues if (i[0], i[1], i[3]) not in before]

    def _stable(self, wd, item):
        if item["build"] == "python":
            from .projects import python_project
            py = os.path.join(wd, ".venv", "bin", "python")
            cmd = "%s -m pytest -q -p no:cacheprovider %s" % (py if os.path.exists(py) else "python3",
                                                             python_project(wd)["tests"] or "tests")
        else:
            cmd = "mvn -B -q -o test"
        return all(self.ctx.sandbox.run(cmd, wd, timeout=900, offline=True)[0] == 0 for _ in range(2))

    def _mutation(self, wd, item, pr):
        out = {}
        thr_max = self.ctx.cfg["verifier"]["max_mutants_per_file"]
        for f in pr.get("test_report", {}).get("files", []):
            if f["tests"] == 0:
                continue
            if f["source"].endswith(".py"):
                code, txt = self.ctx.sandbox.run(
                    "%s %s . %s %s %d -- %s" % (self._py(wd), os.path.join(self.ctx.mesh_dir, "tools", "pymutate.py"),
                                                     f["source"], ",".join(f["units"]), thr_max,
                                                     " ".join([f["test_file"]] + f.get("extra_test_files", []))),
                    wd, timeout=1800, offline=True)
                try:
                    out[f["source"]] = json.loads(txt.strip().splitlines()[-1])
                except (ValueError, IndexError):
                    out[f["source"]] = {"score": None, "error": txt[-300:]}
            elif f["source"].endswith(".java"):
                out[f["source"]] = self._pit(wd, f)
        return out

    @staticmethod
    def _py(wd):
        py = os.path.join(wd, ".venv", "bin", "python")
        return py if os.path.exists(py) else "python3"

    def _pit(self, wd, f):
        """PIT mutation testing, scoped to the class under test and the generated test class only."""
        pom_path = os.path.join(wd, "pom.xml")
        pom = open(pom_path).read()
        open(pom_path, "w").write(pom.replace("<plugins>", "<plugins>\n" + PIT_PLUGIN, 1))   # sandbox copy only
        fqcn = f["source"].split("src/main/java/")[1][:-5].replace("/", ".")
        test_cls = f["test_file"].split("src/test/java/")[1][:-5].replace("/", ".")
        code, txt = self.ctx.sandbox.run(
            "mvn -B -q -o test-compile org.pitest:pitest-maven:mutationCoverage -DtargetClasses=%s -DtargetTests=%s "
            "-DoutputFormats=XML -DtimestampedReports=false -Dthreads=2" % (fqcn, test_cls),
            wd, timeout=1800, offline=True)
        open(pom_path, "w").write(pom)
        rep = os.path.join(wd, "target", "pit-reports", "mutations.xml")
        if not os.path.exists(rep):
            return {"score": None, "error": txt[-300:]}
        muts = list(ET.parse(rep).getroot().iter("mutation"))
        killed = sum(1 for m in muts if m.get("detected") == "true")
        surv = [{"line": m.findtext("lineNumber"), "mutator": m.findtext("mutator").split(".")[-1]}
                for m in muts if m.get("detected") != "true"]
        return {"total": len(muts), "killed": killed, "score": round(killed / len(muts), 3) if muts else None,
                "survivors": surv}

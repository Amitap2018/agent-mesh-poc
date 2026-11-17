"""Orchestrator - plans the work per repo, routes every agent change through the Verifier, applies the
approval policy, keeps state, enforces budgets and the kill switch. It writes no code itself."""
import concurrent.futures as cf
import json
import os
import threading
import time

import yaml

from .adapters.ci import LocalPipelineRunner
from .adapters.sandbox_k8s import make_sandbox
from .adapters.llm import LLMGateway
from .adapters.sandbox import Sandbox
from .adapters.scm import make_scm
from .adapters.secrets import make_vault
from .adapters.sonar import SonarAdapter
from .agents.base import Context, cleanup
from .agents.coverage_analyst import CoverageAnalystAgent
from .agents.discovery import DiscoveryAgent
from .agents.governance import GovernanceAgent
from .agents.onboarding import OnboardingAgent
from .agents.remediation import RemediationAgent
from .agents.test_generator import TestGeneratorAgent
from .agents.test_maintainer import TestMaintainerAgent
from .agents.pr_reviewer import PRReviewerAgent
from .agents.verifier import VerifierAgent
from .state import State

SNAP = ["coverage", "line_coverage", "branch_coverage", "lines_to_cover", "uncovered_lines", "ncloc", "tests",
        "software_quality_maintainability_issues", "software_quality_reliability_issues",
        "software_quality_security_issues", "alert_status"]


class Stop(Exception):
    pass


class Orchestrator:
    def __init__(self, config_path, base_dir):
        with open(config_path) as f:
            self.cfg = yaml.safe_load(f)
        for blk, k in (("scm", "root"), ("vault", "path")):
            if k in self.cfg[blk] and not os.path.isabs(self.cfg[blk][k]):
                self.cfg[blk][k] = os.path.join(base_dir, self.cfg[blk][k])
        self.base_dir = base_dir
        self.run_dir = os.path.join(base_dir, "runs", time.strftime("run-%Y%m%d-%H%M%S"))
        self.state = State(self.run_dir)
        vault = make_vault(self.cfg["vault"])
        url = self.cfg["sonar"]["url"]
        clients = {r: SonarAdapter(url, vault.get("sonar-agent-" + r)) for r in ("reader", "onboarding", "verifier")}
        sandbox = make_sandbox(self.cfg["sandbox"])
        log_dir = os.path.join(self.run_dir, "pipeline-logs")

        def runner_factory(variables, parameters=None):
            return LocalPipelineRunner(sandbox, {"SONAR_HOST_URL": url,
                                                 "SONAR_SCANNER": self.cfg["sonar"].get("scanner", "pysonar"),
                                                 **variables}, log_dir, parameters)

        self.ctx = Context(self.cfg, self.state, make_scm(self.cfg["scm"]), clients,
                           LLMGateway(self.cfg["llm"], self.state.audit, vault), sandbox, runner_factory, vault)
        self.agents = {a.name: a for a in (DiscoveryAgent(self.ctx), OnboardingAgent(self.ctx),
                                           CoverageAnalystAgent(self.ctx), TestGeneratorAgent(self.ctx),
                                           RemediationAgent(self.ctx), VerifierAgent(self.ctx),
                                           GovernanceAgent(self.ctx), TestMaintainerAgent(self.ctx),
                                           PRReviewerAgent(self.ctx))}
        self.pr_count = 0
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ helpers
    def audit(self, action, **kw):
        return self.state.audit("orchestrator", action, **kw)

    def guard(self):
        if os.path.exists(os.path.join(self.base_dir, self.cfg["kill_switch_file"])):
            raise Stop("kill switch present")
        if self.pr_count >= self.cfg["limits"]["max_prs_per_run"]:
            raise Stop("PR budget for this run is spent")

    def snapshot(self, inventory, label):
        reader = self.ctx.sonar("reader")
        snap = {}
        for item in inventory:
            if item["status"] == "no-code":
                continue
            key = item["sonar_key"]
            if reader.project_exists(key) and reader.last_analysis(key):
                snap[item["repo"]] = reader.measures(key, SNAP)
            else:
                snap[item["repo"]] = None
        self.state.data["metrics"][label] = snap
        self.state.save()
        return snap

    def main_ci(self, item):
        """The pipeline that runs on main after a merge (CI trigger), with the project-scoped token."""
        wd = self.ctx.scm.clone(item["repo"])
        try:
            runner = self.ctx.runner_factory({"SONAR_TOKEN": self.ctx.vault.get("sonar-token-" + item["sonar_key"])})
            r = runner.run(wd, item["repo"] + "-main")
            if r["ok"]:
                self.ctx.sonar("reader").wait_for_ce(item["sonar_key"])
            self.audit("ci.main", repo=item["repo"], ok=r["ok"], steps=r["steps"])
            return r["ok"]
        finally:
            cleanup(wd)

    def decide(self, pr, verdict, item, kind):
        """Approval policy. mode 'simulated' (PoC only) merges low-risk PRs itself; mode 'human' never merges:
        it requests review from the repo's code owners and leaves merging to `reconcile` once a person approves."""
        a = self.cfg["approvals"]
        rec = {"id": pr["id"], "repo": pr["repo"], "kind": kind, "title": pr["title"], "labels": pr["labels"],
               "verdict": verdict, "branch": pr["branch"], "url": pr.get("url")}
        if verdict != "pass":
            self.ctx.scm.close_pr(pr, "Verifier rejected")
            rec["outcome"] = "rejected by Verifier"
        elif a.get("mode", "human") != "simulated":   # fail safe: anything but an explicit "simulated" needs people
            reviewers = self.ctx.scm.code_owners(pr["repo"]) or a.get("default_reviewers", [])
            self.ctx.scm.request_review(pr, reviewers)
            rec["outcome"] = "awaiting human review (%s)" % ", ".join(reviewers or ["unassigned"])
        elif any(l in a["always_hold_labels"] for l in pr["labels"]):
            self.ctx.scm.hold_pr(pr, "behaviour change - needs a named human approver")
            rec["outcome"] = "held for human approval"
        elif any(l in a.get("auto_merge_labels", []) for l in pr["labels"]):
            self.ctx.scm.merge_pr(pr, a["simulated_approver"])
            rec["outcome"] = "merged (approver: %s)" % a["simulated_approver"]
        else:
            self.ctx.scm.hold_pr(pr, "waiting for code-owner review")
            rec["outcome"] = "awaiting code-owner review"
        with self.lock:
            self.state.data["prs"].append(rec)
            self.state.save()
        self.audit("pr.decided", pr=pr["id"], repo=pr["repo"], outcome=rec["outcome"])
        return rec["outcome"].startswith("merged")

    def count_pr(self):
        with self.lock:
            self.pr_count += 1
        self.guard()

    # ------------------------------------------------------------- per repo
    def lifecycle(self, item):
        """Everything the mesh does for one repo, in order. Repos run in parallel; steps within a repo are
        sequential because each step builds on the previous merge."""
        ag, repo = self.agents, item["repo"]
        t0 = time.time()
        try:
            if item["status"] in ("unscanned", "misconfigured"):
                self.guard()
                pr = ag["onboarding"].run(item)
                if pr:
                    self.count_pr()
                    verdict, _ = ag["verifier"].verify(pr, item, "onboarding")
                    if not self.decide(pr, verdict, item, "onboarding"):
                        return self._done(repo, t0, "onboarding not merged")
                    self.main_ci(item)
                elif item.get("main_ready"):
                    self.main_ci(item)
            item = ag["discovery"].classify(repo) or item
            if item["status"] != "scanned":
                return self._done(repo, t0, "still %s after onboarding" % item["status"])
            self.guard()
            targets = ag["coverage-analyst"].run(item)
            self.state.repo(repo)["targets"] = targets
            pr, report = ag["test-generator"].run(item, targets)
            self.state.repo(repo)["test_report"] = report
            if pr and pr.get("existing"):
                self.audit("pr.already-open", repo=repo, pr=pr["id"], kind="tests")
            elif pr:
                self.count_pr()
                verdict, ev = ag["verifier"].verify(pr, item, "tests")
                self.state.repo(repo)["test_verification"] = ev
                if self.decide(pr, verdict, item, "tests"):
                    self.main_ci(item)
            self.guard()
            prs, unhandled = ag["remediation"].run(item)
            self.state.repo(repo)["unhandled_issues"] = unhandled
            merged = False
            for pr in prs:
                if pr.get("existing"):
                    self.audit("pr.already-open", repo=repo, pr=pr["id"], kind="remediation")
                    continue
                self.count_pr()
                verdict, ev = ag["verifier"].verify(pr, item, "remediation")
                # a model fix the Verifier rejects gets the Verifier's findings and another try, on the same PR
                retries = self.cfg.get("remediation", {}).get("llm_retries", 2)
                while verdict != "pass" and pr.get("engine") == "llm" and pr.get("attempt", 1) <= retries:
                    again = ag["remediation"].llm_retry(item, pr, ev)
                    if not again:
                        break
                    pr = again
                    verdict, ev = ag["verifier"].verify(pr, item, "remediation")
                self.state.repo(repo).setdefault("remediation", []).append(
                    {"rule": pr.get("rule"), "risk": pr.get("risk"), "fixed": pr.get("fixed"), "id": pr["id"],
                     "verdict": verdict})
                merged |= self.decide(pr, verdict, item, "remediation")
            if merged:
                self.main_ci(item)
            return self._done(repo, t0, "complete")
        except Stop:
            raise
        except Exception as e:  # noqa: BLE001 - one repo's failure must not stop the estate
            import traceback
            self.audit("repo.failed", repo=repo, error="%s: %s" % (type(e).__name__, str(e)[:300]),
                       where=traceback.format_exc()[-1200:])
            return self._done(repo, t0, "failed: %s" % type(e).__name__)

    def _done(self, repo, t0, outcome):
        secs = round(time.time() - t0)
        self.state.repo(repo)["lifecycle"] = {"outcome": outcome, "seconds": secs}
        self.audit("repo.done", repo=repo, outcome=outcome, seconds=secs)
        return outcome

    # --------------------------------------------------------------------- run
    def run(self):
        t0 = time.time()
        self.audit("run.start", environment=self.cfg["environment"], llm=self.cfg["llm"]["provider"],
                   approvals=self.cfg["approvals"].get("mode", "human"),
                   parallel=self.cfg["limits"].get("parallel_repos", 1))
        ag = self.agents
        try:
            self.guard()
            inventory = ag["discovery"].run()
            self.snapshot(inventory, "before")
            gb = ag["governance"].run(inventory)
            gb.pop("prs")
            self.state.data["governance_before"] = gb
            only = set(self.cfg["limits"].get("only_repos") or [])
            work = [i for i in inventory if i["status"] != "no-code" and (not only or i["repo"] in only)]
            with cf.ThreadPoolExecutor(self.cfg["limits"].get("parallel_repos", 1)) as pool:
                outcomes = dict(zip([i["repo"] for i in work], pool.map(self.lifecycle, work)))
            self.state.data["outcomes"] = outcomes
            inventory = ag["discovery"].run()
            self.snapshot(inventory, "after")
            gov = ag["governance"].run(inventory, open_prs=True)
            for pr, item in gov.pop("prs"):
                if pr.get("existing"):
                    self.audit("pr.already-open", repo=item["repo"], pr=pr["id"], kind="governance")
                    continue
                self.count_pr()
                verdict, ev = ag["verifier"].verify(pr, item, "governance")
                self.state.repo(item["repo"])["governance_pr"] = {"id": pr["id"], "verdict": verdict,
                                                                  "evidence": ev}
                self.decide(pr, verdict, item, "governance")
            self.state.data["governance_after"] = gov
        except Stop as e:
            self.audit("run.stopped", reason=str(e))
        self.state.data["seconds"] = round(time.time() - t0)
        self.state.data["llm_tokens"] = self.ctx.llm.used_tokens
        self.state.save()
        self.audit("run.end", seconds=self.state.data["seconds"], prs=len(self.state.data["prs"]))
        return self.run_dir

    # ------------------------------------------------------------- approvals
    def review_prs(self):
        """Posts the test check on every open PR people opened (not the mesh's own, which the Verifier checks),
        once per head commit. Advice only: nothing is approved, blocked or edited."""
        if not self.cfg.get("pr_review", {}).get("enabled", True):
            return []
        seen = self.state.data.setdefault("pr_reviews", {})
        results = []
        for pr in self.ctx.scm.open_prs():
            if "ai-generated" in pr.get("labels", []):
                continue
            key = "%s#%d" % (pr["repo"], pr["id"])
            try:
                if seen.get(key) and seen[key] == self.ctx.scm.pr_head(pr):
                    results.append({"pr": key, "outcome": "already reviewed at %s" % seen[key][:12]})
                    continue
                body, findings, head = self.agents["pr-reviewer"].review(pr)
            except Exception as e:       # one PR that cannot be checked out must not stop the others
                self.audit("pr_review.failed", repo=pr["repo"], pr=pr["id"], error=str(e)[:300])
                results.append({"pr": key, "outcome": "failed: %s" % str(e)[:120]})
                continue
            seen[key] = head
            results.append({"pr": key, "outcome": "commented",
                            "caught": "%d/%d" % (sum(f["caught"] for f in findings),
                                                 sum(f["mutants"] for f in findings))})
        self.state.save()
        return results

    def maintain(self):
        """Re-checks the mesh's own tests on every scanned repo against what changed on main since the last
        check, and opens a test-maintenance PR where needed (always for a person to review). Safe to repeat."""
        done = self.state.data.setdefault("maintained", {})
        results = []
        for item in self.agents["discovery"].run():
            if item["status"] != "scanned" or item.get("build") != "python":
                continue
            base = done.get(item["repo"], "HEAD~1")
            pr, findings = self.agents["test-maintainer"].run(item, base)
            outcome = "nothing to do" if not findings else "reported" if not pr else "PR #%d" % pr["id"]
            if pr and not pr.get("existing"):
                verdict, _ = self.agents["verifier"].verify(pr, item, "test-maintenance")
                merged = self.decide(pr, verdict, item, "test-maintenance")
                outcome = "PR #%d: %s" % (pr["id"], "merged" if merged else
                                          "rejected by Verifier" if verdict != "pass" else "awaiting review")
            if item.get("main_sha"):
                done[item["repo"]] = item["main_sha"]
            results.append({"repo": item["repo"], "outcome": outcome, "findings": findings})
        self.state.data["maintenance"] = results
        self.state.save()
        return results

    def auto_merge_on(self, repo):
        """approvals.auto_merge: true/false, or {enabled, repos: [names or globs], exclude: [...]}. Default on,
        as before: merging still needs a CODEOWNERS approval of the exact commit and green checks."""
        am = self.cfg.get("approvals", {}).get("auto_merge", True)
        if isinstance(am, bool):
            return am
        if not am.get("enabled", True):
            return False
        import fnmatch
        if any(fnmatch.fnmatch(repo, p) for p in am.get("exclude", [])):
            return False
        return any(fnmatch.fnmatch(repo, p) for p in am.get("repos", ["*"]))

    def reconcile(self):
        """Merge what humans approved, close what they rejected. Safe to run repeatedly (e.g. every 10 min)."""
        results = []
        inv = {i["repo"]: i for i in self.agents["discovery"].run()}
        for pr in self.ctx.scm.open_prs():
            state, who, note = self.ctx.scm.review_state(pr)
            if state == "approved":
                if not self.auto_merge_on(pr["repo"]):
                    state = "approved, merge by hand (auto-merge off for this repo)"
                    self.audit("pr.approved", pr=pr["id"], repo=pr["repo"], approved_by=who, merged=False)
                    results.append({"pr": pr["id"], "repo": pr["repo"], "state": state, "by": who})
                    continue
                ready, why = self.ctx.scm.merge_readiness(pr)
                if ready != "ready":
                    state = "approved, %s: %s" % ("waiting" if ready == "waiting" else "not merged", why)
                    self.audit("pr.merge_deferred", pr=pr["id"], repo=pr["repo"], approved_by=who,
                               readiness=ready, reason=why)
                    results.append({"pr": pr["id"], "repo": pr["repo"], "state": state, "by": who})
                    continue
                self.ctx.scm.merge_pr(pr, who)
                state = "merged"
                self.audit("pr.merged", pr=pr["id"], repo=pr["repo"], approved_by=who)
                if pr["repo"] in inv and inv[pr["repo"]]["status"] != "no-code":
                    self.main_ci(inv[pr["repo"]])
            elif state == "rejected":
                self.ctx.scm.close_pr(pr, "rejected by %s: %s" % (who, note))
                self.audit("pr.rejected", pr=pr["id"], repo=pr["repo"], rejected_by=who, note=note)
            results.append({"pr": pr["id"], "repo": pr["repo"], "state": state, "by": who})
        self.state.data["reconcile"] = results
        self.state.save()
        return results

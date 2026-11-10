"""Governance & Reporting - enforces org standards. It may *propose* exclusion removals, gate fixes
or "won't fix" decisions, but applying any of them requires a named human approver."""
import fnmatch

import os

from .base import Agent, cleanup, read_props

TRIAGE_HINTS = {
    "python:S2068": "Likely real: credential in source. Rotate it and load it from the secret store.",
    "java:S2068": "Likely real: credential in source. Rotate it and load it from the secret store.",
    "python:S5332": "Check whether the endpoint is internal-only; prefer TLS everywhere.",
}


class GovernanceAgent(Agent):
    name = "governance"
    sonar_role = "reader"

    def run(self, inventory, open_prs=False):
        cfg = self.ctx.cfg
        findings, proposals, portfolio, prs = [], [], [], []
        for item in inventory:
            if item["status"] == "no-code":
                continue
            repo, key = item["repo"], item["sonar_key"]
            row = {"repo": repo, "status": item["status"]}
            if not self.sonar.project_exists(key) or not self.sonar.last_analysis(key):
                findings.append({"repo": repo, "severity": "high", "finding": "repo is not analysed by SonarQube"})
                portfolio.append(row)
                continue
            gate = self.sonar.gate_of(key)
            if gate != cfg["quality_gate"]:
                findings.append({"repo": repo, "severity": "high",
                                 "finding": "uses gate '%s', org standard is '%s'" % (gate, cfg["quality_gate"])})
            profiles = self.sonar.get("/api/qualityprofiles/search", project=key).get("profiles", [])
            for p in profiles:
                if p["language"] in ("py", "java") and p["name"] != cfg["quality_profile"] and p.get("isInherited") is not True:
                    findings.append({"repo": repo, "severity": "medium",
                                     "finding": "%s profile '%s' differs from org standard '%s'"
                                                % (p["language"], p["name"], cfg["quality_profile"])})
            # exclusions: in the repo config and on the server
            props = read_props(self.ctx.scm.read_file(repo, "sonar-project.properties"))
            files = self.ctx.scm.list_files(repo)
            for prop in ("sonar.exclusions", "sonar.coverage.exclusions"):
                for pattern in filter(None, (props.get(prop) or "").split(",")):
                    hidden = [f for f in files if fnmatch.fnmatch(f, pattern.strip())
                              and not f.startswith("tests/") and "/test/" not in f]
                    if hidden:
                        loc = sum(len((self.ctx.scm.read_file(repo, f) or "").splitlines()) for f in hidden)
                        findings.append({"repo": repo, "severity": "high",
                                         "finding": "%s=%s hides %d production file(s), %d lines, from analysis"
                                                    % (prop, pattern, len(hidden), loc)})
                        proposals.append({"repo": repo, "action": "remove %s pattern '%s'" % (prop, pattern),
                                          "files": hidden, "status": "awaiting-human",
                                          "why": "excluded code is invisible to the quality gate"})
                        only = set(self.ctx.cfg["limits"].get("only_repos") or [])
                        if open_prs and (not only or repo in only):
                            pr = self.exclusion_pr(item, prop, pattern, hidden, loc)
                            if pr:
                                prs.append((pr, item))
            hotspots = self.sonar.hotspots(key)
            vulns = [i for i in self.sonar.issues(key)
                     if any(x.get("softwareQuality") == "SECURITY" for x in i.get("impacts", []))]
            for h in hotspots + vulns:
                rule = h.get("ruleKey") or h.get("rule")
                proposals.append({"repo": repo, "action": "security triage: %s at %s:%s" % (
                    rule, h["component"].split(":", 1)[1], h.get("line")),
                    "suggestion": TRIAGE_HINTS.get(rule, "Needs security review."), "status": "awaiting-human"})
            m = self.sonar.measures(key, ["coverage", "ncloc", "software_quality_maintainability_issues",
                                          "software_quality_reliability_issues", "software_quality_security_issues",
                                          "alert_status"])
            row.update({"gate": self.sonar.quality_gate_status(key)["status"], "coverage": m.get("coverage"),
                        "ncloc": m.get("ncloc"),
                        "issues": sum(m.get(k, 0) or 0 for k in m if k.startswith("software_quality"))})
            portfolio.append(row)
        for f in findings:
            self.audit("finding", **f)
        self.audit("proposals", count=len(proposals), note="none applied: each needs a named human approver")
        return {"findings": findings, "proposals": proposals, "portfolio": portfolio, "prs": prs}

    def exclusion_pr(self, item, prop, pattern, hidden, loc):
        """Proposal as a PR: always labelled needs-human-review, so it can never merge on its own."""
        wd = self.ctx.scm.clone(item["repo"])
        try:
            p = os.path.join(wd, "sonar-project.properties")
            lines = open(p).read().splitlines()
            out = []
            for l in lines:
                if l.strip().startswith(prop + "="):
                    rest = [x for x in l.split("=", 1)[1].split(",") if x.strip() != pattern.strip()]
                    if rest:
                        out.append("%s=%s" % (prop, ",".join(rest)))
                    continue
                out.append(l)
            open(p, "w").write("\n".join(out) + "\n")
            body = ("`%s=%s` hides %d production file(s) (%d lines) from SonarQube: %s.\n\nRemoving it makes that code "
                    "count toward coverage and the quality gate, so the gate may fail until it is tested. "
                    "A human owner must decide." % (prop, pattern, len(hidden), loc, ", ".join(hidden)))
            pr = self.ctx.scm.open_pr(item["repo"], wd, "agent/governance-remove-exclusion",
                                      "[agent-mesh] Stop excluding %s from analysis" % ", ".join(hidden), body, self.name,
                                      labels=["ai-generated", "governance", "needs-human-review"])
            self.audit("pr.opened", repo=item["repo"], pr=pr["id"], proposal="remove %s %s" % (prop, pattern))
            return pr
        finally:
            cleanup(wd)

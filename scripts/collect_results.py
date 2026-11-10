"""Collect the latest run's evidence into one results.json (input to the results page)."""
import glob
import json
import os
import subprocess

POC = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
run = sorted(glob.glob(os.path.join(POC, "runs", "run-*")))[-1]
s = json.load(open(os.path.join(run, "state.json")))
prs = []
for f in sorted(glob.glob(os.path.join(POC, "scm", "_pull_requests", "*.json")), key=lambda p: int(os.path.basename(p)[:-5])):
    pr = json.load(open(f))
    ev = pr["reviews"][0]["evidence"] if pr["reviews"] else {}
    diff = subprocess.run(["git", "show", "--stat", "--format=", pr["branch"]],
                          cwd=os.path.join(POC, "scm", pr["repo"] + ".git"), capture_output=True, text=True).stdout
    prs.append({"id": pr["id"], "repo": pr["repo"], "title": pr["title"].replace("[agent-mesh] ", ""),
                "author": pr["author"], "labels": pr["labels"], "status": pr["status"],
                "merged_by": pr.get("merged_by"), "hold_reason": pr.get("hold_reason"),
                "checks": ev.get("checks", []), "mutation": ev.get("mutation"),
                "coverage_before_after": ev.get("coverage_before_after"),
                "changes": pr.get("changes"), "files": diff.strip().splitlines()[-1] if diff.strip() else "",
                "test_report": pr.get("test_report")})
audit = [json.loads(l) for l in open(os.path.join(run, "audit.jsonl"))]
out = {"run": os.path.basename(run), "seconds": s["seconds"], "metrics": s["metrics"], "prs": prs,
       "inventory": s.get("inventory"), "gov_before": s["governance_before"], "gov_after": s["governance_after"],
       "unhandled": {r: v.get("unhandled_issues") for r, v in s["repos"].items()},
       "targets": {r: v.get("targets", [])[:6] for r, v in s["repos"].items()},
       "audit_events": len(audit), "start": audit[0]["ts"], "end": audit[-1]["ts"]}
json.dump(out, open(os.path.join(POC, "runs", "results.json"), "w"), indent=1, default=str)
print("wrote runs/results.json from", run, "-", len(prs), "PRs,", len(audit), "audit events")

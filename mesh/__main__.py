"""agent-mesh command line.

  python -m mesh run       --config mesh/config/poc.yaml   # discover, onboard, test, fix (parallel per repo)
  python -m mesh reconcile --config mesh/config/poc.yaml   # merge what people approved, close what they rejected
  python -m mesh review 12 --approve --by alice --note "LGTM"   # a person's review (local git server only;
                                                                # on GitHub/Azure Repos people review in the UI)
  python -m mesh pending   --config mesh/config/poc.yaml   # list PRs waiting for a person
  python -m mesh maintain  --config mesh/config/poc.yaml   # repair the mesh's own tests after code changes
  python -m mesh review-prs --config mesh/config/poc.yaml  # "would your tests catch a bug here?" on people's PRs
"""
import argparse
import json
import os

from .orchestrator import Orchestrator


def main():
    p = argparse.ArgumentParser(prog="agent-mesh")
    sub = p.add_subparsers(dest="cmd")
    for name in ("run", "reconcile", "pending", "maintain", "review-prs"):
        sp = sub.add_parser(name)
        sp.add_argument("--config", default="mesh/config/poc.yaml")
        sp.add_argument("--base-dir", default=os.getcwd())
    rv = sub.add_parser("review")
    rv.add_argument("pr", type=int)
    g = rv.add_mutually_exclusive_group(required=True)
    g.add_argument("--approve", action="store_true")
    g.add_argument("--reject", action="store_true")
    rv.add_argument("--by", required=True, help="the reviewer's own login")
    rv.add_argument("--note", default="")
    rv.add_argument("--config", default="mesh/config/poc.yaml")
    rv.add_argument("--base-dir", default=os.getcwd())
    args = p.parse_args()
    cmd = args.cmd or "run"
    o = Orchestrator(args.config, args.base_dir)
    if cmd == "run":
        print("\nrun state and audit log:", o.run())
    elif cmd == "reconcile":
        print(json.dumps(o.reconcile(), indent=1))
    elif cmd == "review-prs":
        print(json.dumps(o.review_prs(), indent=1))
    elif cmd == "maintain":
        print(json.dumps(o.maintain(), indent=1))
    elif cmd == "pending":
        for pr in o.ctx.scm.open_prs():
            print("#%-4d %-22s %-60s reviewers=%s" % (pr["id"], pr["repo"], pr["title"][:60],
                                                     ",".join(pr.get("requested_reviewers") or [])))
    elif cmd == "review":
        pr = o.ctx.scm.submit_human_review(args.pr, args.by, args.approve, args.note)
        print("recorded %s by %s on PR #%d; run `reconcile` to act on it" % (
            "approval" if args.approve else "rejection", args.by, pr["id"]))


if __name__ == "__main__":
    main()

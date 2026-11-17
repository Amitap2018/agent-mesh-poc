import json, collections
print("PR REVIEW (forward, real commits as PRs)")
for lib in ["schedule", "slugify", "tabulate", "tqdm"]:
    r = json.load(open(f"pilot/results/replay/pr-review-{lib}.json"))
    st = [s for s in r["steps"] if "review" in s and "findings" in s["review"]]
    planted = sum(f["mutants"] for s in st for f in s["review"]["findings"])
    caught = sum(f["caught"] for s in st for f in s["review"]["findings"])
    gaps = sum(1 for s in st for f in s["review"]["findings"] if f["survivors"] or f["uncovered"])
    secs = [s["review"]["seconds"] for s in st]
    cant = sum(1 for s in st if "could not run" in s["review"]["comment"])
    print(f"  {lib}: {len(r['steps'])} commits, {len(st)} reviewed, planted {planted}, caught {caught}, "
          f"comments with gaps {gaps}, could-not-run {cant}, median {sorted(secs)[len(secs)//2] if secs else 0}s, max {max(secs) if secs else 0}s")
print("TEST MAINTENANCE (backward, undoing real commits against the loop suites)")
for lib in ["schedule", "slugify", "tabulate", "tqdm"]:
    r = json.load(open(f"pilot/results/replay/maintenance-{lib}.json"))
    c = collections.Counter(); prs = 0; errs = 0; secs = []; regen = 0
    for s in r["steps"]:
        m = s.get("maintenance", {})
        if "error" in m: errs += 1; continue
        secs.append(m.get("seconds", 0))
        for f in m["findings"]: c[f["case"]] += 1
        if m.get("pr"): prs += 1
    broke = sum(1 for s in r["steps"] if s.get("maintenance", {}).get("findings"))
    print(f"  {lib}: start {r['starting_suite']['tests']} tests, {len(r['steps'])} undone commits, steps with failures {broke}, "
          f"cases {dict(c)}, repair PRs {prs}, errors {errs}, median {sorted(secs)[len(secs)//2] if secs else 0}s")

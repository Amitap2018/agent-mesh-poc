"""Mutation loop - make a test suite catch the bugs it currently lets through, and prove every new test.

Starts from any passing suite (written by a person, a plain AI prompt, or the mesh) and repeats:
  1. plant bugs (pymutate) and list the ones the suite lets through, each with the exact code change;
  2. ask the model, a batch at a time, for a test per surviving bug - one that passes on the real code and
     fails with the bug - or for a reason the bug cannot change behaviour ("equivalent");
  3. keep a new test only if it passes on the real code AND is proven (killmap) to catch at least one of
     the bugs it was written for; everything else is dropped, so no shallow test gets in.
New tests are appended to the suite file itself, so they reuse its fixtures (fake clocks, isolation).

The loop only ever sees the "train" half of the mutants (PYMUTATE_SPLIT); the other half stays unseen,
so a suite's score on it is an honest measure of whether the tests got better, not of overfitting.
"""
import json
import os
import re

from .test_generator import extract_code, failed_ids, focus_source, remove_tests
from ..adapters.llm import LLMRequestError

SYSTEM = ("You are a meticulous test engineer. You write pytest tests that catch real bugs: every test checks "
          "exact values, exact output text or exact state, never just that code ran or returned something.")
ASK = """Module under test: `{module}` (import it as the existing tests do).

Relevant code:
```python
{source}
```

The test file starts like this (imports, helpers, fixtures). Your tests are appended to the END of this same file,
so you can use everything defined here:
```python
{head}
```

The current tests pass, but each change below to the code would go unnoticed (a planted bug the tests let through):
{bugs}

For each bug, write one pytest test function that PASSES on the current code and FAILS if that change is made.
Write plain top-level test functions (no test classes). Pin the exact value, output or state the change would alter. Use deterministic inputs (no real clocks, sleeps,
randomness, network or files outside tmp_path). Name the tests test_kill_<anything>.
If a change cannot alter observable behaviour, do not write a test for it; instead add a line
EQUIVALENT <id>: <one-line reason>
after the code block.
Return ONE ```python code block with only the new test functions (and any extra imports they need), then any
EQUIVALENT lines."""


def suite_head(text, limit=12000):
    """Imports, helpers and fixtures: everything before the first test function."""
    m = re.search(r"^(?:@.*\n)*(?:async )?def test_", text, re.M)
    head = text[:m.start()] if m else text
    return head[:limit]


def bug_lines(batch):
    out = []
    for s in batch:
        change = "; ".join(s.get("change") or []) or s["mutation"]
        out.append("- id `%s` in `%s`, line %d: `%s`\n  change: %s" % (
            s["id"], s["function"], s["line"], s.get("source_line", ""), change[:400]))
    return "\n".join(out)


class MutationLoop:
    def __init__(self, ctx, name="mutation-loop"):
        self.ctx, self.name = ctx, name
        cfg = ctx.cfg.get("mutation_loop", {})
        self.rounds = int(cfg.get("rounds", 2))
        self.batch = int(cfg.get("batch", 20))
        self.max_tokens = int(ctx.cfg.get("test_generator", {}).get("llm_max_tokens", 16000))
        self.debug_dir = cfg.get("debug_dir")
        self.tools = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")

    def _py(self, wd):
        py = os.path.join(wd, ".venv", "bin", "python")
        return py if os.path.exists(py) else "python3"

    def survivors(self, wd, module, suite, units):
        code, out = self.ctx.sandbox.run("PYMUTATE_SPLIT=train %s %s . %s %s 1000 -- %s" % (
            self._py(wd), os.path.join(self.tools, "pymutate.py"), module, ",".join(units), suite),
            wd, timeout=14400, offline=True)
        try:
            return json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise RuntimeError("mutation run failed: %s" % out[-400:])

    def killmap(self, wd, module, ids, tests):
        code, out = self.ctx.sandbox.run("%s %s . %s %s -- %s" % (
            self._py(wd), os.path.join(self.tools, "killmap.py"), module, ",".join(ids), " ".join(tests)),
            wd, timeout=7200, offline=True)
        try:
            return json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {}

    def run(self, wd, module, suite_rel, units, log=print):
        """Strengthens suite_rel in place. Returns a report of every round."""
        path = os.path.join(wd, suite_rel)
        equivalent, report = {}, {"rounds": []}
        src = open(os.path.join(wd, module)).read()
        for r in range(1, self.rounds + 1):
            res = self.survivors(wd, module, suite_rel, units)
            todo = [s for s in res["survivors"] if s["id"] not in equivalent]
            rnd = {"round": r, "train_mutants": res["total"], "train_killed": res["killed"],
                   "targeted": len(todo), "proved_killed": 0, "tests_kept": 0, "tests_dropped": 0,
                   "equivalent_claimed": 0}
            log("round %d: %d of %d train mutants caught, %d to target" % (r, res["killed"], res["total"], len(todo)))
            if not todo:
                report["rounds"].append(rnd)
                break
            for b in range(0, len(todo), self.batch):
                batch = todo[b:b + self.batch]
                text = open(path).read()
                prompt = ASK.format(module=module, source=focus_source(src, sorted({s["function"] for s in batch})),
                                    head=suite_head(text), bugs=bug_lines(batch))
                try:
                    reply = self.ctx.llm.complete(self.name, SYSTEM, prompt, max_tokens=self.max_tokens)
                except LLMRequestError as e:
                    log("  batch %d: model request failed: %s" % (b // self.batch + 1, str(e)[:160]))
                    continue
                for m in re.finditer(r"^EQUIVALENT\s+`?([^`:\s]+:\d+)`?\s*:\s*(.+)$", reply or "", re.M):
                    if any(m.group(1) == s["id"] for s in batch):
                        equivalent[m.group(1)] = m.group(2).strip()[:200]
                        rnd["equivalent_claimed"] += 1
                code = extract_code(reply, "python")
                if not code:
                    continue
                tag = "r%db%d_" % (r, b // self.batch + 1)
                code = re.sub(r"^(\s*)(async )?def test_", lambda m: "%s%sdef test_%s" % (
                    m.group(1), m.group(2) or "", tag), code, flags=re.M)
                new = sorted(set(re.findall(r"^(?:async )?def (test_%s\w+)" % tag, code, re.M)))
                if not new:
                    log("  batch %d: reply had no top-level test functions" % (b // self.batch + 1))
                    continue
                with open(path, "a") as f:
                    f.write("\n\n# --- mutation loop round %d, batch %d ---\n%s\n" % (r, b // self.batch + 1, code))
                # 1) must pass on the real code (the file must also still import)
                code_rc, out = self.ctx.sandbox.run("%s -m pytest -q -p no:cacheprovider -rfE %s" % (
                    self._py(wd), " ".join("%s::%s" % (suite_rel, n) for n in new)), wd, timeout=1800, offline=True)
                if code_rc not in (0, 1):                         # the appended code breaks the file: undo
                    with open(path, "w") as f:
                        f.write(text)
                    rnd["tests_dropped"] += len(new)
                    continue
                failing = {i.split("::")[-1].split("[")[0] for i in failed_ids(out)}
                passing = [n for n in new if n not in failing]
                # 2) must be proven to catch at least one of the bugs it was written for
                kills = self.killmap(wd, module, [s["id"] for s in batch],
                                     ["%s::%s" % (suite_rel, n) for n in passing]) if passing else {}
                proven = {t.split("::")[-1].split("[")[0] for v in kills.values() if isinstance(v, list) for t in v}
                keep = [n for n in passing if n in proven]
                if self.debug_dir:
                    with open(os.path.join(self.debug_dir, "loop-r%d-b%d.json" % (r, b // self.batch + 1)), "w") as f:
                        json.dump({"bugs": batch, "code": code, "failing_on_real_code": sorted(failing),
                                   "killmap": kills, "kept": keep, "pytest": out[-3000:]}, f, indent=1)
                drop = set(new) - set(keep)
                if drop:
                    cleaned = remove_tests(open(path).read(), drop)
                    with open(path, "w") as f:
                        f.write(cleaned if cleaned is not None else text)
                rnd["tests_kept"] += len(keep)
                rnd["tests_dropped"] += len(drop)
                rnd["proved_killed"] += sum(1 for v in kills.values() if isinstance(v, list) and
                                            any(t.split("::")[-1].split("[")[0] in keep for t in v))
                log("  batch %d: %d bugs, %d tests written, %d kept (proven), %d bugs now caught, %d equivalent" % (
                    b // self.batch + 1, len(batch), len(new), len(keep), rnd["proved_killed"], len(equivalent)))
            report["rounds"].append(rnd)
        report["equivalent"] = equivalent
        return report

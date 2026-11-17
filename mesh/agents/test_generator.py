"""Test Generator - writes tests for the Coverage Analyst's ranked targets. Never edits production code.

Engines (chosen per target):
  python-search : coverage-guided input search (tools/pyexplore.py), emits pytest tests
  java-search   : reflection-based input search incl. two-step stateful sequences
                  (tools/JavaExplore.java), emits JUnit 5 tests
  llm           : prompt with source + uncovered lines + rules -> test file; used for targets the
                  search engines cannot handle (I/O that needs mocks, constructors with arguments)
                  and only when the model gateway has a provider configured.
Every generated test is executed twice in the no-egress sandbox; failing or flaky tests are dropped
before the PR opens.
"""
import ast
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET

from .base import Agent, cleanup
from .projects import python_project
from ..adapters.llm import LLMRequestError

FOCUS_LIMIT = 30000          # characters; larger files are sent as a focused view, not in full


def failed_ids(output):
    return sorted(set(re.findall(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?$", re.sub(r"\x1b\[[0-9;]*m", "", output), re.M)))


def remove_tests(src, names):
    """The test file without the named test functions (decorators included); None if no test is left."""
    tree, lines = ast.parse(src), src.splitlines(keepends=True)
    drop = set()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names:
            start = min([d.lineno for d in n.decorator_list] + [n.lineno])
            drop.update(range(start, n.end_lineno + 1))
    out = "".join(l for i, l in enumerate(lines, 1) if i not in drop)
    out = re.sub(r"\n{4,}", "\n\n\n", out)
    return out if re.search(r"^(async )?def test_", out, re.M) else None


def changes_shared_state(node):
    """True for a function that writes class attributes (cls.x = ..., setattr(cls, ...)) or module globals."""
    for x in ast.walk(node):
        if isinstance(x, ast.Global):
            return True
        if isinstance(x, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = x.targets if isinstance(x, ast.Assign) else [x.target]
            for tg in targets:
                if isinstance(tg, ast.Attribute) and isinstance(tg.value, ast.Name) and tg.value.id == "cls":
                    return True
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("setattr", "delattr") \
                and x.args and isinstance(x.args[0], ast.Name) and x.args[0].id == "cls":
            return True
    return False


def entry_or(scope):
    """Which file a failed model request was about, for the audit log."""
    return scope.get("path") or (scope.get("entry") or {}).get("source")


def last_json(out):
    """The last line of a tool's output that is a JSON object (other lines may be the program's own prints)."""
    for line in reversed((out or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return None


def extract_code(text, lang):
    """The fenced code block of a model reply. A reply cut off at its length limit has no closing fence: keep
    the longest prefix that still parses (Python), so a long but truncated test file is not thrown away."""
    m = re.search(r"```%s\n(.*?)```" % lang, text or "", re.S)
    if m:
        return m.group(1)
    m = re.search(r"```%s\n(.*)" % lang, text or "", re.S)
    if not m:
        return None
    lines = m.group(1).splitlines()
    if lang != "python":
        return "\n".join(lines) or None
    starts = re.compile(r"^\s*(?:async def |def |class |@)")
    while lines:
        body = "\n".join(lines) + "\n"
        try:
            ast.parse(body)
            return body if re.search(r"^\s*(?:async )?def test_", body, re.M) else None
        except SyntaxError:
            # drop the last function/class (top-level or a method), so class-based suites keep their methods
            cut = max((i for i, l in enumerate(lines[:-1]) if starts.match(l)), default=0)
            while cut and starts.match(lines[cut - 1]) and lines[cut - 1].lstrip().startswith("@"):
                cut -= 1                              # take the decorators with it
            lines = lines[:cut] if cut else []
    return None


def focus_source(src, wanted):
    """Small files go in full. Large ones: the module header (imports, constants), the full source of the
    wanted functions/methods (with their class line) and one-line signatures of everything else."""
    if len(src) <= FOCUS_LIMIT:
        return src
    tree, lines, wanted = ast.parse(src), src.splitlines(), set(wanted)
    out, header = [], []
    seg = lambda n: "\n".join(lines[(n.decorator_list[0].lineno if getattr(n, "decorator_list", None)
                                      else n.lineno) - 1:n.end_lineno])
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign)):
            text = seg(n)
            header.append(text if len(text) < 400 else text[:400] + "  # ...")
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(seg(n) if n.name in wanted else lines[n.lineno - 1] + " ...")
        elif isinstance(n, ast.ClassDef):
            out.append(lines[n.lineno - 1])
            for m in n.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out.append(seg(m) if "%s.%s" % (n.name, m.name) in wanted else lines[m.lineno - 1] + " ...")
                elif isinstance(m, (ast.Assign, ast.AnnAssign)):
                    out.append(seg(m)[:300])
    return ("# focused view: header, the functions under test in full, other definitions as signatures\n"
            + "\n".join(header) + "\n\n" + "\n".join(out))

IO_CALLS = ("urlopen", "requests.", "socket", "subprocess", "open(", "os.environ", "Request(")
STAMP = "Generated by agent-mesh test-generator ({engine}). Assertions pin current behaviour - review them."


def _slug(args, outcome, value):
    """Readable test name from the inputs and the expected outcome, e.g. card_fee__amex_5000__returns_50_0."""
    import ast as _ast
    parts = []
    for k, v in args.items():
        try:
            lit = _ast.literal_eval(v)
        except Exception:  # noqa: BLE001
            lit = v
        if isinstance(lit, bool):
            parts.append(k if lit else "not_" + k)
        elif isinstance(lit, str):
            parts.append((re.sub(r"\W+", "_", lit)[:14].strip("_") or "empty").lower())
        elif lit is None:
            parts.append(k + "_none")
        elif isinstance(lit, (list, set, tuple)):
            parts.append("%s_%d_items" % (k, len(lit)))
        else:
            parts.append(re.sub(r"\W+", "_", str(lit)).strip("_"))
    tail = "raises_" + value.lower() if outcome == "raises" else "returns_" + (
        re.sub(r"\W+", "_", value)[:16].strip("_").lower() or "empty")
    return "__".join(p for p in ["_".join(parts)[:48], tail] if p)


def _java_lit(v, t):
    if v is None:
        return "null"
    if t == "java.lang.String":
        return json.dumps(v)
    if t == "double":
        return repr(float(v))
    if t == "boolean":
        return "true" if v else "false"
    return str(v)



# a test that inspects bytecode, source text or closures pins how code is written, not what it does: it
# kills mutants in dead code and then breaks every legitimate cleanup (seen in the AI-fix benchmark, 8 Nov)
INTROSPECTION = re.compile(r"__code__|co_consts|co_names|co_varnames|__closure__|\bdis\.|inspect\.getsource|"
                           r"inspect\.getclosurevars|f_locals|gc\.get_referr")


def drop_introspection_tests(code):
    """Removes test functions that look inside the implementation (and helpers only they used).
    Returns (code, removed_test_names)."""
    chunks = re.split(r"(?m)^(?=def |@|class )", code)
    head, defs = chunks[0], chunks[1:]
    name = lambda c: (re.match(r"(?:@.*\n)*\s*(?:def|class) (\w+)", c) or re.match(r"()", "")).group(1)
    bad_helpers = {name(c) for c in defs if not name(c).startswith("test_") and INTROSPECTION.search(c)}
    reaches = lambda c: INTROSPECTION.search(c) or any(re.search(r"\b%s\b" % re.escape(h), c) for h in bad_helpers)
    removed = [name(c) for c in defs if name(c).startswith("test_") and reaches(c)]
    keep = [c for c in defs if name(c) not in removed]
    used = "".join(c for c in keep if name(c).startswith("test_"))
    keep = [c for c in keep if name(c).startswith("test_") or not INTROSPECTION.search(c) or
            re.search(r"\b%s\b" % re.escape(name(c)), used)]
    return head + "".join(keep), removed


def free_test_path(wd, rel):
    """Never overwrite tests from an earlier run: a later run adds <name>2, <name>3, ... beside them."""
    if not os.path.exists(os.path.join(wd, rel)):
        return rel
    stem, ext = os.path.splitext(rel)
    n = 2
    while os.path.exists(os.path.join(wd, "%s%d%s" % (stem, n, ext))):
        n += 1
    return "%s%d%s" % (stem, n, ext)

class TestGeneratorAgent(Agent):
    name = "test-generator"
    sonar_role = "reader"

    def run(self, item, targets):
        repo = item["repo"]
        wd = self.ctx.scm.clone(repo)
        report = {"files": [], "skipped": [], "engines": {}}
        try:
            by_file = {}
            for t in targets[: self.ctx.cfg["test_generator"]["max_targets"]]:
                by_file.setdefault(t["file"], []).append(t)
            for path, ts in by_file.items():
                if path.endswith(".py"):
                    self.python_file(wd, path, ts, report)
                elif path.endswith(".java"):
                    self.java_file(wd, path, ts, report)
            if not report["files"]:
                self.audit("no-tests", repo=repo, skipped=report["skipped"])
                return None, report
            body = ("Adds tests for the highest-risk uncovered code found by the Coverage Analyst.\n\n"
                    + "\n".join("- `%s`: %d tests for %s (%s)" % (f["test_file"], f["tests"],
                                ", ".join(f["units"]), f["engine"]) for f in report["files"])
                    + ("\n\nNot covered by this PR (needs a human or LLM mode):\n"
                       + "\n".join("- %s::%s - %s" % (s["file"], s["unit"], s["reason"]) for s in report["skipped"])
                       if report["skipped"] else ""))
            pr = self.ctx.scm.open_pr(repo, wd, "agent/tests", "[agent-mesh] Add tests for uncovered high-risk code",
                                      body, self.name, labels=["ai-generated", "tests"])
            pr["test_report"] = report
            self.audit("pr.opened", repo=repo, pr=pr["id"],
                       tests=sum(f["tests"] for f in report["files"]), skipped=len(report["skipped"]))
            return pr, report
        finally:
            cleanup(wd)

    # ------------------------------------------------------------------ python
    @staticmethod
    def ensure_tests_dir(wd):
        """The repo's test folder; created (as a package, so the repo root is importable) if it has none yet."""
        tdir = python_project(wd)["tests"] or "tests"
        if not os.path.isdir(os.path.join(wd, tdir)):
            os.makedirs(os.path.join(wd, tdir))
            open(os.path.join(wd, tdir, "__init__.py"), "w").close()
        return tdir

    def python_env(self, wd, report):
        """Build the repo's own environment by running its pipeline's install step (packages only, then
        offline). Returns the interpreter to use."""
        if not os.path.exists(os.path.join(wd, ".venv", "bin", "python")):
            r = self.ctx.runner_factory({}).run(wd, "testgen-env", only=["Download dependencies", "Install dependencies"])
            if not r.get("ok"):
                report.setdefault("env_errors", []).append(r.get("log"))
        py = os.path.join(wd, ".venv", "bin", "python")
        return py if os.path.exists(py) else "python3"

    def python_file(self, wd, path, targets, report):
        src = open(os.path.join(wd, path)).read()
        tree = ast.parse(src)
        units = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for c in tree.body:
            if isinstance(c, ast.ClassDef):
                for m in c.body:
                    if isinstance(m, ast.FunctionDef):
                        units["%s.%s" % (c.name, m.name)] = m
        searchable, llm_needed = [], []
        for t in targets:
            node = units.get(t["unit"])
            seg = ast.get_source_segment(src, node) if node else ""
            if node is None:
                llm_needed.append((t, "not a plain function or method"))
            elif any(c in seg for c in IO_CALLS):
                llm_needed.append((t, "performs network/file I/O - needs mocks"))
            elif isinstance(node, ast.AsyncFunctionDef) or any(isinstance(x, (ast.Yield, ast.YieldFrom))
                                                               for x in ast.walk(node)):
                llm_needed.append((t, "async function or generator"))
            elif changes_shared_state(node):
                # calling it with made-up arguments would leave the class or module broken for every later test
                llm_needed.append((t, "changes shared class or module state - needs isolation"))
            else:
                searchable.append(t["unit"])
        proj = python_project(wd)
        root = proj["import_root"]
        module = os.path.relpath(path, root)[:-3].replace("/", ".")
        if module.endswith(".__init__"):
            module = module[:-9]
        if searchable:
            py = self.python_env(wd, report)
            corpus = os.path.join(self.ctx.mesh_dir, "config", "seed_corpus.json")
            code, out = self.ctx.sandbox.run(
                "%s %s . %s %s %s %d %s" % (py, os.path.join(self.ctx.mesh_dir, "tools", "pyexplore.py"), path,
                                            ",".join(searchable), corpus,
                                            self.ctx.cfg["test_generator"]["search_budget"], root),
                wd, timeout=900, offline=True)
            if code != 0:
                if self.ctx.llm.enabled:                 # hand what the search engine could not do to the model
                    llm_needed += [(t, "search engine error") for t in targets if t["unit"] in searchable]
                else:
                    for u in searchable:
                        report["skipped"].append({"file": path, "unit": u, "reason": "search engine error"})
                report.setdefault("engine_errors", []).append((out or "").strip()[-400:])
            else:
                result = last_json(out)       # the code under test may print (e.g. progress bars on stderr)
                if result is None:
                    for u in searchable:
                        report["skipped"].append({"file": path, "unit": u, "reason": "search engine output unreadable"})
                else:
                    self.emit_pytest(wd, path, module, result, report)
        if llm_needed and self.ctx.llm.enabled:
            self.python_env(wd, report)
            self.llm_tests(wd, path, src, [t for t, _ in llm_needed], report)
        else:
            for t, reason in llm_needed:
                report["skipped"].append({"file": path, "unit": t["unit"],
                                          "reason": reason + "; LLM provider is 'offline'"})
        if self.ctx.llm.enabled and self.ctx.cfg["test_generator"].get("mutation_guided", True):
            for entry in [f for f in report["files"] if f["source"] == path and f["engine"] == "python-search"
                          and f["tests"] and "strengthen" not in f]:
                self.strengthen(wd, entry, report)

    def emit_pytest(self, wd, path, module, result, report):
        names = sorted({info.get("class") or fn for fn, info in result.items() if info["cases"]})
        if not names:
            return
        lines = ['"""%s\nTarget: %s"""' % (STAMP.format(engine="python-search"), path), "import pytest", "",
                 "from %s import %s" % (module, ", ".join(names)), "", ""]
        count, used = 0, set()
        for fn, info in result.items():
            for i, c in enumerate(info["cases"], 1):
                name = "test_%s__%s" % (fn.replace(".", "_"), _slug(c["args"], c["outcome"], c["value"]))
                if name in used:
                    name += "_%d" % i
                used.add(name)
                init = ", ".join("%s=%s" % (k[6:], v) for k, v in c["args"].items() if k.startswith("init__"))
                rest = ", ".join("%s=%s" % (k, v) for k, v in c["args"].items() if not k.startswith("init__"))
                if info.get("kind") == "method":
                    call = "%s(%s).%s(%s)" % (info["class"], init, info["method"], rest)
                elif info.get("kind") == "static":
                    call = "%s.%s(%s)" % (info["class"], info["method"], rest)
                else:
                    call = "%s(%s)" % (fn, rest)
                if c["outcome"] == "raises":
                    lines += ["def %s():" % name,
                              "    with pytest.raises(%s):" % c["value"], "        %s" % call, "", ""]
                else:
                    v = c["value"]
                    expect = "pytest.approx(%s)" % v if re.fullmatch(r"-?\d+\.\d+(e-?\d+)?", v) else v
                    op = "is" if v in ("None", "True", "False") else "=="
                    lines += ["def %s():" % name, "    assert %s %s %s" % (call, op, expect), "", ""]
                count += 1
        tdir = self.ensure_tests_dir(wd)
        test_rel = free_test_path(wd, "%s/test_%s_agent.py" % (tdir, module.replace(".", "_")))
        with open(os.path.join(wd, test_rel), "w") as f:
            f.write("\n".join(lines).rstrip() + "\n")
        kept = self.validate_pytest(wd, test_rel)
        report["files"].append({"source": path, "test_file": test_rel, "tests": kept, "generated": count,
                                "units": sorted(result), "engine": "python-search"})
        report["engines"]["python-search"] = report["engines"].get("python-search", 0) + kept

    def reply_limit(self):
        """Max tokens per model reply. Models that think first spend part of it thinking, so large files
        need room (test_generator.llm_max_tokens; the pilot uses the same 64k as its plain-AI baseline)."""
        return int(self.ctx.cfg.get("test_generator", {}).get("llm_max_tokens", 16000))

    def validate_together(self, wd, test_files, report, rounds=3):
        """Each file was validated on its own; run them all together and drop tests that fail only in company
        (one test leaving shared state behind breaks others). Returns the files still present."""
        py = os.path.join(wd, ".venv", "bin", "python")
        for _ in range(rounds):
            files = [f for f in test_files if os.path.exists(os.path.join(wd, f))]
            if not files:
                return []
            code, out = self.ctx.sandbox.run("%s -m pytest -q -p no:cacheprovider -rfE %s" % (
                py if os.path.exists(py) else "python3", " ".join(files)), wd, timeout=1800, offline=True)
            bad = failed_ids(out) if code not in (0, 5) else []
            if not bad:
                return files
            for f in files:
                names = {b.split("::")[-1].split("[")[0] for b in bad if b.split("::")[0] == f}
                if names:
                    new = remove_tests(open(os.path.join(wd, f)).read(), names)
                    if new is None:
                        os.remove(os.path.join(wd, f))
                    else:
                        with open(os.path.join(wd, f), "w") as fh:
                            fh.write(new)
                    report["skipped"] += [{"file": f, "unit": n, "reason": "fails when run with the other tests"}
                                          for n in names]
        return [f for f in test_files if os.path.exists(os.path.join(wd, f))]

    def validate_pytest(self, wd, test_rel):
        """Run twice offline; delete any test that fails either time."""
        failing = set()
        for _ in range(2):
            py = os.path.join(wd, ".venv", "bin", "python")
            py = py if os.path.exists(py) else "python3"
            self.ctx.sandbox.run("%s -m pytest -q -p no:cacheprovider --junitxml=.gen.xml %s" % (py, test_rel),
                                 wd, timeout=300, offline=True)
            xml = os.path.join(wd, ".gen.xml")
            try:
                root = ET.parse(xml).getroot()
            except (OSError, ET.ParseError):
                root = None
            # a collection error (e.g. a bad import) shows as an <error> testcase with no test name of ours
            if root is None or any(tc.find("error") is not None and not tc.get("name", "").startswith("test_")
                                   for tc in root.iter("testcase")):
                if os.path.exists(xml):
                    os.remove(xml)
                os.remove(os.path.join(wd, test_rel))
                return 0
            for tc in root.iter("testcase"):
                if tc.find("failure") is not None or tc.find("error") is not None:
                    failing.add(tc.get("name"))
        os.remove(os.path.join(wd, ".gen.xml"))
        src = open(os.path.join(wd, test_rel)).read()
        for name in failing:
            src = re.sub(r"def %s\(\):\n(?:    .*\n|\n)*?(?=def |\Z)" % re.escape(name), "", src)
        with open(os.path.join(wd, test_rel), "w") as f:
            f.write(src)
        if failing:   # confirm the pruned file is green; otherwise drop it entirely
            py = os.path.join(wd, ".venv", "bin", "python")
            code, _ = self.ctx.sandbox.run("%s -m pytest -q -p no:cacheprovider %s" % (
                py if os.path.exists(py) else "python3", test_rel), wd, timeout=300, offline=True)
            if code != 0:
                os.remove(os.path.join(wd, test_rel))
                return 0
        return len(re.findall(r"^def test_", src, re.M))

    # -------------------------------------------------------------------- java
    def java_file(self, wd, path, targets, report):
        src = open(os.path.join(wd, path)).read()
        pkg = re.search(r"^package\s+([\w.]+);", src, re.M).group(1)
        cls = os.path.basename(path)[:-5]
        if re.search(r"public\s+%s\s*\(\s*\w" % cls, src):
            if self.ctx.llm.enabled:
                return self.java_llm(wd, path, src, targets, report)
            for t in targets:
                report["skipped"].append({"file": path, "unit": t["unit"], "reason": "constructor needs arguments"})
            return
        tools = os.path.join(self.ctx.mesh_dir, "tools")
        code, out = self.ctx.sandbox.run(
            "mvn -B -q -o compile && mkdir -p .gen && javac -d .gen %s/JavaExplore.java" % tools,
            wd, timeout=600, offline=True)
        if code != 0:
            report["skipped"].append({"file": path, "unit": "*", "reason": "compile failed: " + out[-200:]})
            return
        ints, doubles = set([0, 1, -1, 5]), set([0.0, 1.0, 9.99, 100.0])
        for lit in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])", src):
            if "." in lit:
                doubles.add(float(lit))
            else:
                n = int(lit)
                ints.update({n - 1, n, n + 1})
                doubles.add(float(n))
        strings = set(re.findall(r'"([^"\\]{0,40})"', src)) | {"SKU-1", "", " "}
        with open(os.path.join(wd, ".gen", "pools.txt"), "w") as f:
            f.write("\n".join(["I %d" % i for i in sorted(ints)] + ["D %r" % d for d in sorted(doubles)]
                              + ["S " + s for s in sorted(strings)] + ["N"]) + "\n")
        fqcn = pkg + "." + cls
        code, out = self.ctx.sandbox.run("java -cp .gen JavaExplore target/classes %s .gen/pools.txt" % fqcn,
                                         wd, timeout=300, offline=True)
        calls = [json.loads(l) for l in out.splitlines() if l.startswith("{")]
        wanted = {t["unit"] for t in targets}
        boundary = {i for i in ints}
        chosen, seen = [], set()
        for c in calls:
            if c["outcome"] == "crash" or c["method"] not in wanted and not (c["setup"] and c["setup"]["method"] in wanted):
                continue
            ints_only = tuple(a for a, t in zip(c["args"], c["params"]) if t == "int")
            sig = (c["method"], c["setup"]["method"] if c["setup"] else None, c["outcome"],
                   json.dumps(ints_only) if c["returns"] == "double" else json.dumps(c["value"]))
            num_args = [a for a, t in zip(c["args"], c["params"]) if t == "int"]
            keep = sig not in seen
            if not keep and c["returns"] != "double" and c["outcome"] == "return" and num_args \
                    and any(a in boundary for a in num_args):
                # keep the value on each side of a decision boundary so off-by-one mutants die
                bsig = sig + (tuple(num_args),)
                keep = bsig not in seen and sum(1 for s in seen if s[:4] == sig) < 3
                seen.add(bsig)
            if keep:
                seen.add(sig)
                chosen.append(c)
        tests, bodies = [], set()
        for i, c in enumerate(chosen, 1):
            args = ", ".join(_java_lit(a, t) for a, t in zip(c["args"], c["params"]))
            setup = ""
            if c["setup"]:
                sargs = ", ".join(_java_lit(a, t) for a, t in zip(c["setup"]["args"], c["setup"]["params"]))
                setup = "        o.%s(%s);\n" % (c["setup"]["method"], sargs)
            def jslug(vals):
                return "_".join(("null" if v is None else re.sub(r"\W+", "", str(v).replace(".", "p").replace("-", "minus")) or "empty")
                                for v in vals)[:40]
            name = "%s_%s%s_%s_%d" % (c["method"], "after_%s_%s_" % (c["setup"]["method"], jslug(c["setup"]["args"]))
                                      if c["setup"] else "", jslug(c["args"]),
                                      "throws" if c["outcome"] == "raises" else "returns", i)
            if c["outcome"] == "raises":
                body = "        assertThrows(%s.class, () -> o.%s(%s));\n" % (c["value"], c["method"], args)
            elif c["returns"] == "void":
                body = "        assertDoesNotThrow(() -> o.%s(%s));\n" % (c["method"], args)
            elif c["returns"] == "double":
                body = "        assertEquals(%r, o.%s(%s), 1e-9);\n" % (float(c["value"]), c["method"], args)
            else:
                body = "        assertEquals(%s, o.%s(%s));\n" % (_java_lit(c["value"], c["returns"]) if c["returns"] != "int"
                                                                  else c["value"], c["method"], args)
            if setup + body in bodies:          # identical test bodies add nothing (and Sonar flags them)
                continue
            bodies.add(setup + body)
            tests.append("    @Test\n    void %s() {\n        %s o = new %s();\n%s%s    }\n" % (name, cls, cls, setup, body))
        test_rel = free_test_path(wd, "src/test/java/%s/%sAgentTest.java" % (pkg.replace(".", "/"), cls))
        content = ("package %s;\n\nimport static org.junit.jupiter.api.Assertions.*;\n\nimport org.junit.jupiter.api.Test;\n\n"
                   "/** %s */\nclass %s {\n\n%s}\n" % (pkg, STAMP.format(engine="java-search"),
                                                         os.path.basename(test_rel)[:-5], "\n".join(tests)))
        os.makedirs(os.path.dirname(os.path.join(wd, test_rel)), exist_ok=True)
        with open(os.path.join(wd, test_rel), "w") as f:
            f.write(content)
        kept = self.validate_junit(wd, test_rel, cls)
        cleanup(os.path.join(wd, ".gen"))
        report["files"].append({"source": path, "test_file": test_rel, "tests": kept, "generated": len(tests),
                                "units": sorted(wanted), "engine": "java-search"})
        report["engines"]["java-search"] = report["engines"].get("java-search", 0) + kept

    def _junit_failures(self, wd, test_cls):
        failing = set()
        self.ctx.sandbox.run("mvn -B -q -o test -Dtest=%s -Dsurefire.failIfNoSpecifiedTests=false" % test_cls,
                             wd, timeout=600, offline=True)
        rep = os.path.join(wd, "target", "surefire-reports")
        ran = False
        for fn in os.listdir(rep) if os.path.isdir(rep) else []:
            if fn.endswith(".xml") and fn.endswith(test_cls + ".xml"):
                ran = True
                for tc in ET.parse(os.path.join(rep, fn)).getroot().iter("testcase"):
                    if tc.find("failure") is not None or tc.find("error") is not None:
                        failing.add(tc.get("name"))
        return failing, ran

    def validate_junit(self, wd, test_rel, cls):
        """Run twice; drop failing tests; re-run; if anything still fails or nothing ran, drop the file."""
        test_cls = os.path.basename(test_rel)[:-5]
        failing = set()
        for _ in range(2):
            f, _ran = self._junit_failures(wd, test_cls)
            failing |= f
        src = open(os.path.join(wd, test_rel)).read()
        for name in failing:
            src = re.sub(r"[ \t]*@Test\s*\n\s*(?:public\s+)?void %s\(\)\s*(?:throws [\w, .]+)?\s*\{\n(?:.*\n)*?    \}\n\n?"
                         % re.escape(name), "", src)
        with open(os.path.join(wd, test_rel), "w") as f:
            f.write(src)
        still, ran = self._junit_failures(wd, test_cls)
        cleanup(os.path.join(wd, "target"))
        if still or not ran:
            os.remove(os.path.join(wd, test_rel))
            return 0
        return len(re.findall(r"@Test", src))

    # --------------------------------------------------------------------- llm
    # --------------------------------------------------------------------- llm
    def _code(self, text, lang):
        return extract_code(text, lang)

    def llm_tests(self, wd, path, src, targets, report):
        """Tests for units the search engine cannot handle (I/O to mock, async, generators). One call per file."""
        proj = python_project(wd)
        module = os.path.relpath(path, proj["import_root"])[:-3].replace("/", ".")
        if module.endswith(".__init__"):
            module = module[:-9]
        system = ("You write pytest unit tests for production code. Rules: import the code under test as "
                  "`from %s import ...`; never touch the real network, files, clock or environment - patch them "
                  "with unittest.mock where the module looks them up; every test asserts observable behaviour "
                  "(return values, raised exceptions, arguments passed to mocks); no sleeps, no randomness; "
                  "plain functions, no classes; test only through the public interface - never inspect bytecode, "
                  "source text, closures or private internals. Return ONLY one ```python code block." % module)
        prompt = ("Module `%s` (file `%s`):\n```python\n%s\n```\nWrite tests for: %s.\n"
                  "Lines not covered today: %s." % (module, path, focus_source(src, [t["unit"] for t in targets]), ", ".join(t["unit"] for t in targets),
                                                    sorted({l for t in targets for l in t["uncovered"]})))
        try:
            reply = self.ctx.llm.complete(self.name, system, prompt, max_tokens=self.reply_limit())
        except LLMRequestError as e:              # one refused request must not end the whole run
            self.audit("llm.request_failed", agent_file=entry_or(locals()), error=str(e)[:300])
            reply = None
        code = self._code(reply, "python")
        if not code:
            for t in targets:
                report["skipped"].append({"file": path, "unit": t["unit"], "reason": "LLM returned no code"})
            return
        code, dropped = drop_introspection_tests(code)
        for name in dropped:
            report["skipped"].append({"file": path, "unit": name, "reason": "test inspected implementation internals"})
        test_rel = free_test_path(wd, "%s/test_%s_llm.py" % (self.ensure_tests_dir(wd), module.replace(".", "_")))
        with open(os.path.join(wd, test_rel), "w") as f:
            f.write('"""%s\nTarget: %s"""\n' % (STAMP.format(engine="llm"), path) + code)
        generated = len(re.findall(r"^def test_", code, re.M))
        kept = self.validate_pytest(wd, test_rel)
        report["files"].append({"source": path, "test_file": test_rel, "tests": kept, "generated": generated,
                                "units": [t["unit"] for t in targets], "engine": "llm"})
        report["engines"]["llm"] = report["engines"].get("llm", 0) + kept

    def strengthen(self, wd, entry, report):
        """Mutation-guided: show the model the mutants our tests miss; keep only new tests that pass on the real
        code. Records the mutation score before and after."""
        py = self.python_env(wd, report)
        tool = os.path.join(self.ctx.mesh_dir, "tools", "pymutate.py")
        max_m = self.ctx.cfg["verifier"]["max_mutants_per_file"]

        def score(test_files):
            code, out = self.ctx.sandbox.run("%s %s . %s %s %d -- %s" % (py, tool, entry["source"],
                                                                           ",".join(entry["units"]), max_m,
                                                                           " ".join(test_files)),
                                             wd, timeout=1800, offline=True)
            try:
                return json.loads(out.strip().splitlines()[-1])
            except (ValueError, IndexError):
                return None
        before = score([entry["test_file"]])
        if not before or not before.get("survivors"):
            return
        src = open(os.path.join(wd, entry["source"])).read()
        tests = open(os.path.join(wd, entry["test_file"])).read()
        lines = src.splitlines()
        surv = "\n".join("- line %d in %s: `%s` (%s mutation)" % (s["line"], s["function"],
                                                                  lines[s["line"] - 1].strip(), s["mutation"])
                         for s in before["survivors"][:25])
        proj = python_project(wd)
        module = os.path.relpath(entry["source"], proj["import_root"])[:-3].replace("/", ".")
        if module.endswith(".__init__"):
            module = module[:-9]
        system = ("You strengthen pytest suites. Write NEW test functions (do not repeat existing ones) that pass on "
                  "the current code but would fail if the listed mutation were applied: cmp = comparison operator "
                  "flipped (e.g. < to <=), bin = arithmetic operator swapped, const = number +1, ret = return None, "
                  "neg = if-condition negated, bool = and/or swapped. Work out expected values exactly from the "
                  "code; test boundaries. Test only through the public interface: never inspect bytecode, source "
                  "text, closures or private internals; skip mutants in code no caller can reach. Import from "
                  "`%s`. Return ONLY one ```python code block." % module)
        prompt = ("Code under test (`%s`):\n```python\n%s\n```\nExisting tests:\n```python\n%s\n```\n"
                  "Surviving mutants:\n%s" % (entry["source"], focus_source(src, entry["units"]), tests, surv))
        try:
            reply = self.ctx.llm.complete(self.name, system, prompt, max_tokens=self.reply_limit())
        except LLMRequestError as e:              # one refused request must not end the whole run
            self.audit("llm.request_failed", agent_file=entry_or(locals()), error=str(e)[:300])
            reply = None
        code = self._code(reply, "python")
        if not code:
            return
        code, _ = drop_introspection_tests(code)
        extra = entry["test_file"][:-3] + "_mut.py"
        with open(os.path.join(wd, extra), "w") as f:
            f.write('"""%s\nTarget: %s (mutation-guided)"""\n' % (STAMP.format(engine="llm"), entry["source"]) + code)
        generated = len(re.findall(r"^def test_", code, re.M))
        kept = self.validate_pytest(wd, extra)
        if kept == 0:
            if os.path.exists(os.path.join(wd, extra)):
                os.remove(os.path.join(wd, extra))
            entry["strengthen"] = {"before": before["score"], "after": before["score"], "added": 0,
                                   "generated": generated}
            return
        after = score([entry["test_file"], extra])
        entry["strengthen"] = {"before": before["score"], "after": after and after["score"], "added": kept,
                               "generated": generated, "extra_file": extra}
        entry["extra_test_files"] = [extra]
        report["engines"]["llm"] = report["engines"].get("llm", 0) + kept

    def java_llm(self, wd, path, src, targets, report):
        """JUnit 5 tests for classes the reflection engine cannot build (constructors with arguments)."""
        pkg = re.search(r"^package\s+([\w.]+);", src, re.M).group(1)
        cls = os.path.basename(path)[:-5]
        system = ("You write JUnit 5 tests. Class name %sLlmTest in package %s. Every test asserts behaviour "
                  "(assertEquals/assertThrows/assertTrue). No network, files, sleeps or randomness. Return ONLY one "
                  "```java code block." % (cls, pkg))
        code = self._code(self.ctx.llm.complete(self.name, system, "```java\n%s\n```\nCover: %s" % (
            src, ", ".join(t["unit"] for t in targets)), max_tokens=6000), "java")
        if not code:
            return
        test_rel = free_test_path(wd, "src/test/java/%s/%sLlmTest.java" % (pkg.replace(".", "/"), cls))
        code = re.sub(r"\bclass %sLlmTest\b" % cls, "class " + os.path.basename(test_rel)[:-5], code)
        os.makedirs(os.path.dirname(os.path.join(wd, test_rel)), exist_ok=True)
        with open(os.path.join(wd, test_rel), "w") as f:
            f.write(code)
        generated = len(re.findall(r"@Test", code))
        kept = self.validate_junit(wd, test_rel, cls)
        report["files"].append({"source": path, "test_file": test_rel, "tests": kept, "generated": generated,
                                "units": [t["unit"] for t in targets], "engine": "llm"})
        report["engines"]["llm"] = report["engines"].get("llm", 0) + kept

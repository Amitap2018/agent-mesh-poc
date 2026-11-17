"""Coverage-guided input search for Python functions (runs inside the no-egress sandbox).

For each target function it:
  1. builds typed value pools from the function's own literals, the module's constants,
     how each parameter is used in the body, and the org's seed corpus;
  2. calls the function with one-factor-at-a-time variations and seeded random combinations,
     tracing which control-flow arcs each call executes;
  3. keeps only calls that reach new arcs, recording the return value or the exception that the
     function raises *on purpose* (a `raise` statement in its own body).
Output: JSON list of cases the test generator turns into pytest tests.

usage: python pyexplore.py <repo_root> <module_rel_path> <func1,func2,...> <seed_corpus.json> <budget>
"""
import ast
import importlib
import inspect
import itertools
import json
import math
import os
import random
import signal
import sys
import traceback

NUM_HINTS = ("amount", "qty", "quantity", "days", "volume", "max", "min", "count", "budget",
             "threshold", "overlap", "rate", "price", "total", "limit", "size", "words", "chars", "point")
BOOL_HINTS = ("is_", "has_", "used", "priority", "enabled", "flag", "strict")
LIST_HINTS = ("chunks", "items", "list", "lines", "rows", "context")
STR_HINTS = ("text", "question", "answer", "code", "name", "sku", "category", "type", "region",
             "iban", "ccy", "card", "raw", "message", "prompt", "query", "currency")

GENERIC_TEXT = [
    "", "abc", "Hello world",
    "The quick brown fox jumps over the lazy dog. " * 3,
    " ".join("word%d" % i for i in range(300)),
]


class Timeout(Exception):
    pass


def _alarm(signum, frame):
    raise Timeout()


def literal_safe(v):
    """True if repr(v) round-trips through ast.literal_eval to an equal value."""
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return False
    try:
        return ast.literal_eval(repr(v)) == v
    except Exception:
        return False


def analyse(func_node, module_globals):
    """Literal pools and per-parameter type evidence from the function's AST."""
    nums, strs, keys = set(), set(), set()
    params = [a.arg for a in func_node.args.args]
    evidence = {p: set() for p in params}

    docstring = ast.get_docstring(func_node, clean=False)
    # exception messages are not meaningful inputs: skip constants inside `raise ...`
    skip = {id(c) for r in ast.walk(func_node) if isinstance(r, ast.Raise) for c in ast.walk(r)}
    for node in ast.walk(func_node):
        if id(node) in skip or (isinstance(node, ast.Constant) and node.value == docstring):
            continue
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                continue
            if isinstance(node.value, (int, float)):
                nums.add(node.value)
            elif isinstance(node.value, str) and len(node.value) < 60:
                strs.add(node.value)
        elif isinstance(node, ast.Name) and node.id in module_globals:
            g = module_globals[node.id]
            if isinstance(g, str) and len(g) < 60:
                strs.add(g)
            elif isinstance(g, (int, float)) and not isinstance(g, bool):
                nums.add(g)
            elif isinstance(g, dict):
                keys.update(k for k in g if isinstance(k, str))
            elif isinstance(g, (list, tuple, set)):
                strs.update(x for x in g if isinstance(x, str) and len(x) < 80)
        if isinstance(node, ast.Compare):
            sides = [node.left] + node.comparators
            names = [s.id for s in sides if isinstance(s, ast.Name) and s.id in evidence]
            consts = [s.value for s in sides if isinstance(s, ast.Constant)]
            for n in names:
                for c in consts:
                    if c is None:
                        evidence[n].add("nullable")
                    elif isinstance(c, bool):
                        evidence[n].add("bool")
                    elif isinstance(c, (int, float)):
                        evidence[n].add("num")
                    elif isinstance(c, str):
                        evidence[n].add("str")
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.In, ast.NotIn)):
                    if isinstance(right, ast.Name) and right.id in evidence:
                        evidence[right.id].add("collection")
                    if isinstance(node.left, ast.Name) and node.left.id in evidence:
                        evidence[node.left.id].add("str")
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in evidence:
            if node.attr in ("split", "strip", "lower", "upper", "replace", "startswith", "endswith", "rfind", "find"):
                evidence[node.value.id].add("str")
        if isinstance(node, ast.For) and isinstance(node.iter, ast.Name) and node.iter.id in evidence:
            evidence[node.iter.id].add("iterable")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "enumerate":
            for a in node.args:
                if isinstance(a, ast.Name) and a.id in evidence:
                    evidence[a.id].add("iterable")
        if isinstance(node, ast.BinOp):
            for side in (node.left, node.right):
                if isinstance(side, ast.Name) and side.id in evidence:
                    other = node.right if side is node.left else node.left
                    if isinstance(other, ast.Constant) and isinstance(other.value, (int, float)):
                        evidence[side.id].add("num")
    return nums, strs, keys, evidence


def numeric_pool(nums):
    pool = {0, 1, -1, 10, 100, 1000.5, 5000, 100000}
    for n in nums:
        # integers: probe both sides of every boundary; fractions (rates) are rarely inputs
        if isinstance(n, int):
            pool.update({n, n - 1, n + 1})
            if n > 100:
                pool.update({n * 2, n - 0.01})
    # readable values first: whole numbers before decimals, small before large
    return sorted(pool, key=lambda x: (float(x) != int(x), abs(x), x))


def pools_for(func, func_node, module_globals, corpus):
    nums, strs, keys, ev = analyse(func_node, module_globals)
    sig = inspect.signature(func)
    npool = numeric_pool(nums)
    spool = sorted(strs | keys) + list(corpus.get("strings", []))
    text_pool = list(corpus.get("texts", [])) + GENERIC_TEXT
    out = {}
    for name, p in sig.parameters.items():
        if name in ("self", "cls") or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        e = ev.get(name, set())
        low = name.lower()
        if p.default is not inspect.Parameter.empty and p.default is not None:
            t = type(p.default).__name__
            kind = {"bool": "bool", "int": "num", "float": "num", "str": "str"}.get(t, "any")
        elif "collection" in e:
            kind = "collection"
        elif "iterable" in e and "str" not in e:
            kind = "list"
        elif "num" in e:
            kind = "num"
        elif "str" in e:
            kind = "str"
        elif any(low.startswith(h) or low == h for h in BOOL_HINTS):
            kind = "bool"
        elif any(h in low for h in NUM_HINTS):
            kind = "num"
        elif any(h in low for h in LIST_HINTS):
            kind = "list"
        elif any(h in low for h in STR_HINTS):
            kind = "str"
        else:
            kind = "any"
        if kind == "num":
            vals = npool
        elif kind == "bool":
            vals = [False, True]
        elif kind == "str":
            texty = any(h in low for h in ("text", "question", "answer", "message", "prompt", "raw"))
            vals = (text_pool + spool) if texty else (spool + text_pool[:3])
        elif kind == "list":
            vals = [[], ["alpha beta gamma"], ["a b c", "A  b c", "d e"], [w for w in GENERIC_TEXT[3:]],
                    ["word " * 200, "short chunk"]]
        elif kind == "collection":
            vals = [{s.upper() for s in spool if len(s) == 3}, set(), ["USD", "EUR"]]
        else:
            vals = npool[:6] + spool[:6] + [False, True]
        if "nullable" in e or kind in ("str", "num", "list"):
            vals = list(vals) + [None]
        # de-duplicate while keeping order
        seen, uniq = set(), []
        for v in vals:
            k = repr(v)
            if k not in seen:
                seen.add(k)
                uniq.append(v)
        out[name] = {"kind": kind, "values": uniq, "has_default": p.default is not inspect.Parameter.empty}
    return out


def raise_lines(func_node):
    return {n.lineno for n in ast.walk(func_node) if isinstance(n, ast.Raise)}


def explore(func, func_node, filename, pools, budget, rng, extra_nodes=()):
    nodes = [func_node, *extra_nodes]
    code_lines = set().union(*(range(n.lineno, (n.end_lineno or n.lineno) + 1) for n in nodes))
    raises = set().union(*(raise_lines(n) for n in nodes))
    names = list(pools)
    seen_arcs, cases = set(), []

    def run(args):
        arcs, last = set(), [None]

        def tracer(frame, event, arg):
            if frame.f_code.co_filename != filename:
                return tracer
            if event == "line" and frame.f_lineno in code_lines:
                arcs.add((last[0], frame.f_lineno))
                last[0] = frame.f_lineno
            elif event == "return" and frame.f_lineno in code_lines:
                arcs.add((last[0], -1))
            return tracer

        signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(2)
        sys.settrace(tracer)
        outcome = None
        try:
            outcome = ("return", func(**args))
        except Timeout:
            outcome = ("timeout", None)
        except Exception as exc:  # noqa: BLE001 - we classify below
            tb = traceback.extract_tb(exc.__traceback__)[-1]
            intentional = tb.filename == filename and tb.lineno in raises
            outcome = ("raises" if intentional else "crash", type(exc).__name__)
        finally:
            sys.settrace(None)
            signal.alarm(0)
        return arcs, outcome

    def consider(args):
        arcs, outcome = run(args)
        new = arcs - seen_arcs
        if not new or outcome[0] in ("timeout", "crash"):
            return False
        if outcome[0] == "return" and not literal_safe(outcome[1]):
            return False
        # re-run once to make sure the result is deterministic
        _, again = run(args)
        if repr(again) != repr(outcome):
            return False
        seen_arcs.update(arcs)
        cases.append({"args": {k: repr(v) for k, v in args.items()},
                      "outcome": outcome[0], "value": repr(outcome[1]) if outcome[0] == "return" else outcome[1],
                      "new_arcs": len(new)})
        return outcome[0] == "return"

    # base: first value of each pool (defaults left out so the call reads naturally)
    def typical(vals):   # a value that exercises the logic: 1 rather than 0, a non-empty string
        for v in vals:
            if isinstance(v, bool) or v is None:
                continue
            if isinstance(v, (int, float)) and v > 0 or isinstance(v, str) and v.strip() or isinstance(v, (list, set)) and v:
                return v
        return vals[0]
    base = {n: typical(pools[n]["values"]) for n in names if not pools[n]["has_default"]}
    tried = 0
    queue = [dict(base)]
    consider(dict(base))
    while queue and tried < budget:       # one factor at a time, re-based on every new find
        b = queue.pop(0)
        for n in names:
            for v in pools[n]["values"]:
                args = dict(b)
                args[n] = v
                if consider(args):
                    queue.append(args)
                tried += 1
    pairs = list(itertools.combinations(names, 2))
    while tried < budget and names:       # seeded random combinations
        args = {n: rng.choice(pools[n]["values"]) for n in names}
        consider(args)
        tried += 1
        if pairs and tried % 3 == 0:
            a, b = rng.choice(pairs)
            args = dict(base)
            args[a] = rng.choice(pools[a]["values"])
            args[b] = rng.choice(pools[b]["values"])
            consider(args)
            tried += 1
    return cases


def main():
    root, rel, funcs, corpus_path, budget = sys.argv[1:6]
    import_root = sys.argv[6] if len(sys.argv) > 6 else "."
    base = os.path.normpath(os.path.join(root, import_root))
    sys.path.insert(0, base)
    modname = os.path.relpath(os.path.join(root, rel), base)[:-3].replace(os.sep, ".")
    if modname.endswith(".__init__"):
        modname = modname[:-9]
    mod = importlib.import_module(modname)
    filename = inspect.getsourcefile(mod)
    tree = ast.parse(open(filename).read())
    nodes = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    with open(corpus_path) as f:
        corpus = json.load(f)
    rng = random.Random(1234)
    result = {}
    for name in funcs.split(","):
        if name in nodes:
            func = getattr(mod, name)
            pools = pools_for(func, nodes[name], vars(mod), corpus)
            result[name] = {"module": modname, "kind": "function",
                            "params": {k: v["kind"] for k, v in pools.items()},
                            "cases": explore(func, nodes[name], filename, pools, int(budget), rng)}
        elif "." in name and name.split(".")[0] in classes:
            cname, mname = name.split(".", 1)
            cnode = classes[cname]
            meths = {n.name: n for n in cnode.body if isinstance(n, ast.FunctionDef)}
            if mname not in meths or mname.startswith("__") and mname != "__call__":
                continue
            cls = getattr(mod, cname)
            if inspect.isabstract(cls):
                continue
            if not callable(inspect.getattr_static(cls, mname, None)) and \
                    not isinstance(inspect.getattr_static(cls, mname, None), (staticmethod, classmethod)):
                continue                      # a property or other descriptor: not something to call
            mnode = meths[mname]
            is_static = any(isinstance(d, ast.Name) and d.id in ("staticmethod", "classmethod")
                            for d in mnode.decorator_list)
            init_node = meths.get("__init__")
            ipools = {} if is_static or init_node is None else pools_for(cls.__init__, init_node, vars(mod), corpus)
            mpools = pools_for(getattr(cls, mname), mnode, vars(mod), corpus)
            pools = {**{"init__" + k: v for k, v in ipools.items()}, **mpools}

            def call(_cls=cls, _m=mname, _static=is_static, **kw):
                init = {k[6:]: v for k, v in kw.items() if k.startswith("init__")}
                rest = {k: v for k, v in kw.items() if not k.startswith("init__")}
                target = _cls if _static else _cls(**init)
                return getattr(target, _m)(**rest)
            extra = [init_node] if init_node is not None and not is_static else []
            result[name] = {"module": modname, "kind": "static" if is_static else "method",
                            "class": cname, "method": mname,
                            "params": {k: v["kind"] for k, v in pools.items()},
                            "cases": explore(call, mnode, filename, pools, int(budget), rng, extra_nodes=extra)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()

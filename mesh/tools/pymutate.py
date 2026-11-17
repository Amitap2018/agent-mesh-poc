"""Small AST mutation tester (the Verifier's guard against tests that only execute lines).

Mutates the target functions of a module (comparison and arithmetic operators, boolean
operators, numeric constants, returned values, negated conditions) and runs the given tests
against each mutant (the Verifier invokes it inside the no-egress sandbox). A mutant is "killed"
when a test fails (pytest exit 1) or it hangs; collection errors are reported as invalid, not killed.

usage: python pymutate.py <repo_root> <module_rel_path> <func1,func2> <max_mutants> -- <pytest args...>
prints JSON {total, killed, score, survivors:[...]}
"""
import ast
import copy
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import zlib

CMP_SWAP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
            ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In,
            ast.Is: ast.IsNot, ast.IsNot: ast.Is}
BIN_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult,
            ast.Mod: ast.FloorDiv, ast.FloorDiv: ast.Mult}


def mutation_points(func):
    pts = []
    for node in ast.walk(func):
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in CMP_SWAP:
                    pts.append(("cmp", node, i))
        elif isinstance(node, ast.BinOp) and type(node.op) in BIN_SWAP:
            pts.append(("bin", node, None))
        elif isinstance(node, ast.BoolOp):
            pts.append(("bool", node, None))
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                and not isinstance(node.value, bool):
            pts.append(("const", node, None))
        elif isinstance(node, ast.Return) and node.value is not None:
            pts.append(("ret", node, None))
        elif isinstance(node, ast.If):
            pts.append(("neg", node, None))
    return pts


def apply(kind, node, i):
    if kind == "cmp":
        node.ops[i] = CMP_SWAP[type(node.ops[i])]()
    elif kind == "bin":
        node.op = BIN_SWAP[type(node.op)]()
    elif kind == "bool":
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif kind == "const":
        node.value = node.value + 1
    elif kind == "ret":
        node.value = ast.Constant(value=None)
    elif kind == "neg":
        node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)


def describe(tree, src, mutated_tree, fname, pi, kind, line):
    """A surviving mutant, with the original and the mutated code of the function's changed lines."""
    import difflib
    before = ast.unparse(dict(units(tree))[fname]).splitlines()
    after = ast.unparse(dict(units(mutated_tree))[fname]).splitlines()
    diff = [l for l in difflib.unified_diff(before, after, lineterm="", n=0) if l[:1] in "+-" and l[:3] not in ("+++", "---")]
    return {"id": "%s:%d" % (fname, pi), "function": fname, "line": line, "mutation": kind,
            "source_line": src.splitlines()[line - 1].strip()[:160], "change": diff[:6]}


def units(tree):
    """(qualified name, node) for top-level functions and methods of top-level classes."""
    out = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            out.append((n.name, n))
        elif isinstance(n, ast.ClassDef):
            out += [("%s.%s" % (n.name, m.name), m) for m in n.body if isinstance(m, ast.FunctionDef)]
    return out


def main():
    sep = sys.argv.index("--")
    root, rel, funcs, max_mut = sys.argv[1:sep]
    pytest_args = sys.argv[sep + 1:]
    src = open(os.path.join(root, rel)).read()
    tree = ast.parse(src)
    wanted = set(funcs.split(","))
    targets = [n for q, n in units(tree) if q in wanted]
    # enumerate mutants by (function index, point index) on fresh copies
    plan = []
    for q, f in units(tree):
        if q not in wanted:
            continue
        for pi, (kind, node, i) in enumerate(mutation_points(f)):
            plan.append((q, pi, kind, node.lineno))
    only = os.environ.get("PYMUTATE_LINES")            # PR review: mutate only the changed lines
    if only:
        keep = {int(x) for x in only.split(",") if x}
        plan = [p for p in plan if p[3] in keep]
    split = os.environ.get("PYMUTATE_SPLIT")           # "train" / "test": a fixed half of the mutants each
    if split:
        plan = [p for p in plan if (zlib.crc32(("%s:%d" % (p[0], p[1])).encode()) % 2 == 0) == (split == "train")]
    ids = os.environ.get("PYMUTATE_ONLY")               # "Unit:point,..." - re-check specific mutants
    if ids:
        want = set(ids.split(","))
        plan = [p for p in plan if "%s:%d" % (p[0], p[1]) in want]
    rng = random.Random(7)
    if len(plan) > int(max_mut):
        plan = sorted(rng.sample(plan, int(max_mut)), key=lambda x: (x[0], x[1]))

    # mutate the file in place (works with editable installs and src/ layouts); always restore it
    wroot = root
    target_path = os.path.join(wroot, rel)
    killed, survivors, invalid = 0, [], 0
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")   # never let a stale .pyc stand in for a mutant
    try:
        for fname, pi, kind, line in plan:
            t = copy.deepcopy(tree)
            f = dict(units(t))[fname]
            k, node, i = mutation_points(f)[pi]
            apply(k, node, i)
            try:
                mutated = ast.unparse(ast.fix_missing_locations(t))
            except Exception:
                continue
            with open(target_path, "w") as fh:
                fh.write(mutated)
            try:
                r = subprocess.run([sys.executable, "-B", "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider",
                                    *pytest_args], cwd=wroot, capture_output=True, text=True, timeout=60, env=env)
                rc = r.returncode
            except subprocess.TimeoutExpired:
                rc = 1                                   # mutant made the code hang: the tests detect it
            if rc == 1:                                  # a test failed: mutant killed
                killed += 1
            elif rc == 0:
                survivors.append(describe(tree, src, t, fname, pi, kind, line))
            else:                                        # collection/usage error: not a valid mutant
                invalid += 1
    finally:
        with open(target_path, "w") as fh:
            fh.write(src)
    total = len(plan) - invalid
    print(json.dumps({"total": total, "killed": killed, "invalid": invalid,
                      "score": round(killed / total, 3) if total else None, "survivors": survivors}))


if __name__ == "__main__":
    main()

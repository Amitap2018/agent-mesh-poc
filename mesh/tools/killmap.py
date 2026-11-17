"""Which tests catch which planted bugs: the proof step of the mutation loop.

For each requested mutant (pymutate ids "Unit:point") it plants the bug, runs the given tests WITHOUT
stopping at the first failure, and records every test that failed. The file is always restored.

usage: python killmap.py <repo_root> <module_rel> <id1,id2,...> -- <pytest args...>
prints JSON {mutant id: [failing test node ids]}  (an empty list = the tests let that bug through;
"invalid" = the tests could not even be collected with the bug in place)
"""
import ast
import copy
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pymutate import apply, mutation_points, units  # noqa: E402


def main():
    sep = sys.argv.index("--")
    root, rel, ids = sys.argv[1:sep]
    args = sys.argv[sep + 1:]
    path = os.path.join(root, rel)
    src = open(path).read()
    tree = ast.parse(src)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    out = {}
    try:
        for mid in [i for i in ids.split(",") if i]:
            fname, pi = mid.rsplit(":", 1)
            t = copy.deepcopy(tree)
            f = dict(units(t)).get(fname)
            if f is None:
                out[mid] = "invalid"
                continue
            k, node, i = mutation_points(f)[int(pi)]
            apply(k, node, i)
            with open(path, "w") as fh:
                fh.write(ast.unparse(ast.fix_missing_locations(t)))
            try:
                r = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE",
                                    *args], cwd=root, capture_output=True, text=True, timeout=300, env=env)
                if r.returncode not in (0, 1):
                    out[mid] = "invalid"
                else:
                    out[mid] = sorted(set(re.findall(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?$", re.sub(r"\x1b\[[0-9;]*m", "", r.stdout), re.M)))
            except subprocess.TimeoutExpired:
                out[mid] = ["<timeout>"]
    finally:
        with open(path, "w") as fh:
            fh.write(src)
    print(json.dumps(out))


if __name__ == "__main__":
    main()

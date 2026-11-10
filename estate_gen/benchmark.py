"""Issue benchmark for the AI fixer: repos made of small functions, each carrying one SonarQube issue that no
rule-based fixer handles, with tests that pin today's behaviour.

  python estate_gen/benchmark.py probe <out>            all cases in one Python and one Java project
  python estate_gen/benchmark.py repos <out> <keep.json> benchmark repos from the cases the probe confirmed
"""
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_cases_java import CASES as JAVA  # noqa: E402
from bench_cases_py import CASES as PY  # noqa: E402

POM = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "seed_scale", "booking-service",
                        "pom.xml")).read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def py_names(code):
    return re.findall(r"^(?:def|class) (\w+)", code, re.M)


def build_python(root, name, cases, per_module=4):
    pkg = name.replace("-", "_")
    write(os.path.join(root, "pyproject.toml"),
          '[build-system]\nrequires = ["setuptools>=68"]\nbuild-backend = "setuptools.build_meta"\n\n[project]\n'
          'name = "%s"\nversion = "1.0.0"\nrequires-python = ">=3.10"\n\n[project.optional-dependencies]\n'
          'test = ["pytest"]\n\n[tool.setuptools]\npackages = ["%s"]\n' % (name, pkg))
    write(os.path.join(root, pkg, "__init__.py"), "")
    write(os.path.join(root, "tests", "__init__.py"), "")
    placed = []
    for m in range(0, len(cases), per_module):
        mod = "rules%d" % (m // per_module + 1)
        group = cases[m:m + per_module]
        headers, body, tests, timports, names = [], [], [], [], []
        for c, n in group:
            for h in c.get("header", "").splitlines():
                if h and h not in headers:
                    headers.append(h)
            code = c["code"].replace("{n}", str(n)).strip("\n")
            body.append(code)
            names += py_names(code)
            t = c["test"].replace("{n}", str(n)).strip("\n")
            for line in t.splitlines():
                if line.startswith("import ") and line not in timports:
                    timports.append(line)
            tests.append("\n".join(l for l in t.splitlines() if not l.startswith("import ")).strip("\n"))
            placed.append({"case": c["id"], "rule": c["rule"], "trap": bool(c.get("trap")), "file": "%s/%s.py" % (pkg, mod),
                           "n": n})
        src = ('"""%s rules module."""\n' % mod) + ("\n".join(headers) + "\n" if headers else "") + "\n\n" + \
            "\n\n\n".join(body) + "\n"
        write(os.path.join(root, pkg, mod + ".py"), src)
        test = "\n".join(timports) + ("\n\n" if timports else "") + "from %s.%s import %s\n\n\n" % (
            pkg, mod, ", ".join(sorted(names))) + "\n\n\n".join(tests) + "\n"
        write(os.path.join(root, "tests", "test_%s.py" % mod), test)
    return placed


def build_java(root, name, cases):
    pkg = "com.acme." + re.sub(r"\W", "", name)
    pdir = pkg.replace(".", "/")
    write(os.path.join(root, "pom.xml"), POM.replace("<artifactId>booking-service</artifactId>",
                                                     "<artifactId>%s</artifactId>" % name))
    placed = []
    for c, n in cases:
        cls = "C%s" % n
        code = c["code"].replace("C{n}", cls).replace("{n}", str(n))
        src = "package %s;\n\n%s%s\npublic class %s {\n%s}\n" % (
            pkg, c.get("imports", ""), "\n" if c.get("imports") else "", cls, code)
        write(os.path.join(root, "src/main/java", pdir, cls + ".java"), src)
        test = ("package %s;\n\nimport static org.junit.jupiter.api.Assertions.*;\n\nimport org.junit.jupiter.api.Test;\n\n"
                "class %sTest {\n\n    @Test\n    void pinsBehaviour() throws Exception {\n        %s c = new %s();\n"
                "        %s\n    }\n}\n" % (pkg, cls, cls, cls, c["test"].replace("C{n}", cls)))
        write(os.path.join(root, "src/test/java", pdir, cls + "Test.java"), test)
        placed.append({"case": c["id"], "rule": c["rule"], "trap": bool(c.get("trap")),
                       "file": "src/main/java/%s/%s.java" % (pdir, cls), "n": n})
    return placed


def main():
    mode, out = sys.argv[1], sys.argv[2]
    shutil.rmtree(out, ignore_errors=True)
    if mode == "probe":
        manifest = {"probe-py": build_python(os.path.join(out, "probe-py"), "probe-py",
                                             [(c, i) for i, c in enumerate(PY)], per_module=1),
                    "probe-java": build_java(os.path.join(out, "probe-java"), "probe-java",
                                             [(c, i) for i, c in enumerate(JAVA)])}
    else:
        keep = json.load(open(sys.argv[3]))
        py = [c for c in PY if c["id"] in keep["python"]]
        jv = [c for c in JAVA if c["id"] in keep["java"]]
        manifest, n = {}, 100
        # each repo gets a different slice, so every rule is attempted in about two repos
        for k in range(4):
            sel = [py[(k * 9 + j) % len(py)] for j in range(min(18, len(py)))]
            sel = list({c["id"]: c for c in sel}.values())
            name = "bench-py-%d" % (k + 1)
            manifest[name] = build_python(os.path.join(out, name), name, [(c, n + i) for i, c in enumerate(sel)])
            write(os.path.join(out, name, "CODEOWNERS"), "* @platform-team\n")
            write(os.path.join(out, name, "README.md"), "# %s\n\nAI-fix benchmark repo.\n" % name)
            n += 100
        for k in range(3):
            sel = [jv[(k * 12 + j) % len(jv)] for j in range(min(18, len(jv)))]
            sel = list({c["id"]: c for c in sel}.values())
            name = "bench-java-%d" % (k + 1)
            manifest[name] = build_java(os.path.join(out, name), name, [(c, n + i) for i, c in enumerate(sel)])
            write(os.path.join(out, name, "CODEOWNERS"), "* @platform-team\n")
            write(os.path.join(out, name, "README.md"), "# %s\n\nAI-fix benchmark repo.\n" % name)
            n += 100
    write(os.path.join(out, "manifest.json"), json.dumps(manifest, indent=1))
    print({k: len(v) for k, v in manifest.items()})


if __name__ == "__main__":
    main()

"""Build-system detection for real-world repositories (used by Discovery, Onboarding, Test Generator).

Python: flat or src/ layout, pyproject extras, PEP 735 dependency groups, requirement files.
Maven : single module; finds the real <build><plugins> block (not <pluginManagement>).
"""
import os
import re
import tomllib

TEST_WORDS = re.compile(r"^(tests?|testing|test-?deps?|dev)$", re.I)
SKIP_DIRS = {"tests", "test", "testing", "docs", "doc", "examples", "example", "benchmarks", "benchmark",
             "scripts", "tools", "build", "dist", ".venv", "venv", ".git", "site-packages"}


def python_project(wd):
    """Everything onboarding needs to know about a Python repo."""
    src_root = "src" if os.path.isdir(os.path.join(wd, "src")) else "."
    base = os.path.join(wd, src_root)
    packages = sorted(d for d in os.listdir(base)
                      if d not in SKIP_DIRS and not d.startswith((".", "_"))
                      and os.path.isfile(os.path.join(base, d, "__init__.py")))
    modules = []
    if not packages:   # single-module projects
        modules = sorted(f[:-3] for f in os.listdir(base) if f.endswith(".py")
                         and f not in ("setup.py", "conftest.py", "noxfile.py") and not f.startswith("test"))
    tests = next((t for t in ("tests", "test", "testing") if os.path.isdir(os.path.join(wd, t))), None)
    install = []
    pyproject = os.path.join(wd, "pyproject.toml")
    meta = {}
    if os.path.exists(pyproject):
        with open(pyproject, "rb") as f:
            meta = tomllib.load(f)
    has_build = bool(meta.get("build-system") or os.path.exists(os.path.join(wd, "setup.py")))
    extras = [k for k in meta.get("project", {}).get("optional-dependencies", {}) if TEST_WORDS.match(k)]
    groups = [k for k in meta.get("dependency-groups", {}) if TEST_WORDS.match(k) and k != "dev"] or \
             [k for k in meta.get("dependency-groups", {}) if k == "dev"]
    if has_build:
        install.append("-e .%s" % ("[%s]" % ",".join(extras) if extras else ""))
    for g in groups:
        install.append("--group %s" % g)
    for root in (wd, os.path.join(wd, "requirements")):
        if not os.path.isdir(root):
            continue
        for f in sorted(os.listdir(root)):
            if re.search(r"(test|dev)[\w.-]*\.(txt|in)$", f) and "doc" not in f:
                rel = os.path.relpath(os.path.join(root, f), wd)
                install.append("-r %s" % rel)
    if not install and os.path.exists(os.path.join(wd, "requirements.txt")):
        install.append("-r requirements.txt")
    source_dirs = [os.path.normpath(os.path.join(src_root, p)) for p in packages] or \
                  [os.path.normpath(os.path.join(src_root, m + ".py")) for m in modules]
    # What the network step may download: requirement files (checked line by line by the runner) and the
    # pyproject's own declared requirements, quoted. Never the project itself, so no repo code runs online.
    download = [x for x in install if x.startswith("-r ")]
    if os.path.exists(os.path.join(wd, "requirements.txt")) and "-r requirements.txt" not in download:
        download.append("-r requirements.txt")
    specs = list(meta.get("project", {}).get("dependencies", []))
    for e in extras:
        specs += meta["project"]["optional-dependencies"][e]
    for g in groups:
        specs += [x for x in meta["dependency-groups"][g] if isinstance(x, str)]
    if has_build:
        specs += meta.get("build-system", {}).get("requires", ["setuptools>=61", "wheel"])
    for spec in specs:
        name = re.match(r"\s*([A-Za-z0-9_.\-]+)", spec)
        if name and name.group(1).lower().replace("_", "-") == str(meta.get("project", {}).get("name", "")).lower().replace("_", "-"):
            continue                       # self-references such as "pkg[test]" are installed offline
        download.append("'%s'" % spec.replace("'", '"'))
    return {"src_root": src_root, "packages": packages, "modules": modules, "source_dirs": source_dirs,
            "tests": tests, "install": " ".join(install), "import_root": src_root, "download": " ".join(download)}


def maven_add_plugin(pom, plugin_xml):
    """Insert a plugin into <build><plugins>, never into <pluginManagement>. Creates blocks if missing."""
    if "<build>" not in pom:
        return pom.replace("</project>", "  <build>\n    <plugins>\n%s    </plugins>\n  </build>\n</project>" % plugin_xml, 1)
    b0 = pom.index("<build>")
    b1 = pom.index("</build>", b0)
    build = pom[b0:b1]
    pm = re.search(r"<pluginManagement>.*?</pluginManagement>", build, re.S)
    masked = build if not pm else build[:pm.start()] + " " * (pm.end() - pm.start()) + build[pm.end():]
    m = re.search(r"<plugins>", masked)
    if m:
        at = b0 + m.end()
        return pom[:at] + "\n" + plugin_xml + pom[at:]
    return pom[:b1] + "  <plugins>\n%s    </plugins>\n  " % plugin_xml + pom[b1:]


def maven_project(wd):
    pom = open(os.path.join(wd, "pom.xml")).read()
    modules = re.findall(r"<module>([^<]+)</module>", pom)
    return {"multi_module": bool(modules), "modules": modules,
            "has_jacoco": "jacoco-maven-plugin" in pom}

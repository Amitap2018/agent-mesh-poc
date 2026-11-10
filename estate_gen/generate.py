"""Generate a synthetic but realistic estate of services from the hand-written module library.

Every axis the mesh must cope with varies per repo (seeded, reproducible):
language, layout (flat / src), packaging (requirements / pyproject extras / dependency groups),
existing tests (none / smoke), Sonar state (unscanned / wrong coverage path / exclusion hiding code),
CODEOWNERS (present / absent).

usage: python generate.py <out_dir> <count> [seed]
"""
import json
import os
import random
import shutil
import sys

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library")
DOMAINS = ["billing", "checkout", "fulfilment", "crm", "catalog", "returns", "partner", "payroll", "support",
           "marketing", "warehouse", "logistics", "booking", "identity", "pricing", "reporting", "ledger", "quotes"]
OWNERS = ["@amitap2018", "@acme/payments-team", "@acme/platform", "@acme/retail-team"]


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def python_repo(root, name, rng):
    pkg = name.replace("-", "_")
    mods = rng.sample(sorted(f[:-3] for f in os.listdir(os.path.join(LIB, "python")) if f.endswith(".py")), rng.randint(2, 4))
    layout = rng.choice(["flat", "src"])
    packaging = rng.choice(["requirements", "extras", "groups"]) if layout == "flat" else rng.choice(["extras", "groups"])
    base = os.path.join(root, "src", pkg) if layout == "src" else os.path.join(root, pkg)
    write(os.path.join(base, "__init__.py"), '"""%s service."""\n' % name)
    for m in mods:
        shutil.copy(os.path.join(LIB, "python", m + ".py"), os.path.join(base, m + ".py"))
    if packaging == "requirements":
        write(os.path.join(root, "requirements.txt"), "pytest\n")
    else:
        find = '\n[tool.setuptools.packages.find]\nwhere = ["src"]\n' if layout == "src" else \
            '\n[tool.setuptools]\npackages = ["%s"]\n' % pkg
        deps = ('[project.optional-dependencies]\ntest = ["pytest"]\n' if packaging == "extras"
                else '[dependency-groups]\ntests = ["pytest"]\n')
        write(os.path.join(root, "pyproject.toml"),
              '[build-system]\nrequires = ["setuptools>=68"]\nbuild-backend = "setuptools.build_meta"\n\n'
              '[project]\nname = "%s"\nversion = "1.0.0"\nrequires-python = ">=3.10"\n\n%s%s' % (name, deps, find))
    tests = rng.choice(["none", "smoke", "smoke"])
    if tests == "smoke":
        write(os.path.join(root, "tests", "__init__.py"), "")
        imports = "\n".join("import %s.%s  # noqa: F401" % (pkg, m) for m in mods)
        write(os.path.join(root, "tests", "test_smoke.py"),
              '%s\n\n\ndef test_modules_import():\n    assert %s.%s is not None\n' % (imports, pkg, mods[0]))
    return {"lang": "python", "modules": mods, "layout": layout, "packaging": packaging, "tests": tests,
            "package": pkg, "sources": ("src/%s" % pkg) if layout == "src" else pkg}


def java_repo(root, name, rng):
    pkg = "com.acme." + name.replace("-", "")
    classes = rng.sample(sorted(f[:-5] for f in os.listdir(os.path.join(LIB, "java")) if f.endswith(".java")), rng.randint(2, 3))
    pdir = os.path.join(root, "src", "main", "java", *pkg.split("."))
    for c in classes:
        text = open(os.path.join(LIB, "java", c + ".java")).read().replace("{{PKG}}", pkg)
        write(os.path.join(pdir, c + ".java"), text)
    write(os.path.join(root, "pom.xml"), """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.acme</groupId>
  <artifactId>%s</artifactId>
  <version>1.0.0</version>
  <properties>
    <maven.compiler.release>21</maven.compiler.release>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
  </properties>
  <dependencies>
    <dependency>
      <groupId>org.junit.jupiter</groupId>
      <artifactId>junit-jupiter</artifactId>
      <version>5.10.2</version>
      <scope>test</scope>
    </dependency>
  </dependencies>
  <build>
    <pluginManagement>
      <plugins>
        <plugin>
          <groupId>org.apache.maven.plugins</groupId>
          <artifactId>maven-surefire-plugin</artifactId>
          <version>3.2.5</version>
        </plugin>
      </plugins>
    </pluginManagement>
  </build>
</project>
""" % name)
    tests = rng.choice(["none", "smoke"])
    if tests == "smoke":
        c = classes[0]
        write(os.path.join(root, "src", "test", "java", *pkg.split("."), c + "SmokeTest.java"),
              "package %s;\n\nimport static org.junit.jupiter.api.Assertions.assertNotNull;\n\n"
              "import org.junit.jupiter.api.Test;\n\nclass %sSmokeTest {\n\n    @Test\n    void constructs() {\n"
              "        assertNotNull(new %s());\n    }\n}\n" % (pkg, c, c))
    return {"lang": "java", "classes": classes, "tests": tests, "package": pkg}


def main():
    out, count = sys.argv[1], int(sys.argv[2])
    rng = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 2026)
    os.makedirs(out, exist_ok=True)
    manifest = {}
    names = set()
    for i in range(count):
        dom = DOMAINS[i % len(DOMAINS)]
        name = "%s-%s" % (dom, rng.choice(["service", "api", "worker", "engine", "core"]))
        while name in names:
            name = "%s-%s-%d" % (dom, rng.choice(["service", "api", "worker"]), rng.randint(2, 9))
        names.add(name)
        root = os.path.join(out, name)
        shutil.rmtree(root, ignore_errors=True)
        spec = java_repo(root, name, rng) if rng.random() < 0.25 else python_repo(root, name, rng)
        # how far along SonarQube adoption this team got before the mesh arrived
        state = rng.choices(["unscanned", "wrong-report-path", "exclusion"], weights=[6, 2, 1])[0]
        if spec["lang"] == "java" and state != "unscanned":
            state = "unscanned"
        if state != "unscanned":
            props = ["sonar.projectKey=%s" % name, "sonar.sources=%s" % spec["sources"],
                     "sonar.python.version=3.13", "sonar.python.coverage.reportPaths=reports/coverage.xml"]
            if state == "exclusion":
                props[-1] = "sonar.python.coverage.reportPaths=coverage.xml"
                props.append("sonar.exclusions=**/%s.py" % spec["modules"][-1])
            if os.path.isdir(os.path.join(root, "tests")):
                props.insert(2, "sonar.tests=tests")
            write(os.path.join(root, "sonar-project.properties"), "\n".join(props) + "\n")
            install = "-r requirements.txt" if spec["packaging"] == "requirements" else \
                "-e .[test]" if spec["packaging"] == "extras" else "-e . --group tests"
            write(os.path.join(root, "azure-pipelines.yml"),
                  "# team pipeline (hand-written)\ntrigger: [main]\npool:\n  vmImage: ubuntu-latest\nsteps:\n"
                  "  - script: python -m venv .venv && .venv/bin/python -m pip install -q %s pytest-cov pysonar\n"
                  "    displayName: Install dependencies\n"
                  "  - script: .venv/bin/python -m pytest -q --cov=%s --cov-report=xml:coverage.xml || [ $? -eq 5 ]\n"
                  "    displayName: Test\n"
                  "  - script: .venv/bin/pysonar --sonar-host-url=$(SONAR_HOST_URL) --sonar-token=$(SONAR_TOKEN)\n"
                  "    displayName: Sonar\n" % (install, spec["sources"]))
        if rng.random() < 0.6:
            write(os.path.join(root, "CODEOWNERS"), "* %s\n" % rng.choice(OWNERS))
        write(os.path.join(root, "README.md"), "# %s\n\nAcme %s service.\n" % (name, spec.get("package")))
        spec["sonar_state"] = state
        manifest[name] = spec
    with open(os.path.join(out, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    langs = sum(1 for s in manifest.values() if s["lang"] == "python")
    print("generated %d repos (%d python, %d java) in %s" % (count, langs, count - langs, out))


if __name__ == "__main__":
    main()

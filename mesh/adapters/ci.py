"""Runs a repo's own azure-pipelines.yml steps locally, the way an Azure Pipelines agent would.

This proves that the pipeline file an agent commits actually works: the same YAML that would run in
Azure DevOps is executed step by step. Supported syntax: `parameters` (with queue-time overrides,
as `az pipelines run --parameters` does), `$(VAR)` macros from the variable group, `${{ parameters.x }}`,
and a step's `env:` mapping (how Azure Pipelines hands a secret to one step).

Network policy (policy="org-template", the default): the pipeline file comes from the branch under test,
so the runner does not trust it. A step gets network only if its script matches, character for
character, a network step of an org template that the runner itself holds; the only free parts are
template placeholders, which must be plain package specs or requirement-file paths. Everything else -
installing the repo, building it, running tests - runs in the no-egress sandbox. Secrets reach a step
only through an `env:` mapping on such a matched step, never on the command line.

policy="trusted" runs a team's existing, human-written CI as-is (used once by bootstrap to recreate
the estate's starting state, never for agent-written changes).
"""
import glob
import os
import re
import shutil
import threading
import time

import tomllib

import yaml

# The scanner's local cache is not safe for concurrent writers, and SonarQube Community Build processes one
# analysis at a time anyway: analysis steps take turns; build and test steps stay fully parallel.
ANALYSIS_LOCK = threading.Lock()
SYSTEM_JAVA = shutil.which("java")
TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")
NETWORK_STEPS = {"Download dependencies", "Resolve dependencies", "SonarQube analysis"}

SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|PRIVATE_?KEY|ACCESS_?KEY|CREDENTIAL|_PAT$", re.I)
# one PEP 508 requirement: a name, optional extras, optional version specifiers, optional marker.
# Quoted package specs must start like a package name, so a value can never become a pip option.
PKG = r"[A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9._,-]+\])?(?:\s*(?:===|==|!=|~=|<=|>=|<|>)\s*[\w.*+!-]+" \
      r"(?:\s*,\s*(?:===|==|!=|~=|<=|>=|<|>)\s*[\w.*+!-]+)*)?"
MARKER = r"(?:\s*;\s*[\w\s.'\"<>=!~(),-]+)?"
# placeholder -> what a value may look like (no shell metacharacters outside single quotes)
SAFE = {
    "DEPS": r"(?:(?:-r [\w./-]+|'%s%s')(?: (?:-r [\w./-]+|'%s%s'))*)" % (PKG, r"(?:\s*;[^'$`\\]+)?", PKG,
                                                                     r"(?:\s*;[^'$`\\]+)?"),
}
# a requirement file may contain only blank lines, comments and plain requirements (optionally hashed).
# Anything else - options, URLs, paths, VCS links, nested files - is refused rather than enumerated.
GOOD_REQ_LINE = re.compile(r"\A\s*(?:%s%s(?:\s+--hash=sha(?:256|384|512):[0-9a-f]+)*)?\s*(?:#.*)?\Z" % (PKG, MARKER))
# analysis settings a repo may not set: they would redirect the token or run code inside the scanner.
# Compared after normalising (case, '.', '-', '_' removed, optional 'sonar' prefix), the way scanners match keys.
BAD_SONAR_KEYS = ("hosturl", "token", "login", "password", "scanner", "ws")
# files that change how Maven itself runs (extensions, JVM flags, CLI flags) - code the PR controls
MAVEN_RUNTIME_FILES = (".mvn/extensions.xml", ".mvn/maven.config", ".mvn/jvm.config")


def _template_patterns():
    """{displayName: [compiled regex]} for every network step of every org template."""
    out = {}
    for path in glob.glob(os.path.join(TEMPLATES, "azure-pipelines-*.yml")):
        spec = yaml.safe_load(re.sub(r"\{\{(\w+)\}\}", r"__PH_\1__", open(path).read()))
        for step in spec.get("steps", []):
            name = step.get("displayName")
            if name not in NETWORK_STEPS:
                continue
            rx = re.escape(step["script"])
            for ph in re.findall(r"__PH_(\w+)__", step["script"]):
                rx = rx.replace(re.escape("__PH_%s__" % ph), SAFE.get(ph, r"(?!x)x"))   # unknown -> never matches
            out.setdefault(name, []).append((re.compile(r"\A%s\Z" % rx), step.get("env") or {}))
    return out


PATTERNS = _template_patterns()


def check_network_step(name, script, env, workdir):
    """Returns None if the step may have network, else the reason it may not."""
    if name not in PATTERNS:
        return "not an org-template network step"
    for rx, tmpl_env in PATTERNS[name]:
        if rx.match(script.strip()) and env == tmpl_env:
            break
    else:
        return "script differs from the org template"
    for d in (".venv", ".wheels"):        # created by the steps themselves; a committed one would carry PR code
        if name == "Download dependencies" and os.path.lexists(os.path.join(workdir, d)):
            return "the repo already contains %s, which the template creates" % d
    for req in re.findall(r"-r ([\w./-]+)", script):
        p = os.path.realpath(os.path.join(workdir, req))
        if not p.startswith(os.path.realpath(workdir) + os.sep) or not os.path.isfile(p):
            return "requirement file %s is not a file inside the repo" % req
        for line in _logical_lines(open(p, errors="replace").read(), comments=False):
            if not GOOD_REQ_LINE.match(line):
                return "requirement file %s has a line that is not a plain requirement: %s" % (req, line.strip()[:60])
    if name == "Resolve dependencies":
        for f in MAVEN_RUNTIME_FILES:
            if os.path.lexists(os.path.join(workdir, f)):
                return "%s changes how Maven runs; not allowed in a step with network" % f
        # every POM-like file anywhere (modules can use other file names and hidden folders)
        for pom in glob.glob(os.path.join(workdir, "**", "*.xml"), recursive=True, include_hidden=True):
            text = open(pom, errors="replace").read()
            if "<project" not in text:
                continue
            rel = os.path.relpath(pom, workdir)
            if re.search(r"<extensions>\s*true\s*</extensions>|<extension[\s/>]", text):
                return "%s loads Maven build extensions; not allowed in a step with network" % rel
            # the network step runs the dependency plugin at a version the template pins; a POM that
            # configures that plugin (version, its own dependencies) would choose the code that runs
            if re.search(r"<artifactId>\s*maven-dependency-plugin\s*</artifactId>", text):
                return "%s configures maven-dependency-plugin, which the network step runs" % rel
    if name == "SonarQube analysis":
        bad = forbidden_sonar_settings(workdir)
        if bad:
            return bad
    return None


def _logical_lines(text, comments=True):
    """Lines with backslash continuations joined (pip and .properties both join them). With
    comments=True (.properties), a comment line is never continued, as java.util.Properties does."""
    out, cur = [], ""
    for raw in text.splitlines():
        if comments and not cur and raw.lstrip(" \t\f")[:1] in ("#", "!"):
            out.append(raw)
            continue
        line = cur + (raw.lstrip() if cur else raw)
        if (len(line) - len(line.rstrip("\\"))) % 2 == 1:
            cur = line[:-1]
            continue
        cur = ""
        out.append(line)
    if cur:
        out.append(cur)
    return out


def properties_keys(text):
    """Keys of a Java .properties file, parsed the way java.util.Properties does."""
    keys = []
    for line in _logical_lines(text):
        line = line.lstrip(" \t\f")
        if not line or line[0] in "#!":
            continue
        key, i = "", 0
        while i < len(line):
            ch = line[i]
            if ch == "\\" and i + 1 < len(line):
                nxt = line[i + 1]
                if nxt == "u" and re.match(r"[0-9a-fA-F]{4}", line[i + 2:i + 6]):
                    key += chr(int(line[i + 2:i + 6], 16))
                    i += 6
                    continue
                key += {"t": "\t", "n": "\n", "r": "\r", "f": "\f"}.get(nxt, nxt)
                i += 2
                continue
            if ch in "=: \t\f":
                break
            key += ch
            i += 1
        keys.append(key)
    return keys


def _flatten(d, prefix=""):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from _flatten(v, prefix + k + ".")
        else:
            yield prefix + k


def _norm(key):
    k = re.sub(r"[._-]", "", key.lower())
    return k[5:] if k.startswith("sonar") else k


def forbidden_sonar_settings(workdir):
    """A reason if the repo's scanner configuration sets something only the runner may set, else None."""
    found = []
    for path in glob.glob(os.path.join(workdir, "**", "sonar-project.properties"), recursive=True):
        found += [(os.path.relpath(path, workdir), k) for k in properties_keys(open(path, errors="replace").read())]
    p = os.path.join(workdir, "pyproject.toml")
    if os.path.isfile(p):
        try:
            sonar = tomllib.loads(open(p, errors="replace").read()).get("tool", {}).get("sonar", {})
        except tomllib.TOMLDecodeError:
            return "pyproject.toml does not parse, so its scanner settings cannot be checked"
        found += [("pyproject.toml", k) for k in _flatten(sonar)] if isinstance(sonar, dict) else []
    for f, k in found:
        if _norm(k).startswith(BAD_SONAR_KEYS):
            return "%s sets %s, which only the runner may set" % (f, k)
    return None


class LocalPipelineRunner:
    def __init__(self, sandbox, variables, log_dir, parameters=None, policy="org-template"):
        self.sandbox = sandbox
        self.variables = variables
        self.overrides = parameters or {}
        self.log_dir = log_dir
        self.policy = policy
        os.makedirs(log_dir, exist_ok=True)

    def _expand(self, text, params, secrets_ok=False):
        """secrets_ok: only for an `env:` value of a matched step (or trusted CI). A script never gets one."""
        text = re.sub(r"\$\{\{\s*parameters\.(\w+)\s*\}\}", lambda m: params.get(m.group(1), ""), text)
        return re.sub(r"\$\((\w+)\)", lambda m: self.variables.get(m.group(1), m.group(0))
                      if secrets_ok or not SECRET_NAME.search(m.group(1)) else m.group(0), text)

    def run(self, workdir, label, pipeline_file="azure-pipelines.yml", only=None):
        """only: run just the steps whose displayName is listed (e.g. ["Install dependencies"])."""
        path = os.path.join(workdir, pipeline_file)
        if not os.path.exists(path):
            return {"ok": False, "error": "no pipeline file", "steps": []}
        spec = yaml.safe_load(open(path).read())
        params = {p["name"]: str(self.overrides.get(p["name"], p.get("default", "")))
                  for p in spec.get("parameters", []) or []}
        for k, v in params.items():          # a queue-time parameter is data, never shell
            if not re.fullmatch(r"[\w.:-]+", v):
                return {"ok": False, "error": "unsafe parameter %s" % k, "steps": []}
        secrets = sorted({v for k, v in self.variables.items() if SECRET_NAME.search(k) and v}, key=len, reverse=True)
        log_path = os.path.join(self.log_dir, "%s-%s.log" % (label, time.strftime("%H%M%S")))
        steps, ok = [], True

        def mask(s):
            for v in secrets:
                s = s.replace(v, "***")
            return s

        with open(log_path, "w") as log:
            log.write("### policy: %s\n" % self.policy)
            if self.overrides:
                log.write("### queue-time parameter overrides: %s\n" % self.overrides)
            for step in spec.get("steps", []):
                if "script" not in step:
                    continue
                name = step.get("displayName", step["script"][:40])
                if only and name not in only:
                    continue
                step_env = {k: str(v) for k, v in (step.get("env") or {}).items()}
                if self.policy != "trusted":
                    refs = [v for v in re.findall(r"\$\((\w+)\)", step["script"]) if SECRET_NAME.search(v)]
                    if refs:      # a script never sees a secret; refuse rather than run it without
                        log.write("### %s refused: script references secret variable %s\n" % (name, refs[0]))
                        steps.append({"name": name, "exit": 126, "seconds": 0, "network": False,
                                      "offline_reason": "script references a secret variable"})
                        ok = False
                        break
                cmd = self._expand(step["script"], params, secrets_ok=self.policy == "trusted")
                if self.policy == "trusted":
                    analysis = bool(re.search(r"--sonar-host-url|sonar-maven-plugin|sonar:sonar|sonar-scanner|"
                                              r"SONAR_SCANNER", step["script"]))
                    online, why = analysis or "pip install" in cmd or "dependency:go-offline" in cmd, "trusted CI"
                    env = {"SONAR_TOKEN": self.variables.get("SONAR_TOKEN", "")} if analysis else {}
                else:
                    why = check_network_step(name, step["script"], step_env, workdir)
                    online, analysis = why is None, why is None and name == "SonarQube analysis"
                    env = {k: self._expand(v, params, secrets_ok=True) for k, v in step_env.items()} if online else {}
                    if online:     # nothing from the repo folder or a repo config file shapes pip or the scanner
                        env.update({"PYTHONSAFEPATH": "1", "PYTHONNOUSERSITE": "1", "PIP_CONFIG_FILE": os.devnull,
                                    "PIP_NO_INPUT": "1"})
                if analysis and SYSTEM_JAVA:      # use the runner's JDK instead of downloading a JRE per run
                    env.update({"SONAR_SCANNER_SKIP_JRE_PROVISIONING": "true",
                                "SONAR_SCANNER_JAVA_EXE_PATH": os.path.realpath(SYSTEM_JAVA)})
                if analysis:
                    env["PYTHONSAFEPATH"] = "1"
                t0 = time.time()
                if analysis:
                    with ANALYSIS_LOCK:
                        code, out = self.sandbox.run(cmd, workdir, timeout=900, offline=not online, env=env,
                                                    egress="sonar" if analysis else "packages")
                else:
                    code, out = self.sandbox.run(cmd, workdir, timeout=900, offline=not online, env=env,
                                                    egress="sonar" if analysis else "packages")
                log.write("### %s (exit %d, %.1fs, network=%s%s)\n$ %s\n%s\n" % (
                    name, code, time.time() - t0, "on" if online else "off",
                    "" if online else ": " + why, mask(cmd),
                    "\n".join(l for l in mask(out).splitlines() if "JAVA_TOOL_OPTIONS" not in l)[-6000:]))
                steps.append({"name": name, "exit": code, "seconds": round(time.time() - t0, 1),
                              "network": online, **({} if online else {"offline_reason": why})})
                if code != 0 and not step.get("continueOnError"):
                    ok = False
                    break
        return {"ok": ok, "steps": steps, "log": log_path}

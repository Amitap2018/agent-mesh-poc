"""SonarQube adapter (Web API). The same operations are exposed by the SonarQube MCP Server;
agents only depend on this interface, so either backend can sit behind it."""
import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request


class SonarError(RuntimeError):
    pass


class SonarAdapter:
    def __init__(self, url, token):
        self.url = url.rstrip("/")
        self.token = token

    # -- transport -------------------------------------------------------
    def _req(self, method, path, params=None):
        params = {k: v for k, v in (params or {}).items() if v is not None}
        data = None
        url = self.url + path
        if method == "GET" and params:
            url += "?" + urllib.parse.urlencode(params)
        elif params:
            data = urllib.parse.urlencode(params).encode()
        cred = self.token if ":" in self.token else self.token + ":"   # token, or user:password
        auth = base64.b64encode(cred.encode()).decode()
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": "Basic " + auth})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            raise SonarError("%s %s -> %s %s" % (method, path, e.code, e.read()[:300]))
        return json.loads(body) if body else {}

    def get(self, path, **params):
        return self._req("GET", path, params)

    def post(self, path, **params):
        return self._req("POST", path, params)

    # -- projects --------------------------------------------------------
    def project_exists(self, key):
        """Browse-level check (api/projects/search needs admin, which agents do not have)."""
        try:
            self.get("/api/components/show", component=key)
            return True
        except SonarError as e:
            if " 404 " in str(e):
                return False
            raise

    def create_project(self, key, name):
        if not self.project_exists(key):
            self.post("/api/projects/create", project=key, name=name, mainBranch="main")

    def delete_project(self, key):
        if self.project_exists(key):
            self.post("/api/projects/delete", project=key)

    def last_analysis(self, key):
        r = self.get("/api/project_analyses/search", project=key, ps=1)
        a = r.get("analyses", [])
        return a[0]["date"] if a else None

    def set_gate(self, key, gate_name):
        self.post("/api/qualitygates/select", projectKey=key, gateName=gate_name)

    def gate_of(self, key):
        return self.get("/api/qualitygates/get_by_project", project=key)["qualityGate"]["name"]

    def gate_conditions(self, gate_name):
        return self.get("/api/qualitygates/show", name=gate_name).get("conditions", [])

    def project_settings(self, key):
        r = self.get("/api/settings/values", component=key)
        return {s["key"]: s.get("value", s.get("values")) for s in r.get("settings", [])}

    # -- measures --------------------------------------------------------
    METRICS = ["ncloc", "coverage", "line_coverage", "branch_coverage", "lines_to_cover",
               "uncovered_lines", "bugs", "vulnerabilities", "code_smells",
               "security_hotspots", "duplicated_lines_density", "alert_status", "tests"]

    def measures(self, key, metrics=None):
        r = self.get("/api/measures/component", component=key,
                     metricKeys=",".join(metrics or self.METRICS))
        out = {}
        for m in r["component"].get("measures", []):
            v = m.get("value")
            try:
                v = float(v)
            except (TypeError, ValueError):
                pass
            out[m["metric"]] = v
        return out

    def file_measures(self, key):
        r = self.get("/api/measures/component_tree", component=key, qualifiers="FIL", ps=500,
                     metricKeys="coverage,uncovered_lines,lines_to_cover,complexity,cognitive_complexity,ncloc")
        files = []
        for c in r.get("components", []):
            m = {x["metric"]: float(x["value"]) for x in c.get("measures", []) if "value" in x}
            files.append({"key": c["key"], "path": c["path"], "measures": m})
        return files

    def uncovered_lines(self, file_key):
        """Lines Sonar considers coverable but not covered (via api/sources/lines)."""
        r = self.get("/api/sources/lines", key=file_key)
        return [l["line"] for l in r.get("sources", []) if l.get("lineHits") == 0
                or (l.get("conditions", 0) and l.get("coveredConditions", 0) < l.get("conditions", 0))]

    def quality_gate_status(self, key):
        return self.get("/api/qualitygates/project_status", projectKey=key)["projectStatus"]

    # -- issues & hotspots ----------------------------------------------
    def issues(self, key, statuses="OPEN,CONFIRMED,REOPENED"):
        out, page = [], 1
        while True:
            r = self.get("/api/issues/search", componentKeys=key, issueStatuses=None,
                         statuses=statuses, ps=500, p=page)
            out.extend(r.get("issues", []))
            if page * 500 >= r.get("total", 0):
                return out
            page += 1

    def hotspots(self, key):
        return self.get("/api/hotspots/search", project=key, status="TO_REVIEW", ps=500).get("hotspots", [])

    def rule(self, rule_key):
        return self.get("/api/rules/show", key=rule_key)["rule"]

    # -- tokens ----------------------------------------------------------
    def generate_project_token(self, name, project_key):
        try:
            self.post("/api/user_tokens/revoke", name=name)
        except SonarError:
            pass
        return self.post("/api/user_tokens/generate", name=name, type="PROJECT_ANALYSIS_TOKEN",
                         projectKey=project_key)["token"]

    # -- background tasks -----------------------------------------------
    def wait_for_ce(self, key, timeout=300):
        end = time.time() + timeout
        while time.time() < end:
            r = self.get("/api/ce/component", component=key)
            if not r.get("queue") and r.get("current", {}).get("status") in ("SUCCESS", "FAILED", "CANCELED"):
                return r["current"]["status"]
            time.sleep(2)
        raise SonarError("analysis for %s did not finish" % key)

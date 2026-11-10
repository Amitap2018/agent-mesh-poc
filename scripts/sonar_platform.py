"""SonarQube platform setup shared by the local bootstrap and the AKS pilot (done once by the platform team):
least-privilege identities for the agents (tokens straight into the vault), default permissions tightened,
the org quality gate and default profiles."""
import secrets

from mesh.adapters.sonar import SonarError

GATE = "Acme Enterprise Way"
PROFILE = "Sonar agentic AI"
ROLES = {
    # role: (global permissions, description)
    "reader": ([], "discovery, coverage analyst, test generator, remediation, governance (browse only)"),
    "onboarding": (["provisioning", "gateadmin", "scan"],
                   "create projects, assign the org gate, mint project-scoped tokens (incl. for existing projects)"),
    "verifier": (["scan", "provisioning"], "analyse PR branches into throwaway projects it then deletes"),
}



def configure(a, vault):
    """a: SonarAdapter with admin rights; vault: where the agent tokens go (FileVault, AzureKeyVault...)."""
    for role, (perms, desc) in ROLES.items():
        login = "agent-" + role
        try:
            a.post("/api/users/create", login=login, name="agent-mesh " + role, local="true",
                   password="Pw!" + secrets.token_urlsafe(16))
        except SonarError:
            pass
        for p in perms:
            a.post("/api/permissions/add_user", login=login, permission=p)
        try:
            a.post("/api/user_tokens/revoke", login=login, name="mesh")
        except SonarError:
            pass
        tok = a.post("/api/user_tokens/generate", login=login, name="mesh", type="USER_TOKEN")["token"]
        vault.put("sonar-agent-" + role, tok)
        print("identity agent-%s: %s -> %s" % (role, perms or ["browse"], desc))
    # out of the box every user (group sonar-users) may scan, create projects, and administer issues and
    # hotspots on every project - which would let a read-only agent mark issues "won't fix". Remove that.
    for perm in ("scan", "provisioning"):
        try:
            a.post("/api/permissions/remove_group", groupName="sonar-users", permission=perm)
        except SonarError:
            pass
    for perm in ("issueadmin", "securityhotspotadmin", "scan", "admin"):
        for grp in ("sonar-users",):
            try:
                a.post("/api/permissions/remove_group_from_template", templateName="Default template",
                       groupName=grp, permission=perm)
            except SonarError:
                pass
    # project creators get admin on what they create, so the Verifier can delete its throwaway projects
    for perm in ("admin", "user", "codeviewer", "scan"):
        a.post("/api/permissions/add_project_creator_to_template", templateName="Default template", permission=perm)
    # platform administrators keep the right to run analyses (the payments team's legacy CI uses an admin token)
    a.post("/api/permissions/add_group", groupName="sonar-administrators", permission="scan")
    gates = [g["name"] for g in a.get("/api/qualitygates/list")["qualitygates"]]
    if GATE not in gates:
        a.post("/api/qualitygates/create", name=GATE)
    existing = {c["metric"]: c for c in a.gate_conditions(GATE)}
    for metric, op, err in [("coverage", "LT", "80"), ("new_coverage", "LT", "80"),
                            ("reliability_rating", "GT", "1"), ("security_rating", "GT", "1"),
                            ("new_duplicated_lines_density", "GT", "3")]:
        if metric in existing:
            a.post("/api/qualitygates/update_condition", id=existing[metric]["id"], metric=metric, op=op, error=err)
        else:
            a.post("/api/qualitygates/create_condition", gateName=GATE, metric=metric, op=op, error=err)
    a.post("/api/qualitygates/set_as_default", name=GATE)
    for lang in ("py", "java"):   # org standard quality profile
        try:
            a.post("/api/qualityprofiles/set_default", language=lang, qualityProfile=PROFILE)
        except SonarError as e:   # e.g. a SonarQube version without this built-in profile: keep "Sonar way"
            print("WARNING: could not make '%s' the default %s profile (%s); the built-in default stays" % (
                PROFILE, lang, e))
    applied = {p["language"]: p["name"] for p in a.get("/api/qualityprofiles/search", defaults="true").get("profiles", [])
               if p.get("language") in ("py", "java")}
    print("default profile:", applied or PROFILE)
    print("quality gate:", [(c["metric"], c["op"], c["error"]) for c in a.gate_conditions(GATE)])

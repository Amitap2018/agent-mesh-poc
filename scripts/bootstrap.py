"""Platform bootstrap (done once by the platform team, not by the agents).

1. secures the admin account
2. creates one SonarQube identity per agent role with least privilege, tokens go to the vault
3. creates the org quality gate "Acme Enterprise Way"
4. seeds the git server with the sample estate
5. runs the payments team's *existing* pipeline once, reproducing today's misconfigured state
"""
import os
import secrets
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from mesh.adapters.ci import LocalPipelineRunner  # noqa: E402
from mesh.adapters.sandbox import Sandbox  # noqa: E402
from mesh.adapters.secrets import FileVault  # noqa: E402
from mesh.adapters.sonar import SonarAdapter, SonarError  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sonar_platform import GATE, PROFILE, configure  # noqa: E402,F401

POC = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
URL = "http://localhost:9000"
vault = FileVault(os.path.join(POC, "vault"))


def admin():
    """Replace the default admin/admin password with a generated one kept in the vault."""
    try:
        pw = vault.get("sonar-admin-password")
    except FileNotFoundError:
        pw = "Adm!" + secrets.token_urlsafe(18)
        SonarAdapter(URL, "admin:admin").post("/api/users/change_password", login="admin",
                                               previousPassword="admin", password=pw)
        vault.put("sonar-admin-password", pw)
    return SonarAdapter(URL, "admin:" + pw)


def main():
    a = admin()
    configure(a, vault)

    # seed git server: the original sample estate plus any generated estate (seed_scale/)
    scm = os.path.join(POC, "scm")
    if os.path.isdir(scm):
        shutil.rmtree(scm)
    os.makedirs(scm)
    sources = [os.path.join(POC, "seed", r) for r in sorted(os.listdir(os.path.join(POC, "seed")))]
    if os.path.isdir(os.path.join(POC, "seed_scale")) and "--with-scale" in sys.argv:
        sources += [os.path.join(POC, "seed_scale", r) for r in sorted(os.listdir(os.path.join(POC, "seed_scale")))
                    if os.path.isdir(os.path.join(POC, "seed_scale", r))]
    for src in sources:
        repo = os.path.basename(src)
        subprocess.run(["git", "init", "-q", "--bare", os.path.join(scm, repo + ".git")], check=True)
        t = tempfile.mkdtemp()
        shutil.copytree(src, t, dirs_exist_ok=True)
        for cmd in (["init", "-q"], ["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-qm", "Initial import"],
                    ["remote", "add", "origin", os.path.join(scm, repo + ".git")],
                    ["-c", "push.negotiate=false", "push", "-q", "origin", "main"]):
            subprocess.run(["git", *cmd], cwd=t, check=True)
        shutil.rmtree(t)
    print("seeded %d repos" % len(sources))

    # clean slate: remove every project from earlier runs
    for p in a.get("/api/projects/search", ps=500).get("components", []):
        if p["key"].startswith(("gh-", "oss-")):      # the GitHub demo and the open-source fixer evaluation
            continue
        a.post("/api/projects/delete", project=p["key"])
    # today's state: teams that already adopted Sonar run their own (hand-written) pipelines with a
    # global token they copied around
    tok = a.post("/api/user_tokens/generate", name="legacy-teams-" + secrets.token_hex(3),
                 type="GLOBAL_ANALYSIS_TOKEN")["token"]
    runner = LocalPipelineRunner(Sandbox(), {"SONAR_HOST_URL": URL, "SONAR_TOKEN": tok, "SONAR_SCANNER": "/usr/local/bin/pysonar"},
                                 os.path.join(POC, "runs", "bootstrap-logs"), policy="trusted")   # the teams' own CI, not agent-written
    legacy = [os.path.basename(s) for s in sources if os.path.exists(os.path.join(s, "azure-pipelines.yml"))]

    def existing_ci(repo):
        wd = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "clone", "-q", os.path.join(scm, repo + ".git"), wd], check=True)
            r = runner.run(wd, repo + "-existing-ci")
            key = repo
            for line in open(os.path.join(wd, "sonar-project.properties")).read().splitlines():
                if line.startswith("sonar.projectKey="):
                    key = line.split("=", 1)[1].strip()
            if r["ok"]:
                a.wait_for_ce(key)
            return repo, r["ok"], a.measures(key, ["coverage", "ncloc"]) if r["ok"] else None
        finally:
            shutil.rmtree(wd, ignore_errors=True)

    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(3) as pool:
        for repo, ok, m in pool.map(existing_ci, legacy):
            print("existing CI %-24s ok=%s %s" % (repo, ok, m))


if __name__ == "__main__":
    main()

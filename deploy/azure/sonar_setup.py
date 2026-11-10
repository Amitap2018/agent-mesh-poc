"""aks-pilot.sh sonar-setup: configures the pilot's in-cluster SonarQube the same way the PoC was configured
(scripts/sonar_platform.py): agent identities with least privilege, their tokens written straight to Key Vault,
the org quality gate and default profiles. Uses the admin password you stored with `aks-pilot.sh secrets`."""
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from mesh.adapters.secrets import AzureKeyVault  # noqa: E402
from mesh.adapters.sonar import SonarAdapter, SonarError  # noqa: E402
from sonar_platform import configure  # noqa: E402

URL = "http://127.0.0.1:19000"


def az_token():
    out = subprocess.run(["az", "account", "get-access-token", "--resource", "https://vault.azure.net", "-o", "json"],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)["accessToken"]


def main():
    pf = subprocess.Popen(["kubectl", "-n", "sonarqube", "port-forward", "svc/sonarqube", "19000:9000"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                with urllib.request.urlopen(URL + "/api/system/status", timeout=5) as r:
                    if json.loads(r.read()).get("status") == "UP":
                        break
            except OSError:
                pass
            time.sleep(5)
        else:
            sys.exit("SonarQube did not come up through the port-forward")
        if sys.argv[1] == "--set-admin-password":     # new password on stdin; replaces the default admin/admin
            new = sys.stdin.read()
            if len(new) < 12:
                sys.exit("the password needs at least 12 characters")
            try:
                SonarAdapter(URL, "admin:admin").post("/api/users/change_password", login="admin",
                                                       previousPassword="admin", password=new)
            except SonarError as e:
                if "401" in str(e):
                    print("  the default admin password was already changed; keeping it (store it with care)")
                    return
                raise
            return
        kv = AzureKeyVault(sys.argv[1], token_provider=az_token)
        configure(SonarAdapter(URL, "admin:" + kv.get("sonar-admin-password")), kv)
        print("SonarQube configured; agent tokens are in Key Vault (sonar-agent-reader/-onboarding/-verifier).")
    finally:
        pf.terminate()


if __name__ == "__main__":
    main()

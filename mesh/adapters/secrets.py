"""Secrets adapters. Agents ask for secrets by name; they never see where they live.

FileVault      - local 0600 files (PoC / on-prem without a vault)
EnvVault       - environment variables (CI runners)
AzureKeyVault  - Azure Key Vault REST API with a managed-identity / Entra token
HashiCorpVault - HashiCorp Vault KV v2
"""
import json
import urllib.parse
import time
import os
import stat
import urllib.request


class FileVault:
    def __init__(self, path):
        self.path = path
        os.makedirs(path, exist_ok=True)
        os.chmod(path, 0o700)

    def get(self, name):
        with open(os.path.join(self.path, name)) as f:
            return f.read().strip()

    def put(self, name, value):
        p = os.path.join(self.path, name)
        with open(p, "w") as f:
            f.write(value)
        os.chmod(p, stat.S_IRUSR | stat.S_IWUSR)


class EnvVault:
    def __init__(self, prefix="MESH_"):
        self.prefix = prefix

    def get(self, name):
        return os.environ[self.prefix + name.upper().replace("-", "_")]

    def put(self, name, value):
        raise NotImplementedError("EnvVault is read-only")


class AzureKeyVault:
    """Reads secrets from Azure Key Vault. Token comes from IMDS (managed identity) by default."""

    def __init__(self, vault_url, token_provider=None):
        self.vault_url = vault_url.rstrip("/")
        self._cached = (None, 0)
        if token_provider:
            self.token_provider = token_provider
        elif os.environ.get("AZURE_FEDERATED_TOKEN_FILE"):     # AKS workload identity (injected by its webhook)
            self.token_provider = self._cache(self._workload_identity_token)
        else:
            self.token_provider = self._cache(self._imds_token_with_expiry)

    def _cache(self, fetch):
        def provider():
            token, expires = self._cached
            if not token or time.time() > expires - 300:
                self._cached = fetch()
            return self._cached[0]
        return provider

    @staticmethod
    def _workload_identity_token():
        """Exchanges the pod's federated service-account token for a Key Vault token (no secret stored)."""
        assertion = open(os.environ["AZURE_FEDERATED_TOKEN_FILE"]).read().strip()
        authority = os.environ.get("AZURE_AUTHORITY_HOST", "https://login.microsoftonline.com/").rstrip("/")
        body = urllib.parse.urlencode({
            "grant_type": "client_credentials", "client_id": os.environ["AZURE_CLIENT_ID"],
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": assertion, "scope": "https://vault.azure.net/.default"}).encode()
        req = urllib.request.Request("%s/%s/oauth2/v2.0/token" % (authority, os.environ["AZURE_TENANT_ID"]),
                                     data=body, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read())
        return d["access_token"], time.time() + int(d.get("expires_in", 3600))

    @classmethod
    def _imds_token_with_expiry(cls):
        return cls._imds_token(), time.time() + 3000

    @staticmethod
    def _imds_token():
        req = urllib.request.Request(
            "http://169.254.169.254/metadata/identity/oauth2/token"
            "?api-version=2018-02-01&resource=https://vault.azure.net",
            headers={"Metadata": "true"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())["access_token"]

    def get(self, name):
        req = urllib.request.Request(
            "%s/secrets/%s?api-version=7.4" % (self.vault_url, name),
            headers={"Authorization": "Bearer " + self.token_provider()})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())["value"]

    def put(self, name, value):
        body = json.dumps({"value": value}).encode()
        req = urllib.request.Request(
            "%s/secrets/%s?api-version=7.4" % (self.vault_url, name), data=body, method="PUT",
            headers={"Authorization": "Bearer " + self.token_provider(),
                     "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()


class HashiCorpVault:
    def __init__(self, addr, token, mount="secret", base="agent-mesh"):
        self.addr, self.token, self.mount, self.base = addr.rstrip("/"), token, mount, base

    def get(self, name):
        req = urllib.request.Request("%s/v1/%s/data/%s/%s" % (self.addr, self.mount, self.base, name),
                                     headers={"X-Vault-Token": self.token})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())["data"]["data"]["value"]

    def put(self, name, value):
        body = json.dumps({"data": {"value": value}}).encode()
        req = urllib.request.Request("%s/v1/%s/data/%s/%s" % (self.addr, self.mount, self.base, name),
                                     data=body, method="POST",
                                     headers={"X-Vault-Token": self.token, "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()


def make_vault(cfg):
    kind = cfg.get("kind", "file")
    if kind == "file":
        return FileVault(cfg["path"])
    if kind == "env":
        return EnvVault(cfg.get("prefix", "MESH_"))
    if kind == "azure_key_vault":
        return AzureKeyVault(cfg["vault_url"])
    if kind == "hashicorp":
        return HashiCorpVault(cfg["addr"], os.environ["VAULT_TOKEN"])
    raise ValueError("unknown vault kind " + kind)

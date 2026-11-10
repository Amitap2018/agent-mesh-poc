"""Key Vault access from AKS uses workload identity (a federated token file), with the token cached."""
import io
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.adapters import secrets  # noqa: E402


def test_workload_identity_exchange_and_cache(tmp_path, monkeypatch):
    tok = tmp_path / "token"
    tok.write_text("federated-jwt\n")
    monkeypatch.setenv("AZURE_FEDERATED_TOKEN_FILE", str(tok))
    monkeypatch.setenv("AZURE_CLIENT_ID", "cid")
    monkeypatch.setenv("AZURE_TENANT_ID", "tid")
    calls = []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=0):
        calls.append(req)
        if "oauth2" in req.full_url:
            form = urllib.parse.parse_qs(req.data.decode())
            assert form["client_assertion"] == ["federated-jwt"] and form["client_id"] == ["cid"]
            assert form["scope"] == ["https://vault.azure.net/.default"]
            return Resp(json.dumps({"access_token": "kv-token", "expires_in": 3600}).encode())
        assert req.headers["Authorization"] == "Bearer kv-token"
        return Resp(json.dumps({"value": "s3cret"}).encode())
    monkeypatch.setattr(secrets.urllib.request, "urlopen", fake_urlopen)
    kv = secrets.AzureKeyVault("https://kv.vault.azure.net/")
    assert kv.get("a") == "s3cret" and kv.get("b") == "s3cret"
    assert sum("oauth2" in c.full_url for c in calls) == 1          # token fetched once, then cached
    assert "login.microsoftonline.com/tid/oauth2/v2.0/token" in calls[0].full_url

"""Gateway tests against a local mock model server: wire format per provider, endpoint allowlist,
secret redaction, token budget and audit records. No real model is called."""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from mesh.adapters.llm import GatewayError, LLMGateway, redact  # noqa: E402

SEEN = []


class Mock(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        if self.path.startswith("/v1/messages"):
            out = {"content": [{"type": "text", "text": "anthropic-ok"}], "usage": {"input_tokens": 7, "output_tokens": 3}}
        else:
            out = {"choices": [{"message": {"content": "openai-ok"}}], "usage": {"total_tokens": 12}}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def server():
    srv = HTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield "http://localhost:%d" % srv.server_port
    srv.shutdown()


def gw(provider, base, **extra):
    audit = []
    cfg = {"provider": provider, "allowed_hosts": ["localhost"], **extra}
    return LLMGateway(cfg, lambda *a, **k: audit.append((a, k))), audit


def test_offline_returns_none():
    g, _ = gw("offline", None)
    assert g.complete("x", "s", "p") is None


def test_azure_openai_wire_format(server, monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "k-azure")
    g, audit = gw("azure_openai", server, endpoint=server, deployment="gpt-codegen", api_version="2024-10-21")
    assert g.complete("test-generator", "sys", "hello") == "openai-ok"
    req = SEEN[-1]
    assert req["path"] == "/openai/deployments/gpt-codegen/chat/completions?api-version=2024-10-21"
    assert req["headers"]["api-key"] == "k-azure"
    assert req["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert g.used_tokens == 12 and audit[-1][1]["agent"] == "test-generator"


def test_openai_compatible_wire_format(server):
    g, _ = gw("openai_compatible", server, base_url=server + "/v1", model="qwen2.5-coder")
    assert g.complete("remediation", "s", "p") == "openai-ok"
    assert SEEN[-1]["path"] == "/v1/chat/completions" and SEEN[-1]["body"]["model"] == "qwen2.5-coder"


def test_anthropic_wire_format(server, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k-ant")
    g, _ = gw("anthropic", server, base_url=server, model="claude-sonnet-5-5")
    assert g.complete("remediation", "sys", "p") == "anthropic-ok"
    req = SEEN[-1]
    assert req["path"] == "/v1/messages" and req["headers"]["x-api-key"] == "k-ant"
    assert req["body"]["system"] == "sys" and g.used_tokens == 10


def test_endpoint_not_on_allowlist_is_refused(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "k")
    g = LLMGateway({"provider": "azure_openai", "endpoint": "https://public-llm.example.com",
                    "deployment": "d", "allowed_hosts": ["aoai-private.openai.azure.com"]}, lambda *a, **k: None)
    with pytest.raises(GatewayError, match="not on the approved list"):
        g.complete("x", "s", "p")


def test_secrets_redacted_before_leaving(server, monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "k")
    g, _ = gw("azure_openai", server, endpoint=server, deployment="d")
    g.complete("x", "s", 'DB_PASSWORD = "Payments@123"\ntoken: sqp_' + "a" * 40)
    sent = SEEN[-1]["body"]["messages"][1]["content"]
    assert "Payments@123" not in sent and "sqp_" not in sent and "[REDACTED]" in sent


def test_token_budget_enforced(server, monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "k")
    g, _ = gw("azure_openai", server, endpoint=server, deployment="d", max_tokens_per_run=10)
    g.complete("x", "s", "p")
    with pytest.raises(GatewayError, match="budget"):
        g.complete("x", "s", "p")


def test_redact_private_key():
    assert "[REDACTED_PRIVATE_KEY]" in redact("-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----")

"""Model gateway. Every LLM call from every agent goes through here.

Enforces: an endpoint allowlist (code never leaves approved endpoints), secret/PII redaction
before the prompt leaves the boundary, per-run token budgets, and an audit record of each call.

Providers:
  offline           - no model; agents fall back to their deterministic engines (air-gapped default)
  azure_openai      - Azure OpenAI / Azure AI Foundry chat completions deployment
  openai_compatible - any OpenAI-style endpoint: vLLM, Ollama, LM Studio, Bedrock/Vertex gateways
  anthropic         - Anthropic Messages API (also Claude on Bedrock / Vertex / Foundry via base_url)
"""
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.error
import urllib.request

SECRET_PATTERNS = [
    (re.compile(r"(?i)(password|passwd|pwd|secret|api[_-]?key|token)(\s*[:=]\s*)(['\"])[^'\"]{4,}\3"),
     r"\1\2\3[REDACTED]\3"),
    (re.compile(r"\bsq[apu]_[0-9a-f]{40}\b"), "[REDACTED_SONAR_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----"),
     "[REDACTED_PRIVATE_KEY]"),
]


def redact(text):
    for pat, repl in SECRET_PATTERNS:
        text = pat.sub(repl, text)
    return text


class GatewayError(RuntimeError):
    pass


class LLMRequestError(GatewayError):
    """One request the provider refused; the next may succeed (unlike a spent token budget)."""


class LLMGateway:
    def __init__(self, cfg, audit, vault=None):
        self.cfg = cfg
        self.vault = vault
        self.provider = cfg.get("provider", "offline")
        self.allowlist = [h.lower() for h in cfg.get("allowed_hosts", [])]
        self.max_tokens_per_run = cfg.get("max_tokens_per_run", 200000)
        self.used_tokens = 0
        self.audit = audit

    @property
    def enabled(self):
        return self.provider != "offline"

    def _key(self, default_env):
        """API key from the vault (preferred: never in the process environment) or a named variable."""
        if self.cfg.get("api_key_secret") and self.vault is not None:
            return self.vault.get(self.cfg["api_key_secret"])
        return os.environ[self.cfg.get("api_key_env", default_env)]

    def _check_host(self, url):
        host = urllib.parse.urlparse(url).hostname or ""
        if host.lower() not in self.allowlist:
            raise GatewayError("endpoint %s is not on the approved list %s" % (host, self.allowlist))

    def _post(self, url, headers, body):
        self._check_host(url)
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.get("timeout", 120)) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:      # keep the provider's reason (never echoes the key)
            raise LLMRequestError("HTTP %d from %s: %s" % (e.code, urllib.parse.urlparse(url).hostname,
                                                           e.read().decode(errors="replace")[:500]))

    def complete(self, agent, system, prompt, max_tokens=4000):
        if not self.enabled:
            return None
        if self.used_tokens >= self.max_tokens_per_run:
            raise GatewayError("token budget for this run is spent")
        system, prompt = redact(system), redact(prompt)
        t0 = time.time()
        p = self.provider
        if p == "azure_openai":
            url = "%s/openai/deployments/%s/chat/completions?api-version=%s" % (
                self.cfg["endpoint"].rstrip("/"), self.cfg["deployment"], self.cfg.get("api_version", "2024-10-21"))
            data = self._post(url, {"api-key": self._key("AZURE_OPENAI_API_KEY")},
                              {"messages": [{"role": "system", "content": system},
                                            {"role": "user", "content": prompt}],
                               "max_tokens": max_tokens, "temperature": 0})
            text = data["choices"][0]["message"]["content"]
            used = data.get("usage", {}).get("total_tokens", 0)
        elif p == "openai_compatible":
            url = self.cfg["base_url"].rstrip("/") + "/chat/completions"
            key = self._key("OPENAI_API_KEY") if (self.cfg.get("api_key_secret") or
                                                  os.environ.get(self.cfg.get("api_key_env", "OPENAI_API_KEY"))) else "none"
            data = self._post(url, {"Authorization": "Bearer " + key},
                              {"model": self.cfg["model"], "max_tokens": max_tokens, "temperature": 0,
                               "messages": [{"role": "system", "content": system},
                                            {"role": "user", "content": prompt}]})
            text = data["choices"][0]["message"]["content"]
            used = data.get("usage", {}).get("total_tokens", 0)
        elif p == "anthropic":
            url = self.cfg.get("base_url", "https://api.anthropic.com").rstrip("/") + "/v1/messages"
            data = self._post(url, {"x-api-key": self._key("ANTHROPIC_API_KEY"),
                                    "anthropic-version": "2023-06-01"},
                              {"model": self.cfg["model"], "max_tokens": max_tokens, "system": system,
                               "messages": [{"role": "user", "content": prompt}]})
            text = "".join(b.get("text", "") for b in data["content"])
            u = data.get("usage", {})
            used = u.get("input_tokens", 0) + u.get("output_tokens", 0)
            split = {"input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
                     "stop_reason": data.get("stop_reason")}
        else:
            raise GatewayError("unknown provider " + p)
        self.used_tokens += used
        split = locals().get("split") or {}
        self.audit("llm-gateway", "llm.call", agent=agent, provider=p, tokens=used,
                   seconds=round(time.time() - t0, 1),
                   prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest()[:16], **split)
        return text

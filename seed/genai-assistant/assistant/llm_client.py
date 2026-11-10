"""Thin client for an Azure OpenAI chat deployment."""
import json
import os
import urllib.request


class LLMClient:
    def __init__(self, endpoint=None, deployment=None, api_key=None, api_version="2024-10-21"):
        self.endpoint = endpoint or os.environ.get("AZURE_OPENAI_ENDPOINT")
        self.deployment = deployment or os.environ.get("AZURE_OPENAI_DEPLOYMENT")
        self.api_key = api_key or os.environ.get("AZURE_OPENAI_API_KEY")
        self.api_version = api_version

    def complete(self, prompt, temperature=0.0):
        url = "%s/openai/deployments/%s/chat/completions?api-version=%s" % (
            self.endpoint.rstrip("/"), self.deployment, self.api_version)
        body = json.dumps({"messages": [{"role": "user", "content": prompt}],
                           "temperature": temperature}).encode()
        req = urllib.request.Request(url, data=body, headers={
            "api-key": self.api_key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
        return data["choices"][0]["message"]["content"]

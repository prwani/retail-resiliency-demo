"""Narrators: optional explanation layer. Evidence and severity always come from the deterministic rules."""
from __future__ import annotations

import json
import os
import urllib.request

SYSTEM = (
    "You are a cloud resiliency reviewer. You receive JSON findings with evidence. For each finding write a "
    "one or two sentence narrative that explains the failure mode and its effect on the stated RTO/RPO. "
    "Do not invent resources or numbers. Reply with JSON: {\"narratives\": {\"<finding id>\": \"text\"}}."
)


class OfflineNarrator:
    """Deterministic template narrator, used for tests and when no model endpoint is configured."""
    name = "offline"

    def narrate(self, area: str, findings: list) -> dict:
        return {f["id"]: f"{f['title']} on {f['resource']} (tier {f['tier']}, {f['scope']} scope). {f['dr_effect']}".strip()
                for f in findings}

    def summarize(self, report: dict) -> str:
        s = report["summary"]
        top = ", ".join(f"{x['id']} ({x['title']})" for x in report["findings"][:3]) or "none"
        return (f"{s['total']} findings: {s['by_severity']}. Zone gaps: {s['by_scope'].get('zone', 0)}, "
                f"cross-region gaps: {s['by_scope'].get('region', 0)}. Highest priority: {top}.")


class AzureOpenAINarrator:
    """Azure OpenAI / Foundry chat completions with Entra ID bearer tokens only. No API keys."""
    name = "azure-openai"
    SCOPE = "https://cognitiveservices.azure.com/.default"

    def __init__(self, endpoint: str, deployment: str, api_version: str = "2024-10-21",
                 token_provider=None, transport=None):
        self.endpoint = endpoint.rstrip("/")
        self.deployment = deployment
        self.api_version = api_version
        self._token_provider = token_provider or self._default_token_provider
        self._transport = transport or self._http

    @classmethod
    def from_env(cls, **kw):
        endpoint, dep = os.environ.get("AZURE_OPENAI_ENDPOINT"), os.environ.get("AZURE_OPENAI_DEPLOYMENT")
        if not endpoint or not dep:
            return None
        return cls(endpoint, dep, os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21"), **kw)

    def _default_token_provider(self) -> str:
        from azure.identity import DefaultAzureCredential  # lazy: offline mode needs no Azure packages
        return DefaultAzureCredential().get_token(self.SCOPE).token

    def _http(self, url: str, headers: dict, body: dict) -> dict:
        req = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
        with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310 - https endpoint from env
            return json.loads(resp.read())

    def _chat(self, system: str, user: str) -> str:
        url = f"{self.endpoint}/openai/deployments/{self.deployment}/chat/completions?api-version={self.api_version}"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self._token_provider()}"}
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "temperature": 0, "response_format": {"type": "json_object"}}
        return self._transport(url, headers, body)["choices"][0]["message"]["content"]

    def narrate(self, area: str, findings: list) -> dict:
        slim = [{k: f[k] for k in ("id", "title", "resource", "tier", "scope", "evidence", "dr_effect")} for f in findings]
        try:
            data = json.loads(self._chat(SYSTEM, json.dumps({"area": area, "findings": slim})))
            out = data.get("narratives", {})
            known = {f["id"] for f in findings}
            return {k: str(v) for k, v in out.items() if k in known}
        except Exception:  # model failure must never block the assessment
            return OfflineNarrator().narrate(area, findings)

    def summarize(self, report: dict) -> str:
        try:
            compact = {"summary": report["summary"], "top": [
                {k: f[k] for k in ("id", "title", "tier", "scope", "severity")} for f in report["findings"][:8]]}
            data = json.loads(self._chat(
                "Write a 4 sentence executive summary of this resiliency assessment. Reply as JSON {\"summary\": \"...\"}.",
                json.dumps(compact)))
            return str(data["summary"])
        except Exception:
            return OfflineNarrator().summarize(report)


def pick_narrator(offline: bool):
    if offline:
        return OfflineNarrator()
    return AzureOpenAINarrator.from_env() or OfflineNarrator()

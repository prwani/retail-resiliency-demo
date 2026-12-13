"""Read-only ARM client. Uses an `az` CLI access token and issues GET requests only."""
import json
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

ARM = "https://management.azure.com"
TOKEN_TTL_SECONDS = 20 * 60


class LookupFailure(Exception):
    """A single Azure lookup failed; carries a short, secret-free message."""


class AzureReader:
    def __init__(self, az_path=None, timeout=20):
        self.az = az_path or shutil.which("az") or shutil.which("az.cmd")
        self.timeout = timeout
        self._tokens = {}
        self._lock = threading.Lock()

    def _token(self, subscription, refresh=False):
        with self._lock:
            cached = self._tokens.get(subscription)
            if cached and not refresh and time.time() - cached[1] < TOKEN_TTL_SECONDS:
                return cached[0]
        if not self.az:
            raise LookupFailure("Azure CLI (az) not found on PATH")
        try:
            out = subprocess.run(
                [self.az, "account", "get-access-token", "--subscription", subscription,
                 "--resource", ARM, "--query", "accessToken", "-o", "tsv"],
                capture_output=True, text=True, timeout=60, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LookupFailure(f"az token request failed: {type(exc).__name__}") from exc
        token = out.stdout.strip()
        if out.returncode != 0 or not token:
            raise LookupFailure("az login required (token request failed)")
        with self._lock:
            self._tokens[subscription] = (token, time.time())
        return token

    def get(self, subscription, path):
        """GET an ARM path (must start with /) and return parsed JSON."""
        url = path if path.startswith("http") else ARM + path
        for attempt in (0, 1):
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {self._token(subscription, refresh=attempt == 1)}",
                "Accept": "application/json"}, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8") or "{}")
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    continue
                reasons = {403: "forbidden (needs Reader)", 404: "resource not found",
                           429: "throttled by ARM"}
                raise LookupFailure(reasons.get(exc.code, f"ARM returned HTTP {exc.code}")) from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise LookupFailure(f"network error: {type(exc).__name__}") from exc
        raise LookupFailure("authorization failed")

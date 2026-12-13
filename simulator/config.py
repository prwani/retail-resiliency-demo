"""Run configuration and test-user credential loading (never persisted into run output)."""
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from simulator import PHASES


@dataclass
class UserCredential:
    name: str
    username: str = ""
    password: str = ""
    storage_state: str = ""

    def __repr__(self):
        return f"UserCredential(name={self.name!r})"


@dataclass
class RunConfig:
    base_url: str = "http://127.0.0.1:4173"
    run_id: str = "run"
    out_dir: Path = Path("simulator") / "runs"
    users: int = 3
    duration_s: float = 120.0
    ramp_s: float = 10.0
    think_s: float = 3.0
    phase: str = "baseline"
    browser: str = "chromium"
    headless: bool = True
    auth: str = "auto"  # auto | none | app | entra | storage-state
    action_timeout_s: float = 20.0
    confirm_timeout_s: float = 60.0
    reconcile_every_s: float = 300.0
    recycle_after_journeys: int = 40
    resume: bool = False
    mock: bool = False
    mock_outage: tuple = ()
    mock_lose: int = 0
    seed: int | None = None
    appinsights: bool = False
    credentials: list = field(default_factory=list)

    @property
    def run_dir(self):
        return Path(self.out_dir) / self.run_id

    @property
    def is_local(self):
        return (urlsplit(self.base_url).hostname or "") in {"127.0.0.1", "localhost", "::1"}

    def resolved_auth(self):
        if self.auth != "auto":
            return self.auth
        if self.mock or self.is_local:
            return "none"
        return "app"


def validate_phase(phase):
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {', '.join(PHASES)}")
    return phase


def validate_base_url(url):
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("base URL must be http(s)://host[:port] without credentials")
    if parts.scheme == "http" and parts.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("non-loopback targets must use https")
    return f"{parts.scheme}://{parts.netloc}"


def parse_outage(text):
    """'30-90' -> (30.0, 90.0) seconds after run start (mock mode only)."""
    match = re.fullmatch(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)", text or "")
    if not match or float(match[2]) <= float(match[1]):
        raise ValueError("outage must look like START-END seconds with END > START")
    return float(match[1]), float(match[2])


def load_credentials(count, environ=None, secrets_file=None):
    """Credentials come from SIM_USER_<n>_{NAME,PASSWORD,STORAGE_STATE} env vars or a git-ignored JSON file.

    The file format is [{"username": "...", "password": "...", "storage_state": "path"}].
    """
    environ = os.environ if environ is None else environ
    users = []
    path = secrets_file or environ.get("SIM_USERS_FILE")
    if path:
        for index, item in enumerate(json.loads(Path(path).read_text(encoding="utf-8")), 1):
            users.append(UserCredential(f"user{index}", item.get("username", ""),
                                        item.get("password", ""), item.get("storage_state", "")))
    for index in range(1, count + 1):
        prefix = f"SIM_USER_{index}_"
        if prefix + "NAME" in environ or prefix + "STORAGE_STATE" in environ:
            users.append(UserCredential(f"user{len(users) + 1}", environ.get(prefix + "NAME", ""),
                                        environ.get(prefix + "PASSWORD", ""),
                                        environ.get(prefix + "STORAGE_STATE", "")))
    return users[:count]

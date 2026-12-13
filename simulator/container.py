"""Container entrypoint: env-driven, restart-safe launcher for `python -m simulator run`.

All configuration comes from environment variables so the image holds no secrets.
A fixed deadline is stored in the run directory so a restarted container resumes the
same run for the remaining time instead of starting a new full-length one.
"""
import os
import sys
import time
from pathlib import Path

from simulator import PHASES
from simulator.__main__ import main as simulator_main

DEFAULT_DATA = "/data"


class ConfigError(ValueError):
    pass


def _required(env, name):
    value = env.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is required")
    return value


def plan(env, now=None):
    """Return (argv, run_dir) for the simulator, or (None, run_dir) when the run window has ended."""
    now = time.time() if now is None else now
    base_url = _required(env, "SIM_BASE_URL")
    run_id = _required(env, "SIM_RUN_ID")
    phase = env.get("SIM_PHASE", "baseline")
    if phase not in PHASES:
        raise ConfigError(f"SIM_PHASE must be one of {', '.join(PHASES)}")
    out = Path(env.get("SIM_OUT", f"{DEFAULT_DATA}/runs"))
    run_dir = out / run_id
    duration = float(env.get("SIM_DURATION", "86400"))
    deadline_file = run_dir / "deadline.txt"
    if deadline_file.exists():
        deadline = float(deadline_file.read_text().strip())
    else:
        deadline = now + duration
    remaining = deadline - now
    if remaining <= 1:
        return None, run_dir
    argv = ["run", "--base-url", base_url, "--run-id", run_id, "--out", str(out),
            "--users", env.get("SIM_USERS", "5"), "--duration", str(int(remaining)),
            "--ramp", env.get("SIM_RAMP", "120"), "--think", env.get("SIM_THINK", "20"),
            "--browser", env.get("SIM_BROWSER", "firefox")]
    if not (run_dir / "phase.txt").exists():
        argv += ["--phase", phase]
    if (run_dir / "run.json").exists():
        argv.append("--resume")
    if env.get("SIM_APPINSIGHTS", "").lower() in {"1", "true", "yes"}:
        argv.append("--appinsights")
    return argv, run_dir


def main(env=None):
    env = dict(os.environ if env is None else env)
    argv, run_dir = plan(env)
    if argv is None:
        print(f"Run window for {run_dir} has ended; nothing to do.")
        return 0
    run_dir.mkdir(parents=True, exist_ok=True)
    deadline_file = run_dir / "deadline.txt"
    if not deadline_file.exists():
        deadline_file.write_text(str(time.time() + float(env.get("SIM_DURATION", "86400"))))
    return simulator_main(argv) or 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ConfigError as error:
        print(f"configuration error: {error}", file=sys.stderr)
        sys.exit(2)

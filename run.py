"""Start the loopback-only local workload. No cloud APIs or package installs."""
import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4173, help="Storefront port; five internal ports follow.")
    parser.add_argument("--data", type=Path, default=Path(".local"))
    parser.add_argument("--no-simulations", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65530:
        parser.error("port must be between 1024 and 65530")
    ports = dict(zip(["web", "orders", "payment", "platform", "profile", "history"], range(args.port, args.port + 6)))
    for port in ports.values():
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                parser.error(f"port {port} is already in use; choose a different --port")
    args.data.mkdir(parents=True, exist_ok=True)
    lock_path = args.data / "launcher.lock"
    try:
        lock = lock_path.open("x")
    except FileExistsError:
        parser.error(f"{lock_path} already exists. Stop the owning launcher; after an unclean shutdown remove only this lock.")
    lock.write(str(os.getpid()))
    lock.close()
    env = {**os.environ, "RETAIL_ENV": "local", "RETAIL_PORTS": json.dumps(ports),
           "RETAIL_DATA": str(args.data.resolve()), "RETAIL_INTERNAL_KEY": secrets.token_urlsafe(48),
           "RETAIL_SIMULATIONS": "0" if args.no_simulations else "1"}
    processes, logs = [], []
    try:
        from retail.database import Store
        Store(args.data / "platform-v2.db").set_runtime("fault", {"name": "none", "until": 0})
        for role in ["platform", "orders", "payment", "profile", "history", "worker", "web"]:
            log = (args.data / f"{role}.log").open("a", encoding="utf-8")
            logs.append(log)
            processes.append(subprocess.Popen([sys.executable, "-m", "retail.service", role], env=env,
                                               stdout=log, stderr=subprocess.STDOUT))
            time.sleep(0.15)
        print(f"Northstar Supply: http://127.0.0.1:{args.port}", flush=True)
        print(f"LOCAL profile | synthetic data | mock payments | logs: {args.data.resolve()}", flush=True)
        print("Ctrl+C stops all seven processes. Orders survive restart; simulations reset at startup.", flush=True)
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
        failed = [p.returncode for p in processes if p.poll() is not None]
        raise RuntimeError(f"A retail service exited ({failed}). Inspect {args.data} logs.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for log in logs:
            log.close()
        lock_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

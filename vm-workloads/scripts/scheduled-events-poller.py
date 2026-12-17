#!/usr/bin/env python3
"""In-guest poller for Azure Scheduled Events (IMDS) on Linux.

Each new event is written to syslog (facility local4, tag azscheduledevents) so Azure Monitor Agent can forward it.
Early approval is OFF unless --approve-early is passed (Reboot/Redeploy only).
"""
import argparse
import json
import subprocess
import time
import urllib.request

URI = "http://169.254.169.254/metadata/scheduledevents?api-version=2020-07-01"


def call(body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URI, data=data, headers={"Metadata": "true", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}


def log(priority, message):
    subprocess.run(["logger", "-t", "azscheduledevents", "-p", f"local4.{priority}", message], check=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--approve-early", action="store_true")
    ap.add_argument("--interval", type=int, default=10)
    args = ap.parse_args()
    log("info", f"Scheduled events poller started approveEarly={args.approve_early}")
    seen, last_beat = set(), time.time()
    while True:
        try:
            doc = call()
            for ev in doc.get("Events", []):
                key = (ev["EventId"], ev["EventStatus"])
                if key in seen:
                    continue
                seen.add(key)
                level = "err" if ev["EventType"] in ("Preempt", "Terminate", "Redeploy") else "warning"
                log(level, "ScheduledEvent type=%s status=%s id=%s notBefore=%s resources=%s source=%s description=%s" % (
                    ev["EventType"], ev["EventStatus"], ev["EventId"], ev.get("NotBefore", ""),
                    ",".join(ev.get("Resources", [])), ev.get("EventSource", ""), ev.get("Description", "")))
                if args.approve_early and ev["EventStatus"] == "Scheduled" and ev["EventType"] in ("Reboot", "Redeploy"):
                    call({"StartRequests": [{"EventId": ev["EventId"]}]})
                    log("info", "Approved early: " + ev["EventId"])
            if time.time() - last_beat >= 300:
                log("info", "Scheduled events poller heartbeat pending=%d" % len(doc.get("Events", [])))
                last_beat = time.time()
        except Exception as exc:  # keep polling through transient IMDS errors
            log("warning", "Poll failed: %s" % exc)
            time.sleep(50)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()

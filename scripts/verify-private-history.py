"""Read-only History business probes using an explicitly authorized BFF identity."""
import argparse
import hashlib
import json
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

from azure.identity import ManagedIdentityCredential


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-directory", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    outputs = json.loads(args.outputs.read_text())
    configuration = outputs["runtime_configuration"]["value"]["web"]
    identity = outputs["identity_contract"]["value"]["web"]
    base = configuration["RETAIL_HISTORY_URL"]
    if base != "https://nsretailb8fa09-history.azurewebsites.net":
        parser.error("Probe target is outside the approved Terraform lab.")
    web = ManagedIdentityCredential(client_id=identity["client_id"])
    runner = ManagedIdentityCredential()
    token = web.get_token(configuration["RETAIL_API_SCOPE"]).token
    denied_token = runner.get_token(configuration["RETAIL_API_SCOPE"]).token
    wrong_audience = web.get_token("https://management.azure.com/.default").token
    evidence = {"target": base, "checked_at_epoch": time.time(), "read_only": True,
                "caller": "existing BFF managed identity", "probes": []}

    def probe(path, expected_status, authorization=None, customer=None):
        headers = {}
        if authorization:
            headers["Authorization"] = "Bearer " + authorization
        if customer:
            headers["X-Customer-Session"] = customer
        start = time.monotonic()
        request = urllib.request.Request(base + path, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status, body = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, body = error.code, error.read()
        if status != expected_status:
            raise ValueError(f"{path}: expected {expected_status}, got {status}")
        evidence["probes"].append({"path": path, "status": status,
                                   "elapsed_ms": round((time.monotonic() - start) * 1000)})
        return json.loads(body) if expected_status == 200 else None

    probe("/healthz", 200)
    ready = probe("/ready", 200, token)
    if "actual database query" not in ready["detail"]:
        raise ValueError("History readiness is not database-backed")
    fixture = args.fixture_directory / "history.db"
    with sqlite3.connect(fixture.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        db.row_factory = sqlite3.Row
        if db.execute("SELECT COUNT(*) FROM history").fetchone()[0] != 250000:
            raise ValueError("Probe requires the original verified 250,000-row fixture")
        customers = db.execute(
            "SELECT session_id,COUNT(*) AS n FROM history GROUP BY session_id ORDER BY n DESC,session_id LIMIT 2"
        ).fetchall()
        if len(customers) != 2:
            raise ValueError("Two distinct fixture customers are required")
        observed = []
        for customer in customers:
            expected = [dict(row) for row in db.execute(
                "SELECT id,status,total_cents,created FROM history WHERE session_id=? ORDER BY created DESC LIMIT 30",
                (customer["session_id"],))]
            result = probe("/history", 200, token, customer["session_id"])
            if result["synthetic_seed"] or result["orders"] != expected or len(expected) > 30:
                raise ValueError("History response differs from its owned fixture rows")
            observed.append({row["id"] for row in result["orders"]})
            evidence["probes"][-1].update(
                owned_fixture_rows=len(expected), available_fixture_rows=customer["n"],
                expected_rows_match=True,
                response_sha256=hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest())
        if observed[0] & observed[1]:
            raise ValueError("History leaked rows across fixture customers")
        empty = hashlib.sha256(b"retail-history-read-only-empty-probe").hexdigest()
        if db.execute("SELECT COUNT(*) FROM history WHERE session_id=?", (empty,)).fetchone()[0]:
            raise ValueError("Empty-customer probe unexpectedly matches a fixture")
        result = probe("/history", 200, token, empty)
        if result["orders"] or result["synthetic_seed"]:
            raise ValueError("Azure history must not synthesize rows for an empty customer")
    probe("/history", 401)
    probe("/history", 403, denied_token, empty)
    probe("/history", 401, wrong_audience, empty)
    probe("/history", 401, token, "invalid-customer-context")
    evidence["cross_customer_isolation"] = True
    evidence["empty_customer_without_synthetic_seed"] = True
    args.evidence.write_text(json.dumps(evidence, indent=2) + "\n")
    print("PRIVATE_HISTORY_BUSINESS_PROBES_PASS", json.dumps(evidence))


if __name__ == "__main__":
    main()

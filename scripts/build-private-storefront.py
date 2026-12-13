"""Build and scan a web-only layer on the deployed immutable base; never activate it."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from scripts.review_private_artifacts import DISPOSITIONS, accepted_lab_finding


def main():
    root = Path("/opt/retail")
    tag = "retail-web:ui20261128-session-refresh"
    image = "nsretailb8fa09acr.azurecr.io/" + tag
    subscription = os.environ["HUB_SUBSCRIPTION_ID"]
    with tempfile.TemporaryDirectory(prefix="storefront-acr-auth-", dir=root) as directory:
        environment = dict(os.environ, DOCKER_CONFIG=directory)
        login = json.loads(subprocess.check_output([
            "az", "acr", "login", "--subscription", subscription,
            "--name", "nsretailb8fa09acr", "--expose-token", "-o", "json",
        ]))
        subprocess.run([
            "docker", "login", "nsretailb8fa09acr.azurecr.io", "--username",
            "00000000-0000-0000-0000-000000000000", "--password-stdin",
        ], input=login["accessToken"].encode(), env=environment, check=True)
        with (root / "storefront-build.log").open("w") as log:
            subprocess.run([
                "docker", "build", "--pull", "--file", "Dockerfile.storefront",
                "--tag", image, ".",
            ], cwd=root, env=environment, stdout=log, stderr=subprocess.STDOUT, check=True)
        expected = {name: (root / "web" / name).read_text() for name in ("app.js", "index.html")}
        observed = subprocess.check_output([
            "docker", "run", "--rm", "--read-only", "--entrypoint", "python", image,
            "-c", "import json,os; from pathlib import Path; assert os.getuid()==10001; "
            "print(json.dumps({n:Path('/app/web',n).read_text() for n in ['app.js','index.html']}))",
        ], env=environment)
        if json.loads(observed) != expected:
            raise RuntimeError("Built storefront differs from the reviewed source")
        with (root / "storefront-push.log").open("w") as log:
            subprocess.run(["docker", "push", image], env=environment,
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        digest = subprocess.check_output([
            "az", "acr", "repository", "show", "--subscription", subscription,
            "--name", "nsretailb8fa09acr", "--image", tag,
            "--query", "digest", "-o", "tsv",
        ]).decode().strip()
        if not digest.startswith("sha256:") or len(digest) != 71:
            raise RuntimeError("Invalid published storefront digest")
        (root / "storefront-image-digest.json").write_text(json.dumps({"web": digest}, indent=2))
    subprocess.run([
        "trivy", "image", "--image-src", "docker", "--scanners", "vuln",
        "--severity", "HIGH,CRITICAL", "--list-all-pkgs", "--timeout", "15m",
        "--format", "json", "--output", str(root / "storefront-image-scan.json"), image,
    ], check=True, stdout=subprocess.DEVNULL)
    report = json.loads((root / "storefront-image-scan.json").read_text())
    if not any(value.endswith("@" + digest) for value in report.get("Metadata", {}).get("RepoDigests", [])):
        raise RuntimeError("Scanner did not cover the published digest")
    results = report.get("Results", [])
    if not any(result.get("Type") == "debian" for result in results):
        raise RuntimeError("Operating-system scan incomplete")
    findings = [{"kind": result.get("Type"), "id": finding["VulnerabilityID"],
                 "severity": finding["Severity"], "package": finding["PkgName"],
                 "installed": finding["InstalledVersion"], "fixed": finding.get("FixedVersion", "")}
                for result in results for finding in result.get("Vulnerabilities", [])]
    blocked = [finding for result in results for finding in result.get("Vulnerabilities", [])
               if not accepted_lab_finding("image", result.get("Type"), finding)]
    unique = {finding["id"] for finding in findings}
    if blocked or unique != set(DISPOSITIONS):
        print("STOREFRONT_VULNERABILITY_GATE_BLOCKED", digest,
              json.dumps({"blocked": len(blocked), "advisories": sorted(unique)}))
        raise RuntimeError("Changed advisory set requires new review; no runtime activation")
    receipt = {"digest": digest, "base_digest": "sha256:c75b58fd75345061180d6187230d1c1ec5667c6a9884e2f1cb2d1d3330c82c87",
               "advisories": sorted(unique), "accepted_matches": len(findings),
               "critical": 0, "fixable_high": 0, "python_findings": 0,
               "scope": "web-only private lab", "activation": "not performed"}
    (root / "storefront-risk-disposition.json").write_text(json.dumps(receipt, indent=2))
    print("STOREFRONT_SAME_ADVISORIES_DIGEST_REVIEW_PASS", json.dumps(receipt))


if __name__ == "__main__":
    main()

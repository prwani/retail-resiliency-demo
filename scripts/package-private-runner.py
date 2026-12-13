"""Package reviewed source/configuration for the lab runner; never include local data or credentials."""
import base64
import argparse
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path
from review_private_artifacts import APPROVED_DIGEST, APPROVED_WEB_DIGEST

root = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--runtime", action="store_true")
parser.add_argument("--enable-fulfillment", action="store_true")
args = parser.parse_args()
if args.enable_fulfillment and not args.runtime:
    parser.error("--enable-fulfillment requires --runtime")
paths = []
for folder, pattern in [("retail", "*.py"), ("web", "*"), ("infra", "*.tf")]:
    paths.extend(path for path in (root / folder).glob(pattern) if path.is_file())
paths.extend(root / name for name in [
    "Dockerfile", "Dockerfile.storefront", ".dockerignore", "requirements.txt", "function_app.py", "host.json",
    "infra/.terraform.lock.hcl", "scripts/requirements-functions.lock.txt",
    "scripts/orders.k8s.yaml.template", "scripts/setup-private-runner.sh",
    "scripts/review-private-plan.py", "scripts/scan-private-runner.sh",
    "scripts/apply-private-runner.sh",
    "scripts/plan-private-runner.sh", "scripts/private_plan_boundaries.py",
    "scripts/review-private-runtime-plan.py", "scripts/apply-private-runtime.sh",
    "scripts/generate-private-dataset.sh", "data/retail-v1-manifest.json",
    "scripts/pilot-private-dataset.sh", "scripts/load-private-dataset.sh",
    "scripts/publish-private-functions.sh", "scripts/verify-private-functions.py",
    "scripts/reconcile-private-functions-storage.py",
    "scripts/verify-private-functions-host.sh",
    "scripts/probe-private-orders.sh",
    "scripts/probe-private-fulfillment.sh",
    "scripts/build-private-images.sh", "scripts/build-functions-runner.sh",
    "scripts/build-private-storefront.py",
    "scripts/scan-private-images.sh",
    "scripts/scan-private-storefront.sh",
    "scripts/review_private_artifacts.py",
    "scripts/bootstrap-private-databases.sh",
    "scripts/seed-private-catalog.sh",
])
configuration = root / ".local" / "release" / "private.infrastructure.tfvars.json"
settings = json.loads(configuration.read_text())
if args.runtime:
    public_tls = (configuration.parent / "runner-tls-public.txt").read_text()
    match = re.search(r"CA_CERT:([A-Za-z0-9+/=]+)", public_tls)
    if not match:
        raise ValueError("Verified runner public CA certificate is required before runtime planning")
    settings.update(
        image_digests={role: APPROVED_WEB_DIGEST if role == "web" else APPROVED_DIGEST
                       for role in ["orders", "web", "history", "profile", "payment"]},
        internal_ca_certificate=base64.b64decode(match[1]).decode("ascii"),
        functions_package_sha256="e4d6a115401430d4a14001e740831a08db3d6cfccdd23d6c709bafdaf99fe7c8",
        provision_application_containers=True, configure_secret_bindings=True,
        enable_application_runtime=True, enable_fulfillment=args.enable_fulfillment,
    )
buffer = io.BytesIO()
with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
    for path in sorted(set(paths)):
        name = path.relative_to(root).as_posix()
        if path.suffix == ".sh":
            content = path.read_bytes().replace(b"\r\n", b"\n")
            if b"\r" in content:
                raise ValueError(f"Unsupported shell line ending: {name}")
            info = archive.gettarinfo(str(path), arcname=name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
        else:
            archive.add(path, arcname=name, recursive=False)
    config_bytes = json.dumps(settings, indent=2).encode("utf-8")
    info = tarfile.TarInfo("infra/private.auto.tfvars.json")
    info.mode = 0o600
    info.size = len(config_bytes)
    archive.addfile(info, io.BytesIO(config_bytes))
content = buffer.getvalue()
payload = base64.b64encode(content).decode()
checksum = hashlib.sha256(content).hexdigest()
script = f"""#!/usr/bin/env bash
set -euo pipefail
umask 077
mkdir -p /opt/retail
printf '%s' '{payload}' | base64 -d > /opt/retail/source.tar.gz
echo '{checksum}  /opt/retail/source.tar.gz' | sha256sum -c -
tar -xzf /opt/retail/source.tar.gz -C /opt/retail
echo 'Source uploaded and content hash verified; no apply performed.'
"""
output = root / ".local" / "release" / "transfer-private-runner.sh"
output.write_text(script, encoding="ascii", newline="\n")
print(f"Runner source bundle: {len(content)} bytes; SHA256 {checksum}")

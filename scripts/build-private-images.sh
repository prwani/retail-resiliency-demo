#!/usr/bin/env bash
set -euo pipefail
umask 077
if ! command -v docker >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq docker.io > /opt/retail/docker-install.log 2>&1
fi
systemctl start docker
cd /opt/retail
mkdir -p image-context/retail image-context/web
cp Dockerfile requirements.txt .dockerignore image-context/
cp retail/*.py image-context/retail/
cp web/* image-context/web/
python3 - <<'PY'
import json
import os
import subprocess
import tempfile

subscription = os.environ["HUB_SUBSCRIPTION_ID"]
registry = "nsretailb8fa09acr"
server = registry + ".azurecr.io"
tag = "lab20261127"
roles = ["orders", "profile", "payment", "web", "history"]
image = f"{server}/retail-orders:{tag}"
with tempfile.TemporaryDirectory(prefix="docker-auth-", dir="/opt/retail") as directory:
    environment = dict(os.environ, DOCKER_CONFIG=directory)
    login = json.loads(subprocess.check_output([
        "az", "acr", "login", "--subscription", subscription,
        "--name", registry, "--expose-token", "-o", "json",
    ]))
    subprocess.run([
        "docker", "login", server, "--username",
        "00000000-0000-0000-0000-000000000000", "--password-stdin",
    ], input=login["accessToken"].encode(), env=environment, check=True)
    with open("/opt/retail/image-build.log", "w") as log:
        subprocess.run([
            "docker", "build", "--pull", "--file", "image-context/Dockerfile",
            "--tag", image, "image-context",
        ], stdout=log, stderr=subprocess.STDOUT, env=environment, check=True)
    subprocess.run([
        "docker", "run", "--rm", "--entrypoint", "python", image, "-c",
        "import ctypes, glob, os, pyodbc, ssl; import retail.cloud; "
        "ctypes.CDLL(glob.glob('/opt/microsoft/msodbcsql18/lib64/*.so*')[0]); "
        "assert os.getuid() == 10001; "
        "assert os.access('/app/retail/__init__.py', os.R_OK); "
        "assert not os.access('/app/retail/__init__.py', os.W_OK); "
        "from psycopg import pq; assert pq.version() >= 170000; "
        "assert 'ODBC Driver 18 for SQL Server' in pyodbc.drivers(); "
        "assert ssl.create_default_context().cert_store_stats()['x509_ca'] > 0",
    ], env=environment, check=True)
    digests = {}
    for role in roles:
        reference = f"{server}/retail-{role}:{tag}"
        if reference != image:
            subprocess.run(["docker", "tag", image, reference], env=environment, check=True)
        with open(f"/opt/retail/image-push-{role}.log", "w") as log:
            subprocess.run(["docker", "push", reference], env=environment,
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        digest = subprocess.check_output([
            "az", "acr", "repository", "show", "--subscription", subscription,
            "--name", registry, "--image", f"retail-{role}:{tag}",
            "--query", "digest", "-o", "tsv",
        ]).decode().strip()
        if not digest.startswith("sha256:") or len(digest) != 71:
            raise RuntimeError(f"Invalid published digest for {role}")
        digests[role] = digest
with open("/opt/retail/image-digests.json", "w") as output:
    json.dump(digests, output, indent=2)
print(json.dumps(digests, indent=2))
print("PRIVATE_IMAGES_PUBLISHED; vulnerability review and runtime activation remain gated")
PY

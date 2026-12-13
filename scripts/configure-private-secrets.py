"""Create lab credentials directly in private Vault using an encrypted runner envelope."""
import base64
import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

SUBSCRIPTION = os.environ["HUB_SUBSCRIPTION_ID"]
VAULT_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/nsretailb8fa09-private-rg/"
    "providers/Microsoft.KeyVault/vaults/nsretailb8fa09-vault"
)
CLIENT = os.environ["RETAIL_RUNNER_CLIENT_ID"]
RUNNER = os.environ["RETAIL_RUNNER_PRINCIPAL_ID"]


def az(*arguments):
    if arguments[0] != "ad" and "--subscription" not in arguments:
        arguments = (*arguments, "--subscription", SUBSCRIPTION)
    result = subprocess.run([shutil.which("az"), *arguments], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"Azure operation failed ({arguments[0]}): {result.stderr[:1000]}")
    return result.stdout.strip()


def remote(script):
    script = "#!/usr/bin/env bash\n" + script
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".sh", encoding="utf-8", newline="\n", delete=False,
    ) as stream:
        stream.write(script)
        path = Path(stream.name)
    try:
        result = json.loads(az(
            "vm", "run-command", "invoke", "--subscription", SUBSCRIPTION,
            "-g", "nsretailb8fa09-runner-rg", "-n", "retail-runner",
            "--command-id", "RunShellScript", "--scripts", "@" + str(path), "-o", "json",
        ))
    finally:
        path.unlink()
    return "\n".join(item["message"] for item in result["value"])


def main():
    role = json.loads(az(
        "role", "assignment", "create", "--subscription", SUBSCRIPTION,
        "--assignee-object-id", RUNNER, "--assignee-principal-type", "ServicePrincipal",
        "--role", "Key Vault Secrets Officer", "--scope", VAULT_ID, "-o", "json",
    ))["id"]
    display = "retail-private-lab-" + str(uuid.uuid4())
    credential_created = False
    try:
        setup = remote(r"""set -euo pipefail
umask 077
mkdir -p /opt/retail/secret-bootstrap
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 \
  -out /opt/retail/secret-bootstrap/envelope.pem 2>/dev/null
printf 'PUBLIC_KEY:'
openssl pkey -in /opt/retail/secret-bootstrap/envelope.pem -pubout 2>/dev/null | base64 -w0
printf '\n'
""")
        match = re.search(r"PUBLIC_KEY:([A-Za-z0-9+/=]+)", setup)
        if not match:
            raise RuntimeError("Runner public envelope key was not returned: " + setup[-1000:])
        public = serialization.load_pem_public_key(base64.b64decode(match[1]))
        expires = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30)).isoformat()
        credential = json.loads(az(
            "ad", "app", "credential", "reset", "--id", CLIENT, "--append",
            "--display-name", display, "--end-date", expires, "-o", "json",
        ))
        credential_created = True
        envelope = base64.b64encode(public.encrypt(
            credential.pop("password").encode(),
            padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
        )).decode()
        stored = remote(f"""set -euo pipefail
trap 'rm -f /opt/retail/secret-bootstrap/envelope.pem' EXIT
for attempt in $(seq 1 12); do
  if az keyvault secret list --subscription {SUBSCRIPTION} --vault-name nsretailb8fa09-vault \\
      --query '[].name' -o none >/dev/null 2>&1; then break; fi
  if [[ "$attempt" == 12 ]]; then echo 'Vault RBAC did not propagate' >&2; exit 1; fi
  sleep 10
done
printf '%s' '{envelope}' | base64 -d | \\
  openssl pkeyutl -decrypt -inkey /opt/retail/secret-bootstrap/envelope.pem \\
    -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 | \\
  az keyvault secret set --subscription {SUBSCRIPTION} --vault-name nsretailb8fa09-vault \\
    --name retail-bff-oidc-client-secret --file /dev/stdin --encoding utf-8 --query id -o none
python3 -c 'import secrets; print(secrets.token_urlsafe(48), end="")' | \\
  az keyvault secret set --subscription {SUBSCRIPTION} --vault-name nsretailb8fa09-vault \\
    --name mock-merchant-signing-key --file /dev/stdin --encoding utf-8 --query id -o none
echo PRIVATE_LAB_SECRETS_STORED
""")
        if "PRIVATE_LAB_SECRETS_STORED" not in stored:
            raise RuntimeError("Private Vault secret writes did not complete; no success marker")
        az("ad", "app", "update", "--id", CLIENT, "--enable-id-token-issuance", "true",
           "--web-redirect-uris",
           "https://nsretailb8fa09-edge-evh8drb4f7ard9c5.b02.azurefd.net/.auth/login/aad/callback",
           "https://nsretailb8fa09-web.azurewebsites.net/.auth/login/aad/callback")
        print("PRIVATE_OIDC_AND_MERCHANT_SECRETS_READY; 30-day credential; no plaintext persisted or printed")
    except Exception:
        if credential_created:
            credentials = json.loads(az("ad", "app", "credential", "list", "--id", CLIENT, "-o", "json"))
            for item in credentials:
                if item["displayName"] == display:
                    az("ad", "app", "credential", "delete", "--id", CLIENT, "--key-id", item["keyId"])
        raise
    finally:
        try:
            remote("rm -f /opt/retail/secret-bootstrap/envelope.pem")
        finally:
            az("role", "assignment", "delete", "--subscription", SUBSCRIPTION, "--ids", role)


if __name__ == "__main__":
    main()

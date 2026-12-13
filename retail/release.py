"""Build a deterministic Linux/Python-3.12 Functions ZIP without cloud access."""
import argparse
import hashlib
import json
import os
import re
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parent.parent


def render_orders(outputs, output):
    def value(name):
        return outputs[name]["value"]

    if value("intended_subscription_id") != os.environ["HUB_SUBSCRIPTION_ID"]:
        raise ValueError("Only the selected deployment subscription is in scope.")
    ingress = value("orders_ingress")
    image = value("image_contract")["orders"]
    client = value("identity_contract")["orders"]["client_id"]
    uuid.UUID(client)
    if not re.fullmatch(r"[a-z0-9]+\.azurecr\.io/retail-orders@sha256:[a-f0-9]{64}", image):
        raise ValueError("Orders requires its reviewed immutable ACR image digest.")
    if (not re.fullmatch(r"[a-z0-9]+([.-][a-z0-9]+)+", ingress["hostname"])
            or ingress["subnet_name"] != "ingress" or ingress["private_ip"] != "10.40.11.10"):
        raise ValueError("Internal ingress must match the dedicated Terraform subnet/IP/DNS contract.")
    document = (ROOT / "scripts" / "orders.k8s.yaml.template").read_text(encoding="utf-8")
    for token, replacement in {
        "REPLACE_ORDERS_IDENTITY_CLIENT_ID": client, "REPLACE_ORDERS_IMAGE": image,
        "REPLACE_ORDERS_PRIVATE_HOSTNAME": ingress["hostname"],
        "REPLACE_ORDERS_INGRESS_SUBNET": ingress["subnet_name"],
        "REPLACE_ORDERS_PRIVATE_IP": ingress["private_ip"],
    }.items():
        document = document.replace(token, json.dumps(replacement))
    if "REPLACE_" in document:
        raise ValueError("Unresolved Kubernetes placeholders remain.")
    environment = value("runtime_configuration")["orders"]
    if environment.get("RETAIL_ALLOWED_HOSTS") != ingress["hostname"] or environment.get("RETAIL_ENV") != "azure":
        raise ValueError("Orders runtime configuration must match the Azure/private DNS contract.")
    config = {"apiVersion": "v1", "kind": "ConfigMap",
              "metadata": {"name": "orders-azure", "namespace": "retail"}, "data": environment}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document + "\n---\n" + json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return {"manifest": str(output), "sha256": digest(output), "applied": False,
            "tls_secret_required": "orders-ingress-tls"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def package_functions(wheels, output, lock=None, root=ROOT):
    lock = lock or root / "scripts" / "requirements-functions.lock.txt"
    expected = {}
    for line in lock.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(r"([\w.-]+)==([\w.+-]+) --hash=sha256:([a-f0-9]{64})", line)
        if not match:
            raise ValueError(f"Unpinned or invalid release requirement: {line}")
        name, version, checksum = match.groups()
        expected[(re.sub(r"[-_.]+", "-", name).lower(), version)] = checksum
    if not expected:
        raise ValueError("The reviewed Functions lock must not be empty.")
    inputs = []
    seen = set()
    for wheel in sorted(wheels.glob("*.whl")):
        parts = wheel.stem.split("-")
        if len(parts) != 5:
            raise ValueError(f"Unsupported wheel filename: {wheel.name}")
        name, version, python, abi, platform = parts
        key = (re.sub(r"[-_.]+", "-", name).lower(), version)
        if key in seen or key not in expected or digest(wheel) != expected[key]:
            raise ValueError(f"Unreviewed, duplicate or corrupted wheel: {wheel.name}")
        if platform != "any" and not (
                "manylinux" in platform and "x86_64" in platform
                and (python == "cp312" or abi == "abi3")):
            raise ValueError(f"Wheel is not Linux x86_64 / Python 3.12 compatible: {wheel.name}")
        seen.add(key)
        inputs.append(wheel)
    if seen != set(expected):
        raise ValueError(f"Missing reviewed Linux wheels: {sorted(set(expected) - seen)}")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="functions-build-", dir=output.parent) as directory:
        package = Path(directory) / "functions.zip"
        names = set()
        with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            def write(name, content):
                if name in names:
                    raise ValueError(f"Colliding package entry: {name}")
                names.add(name)
                info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, content)

            for name in ["function_app.py", "host.json"]:
                write(name, (root / name).read_bytes())
            write("requirements.txt", lock.read_bytes())
            for source in sorted((root / "retail").glob("*.py")):
                write(f"retail/{source.name}", source.read_bytes())
            for wheel in inputs:
                with zipfile.ZipFile(wheel) as dependency:
                    for member in sorted(dependency.infolist(), key=lambda value: value.filename):
                        if member.is_dir():
                            continue
                        path = PurePosixPath(member.filename)
                        if path.is_absolute() or ".." in path.parts or "\\" in member.filename:
                            raise ValueError(f"Unsafe wheel member: {member.filename}")
                        if path.parts[0].endswith(".data"):
                            if len(path.parts) < 3 or path.parts[1] not in {"purelib", "platlib"}:
                                continue
                            path = PurePosixPath(*path.parts[2:])
                        write(f".python_packages/lib/site-packages/{path}", dependency.read(member))
        with zipfile.ZipFile(package) as archive:
            if invalid := archive.testzip():
                raise ValueError(f"Invalid ZIP entry: {invalid}")
        checksum = digest(package)
        package.replace(output)
    return {"package": str(output), "sha256": checksum, "bytes": output.stat().st_size,
            "wheel_count": len(inputs), "target": "Linux x86_64 / CPython 3.12",
            "deployed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    package = commands.add_parser("package-functions")
    package.add_argument("--wheels", type=Path, required=True)
    package.add_argument("--output", type=Path, default=ROOT / ".local" / "release" / "retail-functions.zip")
    orders = commands.add_parser("render-orders")
    orders.add_argument("--terraform-outputs", type=Path, required=True)
    orders.add_argument("--output", type=Path, default=ROOT / ".local" / "release" / "orders.yaml")
    args = parser.parse_args()
    result = (package_functions(args.wheels, args.output) if args.command == "package-functions"
              else render_orders(json.loads(args.terraform_outputs.read_text(encoding="utf-8")), args.output))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

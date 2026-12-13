"""Explicit admin bootstrap for the private historical-order database."""
import argparse
import json
import os
import re
import urllib.request
from uuid import UUID

from sqlalchemy import text

from retail.cloud import credential, relational_engine
from retail.database import dataset_loads, history, metadata


def bootstrap(engine, name, client_id, principal_id):
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,32}", name):
        raise ValueError("Invalid history principal name")
    client_id = str(UUID(client_id))
    principal_id = str(UUID(principal_id))
    metadata.create_all(engine, tables=[history, dataset_loads])
    with engine.begin() as connection:
        existing = connection.execute(text(
            "SELECT CONCAT(plugin, ':', authentication_string) FROM mysql.user WHERE User=:name"
        ), {"name": name}).scalar()
        # CREATE AADUSER accepts a client ID; MySQL resolves and stores its object ID.
        if existing is not None and (not existing.startswith("aad_auth:") or principal_id not in existing.lower()):
            raise ValueError("Existing MySQL Entra principal object-ID binding differs or cannot be verified")
        if existing is None:
            connection.exec_driver_sql(f"CREATE AADUSER '{name}' IDENTIFIED BY '{client_id}'")
        # Raw PyMySQL statements must escape the literal wildcard-host percent.
        connection.exec_driver_sql(f"GRANT SELECT ON `history`.`history` TO '{name}'@'%%'")
        grants = [row[0] for row in connection.exec_driver_sql(f"SHOW GRANTS FOR '{name}'@'%%'")]
        for grant in grants:
            if not (grant.startswith("GRANT USAGE ON *.* TO ") or
                    grant.startswith("GRANT SELECT ON `history`.`history` TO ")):
                raise ValueError("History runtime principal has unexpected database privileges")
        if not connection.execute(text(
                "SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema='history' "
                "AND table_name='history' AND index_name='ix_history_customer_created'")).scalar():
            connection.exec_driver_sql(
                "CREATE INDEX ix_history_customer_created ON history(session_id,created)")
    return {"principal": name, "client_id": client_id, "grants": grants}


def identity_scope(resource_id, subscription):
    prefix = f"/subscriptions/{UUID(subscription)}/resourceGroups/"
    if not resource_id.lower().startswith(prefix.lower()) or not re.fullmatch(
        r"/subscriptions/[^/]+/resourceGroups/[a-zA-Z0-9._()-]{1,90}/providers/Microsoft\.ManagedIdentity/userAssignedIdentities/[a-zA-Z0-9-]{1,32}",
        resource_id, re.IGNORECASE
    ):
        raise ValueError("History identity is outside the explicit managed-identity scope")


def identity_binding(identity, resource_id, subscription, tenant):
    identity_scope(resource_id, subscription)
    if identity["id"].lower() != resource_id.lower() or (
        identity["name"] != resource_id.rsplit("/", 1)[1]
        or identity["type"].lower() != "microsoft.managedidentity/userassignedidentities"
        or str(UUID(identity["properties"]["tenantId"])) != str(UUID(tenant))
    ):
        raise ValueError("Live History identity does not match the approved resource/tenant")
    return identity["name"], str(UUID(identity["properties"]["clientId"])), str(UUID(identity["properties"]["principalId"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-synthetic-schema", action="store_true", required=True)
    parser.add_argument("--history-identity-id", required=True)
    parser.add_argument("--subscription-id", required=True)
    parser.add_argument("--tenant-id", required=True)
    args = parser.parse_args()
    if os.environ.get("RETAIL_ENV") != "azure" or os.environ.get("MYSQL_DATABASE") != "history":
        parser.error("Use explicitly scoped Azure history database inputs.")
    identity_scope(args.history_identity_id, args.subscription_id)
    identity = credential()
    request = urllib.request.Request(
        "https://management.azure.com" + args.history_identity_id + "?api-version=2023-01-31",
        headers={"Authorization": "Bearer " + identity.get_token("https://management.azure.com/.default").token})
    with urllib.request.urlopen(request, timeout=30) as response:
        binding = identity_binding(json.load(response), args.history_identity_id,
                                   args.subscription_id, args.tenant_id)
    result = bootstrap(relational_engine("history", identity), *binding)
    print("PRIVATE_MYSQL_HISTORY_BOOTSTRAP_READY", json.dumps(result))


if __name__ == "__main__":
    main()

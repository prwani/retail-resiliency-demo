#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "--confirm-synthetic-schema" ]] || {
  echo "Explicit --confirm-synthetic-schema is required." >&2
  exit 2
}
python3 - <<'PY'
import json
import re
import subprocess
from pathlib import Path
from uuid import UUID

root = Path("/opt/retail")
outputs = json.loads((root / "outputs.json").read_text())
subscription = os.environ["HUB_SUBSCRIPTION_ID"]
group = "nsretailb8fa09-private-rg"
if (outputs["intended_subscription_id"]["value"] != subscription
        or outputs["resource_group_name"]["value"] != group):
    raise SystemExit("Database bootstrap is limited to the approved private lab.")
identities = outputs["identity_contract"]["value"]
for role in ("orders", "payment", "profile"):
    value = identities[role]
    UUID(value["principal_id"])
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,63}", value["name"]):
        raise SystemExit("Invalid principal name")
    prefix = f"/subscriptions/{subscription}/resourceGroups/{group}/providers/Microsoft.ManagedIdentity/"
    if not value["resource_id"].startswith(prefix):
        raise SystemExit("Identity is outside the approved lab")
configuration = outputs["runtime_configuration"]["value"]
environment = {key: configuration["orders"][key] for key in ("SQL_SERVER", "SQL_DATABASE")}
environment.update({key: configuration["profile"][key] for key in
                    ("POSTGRES_HOST", "POSTGRES_DATABASE")})
environment.update(POSTGRES_USER="nsretailb8fa09-lab-admins",
                   RETAIL_ENV="azure", RETAIL_DB_IDENTITIES=json.dumps(identities))
command = ["docker", "run", "--rm", "--network", "host", "--entrypoint", "python"]
for key, value in environment.items():
    command.extend(["--env", f"{key}={value}"])
command.extend(["nsretailb8fa09acr.azurecr.io/retail-orders:lab20261127", "-c", r'''
import json
import os
from uuid import UUID
from azure.identity import ManagedIdentityCredential
from sqlalchemy import text
from retail.cloud import relational_engine, sql_engine
from retail.database import Store, metadata, profiles, users, dataset_loads

identities = json.loads(os.environ["RETAIL_DB_IDENTITIES"])
identity = ManagedIdentityCredential()
sql = sql_engine(identity)
Store(engine=sql).ping()
grants = {
    "orders": {
        "products": "SELECT, UPDATE",
        "orders": "SELECT, INSERT, UPDATE",
        "outbox": "SELECT, INSERT, UPDATE",
        "receipts": "SELECT, INSERT",
        "notifications": "SELECT, INSERT",
        "payment_intents": "SELECT, INSERT",
        "support_conversations": "SELECT, INSERT, DELETE",
    },
    "payment": {"payments": "SELECT, INSERT"},
}
sql_names = {}
with sql.begin() as connection:
    for role, tables in grants.items():
        principal = identities[role]
        legacy_name = principal["name"]
        sid = UUID(principal["client_id"]).bytes_le
        legacy_sid = connection.execute(text(
            "SELECT sid FROM sys.database_principals WHERE name=:name"
        ), {"name": legacy_name}).scalar()
        if legacy_sid is not None and bytes(legacy_sid) not in {
                sid, UUID(principal["principal_id"]).bytes_le}:
            raise RuntimeError(f"Unrecognized legacy SQL principal SID: {legacy_name}")
        # SQL service-principal SIDs are client IDs, unlike PostgreSQL's object-ID binding.
        name = legacy_name if legacy_sid is not None and bytes(legacy_sid) == sid else legacy_name + "-client"
        sql_names[role] = name
        existing = connection.execute(text(
            "SELECT sid FROM sys.database_principals WHERE name=:name"
        ), {"name": name}).scalar()
        if existing is None:
            connection.exec_driver_sql(
                f"CREATE USER [{name}] WITH SID=0x{sid.hex()}, TYPE=E")
        elif bytes(existing) != sid:
            raise RuntimeError(f"Existing SQL principal SID differs: {name}")
        connection.exec_driver_sql(f"GRANT CONNECT TO [{name}]")
        for table, operations in tables.items():
            connection.exec_driver_sql(
                f"GRANT {operations} ON OBJECT::dbo.[{table}] TO [{name}]")
            if legacy_sid is not None and name != legacy_name:
                connection.exec_driver_sql(
                    f"REVOKE {operations} ON OBJECT::dbo.[{table}] FROM [{legacy_name}]")
        if legacy_sid is not None and name != legacy_name:
            connection.exec_driver_sql(f"REVOKE CONNECT FROM [{legacy_name}]")
        print(role, "SQL_OBJECT_SCOPED_GRANTS_READY")
    connection.exec_driver_sql(
        "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.outbox') "
        "AND name='ix_outbox_pending_created') "
        "CREATE INDEX ix_outbox_pending_created ON dbo.outbox(created,id) "
        "INCLUDE (published,lease_until,order_id,token,attempts) WHERE published IS NULL")
    print("SQL_PENDING_OUTBOX_INDEX_READY")

pg = relational_engine("profile", identity)
principal = identities["profile"]
name, object_id = principal["name"], principal["principal_id"]
original_database = os.environ["POSTGRES_DATABASE"]
os.environ["POSTGRES_DATABASE"] = "postgres"
directory = relational_engine("profile", identity)
with directory.begin() as connection:
    existing = connection.execute(text(
        "SELECT label FROM pg_shseclabel s JOIN pg_roles r ON s.objoid=r.oid "
        "WHERE r.rolname=:name AND s.provider='pgaadauth'"
    ), {"name": name}).scalar()
    if existing is None:
        connection.execute(text(
            "SELECT * FROM pgaadauth_create_principal_with_oid("
            ":name, :object_id, 'service', false, false)"
        ), {"name": name, "object_id": object_id})
    elif f"oid={object_id}" not in existing:
        raise RuntimeError("Existing PostgreSQL principal OID differs")
os.environ["POSTGRES_DATABASE"] = original_database
metadata.create_all(pg, tables=[profiles, users, dataset_loads])
with pg.begin() as connection:
    database = connection.dialect.identifier_preparer.quote(original_database)
    connection.exec_driver_sql("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    connection.exec_driver_sql(f'GRANT CONNECT ON DATABASE {database} TO "{name}"')
    connection.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO "{name}"')
    connection.exec_driver_sql(
        f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.profiles, public.users TO "{name}"')
    if connection.execute(text(
        "SELECT has_schema_privilege(:name, 'public', 'CREATE')"
    ), {"name": name}).scalar():
        raise RuntimeError("Profile identity must not have schema CREATE permission")
print("profile POSTGRES_TABLE_SCOPED_GRANTS_READY")
with sql.connect() as connection:
    for role in grants:
        name = sql_names[role]
        connection.exec_driver_sql(f"EXECUTE AS USER='{name}'")
        try:
            if connection.exec_driver_sql(
                    "SELECT HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'CREATE TABLE')").scalar():
                raise RuntimeError(f"Serving identity has SQL DDL permission: {role}")
        finally:
            connection.exec_driver_sql("REVERT")
    print("Cloud seed products:", connection.exec_driver_sql("SELECT COUNT(*) FROM dbo.products").scalar())
print("SERVING_DATABASE_DDL_DENIED")
print("PRIVATE_DATABASE_BOOTSTRAP_COMPLETE; no serving DDL or tenant Graph grants")
'''])
subprocess.run(command, check=True)
PY

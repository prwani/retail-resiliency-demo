"""Azure adapters. No local or success-shaped fallback is allowed in Azure mode."""
import json
import os
import ssl
import struct
import time
import urllib.parse

from sqlalchemy import create_engine, event

from retail.database import Store, metadata, profiles, users, history, dataset_loads
from retail.storage import Problem


def credential():
    from azure.identity import DefaultAzureCredential
    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


def sql_engine(identity, bulk=False):
    server, database = os.environ["SQL_SERVER"], os.environ["SQL_DATABASE"]
    odbc = (f"Driver={{ODBC Driver 18 for SQL Server}};Server=tcp:{server},1433;"
            f"Database={database};Encrypt=yes;TrustServerCertificate=no;Connection Timeout=15")
    engine = create_engine("mssql+pyodbc:///?odbc_connect=" + urllib.parse.quote_plus(odbc),
                           pool_pre_ping=True, pool_size=4, max_overflow=4, fast_executemany=bulk)
    @event.listens_for(engine, "do_connect")
    def supply_token(dialect, conn_record, cargs, cparams):
        token = identity.get_token("https://database.windows.net/.default").token.encode("utf-16-le")
        cparams["attrs_before"] = {1256: struct.pack(f"<I{len(token)}s", len(token), token)}
    return engine


def relational_engine(role, identity):
    if role in {"orders", "payment"}:
        return sql_engine(identity)
    if role == "profile":
        from sqlalchemy.engine import URL
        root_certificate = os.environ.get("POSTGRES_SSL_ROOT_CERT")
        if root_certificate is None:
            root_certificate = ssl.get_default_verify_paths().cafile
            if root_certificate is None:
                raise RuntimeError("PostgreSQL requires an available system CA bundle or POSTGRES_SSL_ROOT_CERT.")
        url = URL.create("postgresql+psycopg", username=os.environ["POSTGRES_USER"],
                         host=os.environ["POSTGRES_HOST"], database=os.environ["POSTGRES_DATABASE"],
                         query={"sslmode": "verify-full",
                                "sslrootcert": root_certificate})
        engine = create_engine(url, pool_pre_ping=True)
        @event.listens_for(engine, "do_connect")
        def pg_token(dialect, conn_record, cargs, cparams):
            cparams["password"] = identity.get_token("https://ossrdbms-aad.database.windows.net/.default").token
        return engine
    if role == "history":
        from sqlalchemy.engine import URL
        url = URL.create("mysql+pymysql", username=os.environ["MYSQL_USER"],
                         host=os.environ["MYSQL_HOST"], database=os.environ["MYSQL_DATABASE"])
        engine = create_engine(url, connect_args={"ssl": ssl.create_default_context()}, pool_pre_ping=True)
        @event.listens_for(engine, "do_connect")
        def mysql_token(dialect, conn_record, cargs, cparams):
            cparams["password"] = identity.get_token("https://ossrdbms-aad.database.windows.net/.default").token
        return engine
    return None


class AzureCart:
    def __init__(self, identity):
        import redis
        from redis.credentials import CredentialProvider
        class EntraCredentials(CredentialProvider):
            def get_credentials(self):
                return (os.environ["AZURE_CLIENT_OBJECT_ID"],
                        identity.get_token("https://redis.azure.com/.default").token)
        self.client = redis.Redis(host=os.environ["REDIS_HOST"], port=10000, ssl=True,
                                  credential_provider=EntraCredentials(),
                                  socket_connect_timeout=3, socket_timeout=3,
                                  health_check_interval=15, decode_responses=True)

    def cache_get(self, key):
        value = self.client.get("retail:" + key)
        return json.loads(value) if value else []

    def cache_put(self, key, value, ttl=1800):
        self.client.set("retail:" + key, json.dumps(value), ex=ttl)

    def ping(self):
        self.client.ping()


class CosmosCatalog:
    def __init__(self, identity):
        from azure.cosmos import CosmosClient
        self.client = CosmosClient(os.environ["COSMOS_ENDPOINT"], identity)
        self.container = self.client.get_database_client(os.environ["COSMOS_DATABASE"]).get_container_client("products")

    def descriptions(self, ids=None):
        query = "SELECT " + ("" if ids else "TOP 1 ") + "c.id,c.name,c.description,c.category,c.art FROM c"
        parameters = []
        if ids:
            query += " WHERE ARRAY_CONTAINS(@ids,c.id)"
            parameters = [{"name": "@ids", "value": ids}]
        return {row["id"]: row for row in self.container.query_items(
            query, parameters=parameters, enable_cross_partition_query=True)}


class AzureServices:
    def __init__(self, role):
        self.identity = credential()
        engine = relational_engine(role, self.identity)
        self.store = Store(engine=engine, initialize=False) if engine else None
        self.carts = AzureCart(self.identity) if role == "web" else None
        self.catalog = CosmosCatalog(self.identity) if role == "orders" else None
        self.vault = None
        if role == "payment":
            from azure.keyvault.secrets import SecretClient
            self.vault = SecretClient(os.environ["KEY_VAULT_URI"], self.identity)

    def merchant_key(self):
        return self.vault.get_secret("mock-merchant-signing-key").value


def initialize():
    """Explicit, operator-invoked schema initialization, never called during web startup."""
    import argparse
    from sqlalchemy import insert, select
    parser = argparse.ArgumentParser(description=initialize.__doc__)
    parser.add_argument("--role", required=True, choices=["orders", "profile", "history", "catalog"])
    parser.add_argument("--confirm-synthetic-schema", action="store_true", required=True)
    args = parser.parse_args()
    if os.environ.get("RETAIL_ENV") != "azure":
        parser.error("Use RETAIL_ENV=azure and an explicitly scoped identity.")
    identity = credential()
    if args.role == "catalog":
        catalog = CosmosCatalog(identity)
        from retail.storage import PRODUCTS
        for row in PRODUCTS:
            catalog.container.upsert_item(dict(zip(
                ["id", "name", "description", "category", "price_cents", "stock", "art"], row)))
    elif args.role == "orders":
        Store(engine=sql_engine(identity)).ping()
    else:
        engine = relational_engine(args.role, identity)
        metadata.create_all(engine, tables=[profiles, users, dataset_loads] if args.role == "profile" else [history, dataset_loads])
    print(f"Synthetic {args.role} schema initialized. No customer data migrated or archived.")


if __name__ == "__main__":
    initialize()

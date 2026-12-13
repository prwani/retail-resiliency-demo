"""Shared fail-closed boundaries for reviewed private lab saved plans."""

import os


def private_boundaries(plan, *, history_activation=False):
    resources = {
        item["address"]: item["values"]
        for item in plan["planned_values"]["root_module"]["resources"]
        if item["mode"] == "managed"
    }

    def require(address, field, expected):
        actual = resources[address].get(field)
        if actual != expected:
            raise ValueError(f"Boundary failed: {address}.{field}: {actual!r}")

    for change in plan["resource_changes"]:
        if "delete" in change["change"]["actions"]:
            raise ValueError(f"Unapproved deletion: {change['address']}")
        actions = change["change"]["actions"]
        if history_activation and actions not in (["no-op"], ["read"]) and (
            change["address"] != "azurerm_linux_web_app.history[0]" or actions != ["update"]
        ):
            raise ValueError(f"History activation cannot mutate another resource: {change['address']}")
    for name, value in {
        "subscription_id": os.environ["HUB_SUBSCRIPTION_ID"],
        "location": "swedencentral", "network_mode": "private",
    }.items():
        if plan["variables"][name]["value"] != value:
            raise ValueError(f"Unapproved target: {name}")
    for address in [
        "azurerm_mssql_server.orders", "azurerm_cosmosdb_account.catalog",
        "azurerm_key_vault.retail", "azurerm_container_registry.retail",
        "azurerm_servicebus_namespace.retail", "azurerm_storage_account.functions",
        "azurerm_postgresql_flexible_server.profiles",
        "azurerm_function_app_flex_consumption.fulfillment",
    ]:
        if history_activation and address not in resources:
            continue
        require(address, "public_network_access_enabled", False)
    for address, field, expected in [
        ("azurerm_cosmosdb_account.catalog", "local_authentication_enabled", False),
        ("azurerm_servicebus_namespace.retail", "local_auth_enabled", False),
        ("azurerm_storage_account.functions", "shared_access_key_enabled", False),
        ("azurerm_storage_account.functions", "local_user_enabled", False),
        ("azurerm_container_registry.retail", "admin_enabled", False),
        ("azurerm_container_registry.retail", "anonymous_pull_enabled", False),
        ("azurerm_kubernetes_cluster.retail", "private_cluster_enabled", True),
        ("azurerm_kubernetes_cluster.retail", "local_account_disabled", True),
        ("azurerm_managed_redis.cart", "public_network_access", "Disabled"),
        ("azurerm_container_app_environment.retail", "public_network_access", "Disabled"),
    ]:
        if history_activation and address not in resources:
            continue
        require(address, field, expected)
    if not history_activation or "azurerm_mssql_server.orders" in resources:
        sql = resources["azurerm_mssql_server.orders"]["azuread_administrator"][0]
        if sql["azuread_authentication_only"] is not True:
            raise ValueError("SQL must use Entra-only authentication")
    if not history_activation or "azurerm_postgresql_flexible_server.profiles" in resources:
        pg = resources["azurerm_postgresql_flexible_server.profiles"]["authentication"][0]
        if not pg["active_directory_auth_enabled"] or pg["password_auth_enabled"]:
            raise ValueError("PostgreSQL must use Entra-only authentication")
    for address in ["azurerm_linux_web_app.retail[0]", "azurerm_linux_web_app.history[0]"]:
        if address not in resources:
            continue
        for field, expected in {
            "public_network_access_enabled": False, "https_only": True,
            "ftp_publish_basic_authentication_enabled": False,
            "webdeploy_publish_basic_authentication_enabled": False,
        }.items():
            require(address, field, expected)
        auth = resources[address]["auth_settings_v2"][0]
        if not all(auth.get(key) is True for key in
                   ["auth_enabled", "require_authentication", "require_https"]):
            raise ValueError(f"App authentication boundary failed: {address}")
    return resources, require

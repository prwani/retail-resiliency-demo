"""Fake, non-tenant IDs for tests; real subscription and tenant IDs never belong in the repo."""
import os

HUB_SUBSCRIPTION_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
WORKLOAD_SUBSCRIPTION_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
TENANT_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"

FUNCTIONS_IDENTITY_CLIENT_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff"

os.environ["FUNCTIONS_IDENTITY_CLIENT_ID"] = FUNCTIONS_IDENTITY_CLIENT_ID
os.environ["MYSQL_ADMIN_OBJECT_ID"] = "99999999-9999-4999-8999-999999999999"
os.environ["HUB_SUBSCRIPTION_ID"] = HUB_SUBSCRIPTION_ID
os.environ["WORKLOAD_SUBSCRIPTION_ID"] = WORKLOAD_SUBSCRIPTION_ID
os.environ["AZURE_TENANT_ID"] = TENANT_ID

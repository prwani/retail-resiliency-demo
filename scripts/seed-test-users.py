"""Seed synthetic test customers for app-native sign-in.

Passwords are generated here, stored only in Key Vault (never printed or written to disk) and
the profile database receives scrypt hashes. Idempotent: an existing Key Vault secret is reused
and an existing account is left untouched. Run from the in-VNet operator runner with
RETAIL_ENV=azure and KEY_VAULT_URI set; the operator identity needs Key Vault Secrets Officer
on the vault and the profile-database writer role.
"""
import argparse
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from retail import accounts  # noqa: E402
from retail.storage import Problem  # noqa: E402

ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789-_"


def generate_password():
    return "".join(secrets.choice(ALPHABET) for _ in range(24))


def seed(store, vault, count=5, domain="retail-test.example.com", prefix="retail-testuser", adopt=False):
    """vault needs get_secret(name) (raising when absent) and set_secret(name, value).

    adopt=True attaches the accounts to existing unclaimed profile keys instead of new keys, so the
    already-seeded profile, orders, history and support rows stay attached with no re-keying."""
    created = []
    existing = store.unclaimed_profiles(count) if adopt else []
    for number in range(1, count + 1):
        email = accounts.normalize_email(f"shopper{number}@{domain}")
        name = f"{prefix}-{number}-password"
        try:
            password = vault.get_secret(name).value
        except Exception:
            password = generate_password()
            vault.set_secret(name, password)
        accounts.check_password_policy(password, email)
        if store.user_by_email(email):
            continue
        profile = existing.pop(0) if existing else None
        if adopt and not profile:
            break
        try:
            store.create_user(email, (profile or {}).get("display_name") or f"Test Shopper {number}",
                              accounts.hash_password(password), profile["id"] if profile else None)
            created.append(email)
        except Problem as problem:
            if problem.code != "account_exists":
                raise
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--domain", default="retail-test.example.com")
    parser.add_argument("--adopt-existing", action="store_true",
                        help="attach accounts to existing unclaimed profile keys (keeps their orders/history)")
    parser.add_argument("--confirm-synthetic-data", action="store_true", required=True)
    args = parser.parse_args()
    if os.environ.get("RETAIL_ENV") != "azure":
        parser.error("Use RETAIL_ENV=azure and an explicitly scoped identity.")
    from azure.keyvault.secrets import SecretClient
    from retail.cloud import credential, relational_engine
    from retail.database import Store
    identity = credential()
    store = Store(engine=relational_engine("profile", identity), initialize=False)
    vault = SecretClient(os.environ["KEY_VAULT_URI"], identity)
    created = seed(store, vault, args.count, args.domain, adopt=args.adopt_existing)
    print(f"Seeded {len(created)} new test accounts; passwords are in Key Vault only.")


if __name__ == "__main__":
    main()

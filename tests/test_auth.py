import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from retail.auth import Entra
from retail.storage import Problem


class EntraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.env = patch.dict(os.environ, {"AZURE_TENANT_ID": "tenant", "RETAIL_API_AUDIENCE": "api",
            "RETAIL_TOKEN_ISSUER": "https://issuer.example/tenant/v2.0", "RETAIL_CUSTOMER_AUDIENCE": "customer",
            "RETAIL_CALLER_WEB_OIDS": "web-oid"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.verifier = Entra()
        self.verifier.keys = SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=self.key.public_key()))

    def token(self, **kw):
        value = {"iss": self.verifier.issuer, "sub": "subject", "exp": time.time() + 60,
                 "aud": "customer", "oid": "customer-oid", "nonce": "login-nonce", **kw}
        return "Bearer " + jwt.encode(value, self.key, algorithm="RS256")

    def test_customer_context_is_stable_and_not_model_supplied(self):
        customer, _ = self.verifier.customer(self.token())
        self.assertEqual(len(customer), 64)
        self.assertNotEqual(customer, "customer-oid")
        self.assertEqual(customer, self.verifier.customer(self.token())[0])

    def test_wrong_issuer_audience_expiry_and_app_tokens_rejected(self):
        for fields in [{"iss": "https://other.example"}, {"aud": "other"}, {"exp": time.time() - 60},
                       {"idtyp": "app"}, {"nonce": None}]:
            with self.assertRaises(Problem):
                self.verifier.customer(self.token(**fields))

    def test_external_id_customer_issuer_is_separate_from_workforce_issuer(self):
        ciam = "https://tenant.ciamlogin.com/tenant/v2.0"
        with patch.dict(os.environ, {"RETAIL_CUSTOMER_ISSUER": ciam + "/",
                                     "RETAIL_CUSTOMER_JWKS_URI": "https://tenant.ciamlogin.com/tenant/discovery/v2.0/keys"}):
            verifier = Entra()
        verifier.customer_keys = self.verifier.keys
        verifier.keys = self.verifier.keys
        self.assertEqual(len(verifier.customer(self.token(iss=ciam))[0]), 64)
        with self.assertRaises(Problem):
            verifier.customer(self.token())
        with self.assertRaises(Problem):
            verifier.service(self.token(aud="api", oid="web-oid", nonce=None, iss=ciam), {"web"})

    def test_customer_jwks_must_be_https(self):
        with patch.dict(os.environ, {"RETAIL_CUSTOMER_JWKS_URI": "http://x/keys"}):
            with self.assertRaises(ValueError):
                Entra()

    def test_only_allowlisted_application_identity_can_call_internal_service(self):
        self.verifier.service(self.token(aud="api", oid="web-oid", nonce=None, idtyp="app"), {"web"})
        for fields in [{"oid": "not-allowed"}, {"oid": "web-oid", "scp": "read.orders"}]:
            with self.assertRaises(Problem):
                self.verifier.service(self.token(aud="api", **fields), {"web"})


if __name__ == "__main__":
    unittest.main()

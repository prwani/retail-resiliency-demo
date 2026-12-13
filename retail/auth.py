"""Verify Entra signatures/issuer/audience; never trust model-supplied identity."""
import hashlib
import os

import jwt

from retail.storage import Problem


class Entra:
    def __init__(self):
        self.issuer = os.environ["RETAIL_TOKEN_ISSUER"].rstrip("/")
        self.audience = os.environ["RETAIL_API_AUDIENCE"]
        tenant = os.environ["AZURE_TENANT_ID"]
        self.keys = jwt.PyJWKClient(
            f"https://login.microsoftonline.com/{tenant}/discovery/v2.0/keys", cache_keys=True)
        # Customer tokens may come from a separate consumer IdP (Entra External ID);
        # unset keeps the workforce issuer/keys, and staff/service tokens never use these.
        self.customer_issuer = os.environ.get("RETAIL_CUSTOMER_ISSUER", "").rstrip("/") or self.issuer
        jwks_uri = os.environ.get("RETAIL_CUSTOMER_JWKS_URI", "")
        if jwks_uri and not jwks_uri.startswith("https://"):
            raise ValueError("RETAIL_CUSTOMER_JWKS_URI must be an https URL")
        self._customer_keys = jwt.PyJWKClient(jwks_uri, cache_keys=True) if jwks_uri else None

    @property
    def customer_keys(self):
        return self._customer_keys or self.keys

    @customer_keys.setter
    def customer_keys(self, value):
        self._customer_keys = value

    def decode(self, authorization, audience=None, issuer=None, keys=None):
        if not authorization.startswith("Bearer "):
            raise Problem(401, "sign_in_required", "Sign in to this retail demo to continue.")
        token = authorization[7:]
        try:
            return jwt.decode(token, (keys or self.keys).get_signing_key_from_jwt(token).key,
                              algorithms=["RS256"], audience=audience or self.audience,
                              issuer=issuer or self.issuer, options={"require": ["exp", "iss", "aud", "sub"]})
        except (jwt.PyJWTError, ValueError):
            raise Problem(401, "identity_rejected", "The token could not be verified.") from None

    def service(self, authorization, roles):
        claims = self.decode(authorization)
        principal = claims.get("oid")
        allowed = {oid.strip() for role in roles for oid in
                   os.environ.get(f"RETAIL_CALLER_{role.upper()}_OIDS", "").split(",") if oid.strip()}
        if not principal or principal not in allowed or claims.get("scp"):
            raise Problem(403, "service_denied", "This workload identity cannot call this operation.")
        return claims

    def customer(self, authorization):
        claims = self.decode(authorization, os.environ["RETAIL_CUSTOMER_AUDIENCE"],
                             self.customer_issuer, self.customer_keys)
        if (not claims.get("oid") or claims.get("idtyp") == "app"
                or not (claims.get("scp") or claims.get("nonce"))):
            raise Problem(403, "customer_required", "An authenticated customer session is required.")
        customer = hashlib.sha256(f"{claims['iss']}:{claims['oid']}".encode()).hexdigest()
        return customer, claims

"""App-native customer accounts: scrypt password hashes, signed cookie sessions, login throttling."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time

from retail.storage import Problem

EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,185}\.[A-Za-z]{2,24}$")
COMMON = {"password1234", "passw0rd1234", "123456789012", "qwertyuiop12", "letmein12345", "welcome12345"}
SCRYPT = (2 ** 14, 8, 1)
MAX_FAILURES, LOCK_SECONDS = 5, 900
SESSION_SECONDS = 8 * 3600
COOKIE = "retail_auth"
# Verified against when the account is unknown so response time does not reveal registration.
_DUMMY = None


def normalize_email(value):
    email = value.strip().lower() if isinstance(value, str) else ""
    if len(email) > 254 or not EMAIL.fullmatch(email) or ".." in email:
        raise Problem(400, "invalid_email", "Enter a valid email address.")
    return email


def check_password_policy(password, email=""):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise Problem(400, "weak_password", "Use a password of 12 to 128 characters.")
    if (password.lower() in COMMON or len(set(password)) < 5
            or (email and password.lower().startswith(email.split("@")[0]))):
        raise Problem(400, "weak_password", "Choose a less predictable password that is not based on your email.")


def hash_password(password):
    salt = secrets.token_bytes(16)
    n, r, p = SCRYPT
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=64 * 1024 * 1024)
    return f"scrypt${n}${r}${p}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    global _DUMMY
    if stored is None:
        _DUMMY = _DUMMY or hash_password(secrets.token_hex(8))
        stored = _DUMMY
        known = False
    else:
        known = True
    try:
        _, n, r, p, salt, digest = stored.split("$")
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                                dklen=32, maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(actual, bytes.fromhex(digest)) and known
    except (ValueError, TypeError):
        return False


def customer_key(user_id):
    """Stable internal customer key used by profile, orders, history and loyalty data."""
    return hashlib.sha256(f"retail-local:{user_id}".encode()).hexdigest()


class Sessions:
    def __init__(self, secret):
        if len(secret) < 32:
            raise ValueError("RETAIL_SESSION_SECRET must be at least 32 characters")
        self.secret = secret.encode()

    def _sign(self, payload):
        return hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()

    def issue(self, user_id, email, name, customer=None):
        body = {"uid": user_id, "customer": customer or customer_key(user_id), "email": email, "name": name, "csrf": secrets.token_urlsafe(24),
                "exp": int(time.time()) + SESSION_SECONDS}
        payload = base64.urlsafe_b64encode(json.dumps(body, separators=(",", ":")).encode()).decode()
        return payload + "." + self._sign(payload), body

    def read(self, token):
        try:
            payload, signature = token.split(".")
            if not hmac.compare_digest(signature, self._sign(payload)):
                return None
            body = json.loads(base64.urlsafe_b64decode(payload))
            return body if body["exp"] > time.time() and body["uid"] and body["customer"] else None
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

    @staticmethod
    def cookie(token, secure):
        return (f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_SECONDS}"
                + ("; Secure" if secure else ""))

    @staticmethod
    def clear_cookie(secure):
        return f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0" + ("; Secure" if secure else "")


class Throttle:
    """Per-client sliding window for credential endpoints (in addition to per-account lockout)."""

    def __init__(self, limit=20, window=300):
        self.limit, self.window, self.hits, self.lock = limit, window, {}, threading.Lock()

    def check(self, client):
        now = time.time()
        with self.lock:
            recent = [t for t in self.hits.get(client, []) if t > now - self.window]
            if len(recent) >= self.limit:
                self.hits[client] = recent
                raise Problem(429, "too_many_attempts", "Too many attempts. Wait a few minutes and retry.")
            recent.append(now)
            self.hits[client] = recent
            if len(self.hits) > 10000:
                self.hits = {k: v for k, v in self.hits.items() if v and v[-1] > now - self.window}

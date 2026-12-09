"""Password hashing, JWTs and API keys. Pure functions, no database access."""
import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import get_settings


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt_hex, digest_hex = stored.split("$")
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
    return hmac.compare_digest(digest.hex(), digest_hex)


def create_access_token(
    user_id: str,
    *,
    connection_id: str | None = None,
    expires_minutes: int | None = None,
) -> str:
    s = get_settings()
    ttl = expires_minutes if expires_minutes is not None else s.jwt_expire_minutes
    exp = datetime.now(timezone.utc) + timedelta(minutes=ttl)
    payload: dict = {"sub": user_id, "exp": exp}
    if connection_id:
        payload["cid"] = connection_id
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def decode_access_token_payload(token: str) -> dict | None:
    try:
        return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def decode_access_token(token: str) -> str | None:
    payload = decode_access_token_payload(token)
    return payload.get("sub") if payload else None


def generate_api_key() -> str:
    return "pm_" + secrets.token_urlsafe(32)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def generate_opaque_token(prefix: str = "") -> str:
    return f"{prefix}{secrets.token_urlsafe(32)}"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def verify_pkce_s256(code_verifier: str, code_challenge: str) -> bool:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(computed, code_challenge)

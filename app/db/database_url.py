"""Normalize PostgreSQL URLs (e.g. Render External URLs) for asyncpg + SQLAlchemy."""
from __future__ import annotations

import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.core.config import get_settings

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "postgres"})


def get_database_url(database_url: str | None = None) -> str:
    """Return an asyncpg-compatible DATABASE_URL with SSL enabled for remote hosts."""
    raw = database_url if database_url is not None else (os.getenv("DATABASE_URL") or get_settings().database_url)
    raw = (raw or "").strip()
    if not raw:
        raise ValueError(
            "DATABASE_URL is missing. Please add your Render PostgreSQL External Database URL to .env"
        )

    parts = urlsplit(raw)
    scheme = parts.scheme
    if scheme in {"postgres", "postgresql"}:
        scheme = "postgresql+asyncpg"

    query_params = dict(parse_qsl(parts.query, keep_blank_values=True))

    # asyncpg expects `ssl=...` rather than libpq's `sslmode=...`
    sslmode = query_params.pop("sslmode", None)
    if sslmode and "ssl" not in query_params:
        query_params["ssl"] = sslmode

    host = (parts.hostname or "").lower()
    # Add ssl=require only for FQDN/public hosts (not localhost or single-label Render internal hosts)
    if "ssl" not in query_params and "." in host and host not in _LOCAL_HOSTS:
        query_params["ssl"] = "require"

    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query_params), parts.fragment))

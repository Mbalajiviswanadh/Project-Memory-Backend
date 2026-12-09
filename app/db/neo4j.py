"""Neo4j driver singleton (knowledge graph + vector index)."""
from neo4j import AsyncDriver, AsyncGraphDatabase, TrustCustomCAs

from app.core.config import get_settings

_driver: AsyncDriver | None = None


def _build_driver_kwargs(uri: str) -> tuple[str, dict]:
    """Use certifi CA bundle for +s:// URIs so Windows/uv Python verifies AuraDB TLS certs."""
    for scheme in ("neo4j+s://", "bolt+s://"):
        if uri.startswith(scheme):
            try:
                import certifi
            except ImportError:
                return uri, {}
            base_uri = uri.replace("+s://", "://", 1)
            return base_uri, {
                "encrypted": True,
                "trusted_certificates": TrustCustomCAs(certifi.where()),
            }
    return uri, {}


def get_driver() -> AsyncDriver:
    global _driver
    if _driver is None:
        s = get_settings()
        uri, kwargs = _build_driver_kwargs(s.neo4j_uri)
        _driver = AsyncGraphDatabase.driver(uri, auth=(s.neo4j_user, s.neo4j_password), **kwargs)
    return _driver


async def close_driver() -> None:
    global _driver
    if _driver is not None:
        await _driver.close()
        _driver = None

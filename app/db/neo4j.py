"""Neo4j driver singleton (knowledge graph + vector index)."""
import logging

from neo4j import AsyncDriver, AsyncGraphDatabase, NotificationMinimumSeverity, TrustCustomCAs

from app.core.config import get_settings

# Silence Neo4j driver's verbose "property/index does not exist" schema notifications.
logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)

_driver: AsyncDriver | None = None


def _build_driver_kwargs(uri: str) -> tuple[str, dict]:
    """Use certifi CA bundle for +s:// URIs and disable noisy DBMS notifications."""
    kwargs: dict = {"notifications_min_severity": NotificationMinimumSeverity.OFF}
    for scheme in ("neo4j+s://", "bolt+s://"):
        if uri.startswith(scheme):
            try:
                import certifi
            except ImportError:
                return uri, kwargs
            base_uri = uri.replace("+s://", "://", 1)
            kwargs.update(
                encrypted=True,
                trusted_certificates=TrustCustomCAs(certifi.where()),
            )
            return base_uri, kwargs
    return uri, kwargs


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

"""Every Cypher query lives here. Each function takes user_id and filters by it,
so tenant isolation is enforced in one place and individual callers cannot forget it."""
from app.db.neo4j import get_driver
from app.services.embeddings import EmbeddingSpec, get_spec

MEMORY_FIELDS = (
    "RETURN n.id AS id, n.text AS text, n.kind AS kind, n.importance AS importance, "
    "toString(n.created_at) AS created_at, n.valid_to IS NULL AS valid"
)


async def _run(query: str, **params) -> list[dict]:
    async with get_driver().session() as session:
        result = await session.run(query, **params)
        return await result.data()


async def ensure_schema(spec: EmbeddingSpec | None = None) -> None:
    spec = spec or get_spec()
    statements = [
        "CREATE CONSTRAINT entity_unique IF NOT EXISTS FOR (e:Entity) REQUIRE (e.user_id, e.key) IS UNIQUE",
        "CREATE CONSTRAINT memory_unique IF NOT EXISTS FOR (m:Memory) REQUIRE m.id IS UNIQUE",
        "CREATE INDEX memory_user IF NOT EXISTS FOR (m:Memory) ON (m.user_id)",
        (
            f"CREATE VECTOR INDEX {spec.index_name} IF NOT EXISTS FOR (m:Memory) ON m.{spec.property_name} "
            "OPTIONS {indexConfig: {`vector.dimensions`: "
            f"{spec.dim}, `vector.similarity_function`: 'cosine'}}}}"
        ),
    ]
    for stmt in statements:
        await _run(stmt)


async def add_memory(
    user_id: str,
    memory_id: str,
    text: str,
    kind: str,
    importance: float,
    vector: list[float],
    entities: list[dict],
    relations: list[dict],
) -> None:
    spec = get_spec()
    await _run(
        f"MERGE (m:Memory {{id: $id}}) SET m.user_id = $uid, m.text = $text, m.kind = $kind, "
        f"m.importance = $imp, m.created_at = datetime(), m.{spec.property_name} = $vec",
        id=memory_id, uid=user_id, text=text, kind=kind, imp=importance, vec=vector,
    )
    for e in entities:
        await _run(
            "MERGE (e:Entity {user_id: $uid, key: $key}) "
            "ON CREATE SET e.name = $name, e.type = $type "
            "ON MATCH SET e.name = CASE WHEN e.key = 'user' AND $name <> 'User' THEN $name ELSE e.name END, "
            "e.type = CASE WHEN e.key = 'user' THEN 'person' ELSE e.type END "
            "WITH e MATCH (m:Memory {id: $mid}) MERGE (m)-[:MENTIONS]->(e)",
            uid=user_id, key=e["key"], name=e["name"], type=e["type"], mid=memory_id,
        )
    for r in relations:
        await _run(
            "MATCH (a:Entity {user_id: $uid, key: $a}), (b:Entity {user_id: $uid, key: $b}) "
            "MERGE (a)-[r:RELATES {user_id: $uid, predicate: $p, memory_id: $mid}]->(b) "
            "ON CREATE SET r.valid_from = datetime()",
            uid=user_id, a=r["subject"], b=r["object"], p=r["predicate"], mid=memory_id,
        )


async def vector_search(user_id: str, vector: list[float], k: int) -> list[dict]:
    """Cosine score is normalised to 0..1 by Neo4j.

    The ANN search is global and then filtered by user, so we over-fetch (k * 5).
    For large multi-tenant deployments move vectors to a store with payload pre-filtering.
    """
    spec = get_spec()
    return await _run(
        "CALL db.index.vector.queryNodes($idx, $k, $vec) YIELD node AS n, score "
        "WHERE n.user_id = $uid "
        f"{MEMORY_FIELDS}, score ORDER BY score DESC LIMIT $limit",
        idx=spec.index_name, k=k * 5, vec=vector, uid=user_id, limit=k,
    )


async def related_memories(user_id: str, memory_ids: list[str], limit: int) -> list[dict]:
    """Graph expansion: memories that share entities with the given ones."""
    return await _run(
        "MATCH (m:Memory)-[:MENTIONS]->(e:Entity)<-[:MENTIONS]-(n:Memory) "
        "WHERE m.id IN $ids AND NOT n.id IN $ids AND n.user_id = $uid AND n.valid_to IS NULL "
        "WITH n, count(DISTINCT e) AS shared "
        f"{MEMORY_FIELDS}, shared ORDER BY shared DESC, n.importance DESC LIMIT $limit",
        ids=memory_ids, uid=user_id, limit=limit,
    )


async def close_memory(user_id: str, memory_id: str) -> None:
    """Mark a memory and its relations as no longer valid, keeping history."""
    await _run("MATCH (m:Memory {id: $id, user_id: $uid}) SET m.valid_to = datetime()", id=memory_id, uid=user_id)
    await _run("MATCH ()-[r:RELATES {memory_id: $id, user_id: $uid}]->() SET r.valid_to = datetime()", id=memory_id, uid=user_id)


async def delete_memory(user_id: str, memory_id: str) -> None:
    await _run("MATCH ()-[r:RELATES {memory_id: $id, user_id: $uid}]->() DELETE r", id=memory_id, uid=user_id)
    await _run("MATCH (m:Memory {id: $id, user_id: $uid}) DETACH DELETE m", id=memory_id, uid=user_id)
    await _run("MATCH (e:Entity {user_id: $uid}) WHERE NOT (e)<-[:MENTIONS]-() DETACH DELETE e", uid=user_id)


async def get_graph(user_id: str, limit: int = 500) -> dict:
    nodes = await _run(
        "MATCH (e:Entity {user_id: $uid}) "
        "OPTIONAL MATCH (e)<-[:MENTIONS]-(m:Memory) WHERE m.valid_to IS NULL "
        "RETURN e.key AS id, e.name AS name, e.type AS type, count(m) AS weight "
        "ORDER BY weight DESC LIMIT $limit",
        uid=user_id, limit=limit,
    )
    links = await _run(
        "MATCH (a:Entity {user_id: $uid})-[r:RELATES]->(b:Entity) WHERE r.valid_to IS NULL "
        "RETURN a.key AS source, b.key AS target, r.predicate AS label LIMIT $limit",
        uid=user_id, limit=limit * 2,
    )
    return {"nodes": nodes, "links": links}


async def entity_memories(user_id: str, key: str) -> list[dict]:
    return await _run(
        "MATCH (n:Memory {user_id: $uid})-[:MENTIONS]->(:Entity {user_id: $uid, key: $key}) "
        f"WHERE n.valid_to IS NULL {MEMORY_FIELDS}, 0.0 AS score ORDER BY n.importance DESC",
        uid=user_id, key=key,
    )


async def list_entities(user_id: str, limit: int = 30) -> list[dict]:
    return await _run(
        "MATCH (e:Entity {user_id: $uid}) "
        "OPTIONAL MATCH (e)<-[:MENTIONS]-(m:Memory) WHERE m.valid_to IS NULL "
        "RETURN e.key AS key, e.name AS name, e.type AS type, count(m) AS weight "
        "ORDER BY weight DESC LIMIT $limit",
        uid=user_id, limit=limit,
    )


async def merge_entity_into_user(user_id: str, alias_key: str, display_name: str = "User") -> None:
    """Fold a duplicate self-entity (e.g. 'the user' or user's raw name) into canonical key='user'."""
    if not alias_key or alias_key == "user":
        return
    await _run(
        "MERGE (u:Entity {user_id: $uid, key: 'user'}) "
        "ON CREATE SET u.name = $name, u.type = 'person' "
        "WITH u MATCH (dup:Entity {user_id: $uid, key: $alias}) "
        "OPTIONAL MATCH (m:Memory)-[me:MENTIONS]->(dup) "
        "FOREACH (_ IN CASE WHEN m IS NULL THEN [] ELSE [1] END | MERGE (m)-[:MENTIONS]->(u))",
        uid=user_id, alias=alias_key, name=display_name,
    )
    await _run(
        "MATCH (u:Entity {user_id: $uid, key: 'user'}), (dup:Entity {user_id: $uid, key: $alias}) "
        "MATCH (dup)-[out:RELATES]->(target:Entity) "
        "WHERE target.key <> 'user' AND target.key <> $alias "
        "MERGE (u)-[r:RELATES {user_id: $uid, predicate: out.predicate, memory_id: out.memory_id}]->(target) "
        "ON CREATE SET r.valid_from = out.valid_from, r.valid_to = out.valid_to",
        uid=user_id, alias=alias_key,
    )
    await _run(
        "MATCH (u:Entity {user_id: $uid, key: 'user'}), (dup:Entity {user_id: $uid, key: $alias}) "
        "MATCH (src:Entity)-[inc:RELATES]->(dup) "
        "WHERE src.key <> 'user' AND src.key <> $alias "
        "MERGE (src)-[r:RELATES {user_id: $uid, predicate: inc.predicate, memory_id: inc.memory_id}]->(u) "
        "ON CREATE SET r.valid_from = inc.valid_from, r.valid_to = inc.valid_to",
        uid=user_id, alias=alias_key,
    )
    await _run(
        "MATCH (dup:Entity {user_id: $uid, key: $alias}) DETACH DELETE dup",
        uid=user_id, alias=alias_key,
    )


async def set_user_entity_name(user_id: str, name: str) -> None:
    """Ensure canonical user node has display `name` and fold common self aliases into it."""
    clean = name.strip()
    if not clean:
        return
    await _run(
        "MERGE (u:Entity {user_id: $uid, key: 'user'}) SET u.name = $name, u.type = 'person'",
        uid=user_id, name=clean,
    )
    for alias in ("the user", " ".join(clean.lower().split())):
        await merge_entity_into_user(user_id, alias, clean)

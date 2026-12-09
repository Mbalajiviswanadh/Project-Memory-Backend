# ProjectMemory backend

FastAPI + MCP server + LangChain. Postgres is the system of record, Neo4j holds the knowledge graph and vector index.

```
app/
  core/       config (env), security (passwords, JWT, API keys)
  db/         postgres engine, neo4j driver
  models/     SQLAlchemy tables: users, api_keys, events, memories
  schemas/    Pydantic request/response models
  api/        REST routes for the portal (auth, connect, memories, graph)
  mcp/        remote MCP server, tool definitions, auth middleware
  services/   all business logic
    llm.py            chat model factory (provider/model from env)
    embeddings.py     embedding factory + one vector index per model
    extraction.py     raw text -> atomic memories, entities, relations
    resolution.py     which old memories does a new one replace
    ingest.py         the write pipeline
    retrieval.py      the read pipeline (vector + graph expansion + ranking)
    graph_repo.py     every Cypher query, always scoped by user_id
  workers/    arq background worker (optional)
```

Run: see the top-level README.

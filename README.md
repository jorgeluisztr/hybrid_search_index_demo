# Hybrid Search Index Demo

This project is a small local hybrid search system designed to stay inspectable.

It combines:

- lexical search in PostgreSQL
- semantic vector search in Qdrant
- a Python API and CLI that seed data, run both retrieval paths, and fuse the rankings

## Assumptions

- You can run Docker and Docker Compose locally.
- The first application startup downloads the embedding model `sentence-transformers/all-MiniLM-L6-v2`.
- The sample corpus is synthetic so the demo is self-contained and repeatable.

## 1. Architecture Overview

### Simple Text Diagram

```text
                 +------------------------------+
                 |      Python API / CLI        |
                 |  bootstrap, retrieval, RRF   |
                 +---------------+--------------+
                                 |
                +----------------+----------------+
                |                                 |
                v                                 v
     +------------------------+       +------------------------+
     |      PostgreSQL        |       |        Qdrant          |
     | source of truth        |       | vector index + payload |
     | metadata + FTS index   |       | dense embeddings       |
     +------------------------+       +------------------------+
```

### Why this architecture makes sense

- PostgreSQL stores authoritative document records and structured metadata. It is easy to inspect with SQL and gives you built-in full-text search for the lexical side.
- Qdrant stores dense embeddings and serves nearest-neighbor lookups efficiently. It is optimized for vector search and easier to reason about than forcing ANN behavior out of a relational engine.
- The Python service owns indexing and retrieval orchestration. It keeps the demo honest by making dual writes and hybrid score fusion explicit instead of hiding them inside one large platform.

### What goes where

- PostgreSQL:
  - document id
  - slug
  - title
  - summary
  - body
  - category
  - difficulty
  - author
  - language
  - tags
  - published flag
  - published timestamp
  - generated `tsvector` column for lexical search
- Qdrant:
  - point id equal to the document id
  - dense embedding vector
  - small payload copy for debug and result display

## 2. Stack Selection and Justification

### PostgreSQL

- Problem it solves: transactional source-of-truth storage, relational filters, and lexical retrieval.
- Why it fits: it is familiar, easy to inspect locally, and full-text search is built in.
- Alternatives:
  - MySQL: weaker built-in search ergonomics for this demo.
  - SQLite: fine for a toy app, but not as representative for production-like indexing and Dockerized service composition.
  - PostgreSQL with `pgvector`: useful, but it would collapse SQL and vector storage into one engine and miss your requirement to use one SQL database and one search-oriented database.

### Qdrant

- Problem it solves: fast dense vector retrieval over embeddings.
- Why it fits: lightweight, Docker-friendly, simple collection model, easy HTTP inspection.
- Alternatives:
  - OpenSearch / Elasticsearch: strong hybrid features, but materially heavier for a small educational local stack.
  - Weaviate: good developer experience, but more moving parts than needed here.
  - Redis: possible with vector extensions, but less natural as a search-first educational system.
  - MongoDB Atlas Vector Search: not local-first for this use case.

### Python + FastAPI

- Problem it solves: orchestration, indexing, API serving, and clear business logic.
- Why it fits: minimal code, readable control flow, and easy Docker packaging.
- Alternatives:
  - Flask: also valid, but FastAPI gives typed request models and built-in docs with very little extra code.
  - Node.js: equally possible, but Python has a smoother path for local embedding models and search experiments.

### Sentence Transformers

- Problem it solves: generating embeddings from the document text and the query.
- Why it fits: common, well understood, and good enough for a local demo.
- Alternatives:
  - FastEmbed: smaller runtime footprint, but I kept the example on a very common reference stack.
  - External embedding APIs: easier operationally, but they break the local-only learning goal.

## 3. Project Structure

```text
.
├── .env.example
├── README.md
├── app
│   ├── Dockerfile
│   └── requirements.txt
├── data
│   └── articles.json
├── docker-compose.yml
├── sql
│   └── schema.sql
└── src
    └── hybrid_search
        ├── __init__.py
        ├── api.py
        ├── bootstrap.py
        ├── cli.py
        ├── config.py
        ├── db.py
        ├── embeddings.py
        ├── sample_data.py
        └── search.py
```

## 4. `docker-compose.yml`

The Compose stack defines three services:

- `postgres`: relational metadata store plus lexical index
- `qdrant`: vector store
- `app`: Python service that bootstraps data, serves the API, and exposes the CLI

Default startup command:

```bash
docker compose up --build
```

Key behavior:

- PostgreSQL has a health check.
- The app waits for both dependencies.
- The app seeds PostgreSQL and Qdrant before starting the API.

## 5. Dockerfiles and Config Files

- `app/Dockerfile`
  - builds the Python service image
  - installs dependencies
  - copies source code, data, and SQL schema
  - runs `python -m hybrid_search.bootstrap` before starting Uvicorn
- `.env.example`
  - shows the runtime variables
  - defaults are already baked into `docker-compose.yml`, so manual editing is optional

## 6. Database Schema and Index Definitions

### PostgreSQL schema

Defined in `sql/schema.sql`.

Important parts:

- `articles` table stores the authoritative document record.
- `search_vector` is a generated column built from title, summary, and body.
- GIN index on `search_vector` accelerates lexical matching.
- B-tree indexes on `category`, `difficulty`, and `published_at` help structured filtering.

### Qdrant collection

Created by `src/hybrid_search/bootstrap.py`.

Important parts:

- one collection named `articles`
- one dense vector per document
- cosine distance
- payload fields copied over for debugging and display

## 7. Full Python Code

The full implementation is in `src/hybrid_search`.

- `config.py`: environment-driven configuration
- `db.py`: PostgreSQL and Qdrant client creation
- `sample_data.py`: corpus loading
- `embeddings.py`: embedding model loading and encoding
- `bootstrap.py`: schema creation and idempotent seeding into both databases
- `search.py`: lexical retrieval, semantic retrieval, SQL-based metadata filtering, and reciprocal rank fusion
- `api.py`: `/health` and `/search`
- `cli.py`: local bootstrap, search, SQL inspection, and Qdrant inspection commands

## 8. Data Generation / Ingestion

The dataset lives in `data/articles.json`.

Why synthetic data was chosen:

- no external download step
- deterministic local demo
- document text can be written to exercise both lexical and semantic search behavior

Ingestion flow:

1. Load JSON articles.
2. Create the SQL schema if it does not exist.
3. Upsert all articles into PostgreSQL.
4. Build one embedding per article from title + summary + body + tags.
5. Create the Qdrant collection if needed.
6. Upsert points into Qdrant with the embedding and payload.

## 9. How Hybrid Search Works

### Lexical search

- PostgreSQL tokenizes title, summary, and body into `search_vector`.
- User text is parsed with `websearch_to_tsquery`.
- `ts_rank_cd` scores exact and near-exact term overlap.
- This path is strong for exact commands, acronyms, and literal product terms.

### Semantic search

- The query is embedded with `all-MiniLM-L6-v2`.
- Each document already has a stored embedding in Qdrant.
- Qdrant returns the nearest vectors by cosine similarity.
- This path is strong for paraphrases and concept-level matching.

### Embeddings

- Model: `sentence-transformers/all-MiniLM-L6-v2`
- Input text per document:
  - title
  - summary
  - body
  - tags
- Query text uses the same embedding model.

### Hybrid score combination

- Raw lexical scores and cosine similarity scores are not naturally comparable.
- This demo uses reciprocal rank fusion instead of trying to normalize incompatible score scales.

Formula:

```text
hybrid_score =
  lexical_weight  * (1 / (rrf_k + lexical_rank)) +
  semantic_weight * (1 / (rrf_k + semantic_rank))
```

Default weights:

- lexical: `0.55`
- semantic: `0.45`
- `rrf_k`: `60`

### Metadata filtering

- The app asks PostgreSQL for document ids that satisfy structured filters like category, difficulty, or publish date.
- Those ids become the candidate set for vector search in Qdrant.
- This is intentionally simple and educational. It keeps structured filtering logic anchored in the SQL source of truth.

### One query walkthrough

Example query:

```text
how do i combine keyword and vector search?
```

Flow:

1. API receives the query.
2. PostgreSQL runs lexical retrieval and may strongly match the article about reciprocal rank fusion.
3. The app embeds the query.
4. Qdrant returns semantically close documents such as the architecture article and the RRF article.
5. The app merges both ranked lists with reciprocal rank fusion.
6. Final results are returned with the component ranks and the hybrid score.

## 10. How to Run Locally

### Start everything

```bash
docker compose up --build
```

The API will be available at:

- `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`

### Optional environment file

If you want a real `.env` file:

```bash
cp .env.example .env
```

### Run the CLI inside the app container

```bash
docker compose exec app python -m hybrid_search.cli search --query "combine keyword and vector search"
```

## 11. Example Queries and Expected Outputs

### API example

```bash
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": "combine keyword and vector search",
    "category": "search",
    "limit": 5
  }'
```

Expected highly relevant results:

- `Hybrid Search with Reciprocal Rank Fusion`
- `Why Keep Metadata in PostgreSQL and Vectors in Qdrant`
- `Applying Metadata Filters in Hybrid Search`

### Semantic-leaning query

```bash
docker compose exec app python -m hybrid_search.cli search \
  --query "how containers talk to each other by name"
```

Expected relevant result:

- `Service Discovery in Docker Compose`

### Lexical-leaning query

```bash
docker compose exec app python -m hybrid_search.cli search \
  --query "GIN index tsvector"
```

Expected relevant result:

- `PostgreSQL Full-Text Search with GIN Indexes`

## Inspect the SQL tables manually

```bash
docker compose exec postgres psql -U hybrid -d hybrid_search -c \
  "SELECT id, title, category, difficulty, published_at FROM articles ORDER BY published_at DESC LIMIT 5;"
```

## Inspect the Qdrant collection manually

```bash
curl http://localhost:6333/collections/articles
```

```bash
curl -X POST http://localhost:6333/collections/articles/points/scroll \
  -H "Content-Type: application/json" \
  -d '{"limit": 3, "with_payload": true, "with_vector": false}'
```

Or via the CLI:

```bash
docker compose exec app python -m hybrid_search.cli inspect-qdrant --limit 3
```

## 12. Possible Next Improvements

- chunk documents into passages instead of one vector per article
- add an offline relevance test set and ranking metrics
- add connection pooling and async workers
- add synonym expansion or domain dictionaries to the lexical path
- store embedding version metadata and support safe reindex jobs
- move from id-list filtering to payload indexes inside the vector store for larger corpora

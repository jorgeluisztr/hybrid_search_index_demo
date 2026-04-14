from __future__ import annotations

from datetime import date

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import get_settings
from .db import get_postgres_connection, get_qdrant_client
from .search import SearchFilters, hybrid_search


app = FastAPI(
    title="Hybrid Search Demo",
    version="1.0.0",
    description="Small local demo that fuses PostgreSQL lexical search with Qdrant vector search.",
)


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=2, examples=["combine keyword and vector search"])
    category: str | None = Field(default=None, examples=["search"])
    difficulty: str | None = Field(default=None, examples=["intermediate"])
    published_after: date | None = None
    limit: int = Field(default=5, ge=1, le=20)
    lexical_limit: int = Field(default=10, ge=1, le=50)
    semantic_limit: int = Field(default=10, ge=1, le=50)


@app.get("/health")
def health() -> dict[str, object]:
    settings = get_settings()
    try:
        with get_postgres_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS count FROM articles")
                article_count = cursor.fetchone()["count"]

        collection_info = get_qdrant_client().get_collection(settings.qdrant_collection)
        qdrant_points = collection_info.points_count
    except Exception as exc:  # pragma: no cover - surfaced in container runtime
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {
        "status": "ok",
        "postgres_articles": article_count,
        "qdrant_points": qdrant_points,
        "collection": settings.qdrant_collection,
    }


@app.post("/search")
def search_documents(request: SearchRequest) -> dict[str, object]:
    filters = SearchFilters(
        category=request.category,
        difficulty=request.difficulty,
        published_after=request.published_after,
    )
    return hybrid_search(
        query_text=request.query,
        filters=filters,
        limit=request.limit,
        lexical_limit=request.lexical_limit,
        semantic_limit=request.semantic_limit,
    )

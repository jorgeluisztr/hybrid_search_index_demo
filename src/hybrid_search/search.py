from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from qdrant_client import models

from .config import get_settings
from .db import get_postgres_connection, get_qdrant_client
from .embeddings import embed_query


@dataclass
class SearchFilters:
    category: str | None = None
    difficulty: str | None = None
    published_after: date | None = None

    def has_values(self) -> bool:
        return any(
            [
                self.category,
                self.difficulty,
                self.published_after,
            ]
        )


def build_sql_filters(filters: SearchFilters, params: dict[str, Any]) -> str:
    clauses = ["published = TRUE"]

    if filters.category:
        clauses.append("category = %(category)s")
        params["category"] = filters.category

    if filters.difficulty:
        clauses.append("difficulty = %(difficulty)s")
        params["difficulty"] = filters.difficulty

    if filters.published_after:
        clauses.append("published_at >= %(published_after)s::timestamptz")
        params["published_after"] = filters.published_after.isoformat()

    return " AND ".join(clauses)


def fetch_allowed_ids(filters: SearchFilters) -> list[str] | None:
    if not filters.has_values():
        return None

    params: dict[str, Any] = {}
    where_clause = build_sql_filters(filters, params)
    query = f"SELECT id::text AS id FROM articles WHERE {where_clause}"

    with get_postgres_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(query, params)
            return [row["id"] for row in cursor.fetchall()]


def lexical_search(
    query_text: str,
    filters: SearchFilters,
    limit: int,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "query": query_text,
        "limit": limit,
    }
    where_clause = build_sql_filters(filters, params)

    statement = f"""
        SELECT
            id::text AS id,
            slug,
            title,
            summary,
            category,
            difficulty,
            author,
            published_at,
            ts_rank_cd(
                search_vector,
                websearch_to_tsquery('english', %(query)s)
            ) AS lexical_score
        FROM articles
        WHERE
            {where_clause}
            AND search_vector @@ websearch_to_tsquery('english', %(query)s)
        ORDER BY lexical_score DESC, published_at DESC
        LIMIT %(limit)s
    """

    with get_postgres_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.fetchall()


def semantic_search(
    query_text: str,
    allowed_ids: list[str] | None,
    limit: int,
) -> list[dict[str, Any]]:
    settings = get_settings()
    client = get_qdrant_client()
    query_filter = None

    if allowed_ids is not None:
        if not allowed_ids:
            return []
        # SQL remains the authority for structured filters. The vector search
        # only sees the ids that already satisfy those metadata constraints.
        query_filter = models.Filter(
            must=[
                models.HasIdCondition(has_id=allowed_ids),
            ]
        )

    points = client.search(
        collection_name=settings.qdrant_collection,
        query_vector=embed_query(query_text),
        limit=limit,
        query_filter=query_filter,
        with_payload=True,
        with_vectors=False,
    )

    results = []
    for point in points:
        payload = point.payload or {}
        results.append(
            {
                "id": str(point.id),
                "title": payload.get("title"),
                "summary": payload.get("summary"),
                "category": payload.get("category"),
                "difficulty": payload.get("difficulty"),
                "author": payload.get("author"),
                "published_at": payload.get("published_at"),
                "semantic_score": point.score,
            }
        )
    return results


def fetch_articles_by_ids(article_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not article_ids:
        return {}

    statement = """
        SELECT
            id::text AS id,
            slug,
            title,
            summary,
            category,
            difficulty,
            author,
            published_at
        FROM articles
        WHERE id = ANY(%(article_ids)s::uuid[])
    """

    with get_postgres_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(statement, {"article_ids": article_ids})
            return {row["id"]: row for row in cursor.fetchall()}


def reciprocal_rank(rank: int, k: int) -> float:
    return 1.0 / (k + rank)


def hybrid_search(
    query_text: str,
    filters: SearchFilters | None = None,
    limit: int = 5,
    lexical_limit: int = 10,
    semantic_limit: int = 10,
) -> dict[str, Any]:
    settings = get_settings()
    filters = filters or SearchFilters()
    allowed_ids = fetch_allowed_ids(filters)
    lexical_hits = lexical_search(query_text, filters, lexical_limit)
    semantic_hits = semantic_search(query_text, allowed_ids, semantic_limit)

    article_ids = {
        row["id"]
        for row in lexical_hits
    } | {
        row["id"]
        for row in semantic_hits
    }
    article_map = fetch_articles_by_ids(list(article_ids))

    merged: dict[str, dict[str, Any]] = {}

    for rank, row in enumerate(lexical_hits, start=1):
        item = merged.setdefault(
            row["id"],
            {
                "id": row["id"],
                "title": row["title"],
                "summary": row["summary"],
                "category": row["category"],
                "difficulty": row["difficulty"],
                "author": row["author"],
                "published_at": row["published_at"],
                "lexical_score": None,
                "semantic_score": None,
                "lexical_rank": None,
                "semantic_rank": None,
                "hybrid_score": 0.0,
            },
        )
        item["lexical_score"] = row["lexical_score"]
        item["lexical_rank"] = rank
        # Reciprocal rank fusion is easier to reason about than blending raw
        # ts_rank values with cosine similarities that live on different scales.
        item["hybrid_score"] += settings.lexical_weight * reciprocal_rank(
            rank,
            settings.hybrid_rrf_k,
        )

    for rank, row in enumerate(semantic_hits, start=1):
        metadata = article_map.get(row["id"], row)
        item = merged.setdefault(
            row["id"],
            {
                "id": row["id"],
                "title": metadata["title"],
                "summary": metadata["summary"],
                "category": metadata["category"],
                "difficulty": metadata["difficulty"],
                "author": metadata["author"],
                "published_at": metadata["published_at"],
                "lexical_score": None,
                "semantic_score": None,
                "lexical_rank": None,
                "semantic_rank": None,
                "hybrid_score": 0.0,
            },
        )
        item["semantic_score"] = row["semantic_score"]
        item["semantic_rank"] = rank
        item["hybrid_score"] += settings.semantic_weight * reciprocal_rank(
            rank,
            settings.hybrid_rrf_k,
        )

    results = sorted(
        merged.values(),
        key=lambda item: (
            item["hybrid_score"],
            item["lexical_score"] or 0.0,
            item["semantic_score"] or 0.0,
        ),
        reverse=True,
    )[:limit]

    return {
        "query": query_text,
        "filters": asdict(filters),
        "weights": {
            "lexical": settings.lexical_weight,
            "semantic": settings.semantic_weight,
            "rrf_k": settings.hybrid_rrf_k,
        },
        "results": results,
    }

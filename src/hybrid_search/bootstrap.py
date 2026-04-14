from __future__ import annotations

import json
import time
from typing import Any

from qdrant_client import models

from .config import get_settings
from .db import get_postgres_connection, get_qdrant_client
from .embeddings import embed_texts
from .sample_data import load_articles


def wait_for_postgres(max_attempts: int = 30, delay_seconds: int = 2) -> None:
    for attempt in range(1, max_attempts + 1):
        try:
            with get_postgres_connection():
                return
        except Exception as exc:  # pragma: no cover - exercised in container startup
            if attempt == max_attempts:
                raise RuntimeError("PostgreSQL did not become ready in time") from exc
            time.sleep(delay_seconds)


def wait_for_qdrant(max_attempts: int = 30, delay_seconds: int = 2) -> None:
    client = get_qdrant_client()
    for attempt in range(1, max_attempts + 1):
        try:
            client.get_collections()
            return
        except Exception as exc:  # pragma: no cover - exercised in container startup
            if attempt == max_attempts:
                raise RuntimeError("Qdrant did not become ready in time") from exc
            time.sleep(delay_seconds)


def ensure_schema() -> None:
    settings = get_settings()
    schema_sql = settings.schema_path.read_text(encoding="utf-8")
    with get_postgres_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(schema_sql)


def upsert_articles_in_postgres(articles: list[dict[str, Any]]) -> None:
    statement = """
        INSERT INTO articles (
            id,
            slug,
            title,
            summary,
            body,
            category,
            difficulty,
            author,
            language,
            tags,
            published,
            published_at
        )
        VALUES (
            %(id)s::uuid,
            %(slug)s,
            %(title)s,
            %(summary)s,
            %(body)s,
            %(category)s,
            %(difficulty)s,
            %(author)s,
            %(language)s,
            %(tags)s::jsonb,
            %(published)s,
            %(published_at)s::timestamptz
        )
        ON CONFLICT (id) DO UPDATE SET
            slug = EXCLUDED.slug,
            title = EXCLUDED.title,
            summary = EXCLUDED.summary,
            body = EXCLUDED.body,
            category = EXCLUDED.category,
            difficulty = EXCLUDED.difficulty,
            author = EXCLUDED.author,
            language = EXCLUDED.language,
            tags = EXCLUDED.tags,
            published = EXCLUDED.published,
            published_at = EXCLUDED.published_at
    """

    rows = [
        {
            **article,
            "tags": json.dumps(article["tags"]),
        }
        for article in articles
    ]

    with get_postgres_connection() as connection:
        with connection.cursor() as cursor:
            cursor.executemany(statement, rows)


def build_document_text(article: dict[str, Any]) -> str:
    return "\n\n".join(
        [
            article["title"],
            article["summary"],
            article["body"],
            " ".join(article["tags"]),
        ]
    )


def ensure_qdrant_collection(vector_size: int) -> None:
    settings = get_settings()
    client = get_qdrant_client()
    if client.collection_exists(settings.qdrant_collection):
        return

    client.create_collection(
        collection_name=settings.qdrant_collection,
        vectors_config=models.VectorParams(
            size=vector_size,
            distance=models.Distance.COSINE,
        ),
    )


def upsert_articles_in_qdrant(articles: list[dict[str, Any]]) -> None:
    settings = get_settings()
    client = get_qdrant_client()
    documents = [build_document_text(article) for article in articles]
    embeddings = embed_texts(documents)
    # The collection size is derived from the embedding model so the demo stays
    # configurable if you swap to another local sentence-transformer.
    ensure_qdrant_collection(vector_size=len(embeddings[0]))

    points = []
    for article, embedding, document_text in zip(articles, embeddings, documents, strict=True):
        points.append(
            models.PointStruct(
                id=article["id"],
                vector=embedding,
                payload={
                    "article_id": article["id"],
                    "slug": article["slug"],
                    "title": article["title"],
                    "summary": article["summary"],
                    "category": article["category"],
                    "difficulty": article["difficulty"],
                    "author": article["author"],
                    "published_at": article["published_at"],
                    "text": document_text,
                },
            )
        )

    client.upsert(
        collection_name=settings.qdrant_collection,
        points=points,
        wait=True,
    )


def bootstrap() -> None:
    wait_for_postgres()
    wait_for_qdrant()
    ensure_schema()

    articles = load_articles()
    upsert_articles_in_postgres(articles)
    upsert_articles_in_qdrant(articles)

    print(
        f"Bootstrapped {len(articles)} articles into PostgreSQL and Qdrant.",
        flush=True,
    )


if __name__ == "__main__":
    bootstrap()

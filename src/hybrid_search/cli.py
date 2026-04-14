from __future__ import annotations

import argparse
import json
from datetime import date
from typing import Any

from .bootstrap import bootstrap
from .config import get_settings
from .db import get_postgres_connection, get_qdrant_client
from .search import SearchFilters, hybrid_search


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hybrid search demo CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    search_parser = subparsers.add_parser("search", help="Run a hybrid search query")
    search_parser.add_argument("--query", required=True)
    search_parser.add_argument("--category")
    search_parser.add_argument("--difficulty")
    search_parser.add_argument("--published-after")
    search_parser.add_argument("--limit", type=int, default=5)
    search_parser.add_argument("--lexical-limit", type=int, default=10)
    search_parser.add_argument("--semantic-limit", type=int, default=10)

    sql_parser = subparsers.add_parser(
        "inspect-sql",
        help="Print a few rows from PostgreSQL",
    )
    sql_parser.add_argument("--limit", type=int, default=5)

    qdrant_parser = subparsers.add_parser(
        "inspect-qdrant",
        help="Print collection info and a few points from Qdrant",
    )
    qdrant_parser.add_argument("--limit", type=int, default=3)

    subparsers.add_parser("bootstrap", help="Create schema and seed data")

    return parser.parse_args()


def json_default(value: Any) -> str:
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def run_search(arguments: argparse.Namespace) -> None:
    published_after = (
        date.fromisoformat(arguments.published_after)
        if arguments.published_after
        else None
    )
    filters = SearchFilters(
        category=arguments.category,
        difficulty=arguments.difficulty,
        published_after=published_after,
    )
    response = hybrid_search(
        query_text=arguments.query,
        filters=filters,
        limit=arguments.limit,
        lexical_limit=arguments.lexical_limit,
        semantic_limit=arguments.semantic_limit,
    )
    print(json.dumps(response, indent=2, default=json_default))


def inspect_sql(limit: int) -> None:
    statement = """
        SELECT
            id::text AS id,
            title,
            category,
            difficulty,
            published_at
        FROM articles
        ORDER BY published_at DESC
        LIMIT %(limit)s
    """
    with get_postgres_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(statement, {"limit": limit})
            rows = cursor.fetchall()
    print(json.dumps(rows, indent=2, default=json_default))


def inspect_qdrant(limit: int) -> None:
    settings = get_settings()
    client = get_qdrant_client()
    collection = client.get_collection(settings.qdrant_collection)
    points, _ = client.scroll(
        collection_name=settings.qdrant_collection,
        limit=limit,
        with_payload=True,
        with_vectors=False,
    )
    serialised_points = [
        {
            "id": str(point.id),
            "payload": point.payload,
        }
        for point in points
    ]
    output = {
        "collection": settings.qdrant_collection,
        "points_count": collection.points_count,
        "samples": serialised_points,
    }
    print(json.dumps(output, indent=2, default=json_default))


def main() -> None:
    arguments = parse_args()

    if arguments.command == "bootstrap":
        bootstrap()
        return

    if arguments.command == "search":
        run_search(arguments)
        return

    if arguments.command == "inspect-sql":
        inspect_sql(arguments.limit)
        return

    if arguments.command == "inspect-qdrant":
        inspect_qdrant(arguments.limit)
        return

    raise ValueError(f"Unsupported command: {arguments.command}")


if __name__ == "__main__":
    main()

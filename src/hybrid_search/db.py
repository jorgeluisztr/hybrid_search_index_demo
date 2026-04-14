from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row
from qdrant_client import QdrantClient

from .config import get_settings


@contextmanager
def get_postgres_connection() -> Iterator[psycopg.Connection]:
    settings = get_settings()
    connection = psycopg.connect(
        settings.postgres_dsn,
        autocommit=True,
        row_factory=dict_row,
    )
    try:
        yield connection
    finally:
        connection.close()


def get_qdrant_client() -> QdrantClient:
    settings = get_settings()
    return QdrantClient(url=settings.qdrant_url)

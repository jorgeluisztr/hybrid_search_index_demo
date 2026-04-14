from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    postgres_host: str = os.getenv("POSTGRES_HOST", "postgres")
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    postgres_db: str = os.getenv("POSTGRES_DB", "hybrid_search")
    postgres_user: str = os.getenv("POSTGRES_USER", "hybrid")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "hybrid_password")
    qdrant_url: str = os.getenv("QDRANT_URL", "http://qdrant:6333")
    qdrant_collection: str = os.getenv("QDRANT_COLLECTION", "articles")
    embedding_model: str = os.getenv(
        "EMBEDDING_MODEL",
        "sentence-transformers/all-MiniLM-L6-v2",
    )
    hybrid_rrf_k: int = int(os.getenv("HYBRID_RRF_K", "60"))
    lexical_weight: float = float(os.getenv("LEXICAL_WEIGHT", "0.55"))
    semantic_weight: float = float(os.getenv("SEMANTIC_WEIGHT", "0.45"))
    data_path: Path = BASE_DIR / "data" / "articles.json"
    schema_path: Path = BASE_DIR / "sql" / "schema.sql"

    @property
    def postgres_dsn(self) -> str:
        return (
            f"host={self.postgres_host} "
            f"port={self.postgres_port} "
            f"dbname={self.postgres_db} "
            f"user={self.postgres_user} "
            f"password={self.postgres_password}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

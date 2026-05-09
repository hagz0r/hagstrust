from __future__ import annotations

import os
from dataclasses import dataclass


DEFAULT_DB_URL = "postgresql+asyncpg://hagstrust:hagstrust@localhost:5432/hagstrust"
DEFAULT_QDRANT_URL = "http://localhost:6333"


@dataclass(frozen=True, slots=True)
class DBConfig:
    db_url: str
    qdrant_url: str
    qdrant_api_key: str | None = None
    echo_sql: bool = False
    pool_size: int = 10
    pool_max_overflow: int = 5


def default_db_config() -> DBConfig:
    return DBConfig(
        db_url=os.environ.get("HAGSTRUST_DB_URL", DEFAULT_DB_URL),
        qdrant_url=os.environ.get("HAGSTRUST_QDRANT_URL", DEFAULT_QDRANT_URL),
        qdrant_api_key=os.environ.get("HAGSTRUST_QDRANT_API_KEY"),
        echo_sql=os.environ.get("HAGSTRUST_DB_ECHO", "").lower() in {"1", "true"},
    )

from __future__ import annotations

import os
from dataclasses import dataclass


DEFAULT_DB_URL = "postgresql+asyncpg://hagstrust:hagstrust@localhost:5432/hagstrust"


@dataclass(frozen=True, slots=True)
class DBConfig:
    db_url: str
    echo_sql: bool = False
    pool_size: int = 10
    pool_max_overflow: int = 5


def default_db_config() -> DBConfig:
    return DBConfig(
        db_url=os.environ.get("HAGSTRUST_DB_URL", DEFAULT_DB_URL),
        echo_sql=os.environ.get("HAGSTRUST_DB_ECHO", "").lower() in {"1", "true"},
    )

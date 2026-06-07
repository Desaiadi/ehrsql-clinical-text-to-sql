"""Engine creation and small connection helpers.

We keep a single shared SQLAlchemy engine for the process. SQLAlchemy lets the
same code talk to SQLite (default, zero-setup) or PostgreSQL (production) just
by changing the connection URL in config.
"""
from __future__ import annotations

from functools import lru_cache

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine

import config
from src.database.schema import meta


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Return a process-wide SQLAlchemy engine built from config.DB_URL."""
    # future=True opts into SQLAlchemy 2.0 behaviour.
    return create_engine(config.DB_URL, future=True)


def get_reference_now(engine: Engine | None = None) -> str | None:
    """Return the dataset's reference 'now' timestamp as an ISO string.

    This is the anchor for relative time expressions like "last 24 hours".
    Returns None if the database has not been populated yet.
    """
    engine = engine or get_engine()
    try:
        with engine.connect() as conn:
            row = conn.execute(
                select(meta.c.value).where(meta.c.key == config.META_NOW_KEY)
            ).first()
            return row[0] if row else None
    except Exception:
        # Table may not exist before setup_db has run.
        return None

"""Run SQL against the warehouse and return pandas DataFrames.

Responsibilities (matching the project's "reproducible extraction layer"):
  * execute read-only SQL via SQLAlchemy + pandas.read_sql_query
  * reject anything that is not a single SELECT (safety)
  * cache results on disk keyed by a hash of the query (fast repeats)
  * log every query and its outcome to a JSONL file (auditability)
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

import config
from src.database.connection import get_engine

logger = logging.getLogger("ehrsql.extraction")

LOG_PATH = config.DATA_DIR / "query_log.jsonl"

# A statement is allowed only if it is a single read-only SELECT/WITH.
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|attach|pragma|"
    r"replace|grant|revoke)\b",
    re.IGNORECASE,
)


class UnsafeQueryError(ValueError):
    """Raised when a query is not a single read-only SELECT."""


@dataclass
class QueryResult:
    sql: str
    rows: pd.DataFrame = field(default_factory=pd.DataFrame)
    success: bool = True
    error: str | None = None
    cached: bool = False
    elapsed_ms: float = 0.0

    @property
    def n_rows(self) -> int:
        return len(self.rows)


def assert_read_only(sql: str) -> None:
    """Raise UnsafeQueryError unless `sql` is a single read-only statement."""
    stripped = sql.strip().rstrip(";").strip()
    if ";" in stripped:
        raise UnsafeQueryError("Multiple statements are not allowed.")
    if not re.match(r"^\s*(select|with)\b", stripped, re.IGNORECASE):
        raise UnsafeQueryError("Only SELECT queries are permitted.")
    if _FORBIDDEN.search(stripped):
        raise UnsafeQueryError("Query contains a forbidden keyword.")


def _cache_key(sql: str) -> str:
    norm = " ".join(sql.lower().split())
    return hashlib.sha256(norm.encode()).hexdigest()[:16]


def _log(record: dict[str, Any]) -> None:
    record["ts"] = datetime.now(timezone.utc).isoformat()
    try:
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
    except OSError:
        logger.warning("Could not write to query log at %s", LOG_PATH)


class QueryRunner:
    """Executes validated SELECTs into DataFrames, with caching and logging."""

    def __init__(self, engine: Engine | None = None, use_cache: bool = True):
        self.engine = engine or get_engine()
        self.use_cache = use_cache
        self.cache_dir: Path = config.CACHE_DIR

    def _read_cache(self, key: str) -> pd.DataFrame | None:
        path = self.cache_dir / f"{key}.parquet"
        if self.use_cache and path.exists():
            try:
                return pd.read_parquet(path)
            except Exception:
                return None
        return None

    def _write_cache(self, key: str, df: pd.DataFrame) -> None:
        if not self.use_cache:
            return
        try:
            df.to_parquet(self.cache_dir / f"{key}.parquet", index=False)
        except Exception:
            # Parquet engine (pyarrow/fastparquet) may be missing; caching is
            # an optimisation, so we degrade gracefully.
            logger.debug("Skipping cache write (no parquet engine).")

    def run(self, sql: str) -> QueryResult:
        """Validate, (maybe) serve from cache, execute, log, and return."""
        try:
            assert_read_only(sql)
        except UnsafeQueryError as exc:
            _log({"sql": sql, "success": False, "error": f"unsafe: {exc}"})
            return QueryResult(sql=sql, success=False, error=str(exc))

        key = _cache_key(sql)
        cached = self._read_cache(key)
        if cached is not None:
            _log({"sql": sql, "success": True, "rows": len(cached), "cached": True})
            return QueryResult(sql=sql, rows=cached, cached=True)

        start = time.perf_counter()
        try:
            with self.engine.connect() as conn:
                df = pd.read_sql_query(text(sql), conn)
            elapsed = (time.perf_counter() - start) * 1000
            self._write_cache(key, df)
            _log({"sql": sql, "success": True, "rows": len(df),
                  "elapsed_ms": round(elapsed, 1)})
            return QueryResult(sql=sql, rows=df, elapsed_ms=elapsed)
        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            _log({"sql": sql, "success": False, "error": str(exc)})
            return QueryResult(sql=sql, success=False, error=str(exc),
                               elapsed_ms=elapsed)

"""Shared, fail-closed rate limiting for Kavach API routes.

Supports two atomic backends with an identical protocol:
- `SqliteRateLimiter`: multi-thread & multi-process safe on a single host via
  SQLite `WAL` + `BEGIN IMMEDIATE` transactions (zero external services).
- `SupabaseRateLimiter`: multi-worker safe across deployments via atomic
  Postgres RPCs `public.consume_rate_limit` (single quota) and
  `public.consume_rate_limit_batch` (multi-quota, single `pg_catalog.now()`
  clock, deadlock-free canonical lock order, zero Redis required).

Security guarantees:
- Bucket keys hash identifiers (IP / authenticated `device_id`) with SHA-256 so
  raw client IPs and device IDs are not stored verbatim in rate-limit tables.
- Strict input validation matches SQL constraints (`bucket_key`, `window_seconds`,
  `limit`, `label`).
- Multi-quota checks never increment ANY quota when ANY check is exhausted.
- Fails closed by raising `RateLimitUnavailableError` (mapped to HTTP 503) when
  the configured backend is unreachable or errors — never silently degrades to
  an unshared in-memory dictionary.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import hashlib
import logging
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Optional, Protocol

from app.config import Settings

logger = logging.getLogger(__name__)

MIN_WINDOW_SECONDS = 1
MAX_WINDOW_SECONDS = 604_800  # 7 days
MIN_LIMIT = 1
MAX_LIMIT = 100_000
MAX_BUCKET_KEY_LEN = 128
MAX_BATCH_CHECKS = 5

_SCOPE_RE = re.compile(r"^[a-z0-9_]{1,64}$")
_BUCKET_KEY_RE = re.compile(r"^rl:[a-z0-9_]+:[0-9a-f]{32}$")


class RateLimitUnavailableError(RuntimeError):
    """Raised when the shared rate-limiter backend cannot be reached or fails."""


@dataclass(frozen=True)
class RateLimitCheck:
    """Single quota entry evaluated inside an atomic multi-quota batch."""

    label: str
    scope: str
    subject: str
    window_seconds: int
    limit: int
    detail: str


@dataclass(frozen=True)
class RateLimitDecision:
    """Result of atomically consuming one quota slot."""

    allowed: bool
    retry_after_seconds: int
    count: int
    limit: int


@dataclass(frozen=True)
class BatchRateLimitDecision:
    """Result of atomically checking and consuming multiple quota slots."""

    allowed: bool
    denied_label: Optional[str]
    retry_after_seconds: int
    current_count: Optional[int]


def make_bucket_key(scope: str, subject: str) -> str:
    """Build a fixed-length hashed bucket key without persisting raw IPs/IDs."""
    if not isinstance(scope, str) or not isinstance(subject, str):
        raise ValueError("scope and subject must be strings")
    clean_scope = scope.strip().lower()
    if not _SCOPE_RE.match(clean_scope):
        raise ValueError("scope must contain only lowercase letters, digits, and underscores")
    digest = hashlib.sha256(f"{clean_scope}:{subject.strip()}".encode("utf-8")).hexdigest()[:32]
    key = f"rl:{clean_scope}:{digest}"
    if len(key) > MAX_BUCKET_KEY_LEN or not _BUCKET_KEY_RE.match(key):
        raise ValueError("generated bucket key failed validation")
    return key


def validate_rate_limit_params(window_seconds: int, limit: int) -> tuple[int, int]:
    """Validate rate-limit bounds identically to the Postgres RPCs."""
    if isinstance(window_seconds, bool) or not isinstance(window_seconds, int):
        raise ValueError("window_seconds must be an integer")
    if window_seconds < MIN_WINDOW_SECONDS or window_seconds > MAX_WINDOW_SECONDS:
        raise ValueError(f"window_seconds must be between {MIN_WINDOW_SECONDS} and {MAX_WINDOW_SECONDS}")
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("limit must be an integer")
    if limit < MIN_LIMIT or limit > MAX_LIMIT:
        raise ValueError(f"limit must be between {MIN_LIMIT} and {MAX_LIMIT}")
    return window_seconds, limit


def _validate_batch_checks(checks: list[RateLimitCheck]) -> list[tuple[RateLimitCheck, str, int, int]]:
    if not isinstance(checks, list) or len(checks) < 1 or len(checks) > MAX_BATCH_CHECKS:
        raise ValueError(f"checks must be a list of 1..{MAX_BATCH_CHECKS} entries")
    validated: list[tuple[RateLimitCheck, str, int, int]] = []
    for item in checks:
        if not isinstance(item.label, str) or not _SCOPE_RE.match(item.label):
            raise ValueError("check label must match ^[a-z0-9_]{1,64}$")
        safe_window, safe_limit = validate_rate_limit_params(item.window_seconds, item.limit)
        bucket_key = make_bucket_key(item.scope, item.subject)
        validated.append((item, bucket_key, safe_window, safe_limit))
    return validated


def _window_bounds(now_ts: int, window_seconds: int) -> tuple[int, int]:
    safe_window, _ = validate_rate_limit_params(window_seconds, 1)
    window_start = (now_ts // safe_window) * safe_window
    expires_at = window_start + safe_window
    retry_after = min(safe_window, max(1, expires_at - now_ts))
    return window_start, retry_after


class RateLimiter(Protocol):
    """Protocol implemented by both SQLite and Supabase rate-limiter backends."""

    backend_name: str

    def consume(
        self,
        scope: str,
        subject: str,
        window_seconds: int,
        limit: int,
        now_ts: Optional[int] = None,
    ) -> RateLimitDecision: ...

    def consume_batch(
        self,
        checks: list[RateLimitCheck],
        now_ts: Optional[int] = None,
    ) -> BatchRateLimitDecision: ...


class SqliteRateLimiter:
    """Atomic fixed-window rate limiter backed by SQLite (`WAL` + `BEGIN IMMEDIATE`)."""

    backend_name = "sqlite"

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._last_prune_ts = 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("pragma busy_timeout = 10000")
        return conn

    def _init_schema(self) -> None:
        try:
            with self._lock, closing(self._connect()) as conn:
                conn.execute("pragma journal_mode = WAL")
                conn.execute(
                    """
                    create table if not exists rate_limit_buckets (
                        bucket_key text not null check (
                            length(bucket_key) between 1 and 128
                        ),
                        window_start integer not null check (window_start >= 0),
                        count integer not null default 0 check (count >= 0),
                        expires_at integer not null,
                        primary key (bucket_key, window_start),
                        check (expires_at > window_start)
                    )
                    """
                )
                conn.execute(
                    """
                    create index if not exists idx_rate_limit_expires_at
                        on rate_limit_buckets (expires_at)
                    """
                )
        except sqlite3.Error as exc:
            logger.error("SQLite rate-limiter init failed: %s", type(exc).__name__)
            raise RateLimitUnavailableError("Rate limiter unavailable.") from exc

    def _prune_expired(self, conn: sqlite3.Connection, current: int) -> None:
        if current - self._last_prune_ts >= 300:
            conn.execute(
                """
                delete from rate_limit_buckets
                where (bucket_key, window_start) in (
                    select bucket_key, window_start
                    from rate_limit_buckets
                    where expires_at < ?
                    limit 200
                )
                """,
                (current,),
            )
            self._last_prune_ts = current

    def consume(
        self,
        scope: str,
        subject: str,
        window_seconds: int,
        limit: int,
        now_ts: Optional[int] = None,
    ) -> RateLimitDecision:
        safe_window, safe_limit = validate_rate_limit_params(window_seconds, limit)
        current = int(time.time()) if now_ts is None else int(now_ts)
        if current < 0:
            raise ValueError("now_ts must be non-negative")
        window_start, retry_after = _window_bounds(current, safe_window)
        expires_at = window_start + safe_window
        bucket_key = make_bucket_key(scope, subject)

        try:
            with self._lock, closing(self._connect()) as conn:
                conn.execute("begin immediate")
                try:
                    conn.execute(
                        """
                        insert into rate_limit_buckets (
                            bucket_key, window_start, count, expires_at
                        ) values (?, ?, 1, ?)
                        on conflict (bucket_key, window_start)
                        do update set count = count + 1
                        """,
                        (bucket_key, window_start, expires_at),
                    )
                    row = conn.execute(
                        """
                        select count from rate_limit_buckets
                        where bucket_key = ? and window_start = ?
                        """,
                        (bucket_key, window_start),
                    ).fetchone()
                    self._prune_expired(conn, current)
                    conn.execute("commit")
                except Exception:
                    conn.execute("rollback")
                    raise
        except sqlite3.Error as exc:
            logger.error("SQLite rate-limiter error: %s", type(exc).__name__)
            raise RateLimitUnavailableError("Rate limiter unavailable.") from exc

        if row is None:
            raise RateLimitUnavailableError("Rate limiter unavailable.")
        count = int(row["count"])
        return RateLimitDecision(
            allowed=count <= safe_limit,
            retry_after_seconds=retry_after,
            count=count,
            limit=safe_limit,
        )

    def consume_batch(
        self,
        checks: list[RateLimitCheck],
        now_ts: Optional[int] = None,
    ) -> BatchRateLimitDecision:
        validated = _validate_batch_checks(checks)
        current = int(time.time()) if now_ts is None else int(now_ts)
        if current < 0:
            raise ValueError("now_ts must be non-negative")

        entries: list[tuple[str, str, int, int, int, int]] = []
        for item, bucket_key, safe_window, safe_limit in validated:
            window_start, retry_after = _window_bounds(current, safe_window)
            expires_at = window_start + safe_window
            entries.append((item.label, bucket_key, window_start, expires_at, safe_limit, retry_after))

        try:
            with self._lock, closing(self._connect()) as conn:
                conn.execute("begin immediate")
                try:
                    # 1. Evaluate all checks in caller priority order before mutating any row.
                    for label, bucket_key, window_start, _expires_at, safe_limit, retry_after in entries:
                        row = conn.execute(
                            """
                            select count from rate_limit_buckets
                            where bucket_key = ? and window_start = ?
                            """,
                            (bucket_key, window_start),
                        ).fetchone()
                        count = int(row["count"]) if row is not None else 0
                        if count >= safe_limit:
                            conn.execute("rollback")
                            return BatchRateLimitDecision(
                                allowed=False,
                                denied_label=label,
                                retry_after_seconds=retry_after,
                                current_count=count,
                            )

                    # 2. All quotas passed — increment every distinct bucket atomically.
                    seen: set[tuple[str, int]] = set()
                    for _label, bucket_key, window_start, expires_at, _safe_limit, _retry_after in entries:
                        pk = (bucket_key, window_start)
                        if pk in seen:
                            continue
                        seen.add(pk)
                        conn.execute(
                            """
                            insert into rate_limit_buckets (
                                bucket_key, window_start, count, expires_at
                            ) values (?, ?, 1, ?)
                            on conflict (bucket_key, window_start)
                            do update set count = count + 1
                            """,
                            (bucket_key, window_start, expires_at),
                        )
                    self._prune_expired(conn, current)
                    conn.execute("commit")
                except Exception:
                    conn.execute("rollback")
                    raise
        except sqlite3.Error as exc:
            logger.error("SQLite rate-limiter batch error: %s", type(exc).__name__)
            raise RateLimitUnavailableError("Rate limiter unavailable.") from exc

        return BatchRateLimitDecision(
            allowed=True,
            denied_label=None,
            retry_after_seconds=0,
            current_count=None,
        )


class SupabaseRateLimiter:
    """Atomic multi-worker rate limiter via Postgres RPCs using Postgres `now()`."""

    backend_name = "supabase"

    def __init__(self, settings: Settings, client: Any = None):
        if client is not None:
            self._client = client
        else:
            if not settings.supabase_url or not settings.supabase_service_role_key:
                raise RateLimitUnavailableError("Supabase rate limiter is not configured.")
            from supabase import create_client

            self._client = create_client(settings.supabase_url, settings.supabase_service_role_key)

    def consume(
        self,
        scope: str,
        subject: str,
        window_seconds: int,
        limit: int,
        now_ts: Optional[int] = None,
    ) -> RateLimitDecision:
        _ = now_ts  # Ignored: PostgreSQL now() is the authoritative clock across workers.
        safe_window, safe_limit = validate_rate_limit_params(window_seconds, limit)
        bucket_key = make_bucket_key(scope, subject)

        try:
            response = self._client.rpc(
                "consume_rate_limit",
                {
                    "p_bucket_key": bucket_key,
                    "p_window_seconds": safe_window,
                    "p_limit": safe_limit,
                },
            ).execute()
            payload = response.data
        except Exception as exc:  # noqa: BLE001 — fail closed without leaking internals
            logger.error("Supabase rate-limiter RPC failed: %s", type(exc).__name__)
            raise RateLimitUnavailableError("Rate limiter unavailable.") from exc

        if isinstance(payload, list):
            payload = payload[0] if payload else None
        if not isinstance(payload, dict):
            logger.error("Supabase rate-limiter returned unexpected payload type")
            raise RateLimitUnavailableError("Rate limiter unavailable.")

        allowed = payload.get("allowed")
        count = payload.get("current_count")
        retry_after = payload.get("retry_after_seconds")
        if (
            not isinstance(allowed, bool)
            or isinstance(count, bool)
            or not isinstance(count, int)
            or count < 0
            or isinstance(retry_after, bool)
            or not isinstance(retry_after, int)
        ):
            logger.error("Supabase rate-limiter returned malformed decision payload")
            raise RateLimitUnavailableError("Rate limiter unavailable.")

        bounded_retry = min(safe_window, max(1, retry_after))
        return RateLimitDecision(
            allowed=allowed,
            retry_after_seconds=bounded_retry,
            count=count,
            limit=safe_limit,
        )

    def consume_batch(
        self,
        checks: list[RateLimitCheck],
        now_ts: Optional[int] = None,
    ) -> BatchRateLimitDecision:
        _ = now_ts  # Ignored: PostgreSQL now() is the sole authoritative clock.
        validated = _validate_batch_checks(checks)
        rpc_checks = [
            {
                "label": item.label,
                "bucket_key": bucket_key,
                "window_seconds": safe_window,
                "limit": safe_limit,
            }
            for item, bucket_key, safe_window, safe_limit in validated
        ]
        max_window_by_label = {item.label: safe_window for item, _k, safe_window, _l in validated}

        try:
            response = self._client.rpc(
                "consume_rate_limit_batch",
                {"p_checks": rpc_checks},
            ).execute()
            payload = response.data
        except Exception as exc:  # noqa: BLE001 — fail closed without leaking internals
            logger.error("Supabase batch rate-limiter RPC failed: %s", type(exc).__name__)
            raise RateLimitUnavailableError("Rate limiter unavailable.") from exc

        if isinstance(payload, list):
            payload = payload[0] if payload else None
        if not isinstance(payload, dict):
            logger.error("Supabase batch rate-limiter returned unexpected payload type")
            raise RateLimitUnavailableError("Rate limiter unavailable.")

        allowed = payload.get("allowed")
        denied_label = payload.get("denied_label")
        current_count = payload.get("current_count")
        retry_after = payload.get("retry_after_seconds")

        if not isinstance(allowed, bool):
            logger.error("Supabase batch rate-limiter returned invalid allowed flag")
            raise RateLimitUnavailableError("Rate limiter unavailable.")

        if allowed:
            return BatchRateLimitDecision(
                allowed=True,
                denied_label=None,
                retry_after_seconds=0,
                current_count=None,
            )

        if (
            not isinstance(denied_label, str)
            or denied_label not in max_window_by_label
            or isinstance(retry_after, bool)
            or not isinstance(retry_after, int)
        ):
            logger.error("Supabase batch rate-limiter returned malformed denial payload")
            raise RateLimitUnavailableError("Rate limiter unavailable.")

        if current_count is not None and (
            isinstance(current_count, bool) or not isinstance(current_count, int) or current_count < 0
        ):
            logger.error("Supabase batch rate-limiter returned malformed count payload")
            raise RateLimitUnavailableError("Rate limiter unavailable.")

        max_window = max_window_by_label[denied_label]
        bounded_retry = min(max_window, max(1, retry_after))
        return BatchRateLimitDecision(
            allowed=False,
            denied_label=denied_label,
            retry_after_seconds=bounded_retry,
            current_count=current_count,
        )


def create_rate_limiter(
    settings: Settings,
    supabase_client: Any = None,
) -> Optional[RateLimiter]:
    """Create the appropriate shared rate limiter for the active deployment."""
    if not settings.rate_limit_enabled:
        return None
    if settings.has_supabase_config:
        return SupabaseRateLimiter(settings, client=supabase_client)
    return SqliteRateLimiter(settings.local_db_path)

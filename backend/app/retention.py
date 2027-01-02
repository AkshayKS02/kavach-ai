"""90-day data retention helpers and dry-run-first purge runner (Phase 1I.1 / 1I.3).

Never scheduled automatically against production. Production execution requires
explicit operator invocation with `--execute --confirm PURGE-EXPIRED-SCANS`
(plus `--allow-supabase` when targeting Supabase).
Audit outputs contain aggregate counts and ISO cutoff timestamps only — never
raw device IDs, document titles, quotes, tokens, or signed URLs.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.db import ScanStore, StorageError

DEFAULT_RETENTION_DAYS = 90
PURGE_CONFIRMATION_TOKEN = "PURGE-EXPIRED-SCANS"


@dataclass(frozen=True)
class PurgeAuditReport:
    """Non-PII audit summary emitted by dry-run or live retention purges."""

    dry_run: bool
    backend: str
    retention_days: int
    cutoff_utc: str
    candidates_found: int
    oldest_candidate_utc: Optional[str]
    newest_candidate_utc: Optional[str]
    would_delete_blobs: int
    deleted_scans: int
    deleted_blobs: int
    failed_scans: int
    skipped_invalid_keys: int
    skipped_invalid_timestamps: int

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso_utc(dt: datetime) -> str:
    return _ensure_utc(dt).isoformat().replace("+00:00", "Z")


def compute_retention_cutoff(
    retention_days: int = DEFAULT_RETENTION_DAYS,
    now: Optional[datetime] = None,
) -> datetime:
    """Return UTC timestamp boundary; scans with `created_at <= cutoff` are expired."""
    if isinstance(retention_days, bool) or not isinstance(retention_days, int) or retention_days < 1:
        raise ValueError("retention_days must be a positive integer")
    current = _ensure_utc(now or datetime.now(timezone.utc))
    return current - timedelta(days=retention_days)


def is_scan_expired(created_at: datetime, cutoff: datetime) -> bool:
    """Return True when a scan's creation timestamp is at or before `cutoff`."""
    return _ensure_utc(created_at) <= _ensure_utc(cutoff)


def purge_expired_scans(
    store: ScanStore,
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    now: Optional[datetime] = None,
    dry_run: bool = True,
    limit: int = 100,
) -> PurgeAuditReport:
    """Inspect (dry-run by default) or delete scans older than `retention_days`."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    cutoff = compute_retention_cutoff(retention_days=retention_days, now=now)
    candidates = store.list_expired_scans(cutoff, limit=limit)
    skipped_invalid_timestamps = int(getattr(store, "last_skipped_invalid_timestamps", 0) or 0)

    oldest: Optional[str] = None
    newest: Optional[str] = None
    would_delete_blobs = 0
    if candidates:
        sorted_times = sorted(_ensure_utc(c.created_at) for c in candidates)
        oldest = _iso_utc(sorted_times[0])
        newest = _iso_utc(sorted_times[-1])
        would_delete_blobs = sum(max(0, int(c.blob_count)) for c in candidates)

    deleted_scans = 0
    deleted_blobs = 0
    failed_scans = 0
    skipped_invalid_keys = 0

    if not dry_run:
        for candidate in candidates:
            if not is_scan_expired(candidate.created_at, cutoff):
                continue
            try:
                res = store.delete_scan(candidate.id, candidate.device_id)
                if res.deleted:
                    deleted_scans += 1
                    deleted_blobs += res.deleted_blobs
                    skipped_invalid_keys += res.skipped_invalid_keys
            except StorageError:
                failed_scans += 1

    return PurgeAuditReport(
        dry_run=dry_run,
        backend=getattr(store, "backend_name", "unknown"),
        retention_days=retention_days,
        cutoff_utc=_iso_utc(cutoff),
        candidates_found=len(candidates),
        oldest_candidate_utc=oldest,
        newest_candidate_utc=newest,
        would_delete_blobs=would_delete_blobs,
        deleted_scans=deleted_scans,
        deleted_blobs=deleted_blobs,
        failed_scans=failed_scans,
        skipped_invalid_keys=skipped_invalid_keys,
        skipped_invalid_timestamps=skipped_invalid_timestamps,
    )

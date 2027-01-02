"""Persistence & private media storage abstraction for Kavach.

Supports two backends with an identical interface:
- `SupabaseScanStore`: Postgres `public.scans` + private Storage buckets
  (`scan-images` max 5 MB, `kannada-audio` max 10 MB) returning short-lived
  signed URLs. Never exposes `SUPABASE_SERVICE_ROLE_KEY`.
- `LocalScanStore`: Automatic SQLite + local-disk fallback when Supabase env
  vars are unset so tests and local dev run cleanly with zero credentials.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import io
import json
import logging
from pathlib import Path
import re
import secrets
import sqlite3
import threading
from typing import Any, Optional, Protocol
import uuid

from PIL import Image, ImageOps

from app.auth import DeviceRecord, build_local_media_signature
from app.config import Settings
from app.schemas import (
    BusinessProfile,
    CostBreakdown,
    DocType,
    FieldConfidence,
    Finding,
    ScanReport,
    ScanSummary,
)

# Zero-migration persistence envelope key inside `scans.cost_breakdown` JSONB
# so `ScanReport.field_confidences` survives reloads on both SQLite and live
# Supabase without altering the production table schema. Stripped on read before
# validating `CostBreakdown` (extra="forbid").
_FIELD_CONFIDENCES_ENVELOPE_KEY = "_field_confidences"


def _encode_cost_breakdown_envelope(report: ScanReport) -> dict[str, Any]:
    payload = report.cost_breakdown.model_dump(mode="json")
    if report.field_confidences:
        payload[_FIELD_CONFIDENCES_ENVELOPE_KEY] = [
            fc.model_dump(mode="json") for fc in report.field_confidences
        ]
    return payload


def _decode_cost_breakdown_envelope(raw: Any) -> tuple[CostBreakdown, list[FieldConfidence]]:
    if isinstance(raw, str):
        parsed: dict[str, Any] = json.loads(raw)
    elif isinstance(raw, dict):
        parsed = dict(raw)
    else:
        raise ValueError("cost_breakdown must be a JSON object")
    raw_confs = parsed.pop(_FIELD_CONFIDENCES_ENVELOPE_KEY, None)
    cost_breakdown = CostBreakdown.model_validate(parsed)
    field_confidences: list[FieldConfidence] = []
    if isinstance(raw_confs, list):
        field_confidences = [FieldConfidence.model_validate(item) for item in raw_confs]
    return cost_breakdown, field_confidences

logger = logging.getLogger(__name__)

IMAGE_BUCKET = "scan-images"
AUDIO_BUCKET = "kannada-audio"
ALLOWED_BUCKETS = frozenset({IMAGE_BUCKET, AUDIO_BUCKET})

MAX_STORAGE_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB (`scan-images` bucket ceiling)
MAX_STORAGE_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB (`kannada-audio` bucket ceiling)
MAX_STORAGE_IMAGE_WIDTH = 1600

_SAFE_SEGMENT_RE = re.compile(r"\A[A-Za-z0-9._-]+\Z")
_ALLOWED_IMAGE_FORMATS = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}


class StorageError(RuntimeError):
    """Raised when media compression, upload, or persistence fails."""


class DeviceConflictError(StorageError):
    """Raised on duplicate device registration or concurrent token-rotation conflict."""


class DeviceRevokedError(StorageError):
    """Raised when attempting to persist a scan for a revoked device."""


@dataclass(frozen=True)
class PreparedBlob:
    """Validated/compressed binary object ready for storage upload."""

    data: bytes
    content_type: str
    extension: str


@dataclass(frozen=True)
class ScanDeleteResult:
    """Result of deleting one owned scan and its private storage objects."""

    deleted: bool
    deleted_blobs: int = 0
    failed_blobs: int = 0
    skipped_invalid_keys: int = 0


@dataclass(frozen=True)
class ExpiredScanCandidate:
    """Minimal metadata for dry-run and retention purge execution (no PII/content)."""

    id: str
    device_id: str
    created_at: datetime
    blob_count: int


def is_owned_storage_key(key: Any, device_id: str, scan_id: str) -> bool:
    """Strictly verify a storage key matches `{device_id}/{scan_id}/{filename}`.

    Rejects newlines, carriage returns, tabs, control chars, leading/trailing
    whitespace, alternate separators, traversal segments, and foreign IDs.
    """
    if not isinstance(key, str) or not key:
        return False
    if "\\" in key or any(ord(ch) < 32 or ord(ch) == 127 for ch in key):
        return False
    if key != key.strip():
        return False
    parts = key.split("/")
    if len(parts) != 3:
        return False
    owner, sid, filename = parts
    try:
        safe_owner = sanitize_path_segment(device_id, "device_id")
        safe_scan = sanitize_path_segment(scan_id, "scan_id")
    except ValueError:
        return False
    if owner != safe_owner or sid != safe_scan:
        return False
    if not filename or len(filename) > 128:
        return False
    if filename in (".", "..") or ".." in filename or filename.startswith("-"):
        return False
    if not _SAFE_SEGMENT_RE.match(filename):
        return False
    return True


def _collect_owned_scan_keys(
    device_id: str,
    scan_id: str,
    image_keys: list[str],
    summary_key: Optional[str],
    raw_findings: list[dict[str, Any]],
) -> tuple[dict[str, list[str]], int]:
    """Group deduplicated, ownership-validated object keys by bucket."""
    by_bucket: dict[str, list[str]] = {IMAGE_BUCKET: [], AUDIO_BUCKET: []}
    seen: set[tuple[str, str]] = set()
    skipped = 0

    def _add(bucket: str, key: Any) -> None:
        nonlocal skipped
        if key is None or key == "":
            return
        if not is_owned_storage_key(key, device_id, scan_id):
            skipped += 1
            return
        pair = (bucket, key)
        if pair not in seen:
            seen.add(pair)
            by_bucket[bucket].append(key)

    for key in image_keys:
        _add(IMAGE_BUCKET, key)
    _add(AUDIO_BUCKET, summary_key)
    for item in raw_findings:
        if isinstance(item, dict):
            _add(AUDIO_BUCKET, item.get("audio_url"))

    return by_bucket, skipped


def sanitize_path_segment(value: str, field_name: str = "identifier") -> str:
    """Validate an identifier so storage object keys cannot traverse paths."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 128:
        raise ValueError(f"{field_name} must be between 1 and 128 characters")
    if cleaned in (".", "..") or ".." in cleaned:
        raise ValueError(f"{field_name} contains disallowed path characters")
    if not _SAFE_SEGMENT_RE.match(cleaned):
        raise ValueError(
            f"{field_name} may contain only letters, digits, dots, underscores, and hyphens"
        )
    return cleaned


def validate_device_id(value: str) -> str:
    """Validate and normalize an anonymous client device_id."""
    return sanitize_path_segment(value, field_name="device_id")


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    """Convert any Pillow image mode safely to opaque RGB for JPEG encoding."""
    if image.mode == "RGB":
        return image
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return image.convert("RGB")


def compress_image_for_storage(
    data: bytes,
    max_bytes: int = MAX_STORAGE_IMAGE_BYTES,
    max_width: int = MAX_STORAGE_IMAGE_WIDTH,
) -> PreparedBlob:
    """Ensure uploaded image conforms to `scan-images` format and <= 5 MB limit."""
    if not data:
        raise ValueError("image bytes are empty")

    try:
        with Image.open(io.BytesIO(data)) as raw_img:
            img_format = (raw_img.format or "").upper()
            if len(data) <= max_bytes and img_format in _ALLOWED_IMAGE_FORMATS:
                mime_type, ext = _ALLOWED_IMAGE_FORMATS[img_format]
                return PreparedBlob(data=data, content_type=mime_type, extension=ext)

            transposed = ImageOps.exif_transpose(raw_img)
            rgb_img = _flatten_to_rgb(transposed)

            if rgb_img.width > max_width:
                scale = max_width / float(rgb_img.width)
                new_height = max(1, int(round(rgb_img.height * scale)))
                rgb_img = rgb_img.resize((max_width, new_height), Image.Resampling.LANCZOS)

            current = rgb_img
            for _ in range(4):
                for quality in (85, 75, 65, 55, 45):
                    out = io.BytesIO()
                    current.save(out, format="JPEG", quality=quality, optimize=True)
                    encoded = out.getvalue()
                    if len(encoded) <= max_bytes:
                        return PreparedBlob(
                            data=encoded,
                            content_type="image/jpeg",
                            extension="jpg",
                        )
                next_w = max(320, int(current.width * 0.8))
                next_h = max(320, int(current.height * 0.8))
                if next_w == current.width and next_h == current.height:
                    break
                current = current.resize((next_w, next_h), Image.Resampling.LANCZOS)
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise StorageError("Failed to prepare image for storage") from exc

    raise StorageError(f"Image could not be compressed under {max_bytes} bytes")


def _utc_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    raise ValueError(f"Unsupported timestamp value: {type(value).__name__}")


def _is_valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except (ValueError, TypeError):
        return False


class ScanStore(Protocol):
    """Protocol implemented by both Supabase and local SQLite fallback stores."""

    backend_name: str

    def save_scan(
        self,
        report: ScanReport,
        image_blobs: list[PreparedBlob],
        summary_audio: Optional[PreparedBlob],
        finding_audios: dict[str, PreparedBlob],
        base_url: Optional[str] = None,
        require_active_device: bool = False,
    ) -> ScanReport: ...

    def list_scans(self, device_id: str) -> list[ScanSummary]: ...

    def get_scan(
        self,
        scan_id: str,
        device_id: str,
        base_url: Optional[str] = None,
    ) -> Optional[ScanReport]: ...

    def register_device(self, device_id: str, token_hash: str) -> DeviceRecord: ...

    def get_device_by_token_hash(self, token_hash: str) -> Optional[DeviceRecord]: ...

    def rotate_device_token(
        self,
        device_id: str,
        expected_token_hash: str,
        new_token_hash: str,
    ) -> DeviceRecord: ...

    def revoke_device(self, device_id: str) -> bool: ...

    def is_device_active(self, device_id: str) -> bool: ...

    def delete_scan(self, scan_id: str, device_id: str) -> ScanDeleteResult: ...

    def list_expired_scans(
        self,
        cutoff: datetime,
        limit: int = 100,
    ) -> list[ExpiredScanCandidate]: ...


def _prepare_storage_keys(
    report: ScanReport,
    image_blobs: list[PreparedBlob],
    summary_audio: Optional[PreparedBlob],
    finding_audios: dict[str, PreparedBlob],
) -> tuple[list[tuple[str, PreparedBlob]], Optional[tuple[str, PreparedBlob]], dict[str, tuple[str, PreparedBlob]]]:
    safe_device = sanitize_path_segment(report.device_id, "device_id")
    safe_scan = sanitize_path_segment(report.id, "scan_id")

    image_entries: list[tuple[str, PreparedBlob]] = []
    for idx, blob in enumerate(image_blobs, start=1):
        if len(blob.data) > MAX_STORAGE_IMAGE_BYTES:
            raise StorageError("Compressed image exceeds 5 MB bucket limit")
        key = f"{safe_device}/{safe_scan}/page-{idx}.{blob.extension}"
        image_entries.append((key, blob))

    summary_entry: Optional[tuple[str, PreparedBlob]] = None
    if summary_audio is not None:
        if len(summary_audio.data) > MAX_STORAGE_AUDIO_BYTES:
            logger.warning("Skipping summary audio exceeding 10 MB bucket limit")
        else:
            key = f"{safe_device}/{safe_scan}/summary-kn.{summary_audio.extension}"
            summary_entry = (key, summary_audio)

    finding_entries: dict[str, tuple[str, PreparedBlob]] = {}
    for finding_id, blob in finding_audios.items():
        if len(blob.data) > MAX_STORAGE_AUDIO_BYTES:
            continue
        safe_finding = sanitize_path_segment(finding_id, "finding_id")
        key = f"{safe_device}/{safe_scan}/{safe_finding}-kn.{blob.extension}"
        finding_entries[finding_id] = (key, blob)

    return image_entries, summary_entry, finding_entries


class LocalScanStore:
    """SQLite + local-disk fallback matching the `public.scans` schema."""

    backend_name = "local"

    def __init__(
        self,
        db_path: Path,
        storage_dir: Path,
        public_base_url: Optional[str] = None,
        signed_url_ttl_seconds: int = 1800,
        media_signing_secret: Optional[str] = None,
    ):
        self.db_path = Path(db_path)
        self.storage_dir = Path(storage_dir).resolve()
        self.public_base_url = public_base_url.rstrip("/") if public_base_url else None
        self._signed_url_ttl = max(1, int(signed_url_ttl_seconds))
        self._media_signing_secret = media_signing_secret or secrets.token_urlsafe(32)
        self._lock = threading.Lock()
        self.last_skipped_invalid_timestamps = 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, closing(self._connect()) as conn:
            conn.execute(
                """
                create table if not exists scans (
                    id text primary key,
                    device_id text not null,
                    title text not null,
                    doc_type text not null,
                    business_profile text not null,
                    created_at text not null,
                    image_urls text not null,
                    audio_summary_url text,
                    audio_summary_text_en text not null,
                    audio_summary_text_kn text not null,
                    cost_breakdown text not null,
                    findings text not null,
                    walk_away_count integer not null,
                    missing_count integer not null,
                    true_monthly_cost real not null,
                    status_badge text not null
                )
                """
            )
            conn.execute(
                """
                create index if not exists idx_scans_device_created_at
                    on scans (device_id, created_at desc)
                """
            )
            conn.execute(
                """
                create table if not exists devices (
                    device_id text primary key,
                    token_hash text not null unique,
                    created_at text not null,
                    last_seen_at text not null,
                    rotated_at text,
                    revoked_at text,
                    user_id text
                )
                """
            )
            conn.commit()

    def _media_url(
        self,
        bucket: str,
        key: str,
        device_id: str,
        base_url: Optional[str],
    ) -> str:
        _ = device_id
        prefix = (self.public_base_url or (base_url.rstrip("/") if base_url else "")).rstrip("/")
        exp, sig = build_local_media_signature(
            bucket=bucket,
            key=key,
            ttl_seconds=self._signed_url_ttl,
            secret=self._media_signing_secret,
        )
        path = f"/api/media/{bucket}/{key}?exp={exp}&sig={sig}"
        return f"{prefix}{path}" if prefix else path

    def _write_blob(self, bucket: str, key: str, blob: PreparedBlob) -> Path:
        bucket_root = (self.storage_dir / bucket).resolve()
        target = (bucket_root / key).resolve()
        if not target.is_relative_to(bucket_root):
            raise StorageError("Invalid storage object path")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Exclusive creation guarantees we never overwrite an existing valid scan blob.
            with open(target, "xb") as fh:
                fh.write(blob.data)
        except FileExistsError as exc:
            raise StorageError("Scan storage object already exists") from exc
        except Exception:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return target

    def resolve_media_path(
        self,
        bucket: str,
        device_id: str,
        scan_id: str,
        filename: str,
    ) -> Optional[Path]:
        """Resolve a local media path safely with strict path-traversal protection."""
        if bucket not in ALLOWED_BUCKETS:
            return None
        try:
            safe_device = sanitize_path_segment(device_id, "device_id")
            safe_scan = sanitize_path_segment(scan_id, "scan_id")
            safe_file = sanitize_path_segment(filename, "filename")
        except ValueError:
            return None

        bucket_root = (self.storage_dir / bucket).resolve()
        candidate = (bucket_root / safe_device / safe_scan / safe_file).resolve()
        if not candidate.is_relative_to(bucket_root):
            return None
        if not candidate.is_file():
            return None
        return candidate

    def save_scan(
        self,
        report: ScanReport,
        image_blobs: list[PreparedBlob],
        summary_audio: Optional[PreparedBlob],
        finding_audios: dict[str, PreparedBlob],
        base_url: Optional[str] = None,
        require_active_device: bool = False,
    ) -> ScanReport:
        image_entries, summary_entry, finding_entries = _prepare_storage_keys(
            report, image_blobs, summary_audio, finding_audios
        )

        # Fail fast on duplicate scan IDs or revoked device before writing any blobs.
        with self._lock, closing(self._connect()) as conn:
            if require_active_device:
                dev_row = conn.execute(
                    "select revoked_at from devices where device_id = ? limit 1",
                    (report.device_id,),
                ).fetchone()
                if dev_row is None or dev_row["revoked_at"] is not None:
                    raise DeviceRevokedError("Device has been revoked.")
            exists = conn.execute(
                "select 1 from scans where id = ? limit 1",
                (report.id,),
            ).fetchone()
        if exists is not None:
            raise StorageError("Scan ID already exists")

        written_paths: list[Path] = []
        image_keys: list[str] = []
        try:
            for key, blob in image_entries:
                written_paths.append(self._write_blob(IMAGE_BUCKET, key, blob))
                image_keys.append(key)

            summary_key: Optional[str] = None
            if summary_entry is not None:
                summary_key, blob = summary_entry
                written_paths.append(self._write_blob(AUDIO_BUCKET, summary_key, blob))

            stored_findings: list[Finding] = []
            resolved_findings: list[Finding] = []
            for finding in report.findings:
                if finding.id in finding_entries:
                    f_key, f_blob = finding_entries[finding.id]
                    written_paths.append(self._write_blob(AUDIO_BUCKET, f_key, f_blob))
                    stored_findings.append(finding.model_copy(update={"audio_url": f_key}))
                    resolved_findings.append(
                        finding.model_copy(
                            update={
                                "audio_url": self._media_url(
                                    AUDIO_BUCKET, f_key, report.device_id, base_url
                                )
                            }
                        )
                    )
                else:
                    stored_findings.append(finding.model_copy(update={"audio_url": None}))
                    resolved_findings.append(finding.model_copy(update={"audio_url": None}))

            summary = ScanSummary.from_report(report)
            created_iso = _utc_iso(report.created_at)

            with self._lock, closing(self._connect()) as conn:
                conn.execute("begin immediate")
                try:
                    if require_active_device:
                        dev_row = conn.execute(
                            "select revoked_at from devices where device_id = ? limit 1",
                            (report.device_id,),
                        ).fetchone()
                        if dev_row is None or dev_row["revoked_at"] is not None:
                            raise DeviceRevokedError("Device has been revoked.")
                    conn.execute(
                        """
                        insert into scans (
                            id, device_id, title, doc_type, business_profile, created_at,
                            image_urls, audio_summary_url, audio_summary_text_en,
                            audio_summary_text_kn, cost_breakdown, findings,
                            walk_away_count, missing_count, true_monthly_cost, status_badge
                        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            report.id,
                            report.device_id,
                            report.title,
                            report.doc_type.value,
                            report.business_profile.value,
                            created_iso,
                            json.dumps(image_keys),
                            summary_key,
                            report.audio_summary_text_en,
                            report.audio_summary_text_kn,
                            json.dumps(_encode_cost_breakdown_envelope(report)),
                            json.dumps([f.model_dump(mode="json") for f in stored_findings]),
                            summary.walk_away_count,
                            summary.missing_count,
                            summary.true_monthly_cost,
                            summary.status_badge.value,
                        ),
                    )
                    conn.execute("commit")
                except Exception:
                    conn.execute("rollback")
                    raise
        except Exception as exc:
            for path in written_paths:
                try:
                    path.unlink(missing_ok=True)
                except OSError as cleanup_exc:
                    logger.warning(
                        "Failed to clean up local blob for scan %s: %s",
                        report.id,
                        type(cleanup_exc).__name__,
                    )
            if isinstance(exc, StorageError):
                raise
            logger.error("Local save_scan failed for scan %s: %s", report.id, type(exc).__name__)
            raise StorageError("Failed to persist scan") from exc

        return report.model_copy(
            update={
                "image_urls": [
                    self._media_url(IMAGE_BUCKET, key, report.device_id, base_url)
                    for key in image_keys
                ],
                "audio_summary_url": (
                    self._media_url(AUDIO_BUCKET, summary_key, report.device_id, base_url)
                    if summary_key
                    else None
                ),
                "findings": resolved_findings,
            }
        )

    def list_scans(self, device_id: str) -> list[ScanSummary]:
        clean_device = validate_device_id(device_id)
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                """
                select id, title, doc_type, created_at,
                       walk_away_count, missing_count, true_monthly_cost, status_badge
                from scans
                where device_id = ?
                order by created_at desc, rowid desc
                """,
                (clean_device,),
            ).fetchall()

        summaries: list[ScanSummary] = []
        for row in rows:
            summaries.append(
                ScanSummary(
                    id=row["id"],
                    title=row["title"],
                    doc_type=DocType(row["doc_type"]),
                    created_at=_parse_dt(row["created_at"]),
                    walk_away_count=int(row["walk_away_count"]),
                    missing_count=int(row["missing_count"]),
                    true_monthly_cost=float(row["true_monthly_cost"]),
                    status_badge=row["status_badge"],
                )
            )
        return summaries

    def get_scan(
        self,
        scan_id: str,
        device_id: str,
        base_url: Optional[str] = None,
    ) -> Optional[ScanReport]:
        clean_device = validate_device_id(device_id)
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute(
                """
                select * from scans
                where id = ? and device_id = ?
                """,
                (scan_id, clean_device),
            ).fetchone()

        if row is None:
            return None

        image_keys: list[str] = json.loads(row["image_urls"] or "[]")
        summary_key: Optional[str] = row["audio_summary_url"]
        raw_findings: list[dict[str, Any]] = json.loads(row["findings"] or "[]")

        resolved_findings: list[Finding] = []
        for item in raw_findings:
            finding = Finding.model_validate(item)
            audio_key = finding.audio_url
            resolved_url = (
                self._media_url(AUDIO_BUCKET, audio_key, clean_device, base_url)
                if audio_key
                else None
            )
            resolved_findings.append(finding.model_copy(update={"audio_url": resolved_url}))

        cost_breakdown, field_confidences = _decode_cost_breakdown_envelope(row["cost_breakdown"])
        return ScanReport(
            id=row["id"],
            device_id=row["device_id"],
            title=row["title"],
            doc_type=DocType(row["doc_type"]),
            business_profile=BusinessProfile(row["business_profile"]),
            created_at=_parse_dt(row["created_at"]),
            image_urls=[
                self._media_url(IMAGE_BUCKET, key, clean_device, base_url)
                for key in image_keys
            ],
            audio_summary_url=(
                self._media_url(AUDIO_BUCKET, summary_key, clean_device, base_url)
                if summary_key
                else None
            ),
            audio_summary_text_en=row["audio_summary_text_en"],
            audio_summary_text_kn=row["audio_summary_text_kn"],
            cost_breakdown=cost_breakdown,
            findings=resolved_findings,
            field_confidences=field_confidences,
        )

    def _row_to_device(self, row: sqlite3.Row) -> DeviceRecord:
        return DeviceRecord(
            device_id=row["device_id"],
            token_hash=row["token_hash"],
            created_at=_parse_dt(row["created_at"]),
            last_seen_at=_parse_dt(row["last_seen_at"]),
            rotated_at=_parse_dt(row["rotated_at"]) if row["rotated_at"] else None,
            revoked_at=_parse_dt(row["revoked_at"]) if row["revoked_at"] else None,
            user_id=row["user_id"],
        )

    def register_device(self, device_id: str, token_hash: str) -> DeviceRecord:
        clean_device = validate_device_id(device_id)
        now_dt = datetime.now(timezone.utc)
        now_iso = _utc_iso(now_dt)
        try:
            with self._lock, closing(self._connect()) as conn:
                conn.execute(
                    """
                    insert into devices (
                        device_id, token_hash, created_at, last_seen_at,
                        rotated_at, revoked_at, user_id
                    ) values (?, ?, ?, ?, null, null, null)
                    """,
                    (clean_device, token_hash, now_iso, now_iso),
                )
                conn.commit()
        except sqlite3.IntegrityError as exc:
            raise DeviceConflictError("Device ID or token already exists") from exc
        except sqlite3.Error as exc:
            raise StorageError("Failed to register device") from exc
        return DeviceRecord(
            device_id=clean_device,
            token_hash=token_hash,
            created_at=now_dt,
            last_seen_at=now_dt,
        )

    def get_device_by_token_hash(self, token_hash: str) -> Optional[DeviceRecord]:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute(
                "select * from devices where token_hash = ? limit 1",
                (token_hash,),
            ).fetchone()
        return self._row_to_device(row) if row is not None else None

    def rotate_device_token(
        self,
        device_id: str,
        expected_token_hash: str,
        new_token_hash: str,
    ) -> DeviceRecord:
        clean_device = validate_device_id(device_id)
        now_iso = _utc_iso(datetime.now(timezone.utc))
        try:
            with self._lock, closing(self._connect()) as conn:
                cur = conn.execute(
                    """
                    update devices
                    set token_hash = ?, rotated_at = ?, last_seen_at = ?
                    where device_id = ? and token_hash = ? and revoked_at is null
                    """,
                    (new_token_hash, now_iso, now_iso, clean_device, expected_token_hash),
                )
                if cur.rowcount != 1:
                    raise DeviceConflictError("Device token rotation conflict or device revoked")
                row = conn.execute(
                    "select * from devices where device_id = ? limit 1",
                    (clean_device,),
                ).fetchone()
                conn.commit()
        except DeviceConflictError:
            raise
        except sqlite3.IntegrityError as exc:
            raise DeviceConflictError("New device token conflicts with existing record") from exc
        except sqlite3.Error as exc:
            raise StorageError("Failed to rotate device token") from exc
        if row is None:
            raise DeviceConflictError("Device not found after rotation")
        return self._row_to_device(row)

    def is_device_active(self, device_id: str) -> bool:
        clean_device = validate_device_id(device_id)
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute(
                "select revoked_at from devices where device_id = ? limit 1",
                (clean_device,),
            ).fetchone()
        return row is not None and row["revoked_at"] is None

    def revoke_device(self, device_id: str) -> bool:
        clean_device = validate_device_id(device_id)
        now_iso = _utc_iso(datetime.now(timezone.utc))
        with self._lock, closing(self._connect()) as conn:
            cur = conn.execute(
                """
                update devices
                set revoked_at = ?
                where device_id = ? and revoked_at is null
                """,
                (now_iso, clean_device),
            )
            conn.commit()
            return cur.rowcount == 1

    def _resolve_owned_blob_path(self, bucket: str, key: str) -> Optional[Path]:
        if bucket not in ALLOWED_BUCKETS:
            return None
        bucket_root = (self.storage_dir / bucket).resolve()
        candidate = (bucket_root / key).resolve()
        if not candidate.is_relative_to(bucket_root):
            return None
        return candidate

    def delete_scan(self, scan_id: str, device_id: str) -> ScanDeleteResult:
        clean_device = validate_device_id(device_id)
        try:
            safe_scan_id = sanitize_path_segment(scan_id, "scan_id")
        except ValueError:
            return ScanDeleteResult(deleted=False)
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute(
                """
                select id, device_id, image_urls, audio_summary_url, findings
                from scans
                where id = ? and device_id = ?
                limit 1
                """,
                (safe_scan_id, clean_device),
            ).fetchone()

        if row is None:
            return ScanDeleteResult(deleted=False)

        image_keys: list[str] = json.loads(row["image_urls"] or "[]")
        summary_key: Optional[str] = row["audio_summary_url"]
        raw_findings: list[dict[str, Any]] = json.loads(row["findings"] or "[]")
        by_bucket, skipped_invalid = _collect_owned_scan_keys(
            clean_device, row["id"], image_keys, summary_key, raw_findings
        )
        if skipped_invalid > 0:
            logger.warning(
                "Skipped %d invalid/unowned storage key(s) while deleting scan %s",
                skipped_invalid,
                row["id"],
            )

        deleted_blobs = 0
        failed_blobs = 0
        for bucket, keys in by_bucket.items():
            for key in keys:
                path = self._resolve_owned_blob_path(bucket, key)
                if path is None:
                    skipped_invalid += 1
                    continue
                try:
                    if path.exists():
                        path.unlink()
                        deleted_blobs += 1
                except OSError as exc:
                    failed_blobs += 1
                    logger.warning(
                        "Local blob delete failed for scan %s in bucket %s: %s",
                        row["id"],
                        bucket,
                        type(exc).__name__,
                    )

        # Keep DB row intact on partial storage failure so retry can finish cleanup cleanly.
        if failed_blobs > 0:
            raise StorageError(
                f"Partial storage cleanup failure for scan ({failed_blobs} object(s) failed)."
            )

        try:
            with self._lock, closing(self._connect()) as conn:
                cur = conn.execute(
                    "delete from scans where id = ? and device_id = ?",
                    (safe_scan_id, clean_device),
                )
                conn.commit()
        except sqlite3.Error as exc:
            logger.error(
                "Local db_delete_failed after storage cleanup for scan %s: %s",
                safe_scan_id,
                type(exc).__name__,
            )
            raise StorageError("Database delete failed after storage cleanup.") from exc
        if cur.rowcount != 1:
            return ScanDeleteResult(deleted=False, deleted_blobs=deleted_blobs)

        return ScanDeleteResult(
            deleted=True,
            deleted_blobs=deleted_blobs,
            failed_blobs=0,
            skipped_invalid_keys=skipped_invalid,
        )

    def list_expired_scans(
        self,
        cutoff: datetime,
        limit: int = 100,
    ) -> list[ExpiredScanCandidate]:
        safe_limit = max(1, min(1000, int(limit)))
        cutoff_utc = cutoff if cutoff.tzinfo else cutoff.replace(tzinfo=timezone.utc)
        cutoff_utc = cutoff_utc.astimezone(timezone.utc)
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                """
                select id, device_id, created_at, image_urls, audio_summary_url, findings
                from scans
                order by created_at asc
                """
            ).fetchall()

        candidates: list[ExpiredScanCandidate] = []
        skipped_invalid_ts = 0
        for row in rows:
            raw_created = row["created_at"]
            try:
                if raw_created is None or (isinstance(raw_created, str) and not raw_created.strip()):
                    raise ValueError("missing created_at")
                created = _parse_dt(raw_created)
            except (TypeError, ValueError):
                skipped_invalid_ts += 1
                logger.warning("Skipping scan with malformed created_at during retention listing")
                continue
            if created > cutoff_utc:
                continue
            image_keys: list[str] = json.loads(row["image_urls"] or "[]")
            summary_key: Optional[str] = row["audio_summary_url"]
            raw_findings: list[dict[str, Any]] = json.loads(row["findings"] or "[]")
            by_bucket, _ = _collect_owned_scan_keys(
                row["device_id"], row["id"], image_keys, summary_key, raw_findings
            )
            blob_count = sum(len(keys) for keys in by_bucket.values())
            candidates.append(
                ExpiredScanCandidate(
                    id=row["id"],
                    device_id=row["device_id"],
                    created_at=created,
                    blob_count=blob_count,
                )
            )
            if len(candidates) >= safe_limit:
                break
        self.last_skipped_invalid_timestamps = skipped_invalid_ts
        return candidates


class SupabaseScanStore:
    """Supabase Postgres + private Storage client using service role key."""

    backend_name = "supabase"

    def __init__(self, settings: Settings):
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
        # Lazy import so offline/local fallback never imports supabase SDK.
        from supabase import create_client

        self._client = create_client(settings.supabase_url, settings.supabase_service_role_key)
        self._signed_url_ttl = settings.storage_signed_url_ttl_seconds
        self.last_skipped_invalid_timestamps = 0

    def _upload_blob(self, bucket: str, key: str, blob: PreparedBlob) -> None:
        # Never overwrite an existing object on duplicate key collision.
        self._client.storage.from_(bucket).upload(
            path=key,
            file=blob.data,
            file_options={
                "content-type": blob.content_type,
                "upsert": "false",
            },
        )

    def _remove_blobs_quietly(
        self,
        uploaded_by_bucket: dict[str, list[str]],
        scan_id: str = "",
    ) -> None:
        """Best-effort cleanup for orphaned Storage objects created during a failed save_scan."""
        for bucket, keys in uploaded_by_bucket.items():
            if not keys:
                continue
            try:
                self._client.storage.from_(bucket).remove(keys)
            except Exception as cleanup_exc:  # noqa: BLE001 — preserve original save error
                logger.warning(
                    "Failed to clean up %d orphaned object(s) in bucket %s for scan %s: %s",
                    len(keys),
                    bucket,
                    scan_id or "unknown",
                    type(cleanup_exc).__name__,
                )

    def _signed_url(self, bucket: str, key: str) -> Optional[str]:
        try:
            response = self._client.storage.from_(bucket).create_signed_url(
                key,
                self._signed_url_ttl,
            )
        except Exception as exc:  # noqa: BLE001 — sanitize external SDK errors
            logger.warning("Failed to sign storage URL for bucket %s: %s", bucket, type(exc).__name__)
            return None
        if isinstance(response, dict):
            return response.get("signedURL") or response.get("signedUrl")
        return None

    def save_scan(
        self,
        report: ScanReport,
        image_blobs: list[PreparedBlob],
        summary_audio: Optional[PreparedBlob],
        finding_audios: dict[str, PreparedBlob],
        base_url: Optional[str] = None,
        require_active_device: bool = False,
    ) -> ScanReport:
        _ = base_url
        if require_active_device and not self.is_device_active(report.device_id):
            raise DeviceRevokedError("Device has been revoked.")
        image_entries, summary_entry, finding_entries = _prepare_storage_keys(
            report, image_blobs, summary_audio, finding_audios
        )

        image_keys: list[str] = []
        image_urls: list[str] = []
        uploaded_by_bucket: dict[str, list[str]] = {
            IMAGE_BUCKET: [],
            AUDIO_BUCKET: [],
        }
        try:
            for key, blob in image_entries:
                self._upload_blob(IMAGE_BUCKET, key, blob)
                uploaded_by_bucket[IMAGE_BUCKET].append(key)
                image_keys.append(key)
                signed = self._signed_url(IMAGE_BUCKET, key)
                if signed:
                    image_urls.append(signed)

            summary_key: Optional[str] = None
            summary_url: Optional[str] = None
            if summary_entry is not None:
                summary_key, blob = summary_entry
                self._upload_blob(AUDIO_BUCKET, summary_key, blob)
                uploaded_by_bucket[AUDIO_BUCKET].append(summary_key)
                summary_url = self._signed_url(AUDIO_BUCKET, summary_key)

            stored_findings: list[Finding] = []
            resolved_findings: list[Finding] = []
            for finding in report.findings:
                if finding.id in finding_entries:
                    f_key, f_blob = finding_entries[finding.id]
                    self._upload_blob(AUDIO_BUCKET, f_key, f_blob)
                    uploaded_by_bucket[AUDIO_BUCKET].append(f_key)
                    stored_findings.append(finding.model_copy(update={"audio_url": f_key}))
                    resolved_findings.append(
                        finding.model_copy(
                            update={"audio_url": self._signed_url(AUDIO_BUCKET, f_key)}
                        )
                    )
                else:
                    stored_findings.append(finding.model_copy(update={"audio_url": None}))
                    resolved_findings.append(finding.model_copy(update={"audio_url": None}))

            summary = ScanSummary.from_report(report)
            row = {
                "id": report.id,
                "device_id": report.device_id,
                "title": report.title,
                "doc_type": report.doc_type.value,
                "business_profile": report.business_profile.value,
                "created_at": _utc_iso(report.created_at),
                "image_urls": image_keys,
                "audio_summary_url": summary_key,
                "audio_summary_text_en": report.audio_summary_text_en,
                "audio_summary_text_kn": report.audio_summary_text_kn,
                "cost_breakdown": _encode_cost_breakdown_envelope(report),
                "findings": [f.model_dump(mode="json") for f in stored_findings],
                "walk_away_count": summary.walk_away_count,
                "missing_count": summary.missing_count,
                "true_monthly_cost": summary.true_monthly_cost,
                "status_badge": summary.status_badge.value,
            }
            self._client.table("scans").insert(row).execute()
            if require_active_device and not self.is_device_active(report.device_id):
                # Compensating rollback if revoke committed during the upload/insert window.
                try:
                    self._client.table("scans").delete().eq("id", report.id).eq(
                        "device_id", report.device_id
                    ).execute()
                except Exception as rollback_exc:  # noqa: BLE001
                    logger.error(
                        "Supabase compensating row rollback failed for scan %s: %s",
                        report.id,
                        type(rollback_exc).__name__,
                    )
                self._remove_blobs_quietly(uploaded_by_bucket, scan_id=report.id)
                raise DeviceRevokedError("Device has been revoked.")
        except DeviceRevokedError:
            raise
        except Exception as exc:  # noqa: BLE001 — never leak credentials or SDK internals
            self._remove_blobs_quietly(uploaded_by_bucket, scan_id=report.id)
            logger.error("Supabase save_scan failed for scan %s: %s", report.id, type(exc).__name__)
            raise StorageError("Failed to persist scan") from exc

        return report.model_copy(
            update={
                "image_urls": image_urls,
                "audio_summary_url": summary_url,
                "findings": resolved_findings,
            }
        )

    def list_scans(self, device_id: str) -> list[ScanSummary]:
        clean_device = validate_device_id(device_id)
        try:
            response = (
                self._client.table("scans")
                .select(
                    "id, title, doc_type, created_at, walk_away_count, "
                    "missing_count, true_monthly_cost, status_badge"
                )
                .eq("device_id", clean_device)
                .order("created_at", desc=True)
                .execute()
            )
            rows = response.data or []
        except Exception as exc:  # noqa: BLE001
            logger.error("Supabase list_scans failed: %s", type(exc).__name__)
            raise StorageError("Failed to list scans") from exc

        return [
            ScanSummary(
                id=row["id"],
                title=row["title"],
                doc_type=DocType(row["doc_type"]),
                created_at=_parse_dt(row["created_at"]),
                walk_away_count=int(row["walk_away_count"]),
                missing_count=int(row["missing_count"]),
                true_monthly_cost=float(row["true_monthly_cost"]),
                status_badge=row["status_badge"],
            )
            for row in rows
        ]

    def get_scan(
        self,
        scan_id: str,
        device_id: str,
        base_url: Optional[str] = None,
    ) -> Optional[ScanReport]:
        _ = base_url
        clean_device = validate_device_id(device_id)
        if not _is_valid_uuid(scan_id):
            return None

        try:
            response = (
                self._client.table("scans")
                .select("*")
                .eq("id", scan_id)
                .eq("device_id", clean_device)
                .execute()
            )
            rows = response.data or []
        except Exception as exc:  # noqa: BLE001
            logger.error("Supabase get_scan failed: %s", type(exc).__name__)
            raise StorageError("Failed to fetch scan") from exc

        if not rows:
            return None

        row = rows[0]
        image_keys: list[str] = row.get("image_urls") or []
        image_urls = [
            url
            for key in image_keys
            if (url := self._signed_url(IMAGE_BUCKET, key)) is not None
        ]
        summary_key: Optional[str] = row.get("audio_summary_url")
        summary_url = self._signed_url(AUDIO_BUCKET, summary_key) if summary_key else None

        resolved_findings: list[Finding] = []
        for item in row.get("findings") or []:
            finding = Finding.model_validate(item)
            audio_key = finding.audio_url
            resolved_url = self._signed_url(AUDIO_BUCKET, audio_key) if audio_key else None
            resolved_findings.append(finding.model_copy(update={"audio_url": resolved_url}))

        cost_breakdown, field_confidences = _decode_cost_breakdown_envelope(row["cost_breakdown"])
        return ScanReport(
            id=row["id"],
            device_id=row["device_id"],
            title=row["title"],
            doc_type=DocType(row["doc_type"]),
            business_profile=BusinessProfile(row["business_profile"]),
            created_at=_parse_dt(row["created_at"]),
            image_urls=image_urls,
            audio_summary_url=summary_url,
            audio_summary_text_en=row.get("audio_summary_text_en") or "",
            audio_summary_text_kn=row.get("audio_summary_text_kn") or "",
            cost_breakdown=cost_breakdown,
            findings=resolved_findings,
            field_confidences=field_confidences,
        )

    def _dict_to_device(self, row: dict[str, Any]) -> DeviceRecord:
        return DeviceRecord(
            device_id=row["device_id"],
            token_hash=row["token_hash"],
            created_at=_parse_dt(row["created_at"]),
            last_seen_at=_parse_dt(row["last_seen_at"]),
            rotated_at=_parse_dt(row["rotated_at"]) if row.get("rotated_at") else None,
            revoked_at=_parse_dt(row["revoked_at"]) if row.get("revoked_at") else None,
            user_id=row.get("user_id"),
        )

    def register_device(self, device_id: str, token_hash: str) -> DeviceRecord:
        clean_device = validate_device_id(device_id)
        now_dt = datetime.now(timezone.utc)
        now_iso = _utc_iso(now_dt)
        row = {
            "device_id": clean_device,
            "token_hash": token_hash,
            "created_at": now_iso,
            "last_seen_at": now_iso,
            "rotated_at": None,
            "revoked_at": None,
            "user_id": None,
        }
        try:
            self._client.table("devices").insert(row).execute()
        except Exception as exc:  # noqa: BLE001 — sanitize external SDK errors
            err_text = str(exc).lower()
            if "duplicate" in err_text or "unique" in err_text or "23505" in err_text:
                raise DeviceConflictError("Device ID or token already exists") from exc
            logger.error("Supabase register_device failed: %s", type(exc).__name__)
            raise StorageError("Failed to register device") from exc
        return DeviceRecord(
            device_id=clean_device,
            token_hash=token_hash,
            created_at=now_dt,
            last_seen_at=now_dt,
        )

    def get_device_by_token_hash(self, token_hash: str) -> Optional[DeviceRecord]:
        try:
            response = (
                self._client.table("devices")
                .select("*")
                .eq("token_hash", token_hash)
                .limit(1)
                .execute()
            )
            rows = response.data or []
        except Exception as exc:  # noqa: BLE001
            logger.error("Supabase get_device_by_token_hash failed: %s", type(exc).__name__)
            raise StorageError("Failed to fetch device") from exc
        return self._dict_to_device(rows[0]) if rows else None

    def rotate_device_token(
        self,
        device_id: str,
        expected_token_hash: str,
        new_token_hash: str,
    ) -> DeviceRecord:
        clean_device = validate_device_id(device_id)
        now_iso = _utc_iso(datetime.now(timezone.utc))
        try:
            # Atomic compare-and-swap on device_id + current token_hash + unrevoked status.
            response = (
                self._client.table("devices")
                .update(
                    {
                        "token_hash": new_token_hash,
                        "rotated_at": now_iso,
                        "last_seen_at": now_iso,
                    }
                )
                .eq("device_id", clean_device)
                .eq("token_hash", expected_token_hash)
                .is_("revoked_at", "null")
                .execute()
            )
            rows = response.data or []
        except Exception as exc:  # noqa: BLE001
            err_text = str(exc).lower()
            if "duplicate" in err_text or "unique" in err_text or "23505" in err_text:
                raise DeviceConflictError("New device token conflicts with existing record") from exc
            logger.error("Supabase rotate_device_token failed: %s", type(exc).__name__)
            raise StorageError("Failed to rotate device token") from exc
        if not rows:
            raise DeviceConflictError("Device token rotation conflict or device revoked")
        return self._dict_to_device(rows[0])

    def is_device_active(self, device_id: str) -> bool:
        clean_device = validate_device_id(device_id)
        try:
            response = (
                self._client.table("devices")
                .select("revoked_at")
                .eq("device_id", clean_device)
                .limit(1)
                .execute()
            )
            rows = response.data or []
        except Exception as exc:  # noqa: BLE001
            logger.error("Supabase is_device_active failed: %s", type(exc).__name__)
            raise StorageError("Failed to verify device status") from exc
        return bool(rows) and rows[0].get("revoked_at") is None

    def revoke_device(self, device_id: str) -> bool:
        clean_device = validate_device_id(device_id)
        now_iso = _utc_iso(datetime.now(timezone.utc))
        try:
            response = (
                self._client.table("devices")
                .update({"revoked_at": now_iso})
                .eq("device_id", clean_device)
                .is_("revoked_at", "null")
                .execute()
            )
            return bool(response.data)
        except Exception as exc:  # noqa: BLE001
            logger.error("Supabase revoke_device failed: %s", type(exc).__name__)
            raise StorageError("Failed to revoke device") from exc

    def delete_scan(self, scan_id: str, device_id: str) -> ScanDeleteResult:
        clean_device = validate_device_id(device_id)
        if not _is_valid_uuid(scan_id):
            return ScanDeleteResult(deleted=False)

        try:
            response = (
                self._client.table("scans")
                .select("id, device_id, image_urls, audio_summary_url, findings")
                .eq("id", scan_id)
                .eq("device_id", clean_device)
                .execute()
            )
            rows = response.data or []
        except Exception as exc:  # noqa: BLE001
            logger.error("Supabase delete_scan lookup failed: %s", type(exc).__name__)
            raise StorageError("Failed to delete scan") from exc

        if not rows:
            return ScanDeleteResult(deleted=False)

        row = rows[0]
        image_keys: list[str] = row.get("image_urls") or []
        summary_key: Optional[str] = row.get("audio_summary_url")
        raw_findings: list[dict[str, Any]] = row.get("findings") or []
        by_bucket, skipped_invalid = _collect_owned_scan_keys(
            clean_device, row["id"], image_keys, summary_key, raw_findings
        )
        if skipped_invalid > 0:
            logger.warning(
                "Skipped %d invalid/unowned storage key(s) while deleting scan %s",
                skipped_invalid,
                row["id"],
            )

        deleted_blobs = 0
        failed_blobs = 0
        for bucket, keys in by_bucket.items():
            if not keys:
                continue
            try:
                removed = self._client.storage.from_(bucket).remove(keys)
                if isinstance(removed, list):
                    deleted_blobs += len(removed)
                else:
                    deleted_blobs += len(keys)
            except Exception as exc:  # noqa: BLE001 — preserve DB row for retry
                failed_blobs += len(keys)
                logger.warning(
                    "Supabase storage delete failed for scan %s in bucket %s (%d keys): %s",
                    row["id"],
                    bucket,
                    len(keys),
                    type(exc).__name__,
                )

        # Keep DB row intact on partial storage failure so retry can finish cleanup cleanly.
        if failed_blobs > 0:
            raise StorageError(
                f"Partial storage cleanup failure for scan ({failed_blobs} object(s) failed)."
            )

        try:
            del_resp = (
                self._client.table("scans")
                .delete()
                .eq("id", scan_id)
                .eq("device_id", clean_device)
                .execute()
            )
            deleted_rows = del_resp.data or []
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "Supabase db_delete_failed after storage cleanup for scan %s: %s",
                scan_id,
                type(exc).__name__,
            )
            raise StorageError("Database delete failed after storage cleanup.") from exc

        if not deleted_rows:
            return ScanDeleteResult(deleted=False, deleted_blobs=deleted_blobs)

        return ScanDeleteResult(
            deleted=True,
            deleted_blobs=deleted_blobs,
            failed_blobs=0,
            skipped_invalid_keys=skipped_invalid,
        )

    def list_expired_scans(
        self,
        cutoff: datetime,
        limit: int = 100,
    ) -> list[ExpiredScanCandidate]:
        safe_limit = max(1, min(1000, int(limit)))
        cutoff_iso = _utc_iso(cutoff)
        try:
            response = (
                self._client.table("scans")
                .select("id, device_id, created_at, image_urls, audio_summary_url, findings")
                .lte("created_at", cutoff_iso)
                .order("created_at", desc=False)
                .limit(safe_limit)
                .execute()
            )
            rows = response.data or []
        except Exception as exc:  # noqa: BLE001
            logger.error("Supabase list_expired_scans failed: %s", type(exc).__name__)
            raise StorageError("Failed to list expired scans") from exc

        candidates: list[ExpiredScanCandidate] = []
        skipped_invalid_ts = 0
        for row in rows:
            try:
                created = _parse_dt(row.get("created_at"))
            except (TypeError, ValueError):
                skipped_invalid_ts += 1
                logger.warning("Skipping Supabase scan with malformed created_at during retention listing")
                continue
            by_bucket, _ = _collect_owned_scan_keys(
                row["device_id"],
                row["id"],
                row.get("image_urls") or [],
                row.get("audio_summary_url"),
                row.get("findings") or [],
            )
            candidates.append(
                ExpiredScanCandidate(
                    id=row["id"],
                    device_id=row["device_id"],
                    created_at=created,
                    blob_count=sum(len(keys) for keys in by_bucket.values()),
                )
            )
        self.last_skipped_invalid_timestamps = skipped_invalid_ts
        return candidates


def create_store(settings: Settings, media_signing_secret: Optional[str] = None) -> ScanStore:
    """Create Supabase store when configured, otherwise SQLite + local-disk fallback."""
    if settings.has_supabase_config:
        return SupabaseScanStore(settings)
    return LocalScanStore(
        db_path=settings.local_db_path,
        storage_dir=settings.local_storage_dir,
        public_base_url=settings.public_base_url,
        signed_url_ttl_seconds=settings.storage_signed_url_ttl_seconds,
        media_signing_secret=media_signing_secret or settings.local_media_signing_secret,
    )

"""Cryptographic helpers for anonymous device bearer-token authentication and signed local media."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import hmac
import re
import secrets
import time
from typing import Optional
import uuid

_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_SIG_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_MEDIA_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")

MIN_DEVICE_TOKEN_PEPPER_BYTES = 32
MEDIA_SIGNING_CONTEXT = b"kavach:local-media:v1"


@dataclass(frozen=True)
class DeviceRecord:
    """Stored device credential record (never holds a raw bearer token)."""

    device_id: str
    token_hash: str
    created_at: datetime
    last_seen_at: datetime
    rotated_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    user_id: Optional[str] = None


@dataclass(frozen=True)
class AuthContext:
    """Verified bearer-token context attached to authenticated requests."""

    device_id: str
    token_hash: str


def generate_device_id() -> str:
    """Generate a new UUIDv4 device identifier."""
    return str(uuid.uuid4())


def generate_device_token() -> str:
    """Generate a 256-bit cryptographically secure opaque bearer token."""
    return secrets.token_urlsafe(32)


def is_well_formed_device_token(token: str) -> bool:
    """Reject empty, short, oversized, or non-URL-safe token strings before hashing."""
    return isinstance(token, str) and bool(_TOKEN_RE.match(token))


def hash_device_token(token: str, pepper: str) -> str:
    """Compute HMAC-SHA256 hex digest of a raw bearer token using the server pepper."""
    if not pepper:
        raise ValueError("DEVICE_TOKEN_PEPPER must be non-empty")
    return hmac.new(
        pepper.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_token_hash(candidate_hash: str, stored_hash: str) -> bool:
    """Constant-time token-hash comparison."""
    if not candidate_hash or not stored_hash:
        return False
    return hmac.compare_digest(candidate_hash, stored_hash)


def extract_bearer_token(authorization_header: Optional[str]) -> tuple[bool, Optional[str]]:
    """Parse an Authorization header.

    Returns `(header_present, token)`:
    - `(False, None)` when no Authorization header was sent.
    - `(True, token)` when formatted as `Bearer <token>` with a well-formed token.
    - `(True, None)` when header is present but malformed/non-Bearer.
    """
    if authorization_header is None:
        return False, None
    raw = authorization_header.strip()
    if not raw:
        return True, None
    parts = raw.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return True, None
    token = parts[1].strip()
    if not is_well_formed_device_token(token):
        return True, None
    return True, token


def derive_media_signing_secret(pepper: str) -> str:
    """Derive a domain-separated HMAC key for local media URL signing from the token pepper."""
    if not pepper:
        raise ValueError("DEVICE_TOKEN_PEPPER must be non-empty")
    return hmac.new(
        pepper.encode("utf-8"),
        MEDIA_SIGNING_CONTEXT,
        hashlib.sha256,
    ).hexdigest()


def _validate_media_segment(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field_name} must be a non-empty string")
    if value in (".", "..") or ".." in value:
        raise ValueError(f"{field_name} contains disallowed traversal segment")
    if not _SAFE_MEDIA_SEGMENT_RE.match(value):
        raise ValueError(f"{field_name} contains disallowed characters")
    return value


def sign_local_media_params(
    bucket: str,
    owner_device_id: str,
    scan_id: str,
    filename: str,
    exp: int,
    secret: str,
) -> str:
    """Canonical HMAC-SHA256 signature for a short-lived local media fallback URL."""
    safe_bucket = _validate_media_segment(bucket, "bucket")
    safe_owner = _validate_media_segment(owner_device_id, "owner_device_id")
    safe_scan = _validate_media_segment(scan_id, "scan_id")
    safe_file = _validate_media_segment(filename, "filename")
    payload = f"{safe_bucket}/{safe_owner}/{safe_scan}/{safe_file}:{int(exp)}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def build_local_media_signature(
    bucket: str,
    key: str,
    ttl_seconds: int,
    secret: str,
    now_ts: Optional[int] = None,
) -> tuple[int, str]:
    """Build `(exp, sig)` query parameters for a local `/api/media/{bucket}/{key}` URL."""
    if not isinstance(key, str):
        raise ValueError("key must be a string")
    parts = key.split("/")
    if len(parts) != 3:
        raise ValueError("key must contain exactly 3 segments: device_id/scan_id/filename")
    owner_device_id, scan_id, filename = parts
    base_ts = int(time.time()) if now_ts is None else int(now_ts)
    exp = base_ts + max(1, int(ttl_seconds))
    sig = sign_local_media_params(
        bucket=bucket,
        owner_device_id=owner_device_id,
        scan_id=scan_id,
        filename=filename,
        exp=exp,
        secret=secret,
    )
    return exp, sig


def verify_local_media_signature(
    bucket: str,
    owner_device_id: str,
    scan_id: str,
    filename: str,
    exp: int,
    sig: str,
    secret: str,
    now_ts: Optional[int] = None,
) -> bool:
    """Verify HMAC-SHA256 signature and expiry for a local media fallback URL."""
    if not isinstance(sig, str) or not _SIG_RE.match(sig.lower()):
        return False
    current_ts = int(time.time()) if now_ts is None else int(now_ts)
    if exp < current_ts:
        return False
    try:
        expected = sign_local_media_params(bucket, owner_device_id, scan_id, filename, exp, secret)
    except ValueError:
        return False
    return hmac.compare_digest(sig.lower(), expected)

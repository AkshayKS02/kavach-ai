"""FastAPI application exposing the Locked Kavach API Contract."""

from __future__ import annotations

from datetime import datetime, timezone
import ipaddress
import logging
import secrets
from typing import Literal, Optional
import uuid

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.auth import (
    MIN_DEVICE_TOKEN_PEPPER_BYTES,
    AuthContext,
    derive_media_signing_secret,
    extract_bearer_token,
    generate_device_id,
    generate_device_token,
    hash_device_token,
    verify_local_media_signature,
    verify_token_hash,
)
from app.config import Settings, load_settings
from app.db import (
    DeviceConflictError,
    DeviceRevokedError,
    LocalScanStore,
    PreparedBlob,
    ScanStore,
    StorageError,
    compress_image_for_storage,
    create_store,
    validate_device_id,
)
from app.extractor import ExtractionError, ImageInput, extract_document
from app.legibility import MAX_IMAGE_BYTES, check_legibility_bytes
from app.logging_utils import configure_logging, redact_sensitive_text
from app.rate_limit import (
    RateLimitCheck,
    RateLimiter,
    RateLimitUnavailableError,
    create_rate_limiter,
)
from app.rules.confidence import build_field_confidences
from app.rules.formatting import format_inr
from app.rules.lease_rules import evaluate_lease
from app.rules.models import LeaseExtraction, SupplierQuoteExtraction
from app.rules.quote_rules import evaluate_supplier_quote
from app.schemas import (
    BusinessProfile,
    CostBreakdown,
    DeviceCredentialsResponse,
    DeviceDeleteResponse,
    DocType,
    Finding,
    FindingCategory,
    LegibilityResponse,
    ScanDeleteResponse,
    ScanReport,
    ScanSummary,
)
from app.tts import synthesize_kannada

logger = logging.getLogger(__name__)

_READ_CHUNK_SIZE = 1024 * 1024  # 1 MiB


async def _read_upload_limited(upload: UploadFile, max_bytes: int = MAX_IMAGE_BYTES) -> bytes:
    """Read an UploadFile safely up to `max_bytes`, returning 413 if exceeded."""
    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = await upload.read(_READ_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Uploaded file exceeds maximum allowed size ({max_bytes} bytes).",
                )
            chunks.append(chunk)
    finally:
        await upload.close()

    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    return data


def _build_audio_summary_text(
    doc_type: DocType,
    title: str,
    cost_breakdown: CostBreakdown,
    findings: list[Finding],
) -> tuple[str, str]:
    """Compose deterministic bilingual audio summary copy from rule engine outputs."""
    walk_away_count = sum(1 for f in findings if f.category == FindingCategory.WALK_AWAY_TRAP)
    missing_count = sum(1 for f in findings if f.category == FindingCategory.MISSING_CLAUSE)
    needs_review = any(f.needs_human_review for f in findings)

    printed_fmt = format_inr(cost_breakdown.printed_monthly_cost)
    true_fmt = format_inr(cost_breakdown.true_monthly_cost)

    if doc_type == DocType.SHOP_LEASE:
        en_parts = [
            f"{title}: Printed rent is ₹{printed_fmt} per month, "
            f"while true monthly cost is ₹{true_fmt} per month."
        ]
        kn_parts = [
            f"{title}: ಮುದ್ರಿತ ಮಾಸಿಕ ಬಾಡಿಗೆ ₹{printed_fmt}, "
            f"ಆದರೆ ನಿಜವಾದ ಮಾಸಿಕ ವೆಚ್ಚ ₹{true_fmt} ಆಗಿದೆ."
        ]
    else:
        # Supplier quote totals represent total quote value (NOT recurring monthly cost).
        en_parts = [
            f"{title}: Printed quote total is ₹{printed_fmt}, "
            f"and confirmed total value is ₹{true_fmt}."
        ]
        kn_parts = [
            f"{title}: ಮುದ್ರಿತ ಕೊಟೇಶನ್ ಒಟ್ಟು ಮೊತ್ತ ₹{printed_fmt}, "
            f"ಮತ್ತು ದೃಢಪಟ್ಟ ಒಟ್ಟು ಮೊತ್ತ ₹{true_fmt} ಆಗಿದೆ."
        ]

    if walk_away_count > 0 or missing_count > 0:
        en_parts.append(
            f"Found {walk_away_count} walk-away trap(s) and {missing_count} missing clause(s)."
        )
        kn_parts.append(
            f"{walk_away_count} ದೊಡ್ಡ ಅಪಾಯಗಳು ಮತ್ತು {missing_count} ಬಿಟ್ಟುಹೋದ ಷರತ್ತುಗಳು ಪತ್ತೆಯಾಗಿವೆ."
        )
    else:
        en_parts.append("No walk-away traps or missing required clauses were flagged.")
        kn_parts.append("ಯಾವುದೇ ದೊಡ್ಡ ಅಪಾಯಗಳು ಅಥವಾ ಬಿಟ್ಟುಹೋದ ಷರತ್ತುಗಳು ಪತ್ತೆಯಾಗಿಲ್ಲ.")

    if needs_review:
        en_parts.append("Some items need human or CA review before signing.")
        kn_parts.append("ಸಹಿ ಮಾಡುವ ಮೊದಲು ಕೆಲವು ಅಂಶಗಳಿಗೆ ಸಿಎ ಅಥವಾ ತಜ್ಞರ ಪರಿಶೀಲನೆ ಅಗತ್ಯವಿದೆ.")

    return " ".join(en_parts), " ".join(kn_parts)


def _get_store(app: FastAPI) -> ScanStore:
    if app.state.store is None:
        app.state.store = create_store(
            app.state.settings,
            media_signing_secret=app.state.media_signing_secret,
        )
    return app.state.store


def _get_rate_limiter(app: FastAPI) -> Optional[RateLimiter]:
    cfg: Settings = app.state.settings
    if not cfg.rate_limit_enabled:
        return None
    if app.state.rate_limiter is None:
        # Reuse existing Supabase client if SupabaseScanStore is already initialized.
        existing_store = app.state.store
        sb_client = getattr(existing_store, "_client", None)
        app.state.rate_limiter = create_rate_limiter(cfg, supabase_client=sb_client)
    return app.state.rate_limiter


def _parse_ip_literal(raw: str) -> Optional[str]:
    try:
        return str(ipaddress.ip_address(raw.strip()))
    except ValueError:
        return None


def _get_client_ip(
    request: Request,
    trust_proxy_headers: bool,
    trusted_proxy_hops: int = 1,
) -> str:
    if trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            valid_ips = [
                parsed
                for part in forwarded.split(",")
                if (parsed := _parse_ip_literal(part)) is not None
            ]
            if valid_ips:
                hops = max(1, int(trusted_proxy_hops))
                # Proxies append client IP on the right; index right-to-left to block spoofing.
                idx = max(0, len(valid_ips) - hops)
                return valid_ips[idx]
    if request.client and request.client.host:
        return _parse_ip_literal(request.client.host) or request.client.host
    return "unknown"


def _enforce_rate_limit_batch(
    app: FastAPI,
    checks: list[RateLimitCheck],
) -> None:
    try:
        limiter = _get_rate_limiter(app)
        if limiter is None:
            return
        decision = limiter.consume_batch(checks)
    except (RateLimitUnavailableError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Rate limiter is temporarily unavailable. Please try again shortly.",
            headers={"Retry-After": "30"},
        ) from exc

    if not decision.allowed:
        detail_map = {item.label: item.detail for item in checks}
        detail = detail_map.get(
            decision.denied_label or "",
            "Rate limit reached. Please try again later.",
        )
        raise HTTPException(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


def _enforce_rate_limit(
    app: FastAPI,
    *,
    scope: str,
    subject: str,
    window_seconds: int,
    limit: int,
    detail: str,
) -> None:
    try:
        limiter = _get_rate_limiter(app)
        if limiter is None:
            return
        decision = limiter.consume(
            scope=scope,
            subject=subject,
            window_seconds=window_seconds,
            limit=limit,
        )
    except (RateLimitUnavailableError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Rate limiter is temporarily unavailable. Please try again shortly.",
            headers={"Retry-After": "30"},
        ) from exc

    if not decision.allowed:
        raise HTTPException(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


def _get_token_pepper(app: FastAPI) -> str:
    cfg: Settings = app.state.settings
    if cfg.device_token_pepper:
        if (
            not cfg.mock_ai
            and len(cfg.device_token_pepper.encode("utf-8")) < MIN_DEVICE_TOKEN_PEPPER_BYTES
        ):
            raise HTTPException(
                status_code=503,
                detail="Device authentication is not configured.",
            )
        return cfg.device_token_pepper
    if cfg.mock_ai:
        return app.state.ephemeral_pepper
    raise HTTPException(
        status_code=503,
        detail="Device authentication is not configured.",
    )


def _unauthorized(detail: str = "Invalid or missing device credentials.") -> HTTPException:
    return HTTPException(
        status_code=401,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _authenticate_bearer_if_present(request: Request) -> Optional[AuthContext]:
    """Authenticate Authorization: Bearer token when header is present.

    Always rejects malformed, unknown, or revoked tokens with 401 — never falls
    back to legacy device_id when an Authorization header is supplied.
    """
    header_present, token = extract_bearer_token(request.headers.get("authorization"))
    if not header_present:
        return None
    if not token:
        raise _unauthorized("Malformed bearer token.")

    pepper = _get_token_pepper(request.app)
    token_hash = hash_device_token(token, pepper)
    store = _get_store(request.app)
    try:
        device = store.get_device_by_token_hash(token_hash)
    except StorageError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if device is None or not verify_token_hash(token_hash, device.token_hash):
        raise _unauthorized("Invalid device credentials.")
    if device.revoked_at is not None:
        raise _unauthorized("Device token has been revoked.")
    return AuthContext(device_id=device.device_id, token_hash=token_hash)


def _require_authenticated_device(request: Request) -> AuthContext:
    """FastAPI dependency requiring a valid, non-revoked bearer token."""
    auth = _authenticate_bearer_if_present(request)
    if auth is None:
        raise _unauthorized("Missing bearer token.")
    return auth


def _requires_strict_auth(settings: Settings) -> bool:
    return settings.auth_require_device_token or not settings.allow_legacy_device_id


def _require_optional_device_for_legibility(request: Request) -> Optional[AuthContext]:
    """Enforce bearer auth on /api/legibility in strict mode; allow anonymous in legacy/dev mode."""
    auth = _authenticate_bearer_if_present(request)
    if auth is None and _requires_strict_auth(request.app.state.settings):
        raise _unauthorized("Missing bearer token.")
    return auth


def _resolve_device_id(request: Request, legacy_device_id: Optional[str]) -> str:
    """Derive effective device ownership from verified bearer token (or legacy mode if enabled)."""
    auth = _authenticate_bearer_if_present(request)
    cfg: Settings = request.app.state.settings

    if auth is not None:
        if legacy_device_id is not None and legacy_device_id.strip():
            # Reject spoofed device_id mismatches explicitly.
            if legacy_device_id.strip() != auth.device_id:
                raise HTTPException(
                    status_code=403,
                    detail="Supplied device_id does not match authenticated device.",
                )
        return auth.device_id

    if _requires_strict_auth(cfg):
        raise _unauthorized("Missing bearer token.")

    if legacy_device_id is None:
        raise HTTPException(status_code=400, detail="Missing device_id.")
    try:
        return validate_device_id(legacy_device_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def create_app(
    settings: Optional[Settings] = None,
    store: Optional[ScanStore] = None,
    rate_limiter: Optional[RateLimiter] = None,
) -> FastAPI:
    """Create and configure the Kavach FastAPI app instance."""
    configure_logging()
    cfg = settings or load_settings()

    app = FastAPI(
        title="Kavach API",
        version="0.1.0",
        description="Vernacular pre-signing contract risk & cost screener API.",
    )
    app.state.settings = cfg
    app.state.store = store
    app.state.rate_limiter = rate_limiter
    # Ephemeral fallbacks are used only for offline/mock testing when env secrets are unset.
    app.state.ephemeral_pepper = secrets.token_urlsafe(32)
    if cfg.mock_ai and not cfg.device_token_pepper:
        logger.warning(
            "DEVICE_TOKEN_PEPPER unset in MOCK_AI mode; using ephemeral per-startup pepper."
        )
    if cfg.local_media_signing_secret:
        app.state.media_signing_secret = cfg.local_media_signing_secret
    elif cfg.device_token_pepper and (
        cfg.mock_ai or len(cfg.device_token_pepper.encode("utf-8")) >= MIN_DEVICE_TOKEN_PEPPER_BYTES
    ):
        # Domain-separate media URL signing from valid bearer-token pepper (F-1).
        app.state.media_signing_secret = derive_media_signing_secret(cfg.device_token_pepper)
    elif cfg.mock_ai:
        app.state.media_signing_secret = secrets.token_urlsafe(32)
    else:
        # Fail closed in live mode when both explicit media secret and valid >=32B pepper are absent.
        app.state.media_signing_secret = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled API error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})

    @app.get("/health")
    def health() -> dict[str, object]:
        active_settings: Settings = app.state.settings
        active_store = app.state.store
        backend_name = (
            active_store.backend_name if active_store is not None else active_settings.storage_backend
        )
        return {
            "status": "ok",
            "mock_ai": active_settings.should_mock_ai,
            "storage_backend": backend_name,
        }

    @app.post(
        "/api/devices/register",
        response_model=DeviceCredentialsResponse,
        status_code=201,
    )
    def register_device(request: Request) -> DeviceCredentialsResponse:
        active_settings: Settings = request.app.state.settings
        client_ip = _get_client_ip(
            request,
            active_settings.rate_limit_trust_proxy_headers,
            active_settings.rate_limit_trusted_proxy_hops,
        )
        _enforce_rate_limit(
            request.app,
            scope="register_ip_hour",
            subject=client_ip,
            window_seconds=3600,
            limit=active_settings.rate_limit_register_per_ip_per_hour,
            detail="Too many device registration attempts. Please try again later.",
        )
        pepper = _get_token_pepper(request.app)
        store = _get_store(request.app)
        last_conflict: Optional[Exception] = None
        for _ in range(2):
            device_id = generate_device_id()
            raw_token = generate_device_token()
            token_hash = hash_device_token(raw_token, pepper)
            try:
                store.register_device(device_id, token_hash)
                return DeviceCredentialsResponse(
                    device_id=device_id,
                    device_token=raw_token,
                )
            except DeviceConflictError as exc:
                last_conflict = exc
            except StorageError as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
        raise HTTPException(
            status_code=409,
            detail="Could not register unique device identity.",
        ) from last_conflict

    @app.post(
        "/api/devices/rotate",
        response_model=DeviceCredentialsResponse,
    )
    def rotate_device_token(
        request: Request,
        auth: AuthContext = Depends(_require_authenticated_device),
    ) -> DeviceCredentialsResponse:
        active_settings: Settings = request.app.state.settings
        _enforce_rate_limit(
            request.app,
            scope="rotate_dev_hour",
            subject=auth.device_id,
            window_seconds=3600,
            limit=active_settings.rate_limit_rotate_per_device_per_hour,
            detail="Too many credential rotation requests. Please try again later.",
        )
        pepper = _get_token_pepper(request.app)
        store = _get_store(request.app)
        new_raw_token = generate_device_token()
        new_hash = hash_device_token(new_raw_token, pepper)
        try:
            store.rotate_device_token(
                device_id=auth.device_id,
                expected_token_hash=auth.token_hash,
                new_token_hash=new_hash,
            )
        except DeviceConflictError as exc:
            raise HTTPException(
                status_code=409,
                detail="Device token rotation conflict; retry with current credentials.",
            ) from exc
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return DeviceCredentialsResponse(
            device_id=auth.device_id,
            device_token=new_raw_token,
        )

    @app.post("/api/legibility", response_model=LegibilityResponse)
    async def check_page_legibility(
        request: Request,
        file: UploadFile = File(...),
        page_number: int = Form(default=1, ge=1),
        auth: Optional[AuthContext] = Depends(_require_optional_device_for_legibility),
    ) -> LegibilityResponse:
        active_settings: Settings = request.app.state.settings
        subject = (
            f"dev:{auth.device_id}"
            if auth is not None
            else f"ip:{_get_client_ip(request, active_settings.rate_limit_trust_proxy_headers, active_settings.rate_limit_trusted_proxy_hops)}"
        )
        _enforce_rate_limit(
            request.app,
            scope="legibility_min",
            subject=subject,
            window_seconds=60,
            limit=active_settings.rate_limit_legibility_per_device_per_min,
            detail="Too many legibility checks. Please wait a moment and retry.",
        )
        raw_bytes = await _read_upload_limited(file, max_bytes=MAX_IMAGE_BYTES)
        try:
            return check_legibility_bytes(raw_bytes, page_number=page_number)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/scan", response_model=ScanReport)
    async def scan_document(
        request: Request,
        device_id: Optional[str] = Form(default=None),
        doc_type: DocType = Form(...),
        business_profile: BusinessProfile = Form(...),
        language: Literal["en", "kn"] = Form(default="kn"),
        files_bracket: Optional[list[UploadFile]] = File(default=None, alias="files[]"),
        files: Optional[list[UploadFile]] = File(default=None),
    ) -> ScanReport:
        _ = language  # Accepted per contract; responses always include bilingual EN + KN copy.
        active_settings: Settings = app.state.settings
        auth_ctx = _authenticate_bearer_if_present(request)
        if auth_ctx is not None:
            if device_id is not None and device_id.strip() and device_id.strip() != auth_ctx.device_id:
                raise HTTPException(
                    status_code=403,
                    detail="Supplied device_id does not match authenticated device.",
                )
            clean_device_id = auth_ctx.device_id
            require_active_device = True
        else:
            if _requires_strict_auth(active_settings):
                raise _unauthorized("Missing bearer token.")
            if device_id is None:
                raise HTTPException(status_code=400, detail="Missing device_id.")
            try:
                clean_device_id = validate_device_id(device_id)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            require_active_device = False

        uploads = [*(files_bracket or []), *(files or [])]
        if not uploads:
            raise HTTPException(status_code=400, detail="At least one document image is required.")
        if len(uploads) > active_settings.max_scan_pages:
            for upload in uploads:
                try:
                    await upload.close()
                except Exception:  # noqa: BLE001
                    pass
            raise HTTPException(
                status_code=400,
                detail=f"Maximum {active_settings.max_scan_pages} pages allowed per scan.",
            )

        # Atomically evaluate & consume all applicable scan quotas in a single operation
        # (global daily -> device daily -> device minute). Uses PostgreSQL now() when live;
        # if ANY quota is exhausted, ZERO other quotas are incremented.
        scan_checks: list[RateLimitCheck] = []
        if active_settings.rate_limit_scan_global_per_day is not None:
            scan_checks.append(
                RateLimitCheck(
                    label="scan_global_day",
                    scope="scan_global_day",
                    subject="all",
                    window_seconds=86400,
                    limit=active_settings.rate_limit_scan_global_per_day,
                    detail="Service daily scan capacity reached. Please try again tomorrow.",
                )
            )
        scan_checks.extend(
            [
                RateLimitCheck(
                    label="scan_dev_day",
                    scope="scan_dev_day",
                    subject=clean_device_id,
                    window_seconds=86400,
                    limit=active_settings.rate_limit_scan_per_device_per_day,
                    detail="Daily scan limit reached for this device. Please try again tomorrow.",
                ),
                RateLimitCheck(
                    label="scan_dev_min",
                    scope="scan_dev_min",
                    subject=clean_device_id,
                    window_seconds=60,
                    limit=active_settings.rate_limit_scan_per_device_per_min,
                    detail="Too many scan requests in a short window. Please wait a moment and retry.",
                ),
            ]
        )
        _enforce_rate_limit_batch(request.app, scan_checks)

        image_inputs: list[ImageInput] = []
        image_blobs: list[PreparedBlob] = []
        try:
            for idx, upload in enumerate(uploads, start=1):
                raw_bytes = await _read_upload_limited(upload, max_bytes=MAX_IMAGE_BYTES)
                try:
                    # Validate decodability & collect metadata without blocking blurry "Scan Anyway".
                    legibility = check_legibility_bytes(raw_bytes, page_number=idx)
                    logger.info(
                        "Scan page %d legibility=%s blur=%.2f",
                        idx,
                        legibility.is_legible,
                        legibility.blur_score,
                    )
                except ValueError as exc:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Page {idx} is not a valid readable image: {exc}",
                    ) from exc

                try:
                    blob = compress_image_for_storage(raw_bytes)
                except (ValueError, StorageError) as exc:
                    raise HTTPException(status_code=400, detail=f"Page {idx} image error.") from exc

                image_blobs.append(blob)
                image_inputs.append(
                    ImageInput(
                        data=blob.data,
                        content_type=blob.content_type,
                        page_number=idx,
                    )
                )
        finally:
            for upload in uploads:
                try:
                    await upload.close()
                except Exception:  # noqa: BLE001
                    pass

        try:
            extracted = extract_document(image_inputs, doc_type=doc_type, settings=active_settings)
        except ExtractionError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        if doc_type == DocType.SHOP_LEASE:
            assert isinstance(extracted.data, LeaseExtraction)
            findings, cashflow = evaluate_lease(
                extracted.data,
                business_profile=business_profile,
                annual_opportunity_cost_rate=active_settings.deposit_opportunity_cost_rate,
            )
            cost_breakdown = cashflow.breakdown
        else:
            assert isinstance(extracted.data, SupplierQuoteExtraction)
            findings, cost_breakdown = evaluate_supplier_quote(
                extracted.data,
                business_profile=business_profile,
            )

        field_confidences = build_field_confidences(extracted.data)

        summary_en, summary_kn = _build_audio_summary_text(
            doc_type=doc_type,
            title=extracted.title,
            cost_breakdown=cost_breakdown,
            findings=findings,
        )

        summary_tts = synthesize_kannada(summary_kn, settings=active_settings)
        summary_audio_blob = (
            PreparedBlob(
                data=summary_tts.audio_bytes,
                content_type=summary_tts.content_type,
                extension=summary_tts.extension,
            )
            if summary_tts.audio_bytes
            else None
        )

        finding_audio_blobs: dict[str, PreparedBlob] = {}
        if active_settings.should_mock_tts or active_settings.sarvam_tts_per_finding:
            for finding in findings:
                f_tts = synthesize_kannada(finding.explanation_kn, settings=active_settings)
                if f_tts.audio_bytes:
                    finding_audio_blobs[finding.id] = PreparedBlob(
                        data=f_tts.audio_bytes,
                        content_type=f_tts.content_type,
                        extension=f_tts.extension,
                    )

        report = ScanReport(
            id=str(uuid.uuid4()),
            device_id=clean_device_id,
            title=extracted.title,
            doc_type=doc_type,
            business_profile=business_profile,
            created_at=datetime.now(timezone.utc),
            image_urls=[],
            audio_summary_url=None,
            audio_summary_text_en=summary_en,
            audio_summary_text_kn=summary_kn,
            cost_breakdown=cost_breakdown,
            findings=findings,
            field_confidences=field_confidences,
        )

        base_url = str(request.base_url).rstrip("/")
        active_store = _get_store(app)
        try:
            saved_report = active_store.save_scan(
                report=report,
                image_blobs=image_blobs,
                summary_audio=summary_audio_blob,
                finding_audios=finding_audio_blobs,
                base_url=base_url,
                require_active_device=require_active_device,
            )
        except DeviceRevokedError as exc:
            raise _unauthorized("Device token has been revoked.") from exc
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        return ScanReport.model_validate(saved_report.model_dump())

    @app.get("/api/scans", response_model=list[ScanSummary])
    def list_device_scans(
        request: Request,
        device_id: Optional[str] = Query(default=None),
    ) -> list[ScanSummary]:
        clean_device_id = _resolve_device_id(request, device_id)

        active_store = _get_store(app)
        try:
            return active_store.list_scans(clean_device_id)
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/scans/{scan_id}", response_model=ScanReport)
    def get_scan_report(
        request: Request,
        scan_id: str,
        device_id: Optional[str] = Query(default=None),
    ) -> ScanReport:
        clean_device_id = _resolve_device_id(request, device_id)

        base_url = str(request.base_url).rstrip("/")
        active_store = _get_store(app)
        try:
            report = active_store.get_scan(scan_id, clean_device_id, base_url=base_url)
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        if report is None:
            raise HTTPException(status_code=404, detail="Scan not found.")
        return report

    @app.delete("/api/scans/{scan_id}", response_model=ScanDeleteResponse)
    def delete_scan_report(
        request: Request,
        scan_id: str,
        auth: AuthContext = Depends(_require_authenticated_device),
    ) -> ScanDeleteResponse:
        store = _get_store(request.app)
        safe_scan_id = redact_sensitive_text(scan_id, max_chars=64)
        try:
            result = store.delete_scan(scan_id, auth.device_id)
        except StorageError as exc:
            logger.error("Scan deletion failed for scan=%s error=%s", safe_scan_id, type(exc).__name__)
            raise HTTPException(
                status_code=502,
                detail="Storage cleanup failed while deleting scan; please retry.",
            ) from exc

        if not result.deleted:
            raise HTTPException(status_code=404, detail="Scan not found.")

        logger.info(
            "Scan deleted: scan_id=%s deleted_blobs=%d skipped_invalid=%d",
            safe_scan_id,
            result.deleted_blobs,
            result.skipped_invalid_keys,
        )
        return ScanDeleteResponse(
            scan_id=scan_id,
            deleted_blobs=result.deleted_blobs,
        )

    @app.delete("/api/devices/me", response_model=DeviceDeleteResponse)
    def delete_current_device(
        request: Request,
        purge_data: bool = Query(default=True),
        auth: AuthContext = Depends(_require_authenticated_device),
    ) -> JSONResponse:
        store = _get_store(request.app)
        try:
            # Revoke first so concurrent requests with this bearer token stop immediately.
            revoked = store.revoke_device(auth.device_id)
        except StorageError as exc:
            logger.error("Device revocation failed: %s", type(exc).__name__)
            raise HTTPException(status_code=500, detail="Failed to revoke device.") from exc

        deleted_scans = 0
        failed_scans = 0
        if purge_data:
            try:
                owned_scans = store.list_scans(auth.device_id)
            except StorageError as exc:
                logger.error("Device scan enumeration failed during delete: %s", type(exc).__name__)
                owned_scans = []
                failed_scans = 1
            else:
                for summary in owned_scans:
                    try:
                        del_res = store.delete_scan(summary.id, auth.device_id)
                        if del_res.deleted:
                            deleted_scans += 1
                    except StorageError:
                        failed_scans += 1

        status_label: Literal["revoked", "revoked_partial_cleanup"] = (
            "revoked" if failed_scans == 0 else "revoked_partial_cleanup"
        )
        status_code = 200 if failed_scans == 0 else 202
        logger.info(
            "Device revoked: newly_revoked=%s purge_data=%s deleted_scans=%d failed_scans=%d",
            revoked,
            purge_data,
            deleted_scans,
            failed_scans,
        )
        payload = DeviceDeleteResponse(
            status=status_label,
            device_revoked=True,
            deleted_scans=deleted_scans,
            failed_scans=failed_scans,
        )
        return JSONResponse(status_code=status_code, content=payload.model_dump())

    @app.get("/api/media/{bucket}/{owner_device_id}/{scan_id}/{filename}")
    def get_local_media(
        request: Request,
        bucket: str,
        owner_device_id: str,
        scan_id: str,
        filename: str,
        exp: Optional[int] = Query(default=None),
        sig: Optional[str] = Query(default=None),
    ) -> FileResponse:
        active_store = _get_store(app)
        if not isinstance(active_store, LocalScanStore):
            raise HTTPException(status_code=404, detail="Media not found.")

        if exp is not None or sig is not None:
            media_secret = app.state.media_signing_secret
            if not media_secret:
                raise HTTPException(
                    status_code=503,
                    detail="Media signing is not configured.",
                )
            if exp is None or not sig or not verify_local_media_signature(
                bucket=bucket,
                owner_device_id=owner_device_id,
                scan_id=scan_id,
                filename=filename,
                exp=exp,
                sig=sig,
                secret=media_secret,
            ):
                raise HTTPException(status_code=403, detail="Invalid or expired media signature.")
            authorized_device_id = owner_device_id
        else:
            auth = _authenticate_bearer_if_present(request)
            if auth is None:
                raise _unauthorized("Missing media signature or bearer token.")
            if auth.device_id != owner_device_id:
                raise HTTPException(status_code=404, detail="Media not found.")
            authorized_device_id = auth.device_id

        media_path = active_store.resolve_media_path(bucket, authorized_device_id, scan_id, filename)
        if media_path is None:
            raise HTTPException(status_code=404, detail="Media not found.")

        suffix = media_path.suffix.lower()
        media_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
            ".wav": "audio/wav",
            ".mp3": "audio/mpeg",
        }.get(suffix, "application/octet-stream")
        return FileResponse(path=str(media_path), media_type=media_type)

    return app


app = create_app()

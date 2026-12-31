"""FastAPI application exposing the Locked Kavach API Contract."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Literal, Optional
import uuid

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.config import Settings, load_settings
from app.db import (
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
from app.rules.formatting import format_inr
from app.rules.lease_rules import evaluate_lease
from app.rules.models import LeaseExtraction, SupplierQuoteExtraction
from app.rules.quote_rules import evaluate_supplier_quote
from app.schemas import (
    BusinessProfile,
    CostBreakdown,
    DocType,
    Finding,
    FindingCategory,
    LegibilityResponse,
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
        app.state.store = create_store(app.state.settings)
    return app.state.store


def create_app(
    settings: Optional[Settings] = None,
    store: Optional[ScanStore] = None,
) -> FastAPI:
    """Create and configure the Kavach FastAPI app instance."""
    cfg = settings or load_settings()

    app = FastAPI(
        title="Kavach API",
        version="0.1.0",
        description="Vernacular pre-signing contract risk & cost screener API.",
    )
    app.state.settings = cfg
    app.state.store = store

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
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

    @app.post("/api/legibility", response_model=LegibilityResponse)
    async def check_page_legibility(
        file: UploadFile = File(...),
        page_number: int = Form(default=1, ge=1),
    ) -> LegibilityResponse:
        raw_bytes = await _read_upload_limited(file, max_bytes=MAX_IMAGE_BYTES)
        try:
            return check_legibility_bytes(raw_bytes, page_number=page_number)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/scan", response_model=ScanReport)
    async def scan_document(
        request: Request,
        device_id: str = Form(...),
        doc_type: DocType = Form(...),
        business_profile: BusinessProfile = Form(...),
        language: Literal["en", "kn"] = Form(default="kn"),
        files_bracket: Optional[list[UploadFile]] = File(default=None, alias="files[]"),
        files: Optional[list[UploadFile]] = File(default=None),
    ) -> ScanReport:
        _ = language  # Accepted per contract; responses always include bilingual EN + KN copy.
        active_settings: Settings = app.state.settings

        try:
            clean_device_id = validate_device_id(device_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        uploads = [*(files_bracket or []), *(files or [])]
        if not uploads:
            raise HTTPException(status_code=400, detail="At least one document image is required.")
        if len(uploads) > active_settings.max_scan_pages:
            raise HTTPException(
                status_code=400,
                detail=f"Maximum {active_settings.max_scan_pages} pages allowed per scan.",
            )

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
            )
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        return ScanReport.model_validate(saved_report.model_dump())

    @app.get("/api/scans", response_model=list[ScanSummary])
    def list_device_scans(device_id: str = Query(..., min_length=1)) -> list[ScanSummary]:
        try:
            clean_device_id = validate_device_id(device_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        active_store = _get_store(app)
        try:
            return active_store.list_scans(clean_device_id)
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/scans/{scan_id}", response_model=ScanReport)
    def get_scan_report(
        request: Request,
        scan_id: str,
        device_id: str = Query(..., min_length=1),
    ) -> ScanReport:
        try:
            clean_device_id = validate_device_id(device_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        base_url = str(request.base_url).rstrip("/")
        active_store = _get_store(app)
        try:
            report = active_store.get_scan(scan_id, clean_device_id, base_url=base_url)
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        if report is None:
            raise HTTPException(status_code=404, detail="Scan not found.")
        return report

    @app.get("/api/media/{bucket}/{owner_device_id}/{scan_id}/{filename}")
    def get_local_media(
        bucket: str,
        owner_device_id: str,
        scan_id: str,
        filename: str,
        device_id: str = Query(..., min_length=1),
    ) -> FileResponse:
        try:
            clean_device_id = validate_device_id(device_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        active_store = _get_store(app)
        if not isinstance(active_store, LocalScanStore):
            raise HTTPException(status_code=404, detail="Media not found.")
        if owner_device_id != clean_device_id:
            raise HTTPException(status_code=404, detail="Media not found.")

        media_path = active_store.resolve_media_path(bucket, clean_device_id, scan_id, filename)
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

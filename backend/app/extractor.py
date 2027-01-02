"""Vision-LLM structured fact extractor for Kavach documents.

Strict separation of concerns:
- Extracts ONLY document facts: numeric fields, verbatim spans, handwritten
  override flags, 1-based page numbers, and normalized [y_min, x_min, y_max, x_max]
  (0..1000) bounding boxes.
- MUST NOT compute cash-flow totals, deposit opportunity cost, omissions, or
  statutory/tax verdicts. All math and rules live in `backend/app/rules/`.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import math
from typing import Any, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from app.config import Settings
from app.logging_utils import format_gemini_error_context
from app.rules.models import (
    CounterpartyRole,
    EnterpriseActivity,
    EnterpriseTier,
    EvidenceSpan,
    GstTreatment,
    LeaseExtraction,
    LockInScope,
    PaymentTrigger,
    RawFieldConfidence,
    SupplierQuoteExtraction,
)
from app.schemas import ConfidenceLevel, DocType, validate_normalized_bbox

logger = logging.getLogger(__name__)

_ALLOWED_LEASE_OVERRIDES = {"base_monthly_rent", "cam_monthly", "security_deposit"}
_ALLOWED_QUOTE_OVERRIDES = {"quoted_amount", "freight_or_packing_fee"}


class ExtractionError(RuntimeError):
    """Raised when live Vision-LLM extraction fails without leaking secrets."""


@dataclass(frozen=True)
class ImageInput:
    """Single uploaded document page passed to the extractor."""

    data: bytes
    content_type: str = "image/jpeg"
    page_number: int = 1


@dataclass(frozen=True)
class ExtractionResult:
    """Extractor output pairing a display title with a typed Wave 1 model."""

    title: str
    data: Union[LeaseExtraction, SupplierQuoteExtraction]
    is_mock: bool = False


# ---------------------------------------------------------------------------
# Gemini-schema-safe DTOs (avoid dict[str, ...] for structured JSON output)
# ---------------------------------------------------------------------------
class _OverrideItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    field_name: str
    value: float


class _EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    key: str
    page_number: Optional[int] = None
    verbatim_quote: Optional[str] = None
    bbox: Optional[list[float]] = None
    is_handwritten_override: bool = False
    printed_value: Optional[str] = None
    handwritten_value: Optional[str] = None


class _FieldConfidenceItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    field_name: str
    level: ConfidenceLevel = ConfidenceLevel.MEDIUM
    is_handwritten: bool = False
    is_ambiguous: bool = False
    note: Optional[str] = None


class _GeminiLeasePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = "Commercial Shop Lease"
    base_monthly_rent: float = Field(..., ge=0)
    cam_monthly: float = Field(default=0.0, ge=0)
    security_deposit: float = Field(default=0.0, ge=0)
    annual_escalation_pct: Optional[float] = Field(default=None, ge=0)
    eviction_notice_days: Optional[int] = Field(default=None, ge=0)
    deposit_refund_days: Optional[int] = Field(default=None, ge=0)
    gst_treatment: GstTreatment = GstTreatment.UNSPECIFIED
    gst_rate: Optional[float] = Field(default=None, ge=0, le=1)
    lease_term_months: int = Field(default=11, ge=1)
    lock_in_months: Optional[int] = Field(default=None, ge=0)
    lock_in_scope: LockInScope = LockInScope.UNKNOWN
    lock_in_start_description: Optional[str] = None
    lock_in_end_description: Optional[str] = None
    lock_in_is_ambiguous: Optional[bool] = None
    unilateral_deposit_forfeiture: Optional[bool] = None
    arbitrary_eviction_without_cause: Optional[bool] = None
    uncapped_maintenance_pass_through: Optional[bool] = None
    cam_is_capped: Optional[bool] = None
    has_bescom_submeter_terms: Optional[bool] = None
    has_repair_split_terms: Optional[bool] = None
    handwritten_overrides: list[_OverrideItem] = Field(default_factory=list)
    evidence: list[_EvidenceItem] = Field(default_factory=list)
    field_confidences: list[_FieldConfidenceItem] = Field(default_factory=list)


class _GeminiQuotePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = "Supplier Quote"
    quoted_amount: float = Field(..., ge=0)
    freight_or_packing_fee: float = Field(default=0.0, ge=0)
    gst_treatment: GstTreatment = GstTreatment.UNSPECIFIED
    gst_rate: Optional[float] = Field(default=None, ge=0, le=1)
    payment_days: Optional[int] = Field(default=None, ge=0)
    has_written_agreement: Optional[bool] = None
    payment_trigger: PaymentTrigger = PaymentTrigger.UNSPECIFIED
    advance_pct: Optional[float] = Field(default=None, ge=0, le=100)
    is_advance_non_refundable: Optional[bool] = None
    delivery_sla_days: Optional[int] = Field(default=None, ge=0)
    damaged_return_window_days: Optional[int] = Field(default=None, ge=0)
    user_role: CounterpartyRole = CounterpartyRole.UNKNOWN
    supplier_udyam_registered: Optional[bool] = None
    supplier_enterprise_tier: EnterpriseTier = EnterpriseTier.UNKNOWN
    supplier_activity_type: EnterpriseActivity = EnterpriseActivity.UNKNOWN
    handwritten_overrides: list[_OverrideItem] = Field(default_factory=list)
    evidence: list[_EvidenceItem] = Field(default_factory=list)
    field_confidences: list[_FieldConfidenceItem] = Field(default_factory=list)


_LEASE_PROMPT = (
    "You are extracting factual fields from an Indian commercial 11-month shop lease "
    "photo. Extract ONLY what appears in the document. Do NOT calculate total monthly "
    "cost, deposit opportunity cost, missing-clause verdicts, or legal advice.\n"
    "- Put the original printed amount in base_monthly_rent / cam_monthly / security_deposit.\n"
    "- If a handwritten edit overrides a printed amount, add an entry in handwritten_overrides "
    "with field_name and the handwritten numeric value, and set is_handwritten_override=true "
    "in its evidence item along with printed_value and handwritten_value.\n"
    "- Lock-in period is STRICTLY DISTINCT from lease_term_months (total lease duration). "
    "NEVER infer lock_in_months from lease_term_months. If no lock-in clause is stated, "
    "leave lock_in_months=null, lock_in_scope='unknown', lock_in_start_description=null, "
    "lock_in_end_description=null, lock_in_is_ambiguous=null. If a lock-in clause appears "
    "but duration, start/end window, or who it binds is unclear or contradictory, set "
    "lock_in_is_ambiguous=true and do NOT invent legal interpretations.\n"
    "- Use null for any field not clearly stated (never guess gst_treatment, refund days, "
    "BESCOM sub-meter terms, lock-in period, or repair split).\n"
    "- Provide verbatim_quote, 1-based page_number, and normalized bbox "
    "[y_min, x_min, y_max, x_max] in 0..1000 for evidence items keyed by clause name "
    "(e.g., deposit, deposit_forfeiture, rent, escalation, eviction, lock_in, maintenance, "
    "gst, electricity, repairs, deposit_refund).\n"
    "- Populate field_confidences with categorical level ('high', 'medium', 'low', or "
    "'missing'), is_handwritten, and is_ambiguous for extracted fields. Never mark missing "
    "fields as 'high'."
)

_QUOTE_PROMPT = (
    "You are extracting factual fields from an Indian B2B supplier quote or purchase order. "
    "Extract ONLY what appears in the document. Do NOT calculate totals, tax advice, or "
    "statutory verdicts.\n"
    "- Put the original printed base in quoted_amount and freight_or_packing_fee.\n"
    "- If a handwritten edit overrides a printed amount, record it in handwritten_overrides "
    "and mark its evidence span with is_handwritten_override=true.\n"
    "- Use null / unknown for missing or ambiguous fields — do NOT assume Udyam registration, "
    "enterprise tier (micro/small/medium), or manufacturer/service vs pure trader status "
    "unless explicitly printed on the document.\n"
    "- user_role means the Kavach app user's role ('buyer', 'supplier', or 'unknown'). "
    "Do NOT infer app-user identity from the document issuer: a supplier-issued quotation "
    "addressed to a buyer does not establish who uploaded it. Only return 'buyer' or "
    "'supplier' when supported by explicit evidence identifying the app user; otherwise "
    "return 'unknown'.\n"
    "- Provide verbatim_quote, 1-based page_number, and normalized bbox "
    "[y_min, x_min, y_max, x_max] in 0..1000 for evidence items keyed by clause name "
    "(e.g., payment_terms, gst, price, advance, delivery, returns).\n"
    "- Populate field_confidences with categorical level ('high', 'medium', 'low', or "
    "'missing'), is_handwritten, and is_ambiguous for extracted fields. Never mark missing "
    "fields as 'high'."
)


def _sanitize_bbox(raw: Any) -> Optional[list[int]]:
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)) and len(raw) == 4:
        normalized: list[int] = []
        valid_nums = True
        for item in raw:
            if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
                valid_nums = False
                break
            normalized.append(int(round(item)))
        if valid_nums:
            raw = normalized
    try:
        return validate_normalized_bbox(raw)
    except ValueError:
        logger.warning("Dropping invalid bbox from Vision-LLM output")
        return None


def _sanitize_evidence(
    items: list[_EvidenceItem],
    max_page: int,
) -> dict[str, EvidenceSpan]:
    evidence: dict[str, EvidenceSpan] = {}
    for item in items:
        key = item.key.strip().lower()
        if not key:
            continue
        page: Optional[int] = None
        if item.page_number is not None and 1 <= item.page_number <= max_page:
            page = item.page_number
        quote = item.verbatim_quote.strip() if item.verbatim_quote else None
        if quote == "":
            quote = None
        bbox = _sanitize_bbox(item.bbox)
        evidence[key] = EvidenceSpan(
            page_number=page,
            verbatim_quote=quote,
            bbox=bbox,
            is_handwritten_override=bool(item.is_handwritten_override),
            printed_value=item.printed_value,
            handwritten_value=item.handwritten_value,
        )
    return evidence


def _sanitize_overrides(
    items: list[_OverrideItem],
    allowed_fields: set[str],
) -> dict[str, float]:
    overrides: dict[str, float] = {}
    for item in items:
        field_name = item.field_name.strip()
        if field_name not in allowed_fields:
            continue
        if isinstance(item.value, bool) or not math.isfinite(item.value) or item.value < 0:
            continue
        overrides[field_name] = float(item.value)
    return overrides


def _sanitize_field_confidences(
    items: list[_FieldConfidenceItem],
) -> dict[str, RawFieldConfidence]:
    result: dict[str, RawFieldConfidence] = {}
    for item in items:
        name = item.field_name.strip()
        if not name:
            continue
        note = item.note.strip() if item.note else None
        result[name] = RawFieldConfidence(
            level=item.level,
            is_handwritten=bool(item.is_handwritten),
            is_ambiguous=bool(item.is_ambiguous),
            note=note or None,
        )
    return result


def _convert_lease_payload(payload: _GeminiLeasePayload, max_page: int) -> ExtractionResult:
    data = LeaseExtraction(
        base_monthly_rent=payload.base_monthly_rent,
        cam_monthly=payload.cam_monthly,
        security_deposit=payload.security_deposit,
        annual_escalation_pct=payload.annual_escalation_pct,
        eviction_notice_days=payload.eviction_notice_days,
        deposit_refund_days=payload.deposit_refund_days,
        gst_treatment=payload.gst_treatment,
        gst_rate=payload.gst_rate,
        lease_term_months=payload.lease_term_months,
        lock_in_months=payload.lock_in_months,
        lock_in_scope=payload.lock_in_scope,
        lock_in_start_description=(payload.lock_in_start_description or "").strip() or None,
        lock_in_end_description=(payload.lock_in_end_description or "").strip() or None,
        lock_in_is_ambiguous=payload.lock_in_is_ambiguous,
        unilateral_deposit_forfeiture=payload.unilateral_deposit_forfeiture,
        arbitrary_eviction_without_cause=payload.arbitrary_eviction_without_cause,
        uncapped_maintenance_pass_through=payload.uncapped_maintenance_pass_through,
        cam_is_capped=payload.cam_is_capped,
        has_bescom_submeter_terms=payload.has_bescom_submeter_terms,
        has_repair_split_terms=payload.has_repair_split_terms,
        handwritten_overrides=_sanitize_overrides(
            payload.handwritten_overrides,
            _ALLOWED_LEASE_OVERRIDES,
        ),
        evidence=_sanitize_evidence(payload.evidence, max_page=max_page),
        field_confidences=_sanitize_field_confidences(payload.field_confidences),
    )
    title = payload.title.strip() or "Commercial Shop Lease"
    return ExtractionResult(title=title, data=data, is_mock=False)


def _convert_quote_payload(payload: _GeminiQuotePayload, max_page: int) -> ExtractionResult:
    data = SupplierQuoteExtraction(
        quoted_amount=payload.quoted_amount,
        freight_or_packing_fee=payload.freight_or_packing_fee,
        gst_treatment=payload.gst_treatment,
        gst_rate=payload.gst_rate,
        payment_days=payload.payment_days,
        has_written_agreement=payload.has_written_agreement,
        payment_trigger=payload.payment_trigger,
        advance_pct=payload.advance_pct,
        is_advance_non_refundable=payload.is_advance_non_refundable,
        delivery_sla_days=payload.delivery_sla_days,
        damaged_return_window_days=payload.damaged_return_window_days,
        user_role=payload.user_role,
        supplier_udyam_registered=payload.supplier_udyam_registered,
        supplier_enterprise_tier=payload.supplier_enterprise_tier,
        supplier_activity_type=payload.supplier_activity_type,
        handwritten_overrides=_sanitize_overrides(
            payload.handwritten_overrides,
            _ALLOWED_QUOTE_OVERRIDES,
        ),
        evidence=_sanitize_evidence(payload.evidence, max_page=max_page),
        field_confidences=_sanitize_field_confidences(payload.field_confidences),
    )
    title = payload.title.strip() or "Supplier Quote"
    return ExtractionResult(title=title, data=data, is_mock=False)


def _mock_lease_extraction(num_pages: int) -> ExtractionResult:
    """Deterministic offline shop lease fixture with handwritten rent override & omissions."""
    page_two = min(2, max(1, num_pages))
    data = LeaseExtraction(
        base_monthly_rent=22000.0,
        cam_monthly=3500.0,
        security_deposit=250000.0,
        annual_escalation_pct=15.0,
        eviction_notice_days=15,
        deposit_refund_days=None,  # Intentionally omitted
        gst_treatment=GstTreatment.UNSPECIFIED,  # Intentionally silent
        gst_rate=None,
        lease_term_months=11,
        unilateral_deposit_forfeiture=True,
        arbitrary_eviction_without_cause=False,
        uncapped_maintenance_pass_through=False,
        cam_is_capped=True,
        has_bescom_submeter_terms=None,  # Intentionally omitted (unanchored)
        has_repair_split_terms=None,  # Intentionally omitted (unanchored)
        handwritten_overrides={"base_monthly_rent": 25000.0},
        evidence={
            "deposit": EvidenceSpan(
                page_number=1,
                verbatim_quote=(
                    "6. Security Deposit: The Lessee shall pay Rs. 2,50,000/- as "
                    "interest-free deposit, to be adjusted against damages at Lessor's "
                    "sole discretion upon vacating."
                ),
                bbox=[290, 62, 470, 938],
            ),
            "rent": EvidenceSpan(
                page_number=page_two,
                verbatim_quote=(
                    "3. Monthly Rent: Rs. 25,000/- [handwritten over printed Rs. 22,000/-] "
                    "with 15% escalation upon renewal every 11 months."
                ),
                bbox=[220, 62, 390, 938],
                is_handwritten_override=True,
                printed_value="22000",
                handwritten_value="25000",
            ),
            "escalation": EvidenceSpan(
                page_number=page_two,
                verbatim_quote="Annual rent escalation shall be 15% upon each 11-month renewal.",
                bbox=[220, 62, 390, 938],
            ),
            "eviction": EvidenceSpan(
                page_number=page_two,
                verbatim_quote=(
                    "8. Termination: Lessor may require Lessee to vacate with 15 days' notice."
                ),
                bbox=[540, 62, 690, 938],
            ),
            # Note: 'electricity'/'bescom', 'repairs'/'maintenance', and 'gst' are
            # intentionally left absent so unanchored omissions return null page/quote/bbox.
        },
        field_confidences={
            "base_monthly_rent": RawFieldConfidence(level=ConfidenceLevel.MEDIUM, is_handwritten=True),
            "cam_monthly": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "security_deposit": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "annual_escalation_pct": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "eviction_notice_days": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "lease_term_months": RawFieldConfidence(level=ConfidenceLevel.HIGH),
        },
    )
    return ExtractionResult(
        title="Jayanagar Bakery Shop Lease",
        data=data,
        is_mock=True,
    )


def _mock_quote_extraction(num_pages: int) -> ExtractionResult:
    """Deterministic offline supplier quote fixture with Net 90 + ambiguous Udyam eligibility."""
    _ = num_pages
    data = SupplierQuoteExtraction(
        quoted_amount=42000.0,
        freight_or_packing_fee=0.0,
        gst_treatment=GstTreatment.UNSPECIFIED,
        gst_rate=None,
        payment_days=90,
        has_written_agreement=True,
        payment_trigger=PaymentTrigger.INVOICE_DATE,
        advance_pct=None,
        is_advance_non_refundable=None,
        delivery_sla_days=None,
        damaged_return_window_days=None,  # Intentionally omitted
        user_role=CounterpartyRole.BUYER,
        supplier_udyam_registered=None,  # Intentionally ambiguous -> CA review flag
        supplier_enterprise_tier=EnterpriseTier.UNKNOWN,
        supplier_activity_type=EnterpriseActivity.UNKNOWN,
        handwritten_overrides={},
        evidence={
            "payment_terms": EvidenceSpan(
                page_number=1,
                verbatim_quote=(
                    "Payment Terms: Net 90 days from invoice date. Late balance interest at 24% p.a."
                ),
                bbox=[440, 62, 600, 938],
            ),
            # Note: 'gst' and 'returns' intentionally absent for null omission anchors.
        },
        field_confidences={
            "quoted_amount": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "freight_or_packing_fee": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "payment_days": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "has_written_agreement": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "payment_trigger": RawFieldConfidence(level=ConfidenceLevel.HIGH),
            "user_role": RawFieldConfidence(level=ConfidenceLevel.MEDIUM),
        },
    )
    return ExtractionResult(
        title="Sri Lakshmi Packaging Quote",
        data=data,
        is_mock=True,
    )


def extract_document(
    images: list[ImageInput],
    doc_type: DocType,
    settings: Settings,
) -> ExtractionResult:
    """Extract structured facts from uploaded contract pages.

    Uses deterministic offline fixtures when `settings.mock_ai` is True or
    `GEMINI_API_KEY` is unset. Never computes cash-flow math or rule verdicts.
    """
    if not images:
        raise ValueError("at least one image is required for extraction")

    if settings.should_mock_ai:
        if not settings.mock_ai and not settings.gemini_api_key:
            logger.warning("GEMINI_API_KEY unset; falling back to deterministic mock extractor")
        if doc_type == DocType.SHOP_LEASE:
            return _mock_lease_extraction(len(images))
        return _mock_quote_extraction(len(images))

    # Lazy import so offline/mock runs avoid loading google-genai or emitting SDK warnings.
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise ExtractionError("google-genai package is not installed") from exc

    prompt = _LEASE_PROMPT if doc_type == DocType.SHOP_LEASE else _QUOTE_PROMPT
    schema_cls: type[BaseModel] = (
        _GeminiLeasePayload if doc_type == DocType.SHOP_LEASE else _GeminiQuotePayload
    )

    contents: list[Any] = [prompt]
    for idx, img in enumerate(images, start=1):
        contents.append(f"Page {idx}:")
        contents.append(types.Part.from_bytes(data=img.data, mime_type=img.content_type))

    try:
        # `HttpOptions.timeout` is in milliseconds; keep coordinated with mobile DEFAULT_SCAN_TIMEOUT_MS (90_000 ms).
        client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=settings.gemini_timeout_ms),
        )
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema_cls,
                temperature=0.0,
            ),
        )
        usage = getattr(response, "usage_metadata", None)
        logger.info(
            "Vision-LLM extraction completed: model=%s prompt_tokens=%s output_tokens=%s total_tokens=%s",
            getattr(response, "model_version", None) or settings.gemini_model,
            getattr(usage, "prompt_token_count", None),
            getattr(usage, "candidates_token_count", None),
            getattr(usage, "total_token_count", None),
        )
        raw_text = getattr(response, "text", None)
        if not raw_text:
            raise ExtractionError("Vision-LLM returned an empty response")
        parsed = schema_cls.model_validate_json(raw_text)
    except ExtractionError:
        raise
    except Exception as exc:  # noqa: BLE001 — sanitize external SDK errors
        ctx = format_gemini_error_context(exc, api_key=settings.gemini_api_key)
        logger.error(
            "Vision-LLM extraction failed: type=%s code=%s status=%s",
            ctx["exc_type"],
            ctx["code"],
            ctx["status"],
        )
        raise ExtractionError("Document extraction failed") from exc

    if doc_type == DocType.SHOP_LEASE:
        assert isinstance(parsed, _GeminiLeasePayload)
        return _convert_lease_payload(parsed, max_page=len(images))

    assert isinstance(parsed, _GeminiQuotePayload)
    return _convert_quote_payload(parsed, max_page=len(images))

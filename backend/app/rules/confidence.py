"""Deterministic per-field confidence normalization and review flagging.

Hard invariants (never bypassed by LLM output):
- Missing/unknown values are NEVER reported as high confidence.
- Handwritten overrides always carry `source="handwritten"`, `needs_review=True`,
  and are capped at `medium` confidence at most.
- Ambiguous fields (including ambiguous lock-in clauses) are capped at `low`
  confidence with `source="unclear"` and `needs_review=True`.
- Low-confidence fields (especially numeric values) always set `needs_review=True`.
- When the extractor omits confidence for a present field, default conservatively
  to `medium` — never silently claim `high`.
- Confidence is strictly categorical (`high` / `medium` / `low` / `missing`) to
  avoid displaying misleading decimal precision or implying verified correctness.
"""

from __future__ import annotations

from typing import Literal, Union

from app.rules.localization import field_label
from app.rules.models import (
    CounterpartyRole,
    EnterpriseActivity,
    EnterpriseTier,
    GstTreatment,
    LeaseExtraction,
    LockInScope,
    PaymentTrigger,
    RawFieldConfidence,
    SupplierQuoteExtraction,
)
from app.schemas import ConfidenceLevel, FieldConfidence

_LEASE_CONFIDENCE_FIELDS: tuple[str, ...] = (
    "base_monthly_rent",
    "cam_monthly",
    "security_deposit",
    "annual_escalation_pct",
    "eviction_notice_days",
    "deposit_refund_days",
    "lease_term_months",
    "lock_in_months",
    "lock_in_scope",
    "gst_treatment",
    "gst_rate",
)

_LEASE_EVIDENCE_ALIASES: dict[str, tuple[str, ...]] = {
    "base_monthly_rent": ("base_monthly_rent", "rent"),
    "cam_monthly": ("cam_monthly", "cam", "maintenance"),
    "security_deposit": ("security_deposit", "deposit"),
    "annual_escalation_pct": ("annual_escalation_pct", "escalation"),
    "eviction_notice_days": ("eviction_notice_days", "eviction", "termination"),
    "deposit_refund_days": ("deposit_refund_days", "deposit_refund"),
    "lease_term_months": ("lease_term_months", "lease_term", "term"),
    "lock_in_months": ("lock_in_months", "lock_in"),
    "lock_in_scope": ("lock_in_scope", "lock_in"),
    "gst_treatment": ("gst_treatment", "gst"),
    "gst_rate": ("gst_rate", "gst"),
}

_QUOTE_CONFIDENCE_FIELDS: tuple[str, ...] = (
    "quoted_amount",
    "freight_or_packing_fee",
    "gst_treatment",
    "gst_rate",
    "payment_days",
    "has_written_agreement",
    "payment_trigger",
    "advance_pct",
    "is_advance_non_refundable",
    "delivery_sla_days",
    "damaged_return_window_days",
    "user_role",
    "supplier_udyam_registered",
    "supplier_enterprise_tier",
    "supplier_activity_type",
)

_QUOTE_EVIDENCE_ALIASES: dict[str, tuple[str, ...]] = {
    "quoted_amount": ("quoted_amount", "price", "total"),
    "freight_or_packing_fee": ("freight_or_packing_fee", "freight", "packing"),
    "gst_treatment": ("gst_treatment", "gst"),
    "gst_rate": ("gst_rate", "gst"),
    "payment_days": ("payment_days", "payment_terms", "payment"),
    "has_written_agreement": ("has_written_agreement", "payment_terms"),
    "payment_trigger": ("payment_trigger", "payment_terms"),
    "advance_pct": ("advance_pct", "advance"),
    "is_advance_non_refundable": ("is_advance_non_refundable", "advance"),
    "delivery_sla_days": ("delivery_sla_days", "delivery"),
    "damaged_return_window_days": ("damaged_return_window_days", "returns", "damaged_lot"),
    "user_role": ("user_role",),
    "supplier_udyam_registered": ("supplier_udyam_registered", "udyam"),
    "supplier_enterprise_tier": ("supplier_enterprise_tier", "udyam"),
    "supplier_activity_type": ("supplier_activity_type", "udyam"),
}

_UNKNOWN_ENUM_VALUES = {
    GstTreatment.UNSPECIFIED,
    CounterpartyRole.UNKNOWN,
    EnterpriseTier.UNKNOWN,
    EnterpriseActivity.UNKNOWN,
    PaymentTrigger.UNSPECIFIED,
    LockInScope.UNKNOWN,
}

_LEVEL_RANK = {
    ConfidenceLevel.MISSING: 0,
    ConfidenceLevel.LOW: 1,
    ConfidenceLevel.MEDIUM: 2,
    ConfidenceLevel.HIGH: 3,
}


def _is_value_present(value: object) -> bool:
    if value is None:
        return False
    if value in _UNKNOWN_ENUM_VALUES:
        return False
    return True


def _cap_level(level: ConfidenceLevel, ceiling: ConfidenceLevel) -> ConfidenceLevel:
    return level if _LEVEL_RANK[level] <= _LEVEL_RANK[ceiling] else ceiling


def _has_handwritten_evidence(
    extraction: Union[LeaseExtraction, SupplierQuoteExtraction],
    field_name: str,
    aliases: dict[str, tuple[str, ...]],
) -> bool:
    if field_name in extraction.handwritten_overrides:
        return True
    for key in aliases.get(field_name, (field_name,)):
        span = extraction.evidence.get(key)
        if span is not None and span.is_handwritten_override:
            return True
    return False


def _normalize_single_field(
    extraction: Union[LeaseExtraction, SupplierQuoteExtraction],
    field_name: str,
    aliases: dict[str, tuple[str, ...]],
) -> FieldConfidence:
    raw_value = getattr(extraction, field_name, None)
    present = _is_value_present(raw_value)
    raw_conf: RawFieldConfidence | None = extraction.field_confidences.get(field_name)

    label_en = field_label(field_name, lang="en")
    label_kn = field_label(field_name, lang="kn")

    is_lock_in_ambiguous = (
        isinstance(extraction, LeaseExtraction)
        and field_name in ("lock_in_months", "lock_in_scope")
        and extraction.lock_in_is_ambiguous is True
    )
    is_handwritten = _has_handwritten_evidence(extraction, field_name, aliases) or (
        raw_conf is not None and raw_conf.is_handwritten
    )
    is_ambiguous = is_lock_in_ambiguous or (raw_conf is not None and raw_conf.is_ambiguous)

    source: Literal["printed", "handwritten", "not_found", "unclear"]
    reasons_en: list[str] = []
    reasons_kn: list[str] = []

    if not present:
        level = ConfidenceLevel.MISSING
        if is_ambiguous:
            source = "unclear"
            needs_review = True
            reasons_en.append("Mentioned clause is unclear or incomplete")
            reasons_kn.append("ಉಲ್ಲೇಖಿತ ಷರತ್ತು ಅಸ್ಪಷ್ಟವಾಗಿದೆ ಅಥವಾ ಅಪೂರ್ಣವಾಗಿದೆ")
        else:
            source = "not_found"
            needs_review = False
            reasons_en.append("Not stated in the scanned pages")
            reasons_kn.append("ಸ್ಕ್ಯಾನ್ ಮಾಡಿದ ಪುಟಗಳಲ್ಲಿ ತಿಳಿಸಿಲ್ಲ")
        return FieldConfidence(
            field_name=field_name,
            label_en=label_en,
            label_kn=label_kn,
            level=level,
            source=source,
            value_present=False,
            needs_review=needs_review,
            reason_en="; ".join(reasons_en) if reasons_en else None,
            reason_kn="; ".join(reasons_kn) if reasons_kn else None,
        )

    # Value IS present.
    if raw_conf is None or raw_conf.level == ConfidenceLevel.MISSING:
        # Never invent HIGH when the model did not report a valid confidence signal.
        level = ConfidenceLevel.MEDIUM
        reasons_en.append("Extractor did not report confidence; review if important")
        reasons_kn.append("ಸ್ಕ್ಯಾನ್ ವಿಶ್ವಾಸಾರ್ಹತೆ ವರದಿಯಾಗಿಲ್ಲ; ಮುಖ್ಯವಾದರೆ ಪರಿಶೀಲಿಸಿ")
    else:
        level = raw_conf.level

    source = "printed"
    needs_review = False

    if is_handwritten:
        source = "handwritten"
        level = _cap_level(level, ConfidenceLevel.MEDIUM)
        needs_review = True
        reasons_en.append("Handwritten value — verify against the original page")
        reasons_kn.append("ಕೈಬರಹದ ಮೊತ್ತ — ಮೂಲ ಪುಟದೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ")

    if is_ambiguous:
        source = "unclear"
        level = _cap_level(level, ConfidenceLevel.LOW)
        needs_review = True
        reasons_en.append("Text appears ambiguous or conflicting")
        reasons_kn.append("ಪಠ್ಯ ಅಸ್ಪಷ್ಟವಾಗಿದೆ ಅಥವಾ ಪರಸ್ಪರ ವಿರುದ್ಧವಾಗಿದೆ")

    if level == ConfidenceLevel.LOW:
        needs_review = True
        if not reasons_en:
            reasons_en.append("Low extraction confidence — double-check the document")
            reasons_kn.append("ಕಡಿಮೆ ಓದುವ ವಿಶ್ವಾಸಾರ್ಹತೆ — ದಾಖಲೆಯನ್ನು ಮತ್ತೊಮ್ಮೆ ಪರಿಶೀಲಿಸಿ")

    return FieldConfidence(
        field_name=field_name,
        label_en=label_en,
        label_kn=label_kn,
        level=level,
        source=source,
        value_present=True,
        needs_review=needs_review,
        reason_en="; ".join(reasons_en) if reasons_en else None,
        reason_kn="; ".join(reasons_kn) if reasons_kn else None,
    )


def build_field_confidences(
    extraction: Union[LeaseExtraction, SupplierQuoteExtraction],
) -> list[FieldConfidence]:
    """Produce normalized categorical FieldConfidence records for all supported fields."""
    if isinstance(extraction, LeaseExtraction):
        return [
            _normalize_single_field(extraction, field_name, _LEASE_EVIDENCE_ALIASES)
            for field_name in _LEASE_CONFIDENCE_FIELDS
        ]
    return [
        _normalize_single_field(extraction, field_name, _QUOTE_EVIDENCE_ALIASES)
        for field_name in _QUOTE_CONFIDENCE_FIELDS
    ]


def lookup_confidence_level(
    confidences: list[FieldConfidence],
    *field_names: str,
) -> ConfidenceLevel | None:
    """Return the lowest (most conservative) confidence level across matching fields."""
    matched = [fc.level for fc in confidences if fc.field_name in field_names]
    if not matched:
        return None
    return min(matched, key=lambda lvl: _LEVEL_RANK[lvl])

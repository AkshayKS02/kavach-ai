"""Typed input models for extracted lease and supplier quote facts.

Rule engines operate exclusively on these structured models so financial math
and statutory checks stay 100% deterministic and decoupled from vision/LLM extraction.
"""

from __future__ import annotations

from enum import Enum
import math
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas import ConfidenceLevel, validate_normalized_bbox


class GstTreatment(str, Enum):
    INCLUSIVE = "inclusive"
    EXCLUSIVE = "exclusive"
    EXEMPT = "exempt"
    UNSPECIFIED = "unspecified"


class CounterpartyRole(str, Enum):
    BUYER = "buyer"
    SUPPLIER = "supplier"
    UNKNOWN = "unknown"


class EnterpriseTier(str, Enum):
    MICRO = "micro"
    SMALL = "small"
    MEDIUM = "medium"
    UNREGISTERED = "unregistered"
    UNKNOWN = "unknown"


class EnterpriseActivity(str, Enum):
    MANUFACTURER = "manufacturer"
    SERVICE_PROVIDER = "service_provider"
    PURE_TRADER = "pure_trader"
    UNKNOWN = "unknown"


class PaymentTrigger(str, Enum):
    ACCEPTANCE = "acceptance"
    DEEMED_ACCEPTANCE = "deemed_acceptance"
    INVOICE_DATE = "invoice_date"
    DELIVERY_DATE = "delivery_date"
    UNSPECIFIED = "unspecified"


class LockInScope(str, Enum):
    TENANT_ONLY = "tenant_only"
    LANDLORD_ONLY = "landlord_only"
    MUTUAL = "mutual"
    UNKNOWN = "unknown"


class RawFieldConfidence(BaseModel):
    """Extractor-reported confidence signal prior to deterministic normalization."""

    model_config = ConfigDict(extra="forbid")

    level: ConfidenceLevel = ConfidenceLevel.MEDIUM
    is_handwritten: bool = False
    is_ambiguous: bool = False
    note: Optional[str] = None


class EvidenceSpan(BaseModel):
    """Document grounding metadata linking a fact or finding back to a page and quote."""

    model_config = ConfigDict(extra="forbid")

    page_number: Optional[int] = Field(default=None, ge=1)
    verbatim_quote: Optional[str] = None
    bbox: Optional[list[int]] = None
    is_handwritten_override: bool = False
    printed_value: Optional[str] = None
    handwritten_value: Optional[str] = None

    @field_validator("bbox", mode="before")
    @classmethod
    def _validate_bbox(cls, value: Any) -> Optional[list[int]]:
        return validate_normalized_bbox(value)


def _check_finite_non_negative(value: Optional[float], field_name: str) -> Optional[float]:
    if value is None:
        return None
    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be finite")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return value


class LeaseExtraction(BaseModel):
    """Structured facts extracted from an 11-month commercial shop lease."""

    model_config = ConfigDict(extra="forbid")

    base_monthly_rent: float = Field(..., ge=0)
    cam_monthly: float = Field(default=0.0, ge=0)
    security_deposit: float = Field(default=0.0, ge=0)
    annual_escalation_pct: Optional[float] = Field(default=None, ge=0)
    eviction_notice_days: Optional[int] = Field(default=None, ge=0)
    deposit_refund_days: Optional[int] = Field(default=None, ge=0)
    gst_treatment: GstTreatment = GstTreatment.UNSPECIFIED
    gst_rate: Optional[float] = Field(default=None, ge=0, le=1)
    lease_term_months: int = Field(default=11, gt=0)

    # Distinct from lease_term_months — NEVER infer lock-in from lease duration.
    lock_in_months: Optional[int] = Field(default=None, ge=0)
    lock_in_scope: LockInScope = LockInScope.UNKNOWN
    lock_in_start_description: Optional[str] = None
    lock_in_end_description: Optional[str] = None
    lock_in_is_ambiguous: Optional[bool] = None

    # Clause presence / trap indicators (None = unknown / silent in document)
    unilateral_deposit_forfeiture: Optional[bool] = None
    arbitrary_eviction_without_cause: Optional[bool] = None
    uncapped_maintenance_pass_through: Optional[bool] = None
    cam_is_capped: Optional[bool] = None
    has_bescom_submeter_terms: Optional[bool] = None
    has_repair_split_terms: Optional[bool] = None

    # Optional handwritten override amounts keyed by numeric field name
    # (e.g., {"base_monthly_rent": 28000, "security_deposit": 300000}).
    handwritten_overrides: dict[str, float] = Field(default_factory=dict)

    # Grounding spans keyed by field/rule name (e.g., "deposit", "escalation", "eviction").
    evidence: dict[str, EvidenceSpan] = Field(default_factory=dict)

    # Optional raw extraction confidence signals keyed by field name.
    field_confidences: dict[str, RawFieldConfidence] = Field(default_factory=dict)

    @field_validator("base_monthly_rent", "cam_monthly", "security_deposit")
    @classmethod
    def _validate_money(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("monetary field must be finite")
        return value

    @field_validator("annual_escalation_pct", "gst_rate")
    @classmethod
    def _validate_optional_rates(cls, value: Optional[float]) -> Optional[float]:
        return _check_finite_non_negative(value, "rate")

    @field_validator("handwritten_overrides")
    @classmethod
    def _validate_overrides(cls, overrides: dict[str, float]) -> dict[str, float]:
        allowed = {"base_monthly_rent", "cam_monthly", "security_deposit"}
        for key, value in overrides.items():
            if key not in allowed:
                raise ValueError(
                    f"unknown handwritten override field '{key}'; allowed: {sorted(allowed)}"
                )
            if isinstance(value, bool) or not math.isfinite(value) or value < 0:
                raise ValueError(f"handwritten override for '{key}' must be finite and non-negative")
        return overrides

    def effective_amount(self, field_name: str) -> tuple[float, bool]:
        """Return (effective_value, was_overridden) favoring handwritten overrides."""
        printed = float(getattr(self, field_name))
        if field_name in self.handwritten_overrides:
            override = float(self.handwritten_overrides[field_name])
            return override, not math.isclose(override, printed, abs_tol=1e-9)
        return printed, False


class SupplierQuoteExtraction(BaseModel):
    """Structured facts extracted from a B2B supplier quote or purchase order."""

    model_config = ConfigDict(extra="forbid")

    quoted_amount: float = Field(..., ge=0)
    freight_or_packing_fee: float = Field(default=0.0, ge=0)
    gst_treatment: GstTreatment = GstTreatment.UNSPECIFIED
    gst_rate: Optional[float] = Field(default=None, ge=0, le=1)

    # Payment & advance terms
    payment_days: Optional[int] = Field(default=None, ge=0)
    has_written_agreement: Optional[bool] = None
    payment_trigger: PaymentTrigger = PaymentTrigger.UNSPECIFIED
    advance_pct: Optional[float] = Field(default=None, ge=0, le=100)
    is_advance_non_refundable: Optional[bool] = None
    delivery_sla_days: Optional[int] = Field(default=None, ge=0)
    damaged_return_window_days: Optional[int] = Field(default=None, ge=0)

    # Explicit role & SUPPLIER eligibility metadata.
    # Never derive supplier eligibility solely from the buyer's business_profile.
    user_role: CounterpartyRole = CounterpartyRole.UNKNOWN
    supplier_udyam_registered: Optional[bool] = None
    supplier_enterprise_tier: EnterpriseTier = EnterpriseTier.UNKNOWN
    supplier_activity_type: EnterpriseActivity = EnterpriseActivity.UNKNOWN

    # Optional handwritten override amounts keyed by numeric field name.
    handwritten_overrides: dict[str, float] = Field(default_factory=dict)

    # Grounding spans keyed by clause name (e.g., "payment_terms", "gst", "advance").
    evidence: dict[str, EvidenceSpan] = Field(default_factory=dict)

    # Optional raw extraction confidence signals keyed by field name.
    field_confidences: dict[str, RawFieldConfidence] = Field(default_factory=dict)

    @field_validator("quoted_amount", "freight_or_packing_fee")
    @classmethod
    def _validate_money(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("monetary field must be finite")
        return value

    @field_validator("gst_rate", "advance_pct")
    @classmethod
    def _validate_optional_rates(cls, value: Optional[float]) -> Optional[float]:
        return _check_finite_non_negative(value, "rate")

    @field_validator("handwritten_overrides")
    @classmethod
    def _validate_overrides(cls, overrides: dict[str, float]) -> dict[str, float]:
        allowed = {"quoted_amount", "freight_or_packing_fee"}
        for key, value in overrides.items():
            if key not in allowed:
                raise ValueError(
                    f"unknown handwritten override field '{key}'; allowed: {sorted(allowed)}"
                )
            if isinstance(value, bool) or not math.isfinite(value) or value < 0:
                raise ValueError(f"handwritten override for '{key}' must be finite and non-negative")
        return overrides

    def effective_amount(self, field_name: str) -> tuple[float, bool]:
        """Return (effective_value, was_overridden) favoring handwritten overrides."""
        printed = float(getattr(self, field_name))
        if field_name in self.handwritten_overrides:
            override = float(self.handwritten_overrides[field_name])
            return override, not math.isclose(override, printed, abs_tol=1e-9)
        return printed, False

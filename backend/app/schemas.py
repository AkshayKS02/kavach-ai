"""Pydantic v2 schemas matching the Locked API Contract in PRD.md."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
import math
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocType(str, Enum):
    SHOP_LEASE = "shop_lease"
    SUPPLIER_QUOTE = "supplier_quote"


class BusinessProfile(str, Enum):
    UDYAM_MICRO = "udyam_micro"
    UDYAM_SMALL = "udyam_small"
    UDYAM_MEDIUM = "udyam_medium"
    TRADER_UNREGISTERED = "trader_unregistered"


class ProblemQuadrant(str, Enum):
    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"
    FULL_PAGE = "full_page"


class FindingCategory(str, Enum):
    WALK_AWAY_TRAP = "walk_away_trap"
    MISSING_CLAUSE = "missing_clause"
    NEGOTIATE = "negotiate"


class StatusBadge(str, Enum):
    CRITICAL = "critical"
    WARNING = "warning"
    SAFE = "safe"


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    MISSING = "missing"


class FieldConfidence(BaseModel):
    """Categorical extraction confidence & review metadata (never verified correctness)."""

    model_config = ConfigDict(extra="forbid")

    field_name: str
    label_en: str
    label_kn: str
    level: ConfidenceLevel
    source: Literal["printed", "handwritten", "not_found", "unclear"] = "printed"
    value_present: bool
    needs_review: bool = False
    reason_en: Optional[str] = None
    reason_kn: Optional[str] = None


class CostAdjustment(BaseModel):
    """Structured signed cost/override/assumption transparency item."""

    model_config = ConfigDict(extra="forbid")

    field: str
    kind: Literal["override", "add_on", "gst", "assumed_financing", "principal_override"]
    label_en: str
    label_kn: str
    printed_amount: float = Field(..., ge=0)
    effective_amount: float = Field(..., ge=0)
    delta: float
    is_override: bool = False
    is_assumed: bool = False
    included_in_total: bool = True
    basis_en: Optional[str] = None
    basis_kn: Optional[str] = None

    @field_validator("printed_amount", "effective_amount", "delta")
    @classmethod
    def _ensure_finite_adjustment(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("cost adjustment amount must be finite")
        return value


def validate_normalized_bbox(value: Any) -> Optional[list[int]]:
    """Validate normalized [y_min, x_min, y_max, x_max] coordinates in 0..1000."""
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("bbox must be a list of exactly 4 integers: [y_min, x_min, y_max, x_max]")

    coords: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError("bbox coordinates must be numeric values in 0..1000")
        if not math.isfinite(item):
            raise ValueError("bbox coordinates must be finite numbers in 0..1000")
        if isinstance(item, float) and not item.is_integer():
            raise ValueError("bbox coordinates must be integers in 0..1000")
        coord = int(item)
        if coord < 0 or coord > 1000:
            raise ValueError(f"bbox coordinate {coord} out of allowed range 0..1000")
        coords.append(coord)

    y_min, x_min, y_max, x_max = coords
    if y_min >= y_max:
        raise ValueError("bbox requires y_min < y_max")
    if x_min >= x_max:
        raise ValueError("bbox requires x_min < x_max")
    return coords


class LegibilityResponse(BaseModel):
    """Response contract for POST /api/legibility."""

    model_config = ConfigDict(extra="forbid")

    is_legible: bool
    blur_score: float = Field(..., ge=0)
    brightness_score: float = Field(..., ge=0, le=255)
    problem_quadrant: Optional[ProblemQuadrant] = None
    message_en: str
    message_kn: str

    @field_validator("blur_score", "brightness_score")
    @classmethod
    def _ensure_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("score must be finite")
        return value


class CostAddOn(BaseModel):
    """Single additive monthly or quote cost line item."""

    model_config = ConfigDict(extra="forbid")

    label: str
    amount: float = Field(..., ge=0)

    @field_validator("amount")
    @classmethod
    def _ensure_finite_amount(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("amount must be finite")
        return value


class CostBreakdown(BaseModel):
    """Locked CostBreakdown contract returned inside ScanReport.

    Phase 1H transparency fields are all optional with safe defaults so existing
    stored reports remain 100% backward compatible.
    """

    model_config = ConfigDict(extra="forbid")

    printed_monthly_cost: float = Field(..., ge=0)
    true_monthly_cost: float = Field(..., ge=0)
    currency: Literal["INR"] = "INR"
    add_ons: list[CostAddOn] = Field(default_factory=list)
    printed_base_amount: Optional[float] = Field(default=None, ge=0)
    effective_base_amount: Optional[float] = Field(default=None, ge=0)
    monthly_cash_outflow: Optional[float] = Field(default=None, ge=0)
    effective_deposit_amount: Optional[float] = Field(default=None, ge=0)
    deposit_opportunity_cost_monthly: Optional[float] = Field(default=None, ge=0)
    deposit_opportunity_cost_annual_rate: Optional[float] = Field(default=None, ge=0, le=1)
    adjustments: list[CostAdjustment] = Field(default_factory=list)

    @field_validator("printed_monthly_cost", "true_monthly_cost")
    @classmethod
    def _ensure_finite_cost(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("cost must be finite")
        return value


class Finding(BaseModel):
    """Single risk trap, missing clause, or negotiable item in a ScanReport."""

    model_config = ConfigDict(extra="forbid")

    id: str
    category: FindingCategory
    is_omission: bool
    title_en: str
    title_kn: str
    summary_en: str
    summary_kn: str
    explanation_en: str
    explanation_kn: str
    page_number: Optional[int] = Field(default=None, ge=1)
    verbatim_quote: Optional[str] = None
    bbox: Optional[list[int]] = None
    statutory_ref: Optional[str] = None
    counter_offer_en: str
    counter_offer_kn: str
    audio_url: Optional[str] = None
    # Traceability & legal-review flags (optional with safe defaults for contract compatibility)
    is_handwritten_override: bool = False
    needs_human_review: bool = False
    confidence_level: Optional[ConfidenceLevel] = None

    @field_validator("bbox", mode="before")
    @classmethod
    def _validate_bbox(cls, value: Any) -> Optional[list[int]]:
        return validate_normalized_bbox(value)


class ScanReport(BaseModel):
    """Locked response contract for POST /api/scan and GET /api/scans/{id}."""

    model_config = ConfigDict(extra="forbid")

    id: str
    device_id: str
    title: str
    doc_type: DocType
    business_profile: BusinessProfile
    created_at: datetime
    image_urls: list[str] = Field(default_factory=list)
    audio_summary_url: Optional[str] = None
    audio_summary_text_en: str
    audio_summary_text_kn: str
    cost_breakdown: CostBreakdown
    findings: list[Finding] = Field(default_factory=list)
    field_confidences: list[FieldConfidence] = Field(default_factory=list)


class DeviceCredentialsResponse(BaseModel):
    """Issued once on device registration or token rotation (never stored raw server-side)."""

    model_config = ConfigDict(extra="forbid")

    device_id: str
    device_token: str
    token_type: Literal["Bearer"] = "Bearer"


class ScanDeleteResponse(BaseModel):
    """Response contract for owner-authorized DELETE /api/scans/{scan_id}."""

    model_config = ConfigDict(extra="forbid")

    deleted: Literal[True] = True
    scan_id: str
    deleted_blobs: int = Field(default=0, ge=0)


class DeviceDeleteResponse(BaseModel):
    """Response contract for owner-authorized DELETE /api/devices/me."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["revoked", "revoked_partial_cleanup"]
    device_revoked: bool
    deleted_scans: int = Field(default=0, ge=0)
    failed_scans: int = Field(default=0, ge=0)


class ScanSummary(BaseModel):
    """Locked summary contract returned by GET /api/scans?device_id=<id>."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    doc_type: DocType
    created_at: datetime
    walk_away_count: int = Field(..., ge=0)
    missing_count: int = Field(..., ge=0)
    true_monthly_cost: float = Field(..., ge=0)
    status_badge: StatusBadge

    @classmethod
    def from_report(cls, report: ScanReport) -> "ScanSummary":
        """Derive summary counts and status badge deterministically from a ScanReport.

        Canonical status_badge policy:
        - `walk_away_count >= 1` -> `critical`
        - else `missing_count >= 1` or any `negotiate` finding -> `warning`
        - else -> `safe`
        """
        walk_away_count = sum(
            1 for f in report.findings if f.category == FindingCategory.WALK_AWAY_TRAP
        )
        missing_count = sum(
            1 for f in report.findings if f.category == FindingCategory.MISSING_CLAUSE
        )
        if walk_away_count > 0:
            badge = StatusBadge.CRITICAL
        elif missing_count > 0 or any(
            f.category == FindingCategory.NEGOTIATE for f in report.findings
        ):
            badge = StatusBadge.WARNING
        else:
            badge = StatusBadge.SAFE

        return cls(
            id=report.id,
            title=report.title,
            doc_type=report.doc_type,
            created_at=report.created_at,
            walk_away_count=walk_away_count,
            missing_count=missing_count,
            true_monthly_cost=report.cost_breakdown.true_monthly_cost,
            status_badge=badge,
        )

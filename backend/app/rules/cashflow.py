"""Deterministic cash-flow and true monthly cost calculator (zero LLM math)."""

from __future__ import annotations

import math
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.rules.formatting import format_inr
from app.rules.models import GstTreatment, LeaseExtraction, SupplierQuoteExtraction
from app.schemas import CostAddOn, CostBreakdown

DEFAULT_OPPORTUNITY_COST_ANNUAL_RATE = 0.12
DEFAULT_COMMERCIAL_GST_RATE = 0.18


class CashflowResult(BaseModel):
    """Rich lease cash-flow result wrapping the locked CostBreakdown contract."""

    model_config = ConfigDict(extra="forbid")

    breakdown: CostBreakdown
    effective_base_rent: float = Field(..., ge=0)
    effective_cam_monthly: float = Field(..., ge=0)
    effective_security_deposit: float = Field(..., ge=0)
    deposit_opportunity_cost_monthly: float = Field(..., ge=0)
    gst_status: GstTreatment
    gst_amount_monthly: float = Field(..., ge=0)
    potential_gst_exposure_monthly: Optional[float] = Field(default=None, ge=0)
    annual_opportunity_cost_rate: float = Field(..., ge=0, le=1)
    effective_total_over_term: float = Field(..., ge=0)
    applied_handwritten_overrides: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)


def _validate_rate(rate: float, name: str) -> float:
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate):
        raise ValueError(f"{name} must be a finite number")
    if rate < 0 or rate > 1:
        raise ValueError(f"{name} must be between 0 and 1 inclusive")
    return float(rate)


def _round_rupees(value: float) -> float:
    return float(int(round(value)))


def calculate_lease_cashflow(
    extraction: LeaseExtraction,
    annual_opportunity_cost_rate: float = DEFAULT_OPPORTUNITY_COST_ANNUAL_RATE,
    lease_months: Optional[int] = None,
) -> CashflowResult:
    """Calculate printed vs. true effective monthly cost for a shop lease.

    Guarantees `breakdown.printed_monthly_cost + sum(add_on.amount) == breakdown.true_monthly_cost`.
    Never silently adds GST when `gst_treatment` is `unspecified`.
    """
    opp_rate = _validate_rate(annual_opportunity_cost_rate, "annual_opportunity_cost_rate")
    months = extraction.lease_term_months if lease_months is None else lease_months
    if isinstance(months, bool) or not isinstance(months, int) or months <= 0:
        raise ValueError("lease_months must be a positive integer")

    overrides: list[str] = []
    unknowns: list[str] = []

    base_rent, rent_overridden = extraction.effective_amount("base_monthly_rent")
    if rent_overridden:
        overrides.append("base_monthly_rent")

    cam_monthly, cam_overridden = extraction.effective_amount("cam_monthly")
    if cam_overridden:
        overrides.append("cam_monthly")

    deposit, deposit_overridden = extraction.effective_amount("security_deposit")
    if deposit_overridden:
        overrides.append("security_deposit")

    if base_rent < 0 or cam_monthly < 0 or deposit < 0:
        raise ValueError("lease monetary amounts must be non-negative")

    printed_monthly = _round_rupees(base_rent)
    add_ons: list[CostAddOn] = []

    cam_rounded = _round_rupees(cam_monthly)
    if cam_rounded > 0:
        add_ons.append(CostAddOn(label=f"+₹{format_inr(cam_rounded)} CAM", amount=cam_rounded))

    taxable_base = base_rent + cam_monthly
    gst_amount = 0.0
    potential_gst: Optional[float] = None

    if extraction.gst_treatment == GstTreatment.EXCLUSIVE:
        if extraction.gst_rate is None:
            gst_rate = DEFAULT_COMMERCIAL_GST_RATE
            unknowns.append(
                f"GST is marked exclusive without a stated rate; applied standard "
                f"{int(round(gst_rate * 100))}% commercial rate."
            )
        else:
            gst_rate = _validate_rate(extraction.gst_rate, "gst_rate")
        gst_amount = _round_rupees(taxable_base * gst_rate)
        if gst_amount > 0:
            pct_label = int(round(gst_rate * 100))
            add_ons.append(
                CostAddOn(
                    label=f"+₹{format_inr(gst_amount)} GST ({pct_label}%)",
                    amount=gst_amount,
                )
            )
    elif extraction.gst_treatment == GstTreatment.UNSPECIFIED:
        ref_rate = (
            _validate_rate(extraction.gst_rate, "gst_rate")
            if extraction.gst_rate is not None
            else DEFAULT_COMMERCIAL_GST_RATE
        )
        potential_gst = _round_rupees(taxable_base * ref_rate)
        unknowns.append(
            f"GST inclusivity is unspecified; excluded from true monthly cost. "
            f"If {int(round(ref_rate * 100))}% GST applies extra, monthly exposure rises by "
            f"₹{format_inr(potential_gst)}."
        )
    elif extraction.gst_treatment == GstTreatment.INCLUSIVE:
        gst_amount = 0.0
    elif extraction.gst_treatment == GstTreatment.EXEMPT:
        gst_amount = 0.0

    deposit_opp_cost = _round_rupees(deposit * (opp_rate / 12.0))
    if deposit_opp_cost > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(deposit_opp_cost)} locked deposit cost",
                amount=deposit_opp_cost,
            )
        )

    true_monthly = printed_monthly + sum(item.amount for item in add_ons)

    breakdown = CostBreakdown(
        printed_monthly_cost=printed_monthly,
        true_monthly_cost=true_monthly,
        currency="INR",
        add_ons=add_ons,
    )

    return CashflowResult(
        breakdown=breakdown,
        effective_base_rent=base_rent,
        effective_cam_monthly=cam_monthly,
        effective_security_deposit=deposit,
        deposit_opportunity_cost_monthly=deposit_opp_cost,
        gst_status=extraction.gst_treatment,
        gst_amount_monthly=gst_amount,
        potential_gst_exposure_monthly=potential_gst,
        annual_opportunity_cost_rate=opp_rate,
        effective_total_over_term=true_monthly * months,
        applied_handwritten_overrides=overrides,
        unknowns=unknowns,
    )


def calculate_quote_cost_breakdown(extraction: SupplierQuoteExtraction) -> CostBreakdown:
    """Calculate printed vs. effective cost breakdown for a B2B supplier quote.

    Never silently adds GST when `gst_treatment` is `unspecified`.
    """
    quoted, _ = extraction.effective_amount("quoted_amount")
    freight, _ = extraction.effective_amount("freight_or_packing_fee")

    if quoted < 0 or freight < 0:
        raise ValueError("quote monetary amounts must be non-negative")

    printed = _round_rupees(quoted)
    add_ons: list[CostAddOn] = []

    freight_rounded = _round_rupees(freight)
    if freight_rounded > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(freight_rounded)} freight/packing",
                amount=freight_rounded,
            )
        )

    if extraction.gst_treatment == GstTreatment.EXCLUSIVE:
        gst_rate = (
            _validate_rate(extraction.gst_rate, "gst_rate")
            if extraction.gst_rate is not None
            else DEFAULT_COMMERCIAL_GST_RATE
        )
        gst_amount = _round_rupees((quoted + freight) * gst_rate)
        if gst_amount > 0:
            pct_label = int(round(gst_rate * 100))
            add_ons.append(
                CostAddOn(
                    label=f"+₹{format_inr(gst_amount)} GST ({pct_label}%)",
                    amount=gst_amount,
                )
            )

    true_total = printed + sum(item.amount for item in add_ons)
    return CostBreakdown(
        printed_monthly_cost=printed,
        true_monthly_cost=true_total,
        currency="INR",
        add_ons=add_ons,
    )

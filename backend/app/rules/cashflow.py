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
    """Rich lease cash-flow result wrapping the locked CostBreakdown contract.

    `breakdown.printed_monthly_cost` always preserves the pre-override printed base rent.
    When a handwritten override increases base rent, an explicit positive
    `+₹X handwritten rent override` add-on is appended so
    `printed_monthly_cost + sum(add_ons) == true_monthly_cost`.
    When a handwritten override *decreases* base rent, `CostAddOn.amount` stays
    non-negative per schema, `handwritten_rent_delta` carries the negative delta,
    `unknowns` explains the adjustment, and `breakdown.true_monthly_cost` reflects
    the lower effective monthly cost.
    """

    model_config = ConfigDict(extra="forbid")

    breakdown: CostBreakdown
    printed_base_rent: float = Field(..., ge=0)
    effective_base_rent: float = Field(..., ge=0)
    handwritten_rent_delta: float = 0.0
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


class QuoteCashflowResult(BaseModel):
    """Rich supplier-quote cost result wrapping the locked CostBreakdown contract.

    `breakdown.printed_monthly_cost` and `breakdown.true_monthly_cost` hold total
    quote values (not recurring monthly costs) per the locked API contract.
    Never silently injects an estimated GST rate when `gst_rate` is `None`.
    """

    model_config = ConfigDict(extra="forbid")

    breakdown: CostBreakdown
    printed_base_amount: float = Field(..., ge=0)
    effective_base_amount: float = Field(..., ge=0)
    handwritten_base_delta: float = 0.0
    effective_freight_or_packing_fee: float = Field(..., ge=0)
    gst_status: GstTreatment
    gst_rate: Optional[float] = Field(default=None, ge=0, le=1)
    gst_amount: float = Field(..., ge=0)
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

    Preserves pre-override `extraction.base_monthly_rent` in
    `breakdown.printed_monthly_cost`. Never silently adds GST when
    `gst_treatment` is `unspecified`.
    """
    opp_rate = _validate_rate(annual_opportunity_cost_rate, "annual_opportunity_cost_rate")
    months = extraction.lease_term_months if lease_months is None else lease_months
    if isinstance(months, bool) or not isinstance(months, int) or months <= 0:
        raise ValueError("lease_months must be a positive integer")

    overrides: list[str] = []
    unknowns: list[str] = []

    printed_base_rent = float(extraction.base_monthly_rent)
    effective_base_rent, rent_overridden = extraction.effective_amount("base_monthly_rent")
    if rent_overridden:
        overrides.append("base_monthly_rent")

    cam_monthly, cam_overridden = extraction.effective_amount("cam_monthly")
    if cam_overridden:
        overrides.append("cam_monthly")

    deposit, deposit_overridden = extraction.effective_amount("security_deposit")
    if deposit_overridden:
        overrides.append("security_deposit")

    if printed_base_rent < 0 or effective_base_rent < 0 or cam_monthly < 0 or deposit < 0:
        raise ValueError("lease monetary amounts must be non-negative")

    printed_monthly = _round_rupees(printed_base_rent)
    effective_base_rounded = _round_rupees(effective_base_rent)
    rent_delta = effective_base_rounded - printed_monthly
    add_ons: list[CostAddOn] = []

    if rent_delta > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(rent_delta)} handwritten rent override",
                amount=rent_delta,
            )
        )
    elif rent_delta < 0:
        unknowns.append(
            f"Handwritten override reduces base rent by ₹{format_inr(abs(rent_delta))} "
            f"(printed ₹{format_inr(printed_monthly)} → handwritten "
            f"₹{format_inr(effective_base_rounded)}); reflected in true_monthly_cost."
        )

    cam_rounded = _round_rupees(cam_monthly)
    if cam_rounded > 0:
        add_ons.append(CostAddOn(label=f"+₹{format_inr(cam_rounded)} CAM", amount=cam_rounded))

    taxable_base = effective_base_rent + cam_monthly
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

    if rent_delta >= 0:
        true_monthly = printed_monthly + sum(item.amount for item in add_ons)
    else:
        true_monthly = effective_base_rounded + sum(item.amount for item in add_ons)

    breakdown = CostBreakdown(
        printed_monthly_cost=printed_monthly,
        true_monthly_cost=true_monthly,
        currency="INR",
        add_ons=add_ons,
    )

    return CashflowResult(
        breakdown=breakdown,
        printed_base_rent=printed_base_rent,
        effective_base_rent=effective_base_rent,
        handwritten_rent_delta=rent_delta,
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


def calculate_quote_cashflow(extraction: SupplierQuoteExtraction) -> QuoteCashflowResult:
    """Calculate printed vs. confirmed total cost for a B2B supplier quote.

    Preserves pre-override `extraction.quoted_amount` in
    `breakdown.printed_monthly_cost`. Never silently adds GST when
    `gst_treatment` is `unspecified` OR when `gst_treatment` is `exclusive`
    without an explicit `gst_rate` (B2B GST slabs vary: 5%, 12%, 18%, 28%).
    """
    overrides: list[str] = []
    unknowns: list[str] = []

    printed_base = float(extraction.quoted_amount)
    effective_base, base_overridden = extraction.effective_amount("quoted_amount")
    if base_overridden:
        overrides.append("quoted_amount")

    freight, freight_overridden = extraction.effective_amount("freight_or_packing_fee")
    if freight_overridden:
        overrides.append("freight_or_packing_fee")

    if printed_base < 0 or effective_base < 0 or freight < 0:
        raise ValueError("quote monetary amounts must be non-negative")

    printed_rounded = _round_rupees(printed_base)
    effective_base_rounded = _round_rupees(effective_base)
    base_delta = effective_base_rounded - printed_rounded
    add_ons: list[CostAddOn] = []

    if base_delta > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(base_delta)} handwritten quote override",
                amount=base_delta,
            )
        )
    elif base_delta < 0:
        unknowns.append(
            f"Handwritten override reduces quoted amount by ₹{format_inr(abs(base_delta))} "
            f"(printed ₹{format_inr(printed_rounded)} → handwritten "
            f"₹{format_inr(effective_base_rounded)}); reflected in true_monthly_cost."
        )

    freight_rounded = _round_rupees(freight)
    if freight_rounded > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(freight_rounded)} freight/packing",
                amount=freight_rounded,
            )
        )

    gst_amount = 0.0
    confirmed_gst_rate: Optional[float] = None
    if extraction.gst_treatment == GstTreatment.EXCLUSIVE:
        if extraction.gst_rate is None:
            unknowns.append(
                "GST is marked exclusive without a stated GST rate; excluded from confirmed "
                "quote total because Indian B2B GST slabs vary (5%, 12%, 18%, 28%)."
            )
        else:
            confirmed_gst_rate = _validate_rate(extraction.gst_rate, "gst_rate")
            gst_amount = _round_rupees((effective_base + freight) * confirmed_gst_rate)
            if gst_amount > 0:
                pct_label = int(round(confirmed_gst_rate * 100))
                add_ons.append(
                    CostAddOn(
                        label=f"+₹{format_inr(gst_amount)} GST ({pct_label}%)",
                        amount=gst_amount,
                    )
                )
    elif extraction.gst_treatment == GstTreatment.UNSPECIFIED:
        unknowns.append(
            "GST inclusivity is unspecified; excluded from confirmed quote total."
        )

    if base_delta >= 0:
        true_total = printed_rounded + sum(item.amount for item in add_ons)
    else:
        true_total = effective_base_rounded + sum(item.amount for item in add_ons)

    breakdown = CostBreakdown(
        printed_monthly_cost=printed_rounded,
        true_monthly_cost=true_total,
        currency="INR",
        add_ons=add_ons,
    )

    return QuoteCashflowResult(
        breakdown=breakdown,
        printed_base_amount=printed_base,
        effective_base_amount=effective_base,
        handwritten_base_delta=base_delta,
        effective_freight_or_packing_fee=freight,
        gst_status=extraction.gst_treatment,
        gst_rate=confirmed_gst_rate,
        gst_amount=gst_amount,
        applied_handwritten_overrides=overrides,
        unknowns=unknowns,
    )


def calculate_quote_cost_breakdown(extraction: SupplierQuoteExtraction) -> CostBreakdown:
    """Return the locked CostBreakdown for a supplier quote via `calculate_quote_cashflow`."""
    return calculate_quote_cashflow(extraction).breakdown

"""Deterministic cash-flow and true monthly cost calculator (zero LLM math)."""

from __future__ import annotations

import math
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.rules.formatting import format_inr
from app.rules.models import GstTreatment, LeaseExtraction, SupplierQuoteExtraction
from app.schemas import CostAddOn, CostAdjustment, CostBreakdown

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
    printed_cam_monthly: float = Field(default=0.0, ge=0)
    effective_cam_monthly: float = Field(..., ge=0)
    cam_override_delta: float = 0.0
    printed_security_deposit: float = Field(default=0.0, ge=0)
    effective_security_deposit: float = Field(..., ge=0)
    deposit_override_delta: float = 0.0
    monthly_cash_outflow: float = Field(default=0.0, ge=0)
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
    printed_freight_or_packing_fee: float = Field(default=0.0, ge=0)
    effective_freight_or_packing_fee: float = Field(..., ge=0)
    freight_override_delta: float = 0.0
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

    printed_cam = float(extraction.cam_monthly)
    cam_monthly, cam_overridden = extraction.effective_amount("cam_monthly")
    if cam_overridden:
        overrides.append("cam_monthly")

    printed_deposit = float(extraction.security_deposit)
    deposit, deposit_overridden = extraction.effective_amount("security_deposit")
    if deposit_overridden:
        overrides.append("security_deposit")

    if (
        printed_base_rent < 0
        or effective_base_rent < 0
        or printed_cam < 0
        or cam_monthly < 0
        or printed_deposit < 0
        or deposit < 0
    ):
        raise ValueError("lease monetary amounts must be non-negative")

    printed_monthly = _round_rupees(printed_base_rent)
    effective_base_rounded = _round_rupees(effective_base_rent)
    rent_delta = effective_base_rounded - printed_monthly
    printed_cam_rounded = _round_rupees(printed_cam)
    cam_rounded = _round_rupees(cam_monthly)
    cam_delta = cam_rounded - printed_cam_rounded
    printed_deposit_rounded = _round_rupees(printed_deposit)
    deposit_rounded = _round_rupees(deposit)
    deposit_delta = deposit_rounded - printed_deposit_rounded

    add_ons: list[CostAddOn] = []
    adjustments: list[CostAdjustment] = []

    if rent_delta > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(rent_delta)} handwritten rent override",
                amount=rent_delta,
            )
        )
        adjustments.append(
            CostAdjustment(
                field="base_monthly_rent",
                kind="override",
                label_en="Handwritten rent override",
                label_kn="ಕೈಬರಹದ ಬಾಡಿಗೆ ಬದಲಾವಣೆ",
                printed_amount=printed_monthly,
                effective_amount=effective_base_rounded,
                delta=rent_delta,
                is_override=True,
                is_assumed=False,
                included_in_total=True,
                basis_en=(
                    f"Printed ₹{format_inr(printed_monthly)} → Override ₹{format_inr(effective_base_rounded)}"
                ),
                basis_kn=(
                    f"ಮುದ್ರಿತ ₹{format_inr(printed_monthly)} → ಬದಲಾವಣೆ ₹{format_inr(effective_base_rounded)}"
                ),
            )
        )
    elif rent_delta < 0:
        unknowns.append(
            f"Handwritten override reduces base rent by ₹{format_inr(abs(rent_delta))} "
            f"(printed ₹{format_inr(printed_monthly)} → handwritten "
            f"₹{format_inr(effective_base_rounded)}); reflected in true_monthly_cost."
        )
        adjustments.append(
            CostAdjustment(
                field="base_monthly_rent",
                kind="override",
                label_en="Handwritten rent override",
                label_kn="ಕೈಬರಹದ ಬಾಡಿಗೆ ಬದಲಾವಣೆ",
                printed_amount=printed_monthly,
                effective_amount=effective_base_rounded,
                delta=rent_delta,
                is_override=True,
                is_assumed=False,
                included_in_total=True,
                basis_en=(
                    f"Printed ₹{format_inr(printed_monthly)} → Override ₹{format_inr(effective_base_rounded)}"
                ),
                basis_kn=(
                    f"ಮುದ್ರಿತ ₹{format_inr(printed_monthly)} → ಬದಲಾವಣೆ ₹{format_inr(effective_base_rounded)}"
                ),
            )
        )

    if cam_overridden and cam_delta != 0:
        cam_sign = "+" if cam_delta > 0 else "-"
        unknowns.append(
            f"Handwritten override adjusts monthly CAM by {cam_sign}₹{format_inr(abs(cam_delta))} "
            f"(printed ₹{format_inr(printed_cam_rounded)} → effective ₹{format_inr(cam_rounded)})."
        )
        adjustments.append(
            CostAdjustment(
                field="cam_monthly",
                kind="override",
                label_en="Monthly CAM override",
                label_kn="ಮಾಸಿಕ CAM ಶುಲ್ಕ ಬದಲಾವಣೆ",
                printed_amount=printed_cam_rounded,
                effective_amount=cam_rounded,
                delta=cam_delta,
                is_override=True,
                is_assumed=False,
                included_in_total=False,  # Effective CAM is already counted once in the CAM add-on.
                basis_en=(
                    f"Printed ₹{format_inr(printed_cam_rounded)} → Effective ₹{format_inr(cam_rounded)} "
                    "(not double-counted)"
                ),
                basis_kn=(
                    f"ಮುದ್ರಿತ ₹{format_inr(printed_cam_rounded)} → ಅಂತಿಮ ₹{format_inr(cam_rounded)} "
                    "(ಎರಡು ಬಾರಿ ಎಣಿಸಿಲ್ಲ)"
                ),
            )
        )

    if cam_rounded > 0:
        add_ons.append(CostAddOn(label=f"+₹{format_inr(cam_rounded)} CAM", amount=cam_rounded))
        adjustments.append(
            CostAdjustment(
                field="cam_monthly",
                kind="add_on",
                label_en="Monthly maintenance (CAM)",
                label_kn="ಮಾಸಿಕ ನಿರ್ವಹಣಾ (CAM) ಶುಲ್ಕ",
                printed_amount=printed_cam_rounded,
                effective_amount=cam_rounded,
                delta=cam_rounded,
                is_override=cam_overridden and cam_delta != 0,
                is_assumed=False,
                included_in_total=True,
                basis_en=(
                    f"Effective CAM ₹{format_inr(cam_rounded)}/mo"
                    if not (cam_overridden and cam_delta != 0)
                    else f"Printed ₹{format_inr(printed_cam_rounded)} → Effective ₹{format_inr(cam_rounded)}/mo"
                ),
                basis_kn=(
                    f"ಮಾಸಿಕ CAM ₹{format_inr(cam_rounded)}"
                    if not (cam_overridden and cam_delta != 0)
                    else f"ಮುದ್ರಿತ ₹{format_inr(printed_cam_rounded)} → ಅಂತಿಮ ₹{format_inr(cam_rounded)}"
                ),
            )
        )

    if deposit_overridden and deposit_delta != 0:
        dep_sign = "+" if deposit_delta > 0 else "-"
        unknowns.append(
            f"Handwritten override adjusts refundable security deposit by "
            f"{dep_sign}₹{format_inr(abs(deposit_delta))} "
            f"(printed ₹{format_inr(printed_deposit_rounded)} → effective ₹{format_inr(deposit_rounded)})."
        )
        adjustments.append(
            CostAdjustment(
                field="security_deposit",
                kind="principal_override",
                label_en="Security deposit override (refundable principal)",
                label_kn="ಭದ್ರತಾ ಠೇವಣಿ ಬದಲಾವಣೆ (ಮರುಪಾವತಿ ಮೂಲ)",
                printed_amount=printed_deposit_rounded,
                effective_amount=deposit_rounded,
                delta=deposit_delta,
                is_override=True,
                is_assumed=False,
                included_in_total=False,
                basis_en=(
                    f"Printed ₹{format_inr(printed_deposit_rounded)} → Effective ₹{format_inr(deposit_rounded)} "
                    "(one-time deposit; monthly cost uses opportunity rate below)"
                ),
                basis_kn=(
                    f"ಮುದ್ರಿತ ₹{format_inr(printed_deposit_rounded)} → ಅಂತಿಮ ₹{format_inr(deposit_rounded)} "
                    "(ಒಂದು ಬಾರಿಯ ಠೇವಣಿ; ಮಾಸಿಕ ವೆಚ್ಚವು ಕೆಳಗಿನ ಅಂದಾಜು ದರ ಬಳಸುತ್ತದೆ)"
                ),
            )
        )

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
            adjustments.append(
                CostAdjustment(
                    field="gst",
                    kind="gst",
                    label_en=f"GST ({pct_label}%)",
                    label_kn=f"GST ({pct_label}%)",
                    printed_amount=0.0,
                    effective_amount=gst_amount,
                    delta=gst_amount,
                    is_override=False,
                    is_assumed=extraction.gst_rate is None,
                    included_in_total=True,
                    basis_en=(
                        f"{pct_label}% on ₹{format_inr(_round_rupees(taxable_base))} "
                        "(effective rent + CAM)"
                    ),
                    basis_kn=(
                        f"₹{format_inr(_round_rupees(taxable_base))} (ಬಾಡಿಗೆ + CAM) ಮೇಲೆ {pct_label}%"
                    ),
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
    opp_pct_val = opp_rate * 100.0
    opp_pct_str = f"{int(round(opp_pct_val))}" if abs(opp_pct_val - round(opp_pct_val)) < 1e-6 else f"{opp_pct_val:.1f}"
    monthly_pct_val = opp_pct_val / 12.0
    monthly_pct_str = (
        f"{int(round(monthly_pct_val))}"
        if abs(monthly_pct_val - round(monthly_pct_val)) < 1e-6
        else f"{monthly_pct_val:.2f}"
    )
    if deposit_opp_cost > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(deposit_opp_cost)} locked deposit cost ({opp_pct_str}%/yr est.)",
                amount=deposit_opp_cost,
            )
        )
        adjustments.append(
            CostAdjustment(
                field="deposit_opportunity_cost",
                kind="assumed_financing",
                label_en=f"Locked deposit opportunity cost ({opp_pct_str}%/yr assumed)",
                label_kn=f"ಠೇವಣಿ ಅವಕಾಶ ವೆಚ್ಚ (ವಾರ್ಷಿಕ {opp_pct_str}% ಅಂದಾಜು)",
                printed_amount=0.0,
                effective_amount=deposit_opp_cost,
                delta=deposit_opp_cost,
                is_override=False,
                is_assumed=True,
                included_in_total=True,
                basis_en=(
                    f"₹{format_inr(deposit_rounded)} × ({opp_pct_str}% ÷ 12 = {monthly_pct_str}%/mo) "
                    f"= ₹{format_inr(deposit_opp_cost)}/mo — assumed financing cost, not a cash payment"
                ),
                basis_kn=(
                    f"₹{format_inr(deposit_rounded)} × ({opp_pct_str}% ÷ 12 = {monthly_pct_str}%/ತಿಂ) "
                    f"= ₹{format_inr(deposit_opp_cost)}/ತಿಂ — ಅಂದಾಜು ಬಂಡವಾಳ ವೆಚ್ಚ, ನಗದು ಪಾವತಿಯಲ್ಲ"
                ),
            )
        )

    monthly_cash_outflow = effective_base_rounded + cam_rounded + gst_amount
    true_monthly = monthly_cash_outflow + deposit_opp_cost

    breakdown = CostBreakdown(
        printed_monthly_cost=printed_monthly,
        true_monthly_cost=true_monthly,
        currency="INR",
        add_ons=add_ons,
        printed_base_amount=printed_monthly,
        effective_base_amount=effective_base_rounded,
        monthly_cash_outflow=monthly_cash_outflow,
        effective_deposit_amount=deposit_rounded,
        deposit_opportunity_cost_monthly=deposit_opp_cost,
        deposit_opportunity_cost_annual_rate=opp_rate,
        adjustments=adjustments,
    )

    return CashflowResult(
        breakdown=breakdown,
        printed_base_rent=printed_base_rent,
        effective_base_rent=effective_base_rent,
        handwritten_rent_delta=rent_delta,
        printed_cam_monthly=printed_cam,
        effective_cam_monthly=cam_monthly,
        cam_override_delta=cam_delta,
        printed_security_deposit=printed_deposit,
        effective_security_deposit=deposit,
        deposit_override_delta=deposit_delta,
        monthly_cash_outflow=monthly_cash_outflow,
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

    printed_freight = float(extraction.freight_or_packing_fee)
    freight, freight_overridden = extraction.effective_amount("freight_or_packing_fee")
    if freight_overridden:
        overrides.append("freight_or_packing_fee")

    if printed_base < 0 or effective_base < 0 or printed_freight < 0 or freight < 0:
        raise ValueError("quote monetary amounts must be non-negative")

    printed_rounded = _round_rupees(printed_base)
    effective_base_rounded = _round_rupees(effective_base)
    base_delta = effective_base_rounded - printed_rounded
    printed_freight_rounded = _round_rupees(printed_freight)
    freight_rounded = _round_rupees(freight)
    freight_delta = freight_rounded - printed_freight_rounded

    add_ons: list[CostAddOn] = []
    adjustments: list[CostAdjustment] = []

    if base_delta > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(base_delta)} handwritten quote override",
                amount=base_delta,
            )
        )
        adjustments.append(
            CostAdjustment(
                field="quoted_amount",
                kind="override",
                label_en="Handwritten quote override",
                label_kn="ಕೈಬರಹದ ಕೊಟೇಶನ್ ಬದಲಾವಣೆ",
                printed_amount=printed_rounded,
                effective_amount=effective_base_rounded,
                delta=base_delta,
                is_override=True,
                is_assumed=False,
                included_in_total=True,
                basis_en=(
                    f"Printed ₹{format_inr(printed_rounded)} → Override ₹{format_inr(effective_base_rounded)}"
                ),
                basis_kn=(
                    f"ಮುದ್ರಿತ ₹{format_inr(printed_rounded)} → ಬದಲಾವಣೆ ₹{format_inr(effective_base_rounded)}"
                ),
            )
        )
    elif base_delta < 0:
        unknowns.append(
            f"Handwritten override reduces quoted amount by ₹{format_inr(abs(base_delta))} "
            f"(printed ₹{format_inr(printed_rounded)} → handwritten "
            f"₹{format_inr(effective_base_rounded)}); reflected in true_monthly_cost."
        )
        adjustments.append(
            CostAdjustment(
                field="quoted_amount",
                kind="override",
                label_en="Handwritten quote override",
                label_kn="ಕೈಬರಹದ ಕೊಟೇಶನ್ ಬದಲಾವಣೆ",
                printed_amount=printed_rounded,
                effective_amount=effective_base_rounded,
                delta=base_delta,
                is_override=True,
                is_assumed=False,
                included_in_total=True,
                basis_en=(
                    f"Printed ₹{format_inr(printed_rounded)} → Override ₹{format_inr(effective_base_rounded)}"
                ),
                basis_kn=(
                    f"ಮುದ್ರಿತ ₹{format_inr(printed_rounded)} → ಬದಲಾವಣೆ ₹{format_inr(effective_base_rounded)}"
                ),
            )
        )

    if freight_overridden and freight_delta != 0:
        fr_sign = "+" if freight_delta > 0 else "-"
        unknowns.append(
            f"Handwritten override adjusts freight/packing by {fr_sign}₹{format_inr(abs(freight_delta))} "
            f"(printed ₹{format_inr(printed_freight_rounded)} → effective ₹{format_inr(freight_rounded)})."
        )
        adjustments.append(
            CostAdjustment(
                field="freight_or_packing_fee",
                kind="override",
                label_en="Freight/packing override",
                label_kn="ಸಾಗಾಟ/ಪ್ಯಾಕಿಂಗ್ ಶುಲ್ಕ ಬದಲಾವಣೆ",
                printed_amount=printed_freight_rounded,
                effective_amount=freight_rounded,
                delta=freight_delta,
                is_override=True,
                is_assumed=False,
                included_in_total=False,  # Effective freight is counted once in the freight add-on.
                basis_en=(
                    f"Printed ₹{format_inr(printed_freight_rounded)} → Effective ₹{format_inr(freight_rounded)} "
                    "(not double-counted)"
                ),
                basis_kn=(
                    f"ಮುದ್ರಿತ ₹{format_inr(printed_freight_rounded)} → ಅಂತಿಮ ₹{format_inr(freight_rounded)} "
                    "(ಎರಡು ಬಾರಿ ಎಣಿಸಿಲ್ಲ)"
                ),
            )
        )

    if freight_rounded > 0:
        add_ons.append(
            CostAddOn(
                label=f"+₹{format_inr(freight_rounded)} freight/packing",
                amount=freight_rounded,
            )
        )
        adjustments.append(
            CostAdjustment(
                field="freight_or_packing_fee",
                kind="add_on",
                label_en="Freight and packing fee",
                label_kn="ಸಾಗಾಟ ಮತ್ತು ಪ್ಯಾಕಿಂಗ್ ಶುಲ್ಕ",
                printed_amount=printed_freight_rounded,
                effective_amount=freight_rounded,
                delta=freight_rounded,
                is_override=freight_overridden and freight_delta != 0,
                is_assumed=False,
                included_in_total=True,
                basis_en=(
                    f"Effective freight ₹{format_inr(freight_rounded)}"
                    if not (freight_overridden and freight_delta != 0)
                    else f"Printed ₹{format_inr(printed_freight_rounded)} → Effective ₹{format_inr(freight_rounded)}"
                ),
                basis_kn=(
                    f"ಅಂತಿಮ ಸಾಗಾಟ ₹{format_inr(freight_rounded)}"
                    if not (freight_overridden and freight_delta != 0)
                    else f"ಮುದ್ರಿತ ₹{format_inr(printed_freight_rounded)} → ಅಂತಿಮ ₹{format_inr(freight_rounded)}"
                ),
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
                adjustments.append(
                    CostAdjustment(
                        field="gst",
                        kind="gst",
                        label_en=f"GST ({pct_label}%)",
                        label_kn=f"GST ({pct_label}%)",
                        printed_amount=0.0,
                        effective_amount=gst_amount,
                        delta=gst_amount,
                        is_override=False,
                        is_assumed=False,
                        included_in_total=True,
                        basis_en=(
                            f"{pct_label}% on ₹{format_inr(_round_rupees(effective_base + freight))} "
                            "(effective quote + freight)"
                        ),
                        basis_kn=(
                            f"₹{format_inr(_round_rupees(effective_base + freight))} "
                            f"(ಕೊಟೇಶನ್ + ಸಾಗಾಟ) ಮೇಲೆ {pct_label}%"
                        ),
                    )
                )
    elif extraction.gst_treatment == GstTreatment.UNSPECIFIED:
        unknowns.append(
            "GST inclusivity is unspecified; excluded from confirmed quote total."
        )

    true_total = effective_base_rounded + freight_rounded + gst_amount

    breakdown = CostBreakdown(
        printed_monthly_cost=printed_rounded,
        true_monthly_cost=true_total,
        currency="INR",
        add_ons=add_ons,
        printed_base_amount=printed_rounded,
        effective_base_amount=effective_base_rounded,
        adjustments=adjustments,
    )

    return QuoteCashflowResult(
        breakdown=breakdown,
        printed_base_amount=printed_base,
        effective_base_amount=effective_base,
        handwritten_base_delta=base_delta,
        printed_freight_or_packing_fee=printed_freight,
        effective_freight_or_packing_fee=freight,
        freight_override_delta=freight_delta,
        gst_status=extraction.gst_treatment,
        gst_rate=confirmed_gst_rate,
        gst_amount=gst_amount,
        applied_handwritten_overrides=overrides,
        unknowns=unknowns,
    )


def calculate_quote_cost_breakdown(extraction: SupplierQuoteExtraction) -> CostBreakdown:
    """Return the locked CostBreakdown for a supplier quote via `calculate_quote_cashflow`."""
    return calculate_quote_cashflow(extraction).breakdown

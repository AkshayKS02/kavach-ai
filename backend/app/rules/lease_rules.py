"""Deterministic rule engine for 11-month commercial shop leases."""

from __future__ import annotations

from typing import Optional

from app.rules.cashflow import (
    DEFAULT_OPPORTUNITY_COST_ANNUAL_RATE,
    CashflowResult,
    calculate_lease_cashflow,
)
from app.rules.confidence import build_field_confidences, lookup_confidence_level
from app.rules.formatting import format_inr
from app.rules.localization import format_field_list
from app.rules.models import EvidenceSpan, GstTreatment, LeaseExtraction, LockInScope
from app.schemas import BusinessProfile, Finding, FindingCategory

MAX_SAFE_ESCALATION_PCT = 10.0
NEGOTIABLE_ESCALATION_PCT = 7.0
MIN_EVICTION_NOTICE_DAYS = 30


def _span_fields(
    extraction: LeaseExtraction, *keys: str
) -> tuple[Optional[int], Optional[str], Optional[list[int]], bool]:
    for key in keys:
        span: Optional[EvidenceSpan] = extraction.evidence.get(key)
        if span is not None:
            return (
                span.page_number,
                span.verbatim_quote,
                span.bbox,
                span.is_handwritten_override,
            )
    return None, None, None, False


def _format_pct(value: float) -> str:
    return f"{int(value)}" if value.is_integer() else f"{value:.1f}"


def evaluate_lease(
    extraction: LeaseExtraction,
    business_profile: BusinessProfile,
    annual_opportunity_cost_rate: float = DEFAULT_OPPORTUNITY_COST_ANNUAL_RATE,
) -> tuple[list[Finding], CashflowResult]:
    """Run all deterministic 11-month shop lease rules and cash-flow calculations.

    Distinguishes:
    - `walk_away_trap`: Severe unilateral/high-cost exposure
    - `negotiate`: Moderate/commercial terms worth polite revision
    - `missing_clause`: Omitted protections silent in the document
    """
    _ = business_profile  # Accepted for uniform rule-engine signature across doc types.
    cashflow = calculate_lease_cashflow(
        extraction,
        annual_opportunity_cost_rate=annual_opportunity_cost_rate,
    )
    field_confs = build_field_confidences(extraction)
    findings: list[Finding] = []
    deposit_fmt = format_inr(cashflow.effective_security_deposit)

    # ------------------------------------------------------------------
    # 1. Walk-Away Traps
    # ------------------------------------------------------------------
    if extraction.unilateral_deposit_forfeiture is True:
        page, quote, bbox, hw = _span_fields(extraction, "deposit_forfeiture", "deposit")
        findings.append(
            Finding(
                id="lease-unilateral-forfeiture",
                category=FindingCategory.WALK_AWAY_TRAP,
                is_omission=False,
                title_en="Unilateral Deposit Forfeiture",
                title_kn="ಏಕಪಕ್ಷೀಯ ಠೇವಣಿ ಕಡಿತ",
                summary_en="Landlord can deduct arbitrary painting & repair charges.",
                summary_kn="ಮಾಲೀಕರು ಮನಬಂದಂತೆ ಬಣ್ಣ ಮತ್ತು ದುರಸ್ತಿ ವೆಚ್ಚ ಕಡಿತಗೊಳಿಸಬಹುದು.",
                explanation_en=(
                    f"This clause lets the landlord deduct damages from your ₹{deposit_fmt} "
                    "deposit at their sole discretion, without itemized bills or normal "
                    "wear-and-tear protection."
                ),
                explanation_kn=(
                    f"ಈ ಷರತ್ತು ಯಾವುದೇ ಬಿಲ್ ಅಥವಾ ಸಾಮಾನ್ಯ ಸವೆತದ ವಿನಾಯಿತಿ ಇಲ್ಲದೆ ನಿಮ್ಮ ₹{deposit_fmt} "
                    "ಠೇವಣಿಯಿಂದ ಮಾಲೀಕರು ತಮ್ಮ ಇಷ್ಟದಂತೆ ಹಣ ಕಡಿತಗೊಳಿಸಲು ಅವಕಾಶ ನೀಡುತ್ತದೆ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, I am ready to sign. Can we state that any deposit deduction will be "
                    "only for actual damages beyond normal wear and tear, backed by written bills?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ನಾನು ಒಪ್ಪಂದಕ್ಕೆ ಸಹಿ ಹಾಕಲು ಸಿದ್ಧನಿದ್ದೇನೆ. ಸಾಮಾನ್ಯ ಸವೆತವನ್ನು ಹೊರತುಪಡಿಸಿ "
                    "ನಿಜವಾದ ಹಾನಿಗೆ ಮಾತ್ರ ಬಿಲ್ ಆಧಾರದ ಮೇಲೆ ಠೇವಣಿ ಕಡಿತ ಮಾಡಲಾಗುವುದು ಎಂದು ಸೇರಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
            )
        )

    if (
        extraction.annual_escalation_pct is not None
        and extraction.annual_escalation_pct > MAX_SAFE_ESCALATION_PCT
    ):
        pct_str = _format_pct(extraction.annual_escalation_pct)
        page, quote, bbox, hw = _span_fields(extraction, "escalation", "rent")
        findings.append(
            Finding(
                id="lease-high-escalation",
                category=FindingCategory.WALK_AWAY_TRAP,
                is_omission=False,
                title_en=f"High Rent Escalation ({pct_str}%/yr)",
                title_kn=f"ಹೆಚ್ಚಿನ ವಾರ್ಷಿಕ ಬಾಡಿಗೆ ಏರಿಕೆ ({pct_str}%)",
                summary_en=(
                    f"Annual rent increase of {pct_str}% exceeds the typical 10% ceiling "
                    "for small shops."
                ),
                summary_kn=(
                    f"ವಾರ್ಷಿಕ {pct_str}% ಬಾಡಿಗೆ ಏರಿಕೆ ಸಣ್ಣ ಅಂಗಡಿಗಳ ಸಾಮಾನ್ಯ 10% ಮಿತಿಗಿಂತ ಹೆಚ್ಚಾಗಿದೆ."
                ),
                explanation_en=(
                    f"At {pct_str}% annual escalation, your base rent compounds rapidly at every "
                    "renewal. Commercial shop leases are commonly negotiated between 5% and 8% "
                    "per year, and staying above 10% squeezes shop margins."
                ),
                explanation_kn=(
                    f"ಪ್ರತಿ ವರ್ಷ {pct_str}% ಬಾಡಿಗೆ ಹೆಚ್ಚಳವಾದರೆ ನವೀಕರಣದ ಸಮಯದಲ್ಲಿ ವೆಚ್ಚ ವೇಗವಾಗಿ "
                    "ಹೆಚ್ಚುತ್ತದೆ. ಸಾಮಾನ್ಯವಾಗಿ ಸಣ್ಣ ಅಂಗಡಿಗಳಿಗೆ 5%–8% ಏರಿಕೆ ಸೂಕ್ತವಾಗಿರುತ್ತದೆ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, since we plan to stay long-term, could we cap the annual rent "
                    "escalation at 5% to 7% instead of "
                    f"{pct_str}%?"
                ),
                counter_offer_kn=(
                    f"ಸರ್, ನಾವು ದೀರ್ಘಕಾಲ ಇರಲು ಬಯಸುವುದರಿಂದ ವಾರ್ಷಿಕ ಬಾಡಿಗೆ ಏರಿಕೆಯನ್ನು {pct_str}% ಬದಲು "
                    "5% ರಿಂದ 7% ಕ್ಕೆ ಮಿತಿಗೊಳಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
            )
        )
    elif (
        extraction.annual_escalation_pct is not None
        and extraction.annual_escalation_pct > NEGOTIABLE_ESCALATION_PCT
    ):
        pct_str = _format_pct(extraction.annual_escalation_pct)
        page, quote, bbox, hw = _span_fields(extraction, "escalation", "rent")
        findings.append(
            Finding(
                id="lease-moderate-escalation",
                category=FindingCategory.NEGOTIATE,
                is_omission=False,
                title_en=f"Negotiable Rent Escalation ({pct_str}%/yr)",
                title_kn=f"ಮಾತುಕತೆ ಮಾಡಬಹುದಾದ ಬಾಡಿಗೆ ಏರಿಕೆ ({pct_str}%)",
                summary_en=(
                    f"Annual escalation of {pct_str}% is within 10% but worth lowering to 5%–7%."
                ),
                summary_kn=(
                    f"ವಾರ್ಷಿಕ {pct_str}% ಏರಿಕೆ 10% ಮಿತಿಯಲ್ಲಿದೆ, ಆದರೆ 5%–7% ಕ್ಕೆ ಇಳಿಸಲು ಮಾತುಕತೆ ಮಾಡಿ."
                ),
                explanation_en=(
                    f"Your renewal escalation is {pct_str}% per year. While not above the 10% "
                    "walk-away threshold, asking for a 5%–7% cap protects your shop cash flow."
                ),
                explanation_kn=(
                    f"ನವೀಕರಣದಲ್ಲಿ ವಾರ್ಷಿಕ {pct_str}% ಬಾಡಿಗೆ ಏರಿಕೆ ಇದೆ. ಇದು 10% ಗಿಂತ ಹೆಚ್ಚಲ್ಲವಾದರೂ, "
                    "5%–7% ಮಿತಿ ಕೇಳಿದರೆ ನಿಮ್ಮ ವ್ಯಾಪಾರದ ನಗದು ಹರಿವಿಗೆ ಸಹಾಯವಾಗುತ್ತದೆ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    f"Sir, could we adjust the yearly renewal increase from {pct_str}% to 5% "
                    "so my monthly expenses stay predictable?"
                ),
                counter_offer_kn=(
                    f"ಸರ್, ನನ್ನ ಮಾಸಿಕ ವೆಚ್ಚ ನಿಯಂತ್ರಣದಲ್ಲಿರಲು ವಾರ್ಷಿಕ ಏರಿಕೆಯನ್ನು {pct_str}% ಬದಲು "
                    "5% ಕ್ಕೆ ನಿಗದಿಪಡಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
            )
        )

    short_notice = (
        extraction.eviction_notice_days is not None
        and extraction.eviction_notice_days < MIN_EVICTION_NOTICE_DAYS
    )
    if short_notice or extraction.arbitrary_eviction_without_cause is True:
        page, quote, bbox, hw = _span_fields(extraction, "eviction", "termination")
        if short_notice and extraction.eviction_notice_days is not None:
            days = extraction.eviction_notice_days
            title_en = f"Short Eviction Notice ({days} Days)"
            title_kn = f"ಕಡಿಮೆ ತೆರವು ನೋಟಿಸ್ ಅವಧಿ ({days} ದಿನಗಳು)"
            summary_en = f"Landlord can ask you to vacate with only {days} days' notice."
            summary_kn = f"ಮಾಲೀಕರು ಕೇವಲ {days} ದಿನಗಳ ನೋಟಿಸ್‌ನಲ್ಲಿ ಅಂಗಡಿ ಖಾಲಿ ಮಾಡಲು ಹೇಳಬಹುದು."
            explanation_en = (
                f"A {days}-day eviction notice leaves almost no time to shift inventory, "
                "update GST/business addresses, or find a new shop. Ask for at least 30–60 days' "
                "written notice."
            )
            explanation_kn = (
                f"{days} ದಿನಗಳಲ್ಲಿ ಸಾಮಾನು ಸ್ಥಳಾಂತರಿಸಿ ಹೊಸ ಅಂಗಡಿ ಹುಡುಕುವುದು ತುಂಬಾ ಕಷ್ಟ. "
                "ಕನಿಷ್ಠ 30 ರಿಂದ 60 ದಿನಗಳ ಲಿಖಿತ ನೋಟಿಸ್ ಕೇಳುವುದು ಸುರಕ್ಷಿತ."
            )
        else:
            title_en = "Arbitrary Eviction Clause"
            title_kn = "ಏಕಪಕ್ಷೀಯ ತೆರವು ಷರತ್ತು"
            summary_en = "Landlord can end the lease abruptly without a clear breach."
            summary_kn = "ಸ್ಪಷ್ಟ ಕಾರಣವಿಲ್ಲದೆ ಮಾಲೀಕರು ಒಪ್ಪಂದವನ್ನು ತಕ್ಷಣವೇ ರದ್ದುಪಡಿಸಬಹುದು."
            explanation_en = (
                "The agreement allows early eviction without clearly requiring rent default or "
                "material breach. Request mutual 30–60 day written notice and valid cause."
            )
            explanation_kn = (
                "ಬಾಡಿಗೆ ಬಾಕಿ ಅಥವಾ ಸ್ಪಷ್ಟ ಉಲ್ಲಂಘನೆಯಿಲ್ಲದೆ ಅಂಗಡಿ ಖಾಲಿ ಮಾಡಿಸಲು ಅವಕಾಶವಿದೆ. "
                "ಕನಿಷ್ಠ 30–60 ದಿನಗಳ ಪರಸ್ಪರ ಲಿಖಿತ ನೋಟಿಸ್ ಸೇರಿಸಿ."
            )

        findings.append(
            Finding(
                id="lease-arbitrary-eviction",
                category=FindingCategory.WALK_AWAY_TRAP,
                is_omission=False,
                title_en=title_en,
                title_kn=title_kn,
                summary_en=summary_en,
                summary_kn=summary_kn,
                explanation_en=explanation_en,
                explanation_kn=explanation_kn,
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, shifting shop stock and customers takes time. Can we keep a mutual "
                    "written notice period of at least 30 to 60 days for vacating?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ಅಂಗಡಿಯ ಸಾಮಾನು ಮತ್ತು ಗ್ರಾಹಕರನ್ನು ಸ್ಥಳಾಂತರಿಸಲು ಸಮಯ ಬೇಕಾಗುತ್ತದೆ. "
                    "ಖಾಲಿ ಮಾಡಲು ಕನಿಷ್ಠ 30 ರಿಂದ 60 ದಿನಗಳ ಪರಸ್ಪರ ಲಿಖಿತ ನೋಟಿಸ್ ಇಡಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
            )
        )

    if extraction.uncapped_maintenance_pass_through is True:
        page, quote, bbox, hw = _span_fields(extraction, "maintenance", "cam")
        findings.append(
            Finding(
                id="lease-uncapped-maintenance",
                category=FindingCategory.WALK_AWAY_TRAP,
                is_omission=False,
                title_en="Uncapped Maintenance Charges",
                title_kn="ಮಿತಿರಹಿತ ನಿರ್ವಹಣಾ ಶುಲ್ಕ",
                summary_en="Maintenance/CAM fees can be raised arbitrarily with no ceiling.",
                summary_kn="ನಿರ್ವಹಣಾ/CAM ಶುಲ್ಕಗಳನ್ನು ಯಾವುದೇ ಮಿತಿಯಿಲ್ಲದೆ ಹೆಚ್ಚಿಸಬಹುದು.",
                explanation_en=(
                    "Uncapped maintenance pass-through exposes you to surprise monthly bills "
                    "for building expenses you do not control. Ask for a fixed monthly amount "
                    "or annual cap backed by actual association receipts."
                ),
                explanation_kn=(
                    "ನಿರ್ವಹಣಾ ಶುಲ್ಕಕ್ಕೆ ಮಿತಿಯಿಲ್ಲದಿದ್ದರೆ ಅನಿರೀಕ್ಷಿತ ಮಾಸಿಕ ಬಿಲ್‌ಗಳು ಬರಬಹುದು. "
                    "ನಿಗದಿತ ಮಾಸಿಕ ಶುಲ್ಕ ಅಥವಾ ರಸೀದಿ ಆಧಾರಿತ ವಾರ್ಷಿಕ ಮಿತಿ ಕೇಳಿ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, can we fix the monthly maintenance/CAM charge or cap any revision at "
                    "actual society bills shared with receipts?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ಮಾಸಿಕ ನಿರ್ವಹಣಾ/CAM ಶುಲ್ಕವನ್ನು ನಿಗದಿಪಡಿಸಬಹುದೇ ಅಥವಾ ರಸೀದಿ ಆಧಾರಿತ "
                    "ನಿಜವಾದ ವೆಚ್ಚಕ್ಕೆ ಸೀಮಿತಗೊಳಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
            )
        )

    # ------------------------------------------------------------------
    # 1b. Minimum Lock-In Period (distinct from lease_term_months)
    # ------------------------------------------------------------------
    lock_in_months = extraction.lock_in_months
    lock_in_scope = extraction.lock_in_scope
    lock_in_ambiguous = extraction.lock_in_is_ambiguous is True
    # Only bind to explicit "lock_in" evidence — never fall back to lease term or eviction.
    li_page, li_quote, li_bbox, li_hw = _span_fields(extraction, "lock_in")
    li_start = (extraction.lock_in_start_description or "").strip()
    li_end = (extraction.lock_in_end_description or "").strip()
    li_window_en = ""
    li_window_kn = ""
    if li_start and li_end:
        li_window_en = f" Stated window: {li_start} to {li_end}."
        li_window_kn = f" ಉಲ್ಲೇಖಿತ ಅವಧಿ: {li_start} ರಿಂದ {li_end}."
    elif li_start:
        li_window_en = f" Stated start: {li_start}."
        li_window_kn = f" ಉಲ್ಲೇಖಿತ ಆರಂಭ: {li_start}."
    elif li_end:
        li_window_en = f" Stated end: {li_end}."
        li_window_kn = f" ಉಲ್ಲೇಖಿತ ಅಂತ್ಯ: {li_end}."

    if lock_in_months is not None and lock_in_months > extraction.lease_term_months:
        findings.append(
            Finding(
                id="lease-lock-in-exceeds-term",
                category=FindingCategory.WALK_AWAY_TRAP,
                is_omission=False,
                title_en=f"Lock-In ({lock_in_months} mo) Exceeds Lease Term ({extraction.lease_term_months} mo)",
                title_kn=f"ಲಾಕ್-ಇನ್ ({lock_in_months} ತಿಂ) ಒಪ್ಪಂದದ ಅವಧಿ ({extraction.lease_term_months} ತಿಂ) ಮೀರಿದೆ",
                summary_en=(
                    f"Extracted lock-in of {lock_in_months} months is longer than the "
                    f"{extraction.lease_term_months}-month lease tenure."
                ),
                summary_kn=(
                    f"{lock_in_months} ತಿಂಗಳ ಲಾಕ್-ಇನ್ ಅವಧಿ {extraction.lease_term_months} ತಿಂಗಳ "
                    "ಒಪ್ಪಂದದ ಅವಧಿಗಿಂತ ಹೆಚ್ಚಾಗಿದೆ."
                ),
                explanation_en=(
                    f"The document appears to state a {lock_in_months}-month minimum lock-in "
                    f"inside a {extraction.lease_term_months}-month lease.{li_window_en} "
                    "This contradiction should be clarified in writing before signing. "
                    "Commercial risk flag only — not legal advice."
                ),
                explanation_kn=(
                    f"{extraction.lease_term_months} ತಿಂಗಳ ಒಪ್ಪಂದದಲ್ಲಿ {lock_in_months} ತಿಂಗಳ "
                    f"ಲಾಕ್-ಇನ್ ಅವಧಿ ಉಲ್ಲೇಖಿಸಲಾಗಿದೆ.{li_window_kn} ಸಹಿ ಮಾಡುವ ಮೊದಲು ಈ "
                    "ವೈರುಧ್ಯವನ್ನು ಲಿಖಿತವಾಗಿ ಸ್ಪಷ್ಟಪಡಿಸಿ. ಇದು ವಾಣಿಜ್ಯ ಎಚ್ಚರಿಕೆ ಮಾತ್ರ."
                ),
                page_number=li_page,
                verbatim_quote=li_quote,
                bbox=li_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, the lock-in duration seems longer than the lease tenure. Could we "
                    "clarify the exact lock-in period and exit notice terms in writing?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ಲಾಕ್-ಇನ್ ಅವಧಿ ಒಪ್ಪಂದದ ಅವಧಿಗಿಂತ ಹೆಚ್ಚಾಗಿ ಕಾಣುತ್ತಿದೆ. ನಿಖರ ಲಾಕ್-ಇನ್ "
                    "ಅವಧಿ ಮತ್ತು ನಿರ್ಗಮನ ನೋಟಿಸ್ ನಿಯಮವನ್ನು ಲಿಖಿತವಾಗಿ ಸ್ಪಷ್ಟಪಡಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=li_hw,
                needs_human_review=True,
                confidence_level=lookup_confidence_level(field_confs, "lock_in_months", "lock_in_scope"),
            )
        )
    elif lock_in_ambiguous or (
        lock_in_months is not None and lock_in_months > 0 and lock_in_scope == LockInScope.UNKNOWN
    ):
        dur_en = (
            f"of {lock_in_months} months "
            if lock_in_months is not None and lock_in_months > 0
            else ""
        )
        dur_kn = (
            f"{lock_in_months} ತಿಂಗಳ "
            if lock_in_months is not None and lock_in_months > 0
            else ""
        )
        findings.append(
            Finding(
                id="lease-ambiguous-lock-in",
                category=FindingCategory.NEGOTIATE,
                is_omission=False,
                title_en="Unclear Lock-In Clause — Review Needed",
                title_kn="ಅಸ್ಪಷ್ಟ ಲಾಕ್-ಇನ್ ಷರತ್ತು — ಪರಿಶೀಲನೆ ಅಗತ್ಯ",
                summary_en=(
                    f"Lock-in terms {dur_en}are mentioned but duration, dates, or who is bound "
                    "are unclear."
                ),
                summary_kn=(
                    f"{dur_kn}ಲಾಕ್-ಇನ್ ಷರತ್ತು ಇದೆ, ಆದರೆ ಅವಧಿ, ದಿನಾಂಕ ಅಥವಾ ಯಾರಿಗೆ ಅನ್ವಯಿಸುತ್ತದೆ "
                    "ಎಂಬುದು ಸ್ಪಷ್ಟವಾಗಿಲ್ಲ."
                ),
                explanation_en=(
                    f"Kavach detected a lock-in clause {dur_en}that does not clearly specify "
                    "both parties' obligations or exact start/end boundaries."
                    f"{li_window_en} Confirm whether early exit carries any penalty and whether "
                    "the lock-in applies equally to both sides."
                ),
                explanation_kn=(
                    f"ಕವಚ್ {dur_kn}ಲಾಕ್-ಇನ್ ಷರತ್ತನ್ನು ಗುರುತಿಸಿದೆ, ಆದರೆ ಇಬ್ಬರ ಜವಾಬ್ದಾರಿಗಳು "
                    f"ಅಥವಾ ಆರಂಭ/ಅಂತ್ಯದ ದಿನಾಂಕಗಳು ಸ್ಪಷ್ಟವಾಗಿಲ್ಲ.{li_window_kn} ಬೇಗ ಖಾಲಿ ಮಾಡಿದರೆ "
                    "ದಂಡ ಇದೆಯೇ ಮತ್ತು ಇಬ್ಬರಿಗೂ ಸಮಾನವಾಗಿ ಅನ್ವಯಿಸುತ್ತದೆಯೇ ಎಂದು ದೃಢಪಡಿಸಿ."
                ),
                page_number=li_page,
                verbatim_quote=li_quote,
                bbox=li_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, could we clearly write whether there is a lock-in period, exact start "
                    "and end dates, and that it applies mutually to both of us?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ಲಾಕ್-ಇನ್ ಅವಧಿ ಇದೆಯೇ, ಆರಂಭ ಮತ್ತು ಅಂತ್ಯದ ದಿನಾಂಕಗಳು ಹಾಗೂ ಅದು ಇಬ್ಬರಿಗೂ "
                    "ಸಮಾನವಾಗಿ ಅನ್ವಯಿಸುತ್ತದೆಯೇ ಎಂದು ಸ್ಪಷ್ಟವಾಗಿ ಬರೆಯಬಹುದೇ?"
                ),
                is_handwritten_override=li_hw,
                needs_human_review=True,
                confidence_level=lookup_confidence_level(field_confs, "lock_in_months", "lock_in_scope"),
            )
        )
    elif lock_in_months is not None and lock_in_months > 0 and lock_in_scope == LockInScope.TENANT_ONLY:
        findings.append(
            Finding(
                id="lease-lock-in-one-sided",
                category=FindingCategory.WALK_AWAY_TRAP,
                is_omission=False,
                title_en=f"One-Sided Lock-In ({lock_in_months} Months)",
                title_kn=f"ಏಕಪಕ್ಷೀಯ ಲಾಕ್-ಇನ್ ({lock_in_months} ತಿಂಗಳು)",
                summary_en=(
                    f"You appear locked in for {lock_in_months} months, without the same "
                    "restriction stated for the landlord."
                ),
                summary_kn=(
                    f"ನೀವು {lock_in_months} ತಿಂಗಳು ಬದ್ಧರಾಗಿದ್ದೀರಿ, ಆದರೆ ಮಾಲೀಕರಿಗೆ ಅದೇ ಮಿತಿ ತಿಳಿಸಿಲ್ಲ."
                ),
                explanation_en=(
                    f"A tenant-only {lock_in_months}-month lock-in restricts your ability to leave "
                    f"without risking rent or deposit penalties.{li_window_en} Ask to make the "
                    "lock-in mutual (so you also have security during that period) or reduce it."
                ),
                explanation_kn=(
                    f"ಕೇವಲ ಬಾಡಿಗೆದಾರರಿಗೆ {lock_in_months} ತಿಂಗಳ ಲಾಕ್-ಇನ್ ಇದ್ದರೆ ಬೇಗ ಖಾಲಿ ಮಾಡುವಾಗ "
                    f"ಠೇವಣಿ ಅಥವಾ ಬಾಡಿಗೆ ನಷ್ಟದ ಅಪಾಯವಿರುತ್ತದೆ.{li_window_kn} ಲಾಕ್-ಇನ್ ಅವಧಿಯನ್ನು "
                    "ಪರಸ್ಪರಗೊಳಿಸಲು ಅಥವಾ ಕಡಿಮೆ ಮಾಡಲು ಕೇಳಿ."
                ),
                page_number=li_page,
                verbatim_quote=li_quote,
                bbox=li_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    f"Sir, could we make the {lock_in_months}-month lock-in mutual for both sides "
                    "so my shop setup investment is also protected?"
                ),
                counter_offer_kn=(
                    f"ಸರ್, ನನ್ನ ಅಂಗಡಿಯ ಹೂಡಿಕೆಗೂ ರಕ್ಷಣೆ ಇರಲು {lock_in_months} ತಿಂಗಳ ಲಾಕ್-ಇನ್ "
                    "ಅವಧಿಯನ್ನು ಇಬ್ಬರಿಗೂ ಪರಸ್ಪರವಾಗಿ ಅನ್ವಯಿಸುವಂತೆ ಮಾಡಬಹುದೇ?"
                ),
                is_handwritten_override=li_hw,
                needs_human_review=False,
                confidence_level=lookup_confidence_level(field_confs, "lock_in_months", "lock_in_scope"),
            )
        )
    elif lock_in_months is not None and lock_in_months > 0 and lock_in_scope == LockInScope.LANDLORD_ONLY:
        findings.append(
            Finding(
                id="lease-lock-in-landlord-only",
                category=FindingCategory.NEGOTIATE,
                is_omission=False,
                title_en=f"Landlord-Only Lock-In ({lock_in_months} Months)",
                title_kn=f"ಮಾಲೀಕರಿಗೆ ಮಾತ್ರ ಲಾಕ್-ಇನ್ ({lock_in_months} ತಿಂಗಳು)",
                summary_en=(
                    f"Clause reads as a {lock_in_months}-month lock-in on the landlord only — "
                    "verify exact wording."
                ),
                summary_kn=(
                    f"{lock_in_months} ತಿಂಗಳ ಲಾಕ್-ಇನ್ ಮಾಲೀಕರಿಗೆ ಮಾತ್ರ ಎಂದು ಕಾಣುತ್ತದೆ — "
                    "ನಿಖರ ಪದಗಳನ್ನು ಪರಿಶೀಲಿಸಿ."
                ),
                explanation_en=(
                    f"The extracted text indicates a {lock_in_months}-month lock-in binding the "
                    f"landlord.{li_window_en} Unusual one-sided lock-in terms are often drafted "
                    "by mistake; verify both copies before signing."
                ),
                explanation_kn=(
                    f"ಈ ಷರತ್ತು ಮಾಲೀಕರಿಗೆ {lock_in_months} ತಿಂಗಳ ಲಾಕ್-ಇನ್ ಎಂದು ಸೂಚಿಸುತ್ತದೆ."
                    f"{li_window_kn} ಇಂತಹ ಅಸಾಮಾನ್ಯ ಷರತ್ತುಗಳನ್ನು ಸಹಿ ಮಾಡುವ ಮೊದಲು ಪರಿಶೀಲಿಸಿ."
                ),
                page_number=li_page,
                verbatim_quote=li_quote,
                bbox=li_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, let us double-check the lock-in wording so both of us clearly agree "
                    "on the exit terms."
                ),
                counter_offer_kn=(
                    "ಸರ್, ಇಬ್ಬರಿಗೂ ನಿರ್ಗಮನ ನಿಯಮಗಳು ಸ್ಪಷ್ಟವಾಗಿರಲು ಲಾಕ್-ಇನ್ ಪದಗಳನ್ನು ಮತ್ತೊಮ್ಮೆ "
                    "ಪರಿಶೀಲಿಸೋಣವೇ?"
                ),
                is_handwritten_override=li_hw,
                needs_human_review=True,
                confidence_level=lookup_confidence_level(field_confs, "lock_in_months", "lock_in_scope"),
            )
        )
    elif lock_in_months is not None and lock_in_months > 0 and lock_in_scope == LockInScope.MUTUAL:
        is_long = lock_in_months >= 6
        findings.append(
            Finding(
                id="lease-long-lock-in" if is_long else "lease-lock-in-period",
                category=FindingCategory.NEGOTIATE,
                is_omission=False,
                title_en=(
                    f"Long Mutual Lock-In ({lock_in_months} Months)"
                    if is_long
                    else f"Mutual Lock-In Period ({lock_in_months} Months)"
                ),
                title_kn=(
                    f"ದೀರ್ಘ ಪರಸ್ಪರ ಲಾಕ್-ಇನ್ ({lock_in_months} ತಿಂಗಳು)"
                    if is_long
                    else f"ಪರಸ್ಪರ ಲಾಕ್-ಇನ್ ಅವಧಿ ({lock_in_months} ತಿಂಗಳು)"
                ),
                summary_en=(
                    f"Both parties are locked in for {lock_in_months} months "
                    f"(separate from the {extraction.lease_term_months}-month lease tenure)."
                ),
                summary_kn=(
                    f"ಇಬ್ಬರೂ {lock_in_months} ತಿಂಗಳು ಲಾಕ್-ಇನ್ ಅವಧಿಗೆ ಬದ್ಧರಾಗಿದ್ದಾರೆ "
                    f"(ಒಟ್ಟು ಒಪ್ಪಂದ {extraction.lease_term_months} ತಿಂಗಳು)."
                ),
                explanation_en=(
                    f"Neither side can terminate early without penalty during the "
                    f"{lock_in_months}-month mutual lock-in.{li_window_en} "
                    + (
                        "For a short commercial lease, consider reducing the lock-in to 3 months."
                        if is_long
                        else "Confirm the start date and notice period that applies after lock-in ends."
                    )
                ),
                explanation_kn=(
                    f"{lock_in_months} ತಿಂಗಳ ಪರಸ್ಪರ ಲಾಕ್-ಇನ್ ಅವಧಿಯಲ್ಲಿ ಯಾರೂ ದಂಡವಿಲ್ಲದೆ ಬೇಗ "
                    f"ಒಪ್ಪಂದ ರದ್ದುಪಡಿಸುವಂತಿಲ್ಲ.{li_window_kn} "
                    + (
                        "ಸಣ್ಣ ಅಂಗಡಿ ಒಪ್ಪಂದಕ್ಕೆ 3 ತಿಂಗಳ ಲಾಕ್-ಇನ್ ಹೆಚ್ಚು ಸುಲಭವಾಗಬಹುದು."
                        if is_long
                        else "ಲಾಕ್-ಇನ್ ಮುಗಿದ ನಂತರ ಅನ್ವಯಿಸುವ ನೋಟಿಸ್ ಅವಧಿಯನ್ನು ದೃಢಪಡಿಸಿ."
                    )
                ),
                page_number=li_page,
                verbatim_quote=li_quote,
                bbox=li_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    f"Sir, could we keep the mutual lock-in period at 3 months instead of "
                    f"{lock_in_months} months while we stabilize the shop?"
                    if is_long
                    else "Sir, could we confirm the exact lock-in start/end dates and post-lock-in notice period?"
                ),
                counter_offer_kn=(
                    f"ಸರ್, ಅಂಗಡಿ ವ್ಯಾಪಾರ ಸ್ಥಿರವಾಗುವವರೆಗೆ ಪರಸ್ಪರ ಲಾಕ್-ಇನ್ ಅವಧಿಯನ್ನು "
                    f"{lock_in_months} ತಿಂಗಳ ಬದಲು 3 ತಿಂಗಳಿಗೆ ಇಡಬಹುದೇ?"
                    if is_long
                    else "ಸರ್, ಲಾಕ್-ಇನ್ ಆರಂಭ/ಅಂತ್ಯದ ದಿನಾಂಕ ಮತ್ತು ನಂತರದ ನೋಟಿಸ್ ಅವಧಿಯನ್ನು ದೃಢಪಡಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=li_hw,
                needs_human_review=False,
                confidence_level=lookup_confidence_level(field_confs, "lock_in_months", "lock_in_scope"),
            )
        )

    # ------------------------------------------------------------------
    # 2. Handwritten Numeric Override Traceability Notice
    # ------------------------------------------------------------------
    if cashflow.applied_handwritten_overrides:
        override_evidence_keys: list[str] = []
        evidence_key_map = {
            "base_monthly_rent": ("base_monthly_rent", "rent"),
            "cam_monthly": ("cam_monthly", "cam", "maintenance"),
            "security_deposit": ("security_deposit", "deposit"),
        }
        for field_name in cashflow.applied_handwritten_overrides:
            override_evidence_keys.extend(evidence_key_map.get(field_name, (field_name,)))

        fields_en = format_field_list(cashflow.applied_handwritten_overrides, lang="en")
        fields_kn = format_field_list(cashflow.applied_handwritten_overrides, lang="kn")
        page, quote, bbox, _ = _span_fields(extraction, *override_evidence_keys)
        delta_parts_en: list[str] = []
        delta_parts_kn: list[str] = []
        if cashflow.handwritten_rent_delta < 0:
            delta_abs = format_inr(abs(cashflow.handwritten_rent_delta))
            delta_parts_en.append(
                f" This edit lowers base rent by ₹{delta_abs} below the printed figure "
                f"(printed ₹{format_inr(cashflow.breakdown.printed_monthly_cost)})."
            )
            delta_parts_kn.append(
                f" ಈ ಬದಲಾವಣೆಯು ಮೂಲ ಬಾಡಿಗೆಯನ್ನು ಮುದ್ರಿತ ಮೊತ್ತಕ್ಕಿಂತ ₹{delta_abs} ಕಡಿಮೆ ಮಾಡುತ್ತದೆ."
            )
        elif cashflow.handwritten_rent_delta > 0:
            delta_abs = format_inr(cashflow.handwritten_rent_delta)
            delta_parts_en.append(
                f" This edit adds ₹{delta_abs} above the printed base rent "
                f"(printed ₹{format_inr(cashflow.breakdown.printed_monthly_cost)})."
            )
            delta_parts_kn.append(
                f" ಈ ಬದಲಾವಣೆಯು ಮೂಲ ಬಾಡಿಗೆಗೆ ₹{delta_abs} ಹೆಚ್ಚುವರಿ ಮೊತ್ತವನ್ನು ಸೇರಿಸುತ್ತದೆ."
            )
        if cashflow.cam_override_delta != 0:
            cam_dir_en = "increases" if cashflow.cam_override_delta > 0 else "lowers"
            cam_dir_kn = "ಹೆಚ್ಚಿಸುತ್ತದೆ" if cashflow.cam_override_delta > 0 else "ಕಡಿಮೆ ಮಾಡುತ್ತದೆ"
            cam_abs = format_inr(abs(cashflow.cam_override_delta))
            delta_parts_en.append(
                f" Monthly CAM {cam_dir_en} by ₹{cam_abs} "
                f"(printed ₹{format_inr(cashflow.printed_cam_monthly)} → ₹{format_inr(cashflow.effective_cam_monthly)})."
            )
            delta_parts_kn.append(
                f" ಮಾಸಿಕ CAM ಶುಲ್ಕವನ್ನು ₹{cam_abs} {cam_dir_kn}."
            )
        if cashflow.deposit_override_delta != 0:
            dep_dir_en = "increases" if cashflow.deposit_override_delta > 0 else "lowers"
            dep_dir_kn = "ಹೆಚ್ಚಿಸುತ್ತದೆ" if cashflow.deposit_override_delta > 0 else "ಕಡಿಮೆ ಮಾಡುತ್ತದೆ"
            dep_abs = format_inr(abs(cashflow.deposit_override_delta))
            delta_parts_en.append(
                f" Refundable security deposit {dep_dir_en} by ₹{dep_abs} "
                f"(printed ₹{format_inr(cashflow.printed_security_deposit)} → ₹{format_inr(cashflow.effective_security_deposit)})."
            )
            delta_parts_kn.append(
                f" ಭದ್ರತಾ ಠೇವಣಿಯನ್ನು ₹{dep_abs} {dep_dir_kn}."
            )
        delta_note_en = "".join(delta_parts_en)
        delta_note_kn = "".join(delta_parts_kn)
        findings.append(
            Finding(
                id="lease-handwritten-override",
                category=FindingCategory.NEGOTIATE,
                is_omission=False,
                title_en="Handwritten Amount Edit Detected",
                title_kn="ಕೈಬರಹದಲ್ಲಿ ಬದಲಾಯಿಸಿದ ಮೊತ್ತ ಪತ್ತೆಯಾಗಿದೆ",
                summary_en=f"Manual edit overrides printed text for: {fields_en}.",
                summary_kn=f"ಮುದ್ರಿತ ಮೊತ್ತವನ್ನು ಕೈಬರಹದಲ್ಲಿ ಬದಲಾಯಿಸಲಾಗಿದೆ: {fields_kn}.",
                explanation_en=(
                    f"Handwritten changes were used for {fields_en} in the cost calculation."
                    f"{delta_note_en} Make sure both you and the landlord sign initials and date "
                    "next to every handwritten edit before signing."
                ),
                explanation_kn=(
                    f"ವೆಚ್ಚದ ಲೆಕ್ಕದಲ್ಲಿ {fields_kn} ಗೆ ಕೈಬರಹದ ಮೊತ್ತವನ್ನು ಬಳಸಲಾಗಿದೆ."
                    f"{delta_note_kn} ಸಹಿ ಮಾಡುವ ಮೊದಲು ಪ್ರತಿ ಕೈಬರಹದ ಬದಲಾವಣೆಯ ಪಕ್ಕದಲ್ಲಿ ಇಬ್ಬರೂ "
                    "ಸಣ್ಣ ಸಹಿ ಮತ್ತು ದಿನಾಂಕ ಹಾಕಿ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, let us both initial and date next to the handwritten amount edits "
                    "so our final copies match clearly."
                ),
                counter_offer_kn=(
                    "ಸರ್, ನಮ್ಮ ಇಬ್ಬರ ಪ್ರತಿಗಳಲ್ಲೂ ಸ್ಪಷ್ಟತೆ ಇರಲು ಕೈಬರಹದ ಬದಲಾವಣೆಗಳ ಪಕ್ಕದಲ್ಲಿ "
                    "ಇಬ್ಬರೂ ಸಹಿ ಮತ್ತು ದಿನಾಂಕ ಹಾಕೋಣವೇ?"
                ),
                is_handwritten_override=True,
                needs_human_review=True,
                confidence_level=lookup_confidence_level(
                    field_confs, *cashflow.applied_handwritten_overrides
                ),
            )
        )

    # ------------------------------------------------------------------
    # 3. Missing Clauses / Omissions
    # ------------------------------------------------------------------
    if extraction.deposit_refund_days is None:
        # Never fall back to general "deposit" clause for a missing refund timeline.
        page, quote, bbox, hw = _span_fields(extraction, "deposit_refund")
        findings.append(
            Finding(
                id="lease-missing-deposit-refund-timeline",
                category=FindingCategory.MISSING_CLAUSE,
                is_omission=True,
                title_en="No Deposit Refund Timeline",
                title_kn="ಠೇವಣಿ ಮರುಪಾವತಿ ಅವಧಿ ಇಲ್ಲ",
                summary_en=(
                    f"Agreement does not state when ₹{deposit_fmt} returns after vacating."
                ),
                summary_kn=(
                    f"ಅಂಗಡಿ ಖಾಲಿ ಮಾಡಿದ ನಂತರ ₹{deposit_fmt} ಠೇವಣಿ ಯಾವಾಗ ಮರಳುತ್ತದೆ ಎಂದು ತಿಳಿಸಿಲ್ಲ."
                ),
                explanation_en=(
                    f"There is no fixed deadline for returning your ₹{deposit_fmt} deposit "
                    "after you hand back the keys. Without a clear 15-day refund deadline, "
                    "your capital can stay locked indefinitely."
                ),
                explanation_kn=(
                    f"ಕೀಲಿ ಹಸ್ತಾಂತರಿಸಿದ ನಂತರ ನಿಮ್ಮ ₹{deposit_fmt} ಠೇವಣಿ ಎಷ್ಟು ದಿನಗಳಲ್ಲಿ ಮರಳುತ್ತದೆ ಎಂಬ "
                    "ನಿಗದಿತ ದಿನಾಂಕವಿಲ್ಲ. ಸ್ಪಷ್ಟ 15 ದಿನಗಳ ಗಡುವು ಸೇರಿಸದಿದ್ದರೆ ಹಣ ಸಿಲುಕಿಕೊಳ್ಳಬಹುದು."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    f"Sir, I am ready to sign the agreement. Just so there is clarity for both "
                    f"of us, can we add one line stating the ₹{deposit_fmt} deposit will be "
                    "returned within 15 days of key handover?"
                ),
                counter_offer_kn=(
                    f"ಸರ್, ನಾನು ಒಪ್ಪಂದಕ್ಕೆ ಸಹಿ ಹಾಕಲು ಸಿದ್ಧನಿದ್ದೇನೆ. ಇಬ್ಬರಿಗೂ ಸ್ಪಷ್ಟತೆ ಇರಲು ಕೀಲಿ "
                    f"ಹಸ್ತಾಂತರಿಸಿದ 15 ದಿನಗಳಲ್ಲಿ ₹{deposit_fmt} ಠೇವಣಿ ಮರಳಿಸಲಾಗುವುದು ಎಂದು ಒಂದು ಸಾಲು ಸೇರಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
            )
        )

    if extraction.has_bescom_submeter_terms is not True:
        page, quote, bbox, hw = _span_fields(extraction, "electricity", "bescom")
        findings.append(
            Finding(
                id="lease-missing-bescom-submeter",
                category=FindingCategory.MISSING_CLAUSE,
                is_omission=True,
                title_en="Missing Electricity / BESCOM Terms",
                title_kn="ವಿದ್ಯುತ್ / BESCOM ಸಬ್-ಮೀಟರ್ ನಿಯಮಗಳಿಲ್ಲ",
                summary_en="No clear sub-meter reading or actual BESCOM tariff rule stated.",
                summary_kn="ಸಬ್-ಮೀಟರ್ ರೀಡಿಂಗ್ ಅಥವಾ ನಿಜವಾದ BESCOM ದರದ ಬಗ್ಗೆ ಸ್ಪಷ್ಟ ನಿಯಮವಿಲ್ಲ.",
                explanation_en=(
                    "The lease does not specify a dedicated meter or BESCOM sub-meter, "
                    "opening meter reading, or that power is billed at actual utility rates "
                    "without mark-ups."
                ),
                explanation_kn=(
                    "ಒಪ್ಪಂದದಲ್ಲಿ ಪ್ರತ್ಯೇಕ ಮೀಟರ್/BESCOM ಸಬ್-ಮೀಟರ್, ಆರಂಭಿಕ ರೀಡಿಂಗ್ ಅಥವಾ ಹೆಚ್ಚುವರಿ "
                    "ಶುಲ್ಕವಿಲ್ಲದೆ ನಿಜವಾದ ವಿದ್ಯುತ್ ಬಿಲ್ ಪಾವತಿಸುವ ಬಗ್ಗೆ ಉಲ್ಲೇಖವಿಲ್ಲ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, can we record the opening BESCOM meter reading and note that "
                    "electricity will be paid at actual BESCOM bill/sub-meter rates?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ಆರಂಭಿಕ BESCOM ಮೀಟರ್ ರೀಡಿಂಗ್ ದಾಖಲಿಸಿ, ವಿದ್ಯುತ್ ಬಿಲ್ ಅನ್ನು ನಿಜವಾದ "
                    "BESCOM/ಸಬ್-ಮೀಟರ್ ದರದಂತೆ ಪಾವತಿಸಲಾಗುವುದು ಎಂದು ಸೇರಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
            )
        )

    if extraction.gst_treatment == GstTreatment.UNSPECIFIED:
        # Never fall back to "rent" clause when GST is omitted from the document.
        page, quote, bbox, hw = _span_fields(extraction, "gst")
        exposure_note = ""
        exposure_kn = ""
        if cashflow.potential_gst_exposure_monthly is not None:
            exp_fmt = format_inr(cashflow.potential_gst_exposure_monthly)
            exposure_note = (
                f" If 18% GST is charged extra later, your monthly outlay could rise by "
                f"₹{exp_fmt}."
            )
            exposure_kn = (
                f" ನಂತರ 18% GST ಹೆಚ್ಚುವರಿಯಾಗಿ ವಿಧಿಸಿದರೆ ಮಾಸಿಕ ವೆಚ್ಚ ₹{exp_fmt} ರಷ್ಟು ಹೆಚ್ಚಬಹುದು."
            )
        findings.append(
            Finding(
                id="lease-unspecified-gst",
                category=FindingCategory.MISSING_CLAUSE,
                is_omission=True,
                title_en="GST Inclusivity Not Stated",
                title_kn="GST ಒಳಗೊಂಡಿದೆಯೇ ಎಂಬುದು ಸ್ಪಷ್ಟವಿಲ್ಲ",
                summary_en="Lease is silent on whether rent includes or excludes GST.",
                summary_kn="ಬಾಡಿಗೆಯಲ್ಲಿ GST ಸೇರಿದೆಯೇ ಅಥವಾ ಪ್ರತ್ಯೇಕವೇ ಎಂದು ಒಪ್ಪಂದದಲ್ಲಿ ತಿಳಿಸಿಲ್ಲ.",
                explanation_en=(
                    "Because GST treatment is unspecified, Kavach did not add GST into your "
                    f"true monthly cost.{exposure_note} Confirm in writing whether the landlord "
                    "is GST-registered and whether quoted rent is inclusive or exclusive of GST."
                ),
                explanation_kn=(
                    "GST ಬಗ್ಗೆ ಸ್ಪಷ್ಟತೆಯಿಲ್ಲದ ಕಾರಣ ಕವಚ್ ಅದನ್ನು ಮಾಸಿಕ ವೆಚ್ಚಕ್ಕೆ ಸೇರಿಸಿಲ್ಲ."
                    f"{exposure_kn} ಮಾಲೀಕರು GST ನೋಂದಣಿ ಹೊಂದಿದ್ದಾರೆಯೇ ಮತ್ತು ಬಾಡಿಗೆ GST ಸೇರಿದೆಯೇ "
                    "ಎಂದು ಲಿಖಿತವಾಗಿ ದೃಢಪಡಿಸಿ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, just to avoid confusion later, could we mention clearly whether the "
                    "monthly rent is inclusive of GST or if GST is not applicable?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ಮುಂದೆ ಗೊಂದಲವಾಗದಂತೆ ಮಾಸಿಕ ಬಾಡಿಗೆಯಲ್ಲಿ GST ಸೇರಿದೆಯೇ ಅಥವಾ GST ಅನ್ವಯಿಸುವುದಿಲ್ಲವೇ "
                    "ಎಂದು ಸ್ಪಷ್ಟವಾಗಿ ಬರೆಯಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
                needs_human_review=True,
            )
        )
    elif extraction.gst_treatment == GstTreatment.EXCLUSIVE and extraction.gst_rate is None:
        # Preserve genuine GST clause evidence only; never fall back to "rent".
        page, quote, bbox, hw = _span_fields(extraction, "gst")
        assumed_fmt = format_inr(cashflow.gst_amount_monthly)
        findings.append(
            Finding(
                id="lease-exclusive-gst-rate-assumed",
                category=FindingCategory.MISSING_CLAUSE,
                is_omission=True,
                title_en="GST Extra — Rate Not Stated",
                title_kn="GST ಪ್ರತ್ಯೇಕ — ದರ ತಿಳಿಸಿಲ್ಲ",
                summary_en=(
                    f"Assumed 18% GST (+₹{assumed_fmt}/mo) because the exact GST % is omitted."
                ),
                summary_kn=(
                    f"ನಿಖರ GST ದರ ತಿಳಿಸದ ಕಾರಣ 18% GST (+₹{assumed_fmt}/ತಿಂ) ಅಂದಾಜು ಸೇರಿಸಲಾಗಿದೆ."
                ),
                explanation_en=(
                    "The lease marks GST as extra without stating the percentage. Kavach included "
                    f"an assumed standard 18% commercial GST (+₹{assumed_fmt}/mo) in your true "
                    "monthly cost. Confirm the landlord's GST registration, SAC code, and exact "
                    "GST rate in writing before signing."
                ),
                explanation_kn=(
                    "ಒಪ್ಪಂದದಲ್ಲಿ GST ಪ್ರತ್ಯೇಕ ಎಂದು ಹೇಳಿದ್ದರೂ ದರ ನಮೂದಿಸಿಲ್ಲ. ಕವಚ್ ನಿಮ್ಮ ನಿಜವಾದ ಮಾಸಿಕ "
                    f"ವೆಚ್ಚದಲ್ಲಿ 18% ಅಂದಾಜು GST (+₹{assumed_fmt}/ತಿಂ) ಸೇರಿಸಿದೆ. ಸಹಿ ಮಾಡುವ ಮೊದಲು "
                    "ಮಾಲೀಕರ GST ನೋಂದಣಿ ಮತ್ತು ನಿಖರ ದರವನ್ನು ಲಿಖಿತವಾಗಿ ದೃಢಪಡಿಸಿ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, since GST is listed as extra, could you confirm your GST registration "
                    "number and the exact GST % applicable on the monthly rent?"
                ),
                counter_offer_kn=(
                    "ಸರ್, GST ಪ್ರತ್ಯೇಕ ಎಂದು ಇರುವುದರಿಂದ ನಿಮ್ಮ GST ನೋಂದಣಿ ಸಂಖ್ಯೆ ಮತ್ತು ಮಾಸಿಕ ಬಾಡಿಗೆಗೆ "
                    "ಅನ್ವಯಿಸುವ ನಿಖರ GST % ಎಷ್ಟು ಎಂದು ಲಿಖಿತವಾಗಿ ತಿಳಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
                needs_human_review=True,
            )
        )

    if extraction.has_repair_split_terms is not True:
        # Never fall back to CAM/maintenance clause for a missing repair split (Phase 1E defect).
        page, quote, bbox, hw = _span_fields(extraction, "repairs")
        findings.append(
            Finding(
                id="lease-missing-repair-split",
                category=FindingCategory.MISSING_CLAUSE,
                is_omission=True,
                title_en="No Major vs. Minor Repair Split",
                title_kn="ದೊಡ್ಡ ಮತ್ತು ಸಣ್ಣ ದುರಸ್ತಿ ಹಂಚಿಕೆ ಇಲ್ಲ",
                summary_en="Silent on who pays for structural, seepage, or plumbing repairs.",
                summary_kn="ಕಟ್ಟಡದ ರಚನಾತ್ಮಕ, ಸೋರಿಕೆ ಅಥವಾ ದೊಡ್ಡ ದುರಸ್ತಿ ವೆಚ್ಚ ಯಾರು ಭರಿಸಬೇಕು ಎಂಬುದಿಲ್ಲ.",
                explanation_en=(
                    "Without a clear split, tenants often get billed for roof leaks, wiring "
                    "faults, or structural cracks. Standard practice puts major/structural "
                    "repairs on the landlord and day-to-day minor upkeep on the tenant."
                ),
                explanation_kn=(
                    "ಸ್ಪಷ್ಟ ಹಂಚಿಕೆ ಇಲ್ಲದಿದ್ದರೆ ಮೇಲ್ಛಾವಣಿ ಸೋರಿಕೆ, ವೈರಿಂಗ್ ಅಥವಾ ಕಟ್ಟಡದ ಬಿರುಕುಗಳ ವೆಚ್ಚವೂ "
                    "ನಿಮ್ಮ ಮೇಲೆ ಬೀಳಬಹುದು. ದೊಡ್ಡ ದುರಸ್ತಿ ಮಾಲೀಕರಿಗೆ ಮತ್ತು ಸಣ್ಣ ದುರಸ್ತಿ ಬಾಡಿಗೆದಾರರಿಗೆ ಎಂದು ಸೇರಿಸಿ."
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, can we add a simple line that major/structural repairs (seepage, roof, "
                    "main wiring/plumbing) are handled by the owner and minor upkeep by me?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ದೊಡ್ಡ/ರಚನಾತ್ಮಕ ದುರಸ್ತಿಗಳು (ಸೋರಿಕೆ, ಛಾವಣಿ, ಮುಖ್ಯ ವೈರಿಂಗ್/ಪೈಪ್) ಮಾಲೀಕರದು "
                    "ಮತ್ತು ಸಣ್ಣ ನಿರ್ವಹಣೆ ನನ್ನದು ಎಂದು ಒಂದು ಸಾಲು ಸೇರಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
            )
        )

    return findings, cashflow

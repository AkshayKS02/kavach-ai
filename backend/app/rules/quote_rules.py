"""Deterministic rule engine for B2B supplier quotes and purchase orders.

Important legal framing:
- Statutory checks under MSMED Act, 2006 (Sec 15, Sec 16/23) and Income-tax Act, 2025
  (Sec 37(2)(g)) are emitted strictly as commercial risk flags, NOT legal or tax advice.
- Never assumes the buyer's `business_profile` alone establishes a supplier's statutory
  eligibility. Pure wholesale/retail traders, medium enterprises, and unregistered
  suppliers are excluded as qualifying micro/small suppliers.
- When counterparty role, supplier Udyam registration, or manufacturing/service
  classification is missing or ambiguous, emits a qualified finding marked
  `needs_human_review=True` for human/CA review.
"""

from __future__ import annotations

from typing import Literal, Optional

from app.rules.cashflow import calculate_quote_cashflow
from app.rules.confidence import build_field_confidences, lookup_confidence_level
from app.rules.formatting import format_inr
from app.rules.localization import (
    activity_label,
    format_field_list,
    profile_label,
    tier_label,
)
from app.rules.models import (
    CounterpartyRole,
    EnterpriseActivity,
    EnterpriseTier,
    EvidenceSpan,
    GstTreatment,
    PaymentTrigger,
    SupplierQuoteExtraction,
)
from app.schemas import BusinessProfile, CostBreakdown, Finding, FindingCategory

MSMED_NO_WRITTEN_DAYS = 15
MSMED_MAX_WRITTEN_DAYS = 45
MAX_SAFE_ADVANCE_PCT = 50.0

EligibilityStatus = Literal["qualifying", "non_qualifying", "needs_review"]


def _span_fields(
    extraction: SupplierQuoteExtraction, *keys: str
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


def _classify_supplier_eligibility(
    extraction: SupplierQuoteExtraction,
    business_profile: BusinessProfile,
) -> tuple[EligibilityStatus, str, str]:
    """Classify whether the supplier side qualifies for MSMED Sec 15 / Sec 37(2)(g).

    Strictly separates buyer vs. supplier roles so a buyer's `business_profile`
    cannot mistakenly qualify or disqualify an unrelated supplier.
    Returns `(status, reason_en, reason_kn)` with plain-language localized text.
    """
    if extraction.user_role == CounterpartyRole.UNKNOWN:
        return (
            "needs_review",
            "counterparty role (buyer vs. supplier) is unclear from the document",
            "ದಾಖಲೆಯಿಂದ ಖರೀದಿದಾರರು ಮತ್ತು ಪೂರೈಕೆದಾರರಲ್ಲಿ ನಿಮ್ಮ ಪಾತ್ರ ಸ್ಪಷ್ಟವಾಗಿಲ್ಲ",
        )

    if extraction.supplier_activity_type == EnterpriseActivity.PURE_TRADER:
        return (
            "non_qualifying",
            "supplier is classified as a pure wholesale/retail trader",
            "ಪೂರೈಕೆದಾರರು ಕೇವಲ ಸಗಟು/ಚಿಲ್ಲರೆ ವ್ಯಾಪಾರಿಯಾಗಿದ್ದಾರೆ",
        )

    if extraction.user_role == CounterpartyRole.SUPPLIER:
        prof_en = profile_label(business_profile.value, lang="en")
        prof_kn = profile_label(business_profile.value, lang="kn")
        # User states they are the supplier; exclude medium & unregistered profiles.
        if business_profile in (
            BusinessProfile.UDYAM_MEDIUM,
            BusinessProfile.TRADER_UNREGISTERED,
        ):
            return (
                "non_qualifying",
                f"supplier profile ({prof_en}) is not a qualifying Micro or Small unit",
                f"ಪೂರೈಕೆದಾರರ ವರ್ಗ ({prof_kn}) ಅರ್ಹ ಸೂಕ್ಷ್ಮ ಅಥವಾ ಸಣ್ಣ ಉದ್ಯಮವಲ್ಲ",
            )
        if extraction.supplier_udyam_registered is False:
            return (
                "needs_review",
                "selected supplier profile conflicts with unregistered status extracted from the document",
                "ಆಯ್ಕೆಮಾಡಿದ ಪೂರೈಕೆದಾರರ ವರ್ಗವು ದಾಖಲೆಯ ನೋಂದಣಿಯಾಗದ ಸ್ಥಿತಿಗೆ ಹೊಂದಿಕೆಯಾಗುತ್ತಿಲ್ಲ",
            )
        if extraction.supplier_udyam_registered is None:
            return (
                "needs_review",
                "supplier Udyam registration is not confirmed from this document",
                "ಈ ದಾಖಲೆಯಿಂದ ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ್ ನೋಂದಣಿ ದೃಢಪಟ್ಟಿಲ್ಲ",
            )
        if extraction.supplier_enterprise_tier in (
            EnterpriseTier.MEDIUM,
            EnterpriseTier.UNREGISTERED,
        ):
            return (
                "needs_review",
                "selected supplier profile conflicts with enterprise tier extracted from the document",
                "ಆಯ್ಕೆಮಾಡಿದ ಪೂರೈಕೆದಾರರ ವರ್ಗವು ದಾಖಲೆಯಲ್ಲಿನ ಉದ್ಯಮ ಮಟ್ಟಕ್ಕೆ ಹೊಂದಿಕೆಯಾಗುತ್ತಿಲ್ಲ",
            )
        if (
            business_profile == BusinessProfile.UDYAM_MICRO
            and extraction.supplier_enterprise_tier == EnterpriseTier.SMALL
        ) or (
            business_profile == BusinessProfile.UDYAM_SMALL
            and extraction.supplier_enterprise_tier == EnterpriseTier.MICRO
        ):
            ext_tier_en = tier_label(extraction.supplier_enterprise_tier.value, lang="en")
            ext_tier_kn = tier_label(extraction.supplier_enterprise_tier.value, lang="kn")
            return (
                "needs_review",
                f"selected profile ({prof_en}) conflicts with extracted {ext_tier_en} tier",
                f"ಆಯ್ಕೆಮಾಡಿದ ವರ್ಗ ({prof_kn}) ದಾಖಲೆಯಲ್ಲಿನ {ext_tier_kn} ಮಟ್ಟಕ್ಕೆ ಹೊಂದಿಕೆಯಾಗುತ್ತಿಲ್ಲ",
            )
        if extraction.supplier_activity_type in (
            EnterpriseActivity.MANUFACTURER,
            EnterpriseActivity.SERVICE_PROVIDER,
        ):
            act_en = activity_label(extraction.supplier_activity_type.value, lang="en")
            act_kn = activity_label(extraction.supplier_activity_type.value, lang="kn")
            return (
                "qualifying",
                f"confirmed {prof_en} supplier operating as a {act_en}",
                f"ದೃಢಪಟ್ಟ {prof_kn} {act_kn} ಪೂರೈಕೆದಾರರು",
            )
        return (
            "needs_review",
            "supplier manufacturing/service classification is missing or unconfirmed "
            "(pure traders do not qualify)",
            "ಪೂರೈಕೆದಾರರ ಉತ್ಪಾದನೆ/ಸೇವಾ ವರ್ಗ ದೃಢಪಟ್ಟಿಲ್ಲ (ಕೇವಲ ವ್ಯಾಪಾರಿಗಳು ಅರ್ಹರಲ್ಲ)",
        )

    # Normal case: user_role == BUYER. Use ONLY supplier metadata — never user's business_profile.
    if (
        extraction.supplier_udyam_registered is True
        and extraction.supplier_enterprise_tier == EnterpriseTier.UNREGISTERED
    ):
        return (
            "needs_review",
            "document shows conflicting Udyam registration (registered but listed as unregistered)",
            "ದಾಖಲೆಯಲ್ಲಿ ಪರಸ್ಪರ ವಿರುದ್ಧವಾದ ಉದ್ಯಮ್ ನೋಂದಣಿ ಮಾಹಿತಿ ಇದೆ (ನೋಂದಾಯಿತ ಆದರೆ ನೋಂದಣಿಯಾಗದ ವರ್ಗ)",
        )
    if (
        extraction.supplier_udyam_registered is False
        and extraction.supplier_enterprise_tier in (EnterpriseTier.MICRO, EnterpriseTier.SMALL)
    ):
        ext_tier_en = tier_label(extraction.supplier_enterprise_tier.value, lang="en")
        ext_tier_kn = tier_label(extraction.supplier_enterprise_tier.value, lang="kn")
        return (
            "needs_review",
            f"document shows conflicting Udyam registration (not registered but listed as {ext_tier_en})",
            f"ದಾಖಲೆಯಲ್ಲಿ ಪರಸ್ಪರ ವಿರುದ್ಧವಾದ ಉದ್ಯಮ್ ನೋಂದಣಿ ಮಾಹಿತಿ ಇದೆ (ನೋಂದಣಿಯಾಗಿಲ್ಲ ಆದರೆ {ext_tier_kn} ಎಂದು ಉಲ್ಲೇಖಿಸಲಾಗಿದೆ)",
        )
    if extraction.supplier_udyam_registered is False:
        return (
            "non_qualifying",
            "supplier is confirmed as not Udyam-registered",
            "ಪೂರೈಕೆದಾರರು ಉದ್ಯಮ್ ನೋಂದಣಿ ಹೊಂದಿಲ್ಲ ಎಂದು ದೃಢಪಟ್ಟಿದೆ",
        )
    if extraction.supplier_enterprise_tier in (
        EnterpriseTier.MEDIUM,
        EnterpriseTier.UNREGISTERED,
    ):
        ext_tier_en = tier_label(extraction.supplier_enterprise_tier.value, lang="en")
        ext_tier_kn = tier_label(extraction.supplier_enterprise_tier.value, lang="kn")
        return (
            "non_qualifying",
            f"supplier tier ({ext_tier_en}) does not qualify as a Micro or Small enterprise",
            f"ಪೂರೈಕೆದಾರರ ಮಟ್ಟ ({ext_tier_kn}) ಸೂಕ್ಷ್ಮ ಅಥವಾ ಸಣ್ಣ ಉದ್ಯಮವಾಗಿ ಅರ್ಹವಲ್ಲ",
        )

    missing_en: list[str] = []
    missing_kn: list[str] = []
    if extraction.supplier_udyam_registered is None:
        missing_en.append("supplier Udyam registration")
        missing_kn.append("ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ್ ನೋಂದಣಿ")
    if extraction.supplier_enterprise_tier == EnterpriseTier.UNKNOWN:
        missing_en.append("supplier enterprise tier (Micro/Small vs. Medium)")
        missing_kn.append("ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ ಮಟ್ಟ (ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ಅಥವಾ ಮಧ್ಯಮ)")
    if extraction.supplier_activity_type == EnterpriseActivity.UNKNOWN:
        missing_en.append("supplier activity (manufacturer/service vs. pure trader)")
        missing_kn.append("ಪೂರೈಕೆದಾರರ ಚಟುವಟಿಕೆ (ಉತ್ಪಾದಕ/ಸೇವೆ ಅಥವಾ ಕೇವಲ ವ್ಯಾಪಾರಿ)")

    if missing_en:
        return (
            "needs_review",
            "cannot verify " + ", ".join(missing_en) + " from this document alone",
            "ಈ ದಾಖಲೆಯಿಂದ ಮಾತ್ರ " + ", ".join(missing_kn) + " ದೃಢಪಡಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ",
        )

    ext_tier_en = tier_label(extraction.supplier_enterprise_tier.value, lang="en")
    ext_tier_kn = tier_label(extraction.supplier_enterprise_tier.value, lang="kn")
    act_en = activity_label(extraction.supplier_activity_type.value, lang="en")
    act_kn = activity_label(extraction.supplier_activity_type.value, lang="kn")
    return (
        "qualifying",
        f"confirmed Udyam-registered {ext_tier_en} {act_en} supplier",
        f"ದೃಢಪಟ್ಟ ಉದ್ಯಮ್ ನೋಂದಾಯಿತ {ext_tier_kn} {act_kn} ಪೂರೈಕೆದಾರರು",
    )


def _format_pct(value: float) -> str:
    return f"{int(value)}" if value.is_integer() else f"{value:.1f}"


def evaluate_supplier_quote(
    extraction: SupplierQuoteExtraction,
    business_profile: BusinessProfile,
) -> tuple[list[Finding], CostBreakdown]:
    """Evaluate a B2B supplier quote or PO deterministically."""
    quote_cashflow = calculate_quote_cashflow(extraction)
    cost_breakdown = quote_cashflow.breakdown
    field_confs = build_field_confidences(extraction)
    findings: list[Finding] = []

    eligibility, eligibility_reason, eligibility_reason_kn = _classify_supplier_eligibility(
        extraction, business_profile
    )

    # ------------------------------------------------------------------
    # 1. Payment Terms & Statutory Checks (MSMED Sec 15 + IT Act 2025 Sec 37(2)(g))
    # ------------------------------------------------------------------
    payment_days = extraction.payment_days
    has_written = extraction.has_written_agreement
    trigger_note_en = ""
    trigger_note_kn = ""
    if extraction.payment_trigger == PaymentTrigger.INVOICE_DATE:
        trigger_note_en = (
            " Note: MSMED Sec 15 counts from the date of acceptance or deemed acceptance "
            "of goods/services, not automatically from the invoice date."
        )
        trigger_note_kn = (
            " ಗಮನಿಸಿ: MSMED ಸೆಕ್ಷನ್ 15 ಅವಧಿಯನ್ನು ಸರಕು/ಸೇವೆ ಸ್ವೀಕರಿಸಿದ ದಿನಾಂಕದಿಂದ ಲೆಕ್ಕಿಸಲಾಗುತ್ತದೆ, "
            "ಬಿಲ್ ದಿನಾಂಕದಿಂದ ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಅಲ್ಲ."
        )

    page, quote, bbox, hw = _span_fields(extraction, "payment_terms", "payment")

    if payment_days is None:
        # Payment timeline is omitted; never attach an unrelated clause anchor.
        if eligibility == "non_qualifying":
            findings.append(
                Finding(
                    id="quote-missing-payment-timeline",
                    category=FindingCategory.MISSING_CLAUSE,
                    is_omission=True,
                    title_en="No Written Payment Timeline",
                    title_kn="ಪಾವತಿ ಅವಧಿ ಲಿಖಿತವಾಗಿಲ್ಲ",
                    summary_en=(
                        "Quote does not specify payment days; set a clear written deadline "
                        "to prevent billing disputes."
                    ),
                    summary_kn=(
                        "ಪಾವತಿ ದಿನಗಳ ಉಲ್ಲೇಖವಿಲ್ಲ; ಗೊಂದಲ ತಪ್ಪಿಸಲು ಲಿಖಿತ ಗಡುವು ಸೇರಿಸಿ."
                    ),
                    explanation_en=(
                        f"Without a written payment clause, commercial disputes are harder to "
                        f"settle. Based on {eligibility_reason}, MSMED Sec 15 does not apply "
                        "here, so agree on a clear written payment deadline (e.g., 30–45 days "
                        "from delivery/acceptance)."
                    ),
                    explanation_kn=(
                        f"ಲಿಖಿತ ಪಾವತಿ ಅವಧಿ ಇಲ್ಲದಿದ್ದರೆ ಮುಂದೆ ಗೊಂದಲವಾಗಬಹುದು ({eligibility_reason_kn}). "
                        "MSMED ಸೆಕ್ಷನ್ 15 ಇಲ್ಲಿ ಅನ್ವಯಿಸುವುದಿಲ್ಲ; ಆದರೂ ಸ್ಪಷ್ಟ 30–45 ದಿನಗಳ ಪಾವತಿ "
                        "ಗಡುವನ್ನು ಲಿಖಿತವಾಗಿ ಸೇರಿಸಿ."
                    ),
                    page_number=None,
                    verbatim_quote=None,
                    bbox=None,
                    statutory_ref=None,
                    counter_offer_en=(
                        "Sir, before confirming this order, could we clearly write the payment "
                        "timeline (within 30–45 days of delivery/acceptance) on the quote?"
                    ),
                    counter_offer_kn=(
                        "ಸರ್, ಆರ್ಡರ್ ದೃಢಪಡಿಸುವ ಮೊದಲು ಪಾವತಿ ಅವಧಿಯನ್ನು (ಸ್ವೀಕಾರದ ನಂತರ 30–45 ದಿನಗಳೊಳಗೆ) "
                        "ಸ್ಪಷ್ಟವಾಗಿ ಬರೆಯಬಹುದೇ?"
                    ),
                    is_handwritten_override=False,
                    needs_human_review=False,
                )
            )
        else:
            findings.append(
                Finding(
                    id="quote-missing-payment-timeline",
                    category=FindingCategory.MISSING_CLAUSE,
                    is_omission=True,
                    title_en="No Written Payment Timeline",
                    title_kn="ಪಾವತಿ ಅವಧಿ ಲಿಖಿತವಾಗಿಲ್ಲ",
                    summary_en=(
                        "Quote does not specify payment days; default 15-day statutory rule "
                        "may apply if supplier qualifies."
                    ),
                    summary_kn=(
                        "ಪಾವತಿ ದಿನಗಳ ಉಲ್ಲೇಖವಿಲ್ಲ; ಪೂರೈಕೆದಾರರು ಅರ್ಹರಾದರೆ 15 ದಿನಗಳ ನಿಯಮ ಅನ್ವಯಿಸಬಹುದು."
                    ),
                    explanation_en=(
                        "Without a written payment clause, commercial disputes are harder to settle. "
                        "Where a supplier is a qualifying Udyam Micro/Small manufacturer or service "
                        "provider, MSMED Act 2006 Sec 15 sets a 15-day default payment period from "
                        "acceptance/deemed acceptance when no written agreement exists. "
                        "Commercial risk flag only — confirm eligibility with a CA."
                    ),
                    explanation_kn=(
                        "ಲಿಖಿತ ಪಾವತಿ ಅವಧಿ ಇಲ್ಲದಿದ್ದರೆ ಮುಂದೆ ಗೊಂದಲವಾಗಬಹುದು. ಪೂರೈಕೆದಾರರು ಅರ್ಹ ಉದ್ಯಮ್ "
                        "ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ಉತ್ಪಾದಕ ಅಥವಾ ಸೇವಾ ಪೂರೈಕೆದಾರರಾಗಿದ್ದರೆ MSMED ಸೆಕ್ಷನ್ 15 ರಂತೆ "
                        "15 ದಿನಗಳ ಡಿಫಾಲ್ಟ್ ಅವಧಿ ಅನ್ವಯಿಸಬಹುದು. ಇದನ್ನು ಸಿಎ ಜೊತೆ ಪರಿಶೀಲಿಸಿ."
                    ),
                    page_number=None,
                    verbatim_quote=None,
                    bbox=None,
                    statutory_ref="MSMED Act, 2006 Sec 15 (15-day unwritten default — verify eligibility)",
                    counter_offer_en=(
                        "Sir, before confirming this order, could we clearly write the payment "
                        "timeline (within 30–45 days of delivery/acceptance) on the quote?"
                    ),
                    counter_offer_kn=(
                        "ಸರ್, ಆರ್ಡರ್ ದೃಢಪಡಿಸುವ ಮೊದಲು ಪಾವತಿ ಅವಧಿಯನ್ನು (ಸ್ವೀಕಾರದ ನಂತರ 30–45 ದಿನಗಳೊಳಗೆ) "
                        "ಸ್ಪಷ್ಟವಾಗಿ ಬರೆಯಬಹುದೇ?"
                    ),
                    is_handwritten_override=False,
                    needs_human_review=(eligibility == "needs_review"),
                )
            )
    elif payment_days > MSMED_MAX_WRITTEN_DAYS:
        # > 45 days (e.g., Net 60, Net 90)
        written_caveat_en = (
            " (and no written agreement is confirmed)" if has_written is not True else ""
        )
        if eligibility == "qualifying":
            findings.append(
                Finding(
                    id="quote-payment-over-45-days",
                    category=FindingCategory.WALK_AWAY_TRAP,
                    is_omission=False,
                    title_en=f"Payment Trap: Net {payment_days} (>45 Days)",
                    title_kn=f"ಪಾವತಿ ಅಪಾಯ: ನೆಟ್ {payment_days} (>45 ದಿನಗಳು)",
                    summary_en=(
                        f"Net {payment_days} exceeds the 45-day MSMED Sec 15 cap for "
                        "qualifying Micro/Small suppliers."
                    ),
                    summary_kn=(
                        f"ನೆಟ್ {payment_days} ದಿನಗಳು ಅರ್ಹ ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ಪೂರೈಕೆದಾರರ 45 ದಿನಗಳ "
                        "MSMED ಮಿತಿಯನ್ನು ಮೀರಿದೆ."
                    ),
                    explanation_en=(
                        f"Net {payment_days} terms{written_caveat_en} go past the 45-day maximum "
                        "written payment period under MSMED Act, 2006 Sec 15 (applicable here based "
                        f"on {eligibility_reason}). Risk flags to review: potential compound-interest "
                        "exposure under Sec 16/23 (3x RBI bank rate, non-deductible) and buyer-side "
                        "income-tax deduction deferral under Income-tax Act, 2025 Sec 37(2)(g) "
                        "(no grace period between year-end and ITR filing due date)."
                        f"{trigger_note_en} Commercial risk flag only — not legal or tax advice."
                    ),
                    explanation_kn=(
                        f"ನೆಟ್ {payment_days} ದಿನಗಳ ಅವಧಿ MSMED ಕಾಯ್ದೆ 2006 ಸೆಕ್ಷನ್ 15 ರ ಗರಿಷ್ಠ 45 ದಿನಗಳ "
                        f"ಮಿತಿಯನ್ನು ಮೀರಿದೆ ({eligibility_reason_kn}). ಗಮನಿಸಬೇಕಾದ ಅಪಾಯಗಳು: ಸೆಕ್ಷನ್ 16/23 "
                        "ಅಡಿಯಲ್ಲಿ ಬಡ್ಡಿ ಅಪಾಯ (RBI ದರದ 3 ಪಟ್ಟು, ಕಡಿತಕ್ಕೆ ಅರ್ಹವಲ್ಲ) ಮತ್ತು ಆದಾಯ ತೆರಿಗೆ "
                        "ಕಾಯ್ದೆ 2025 ಸೆಕ್ಷನ್ 37(2)(g) ಅಡಿಯಲ್ಲಿ ಖರೀದಿದಾರರ ವೆಚ್ಚ ಕಡಿತ ಮುಂದೂಡಿಕೆ."
                        f"{trigger_note_kn} ಇದು ವಾಣಿಜ್ಯ ಎಚ್ಚರಿಕೆ ಮಾತ್ರ — ಕಾನೂನು/ತೆರಿಗೆ ಸಲಹೆಯಲ್ಲ."
                    ),
                    page_number=page,
                    verbatim_quote=quote,
                    bbox=bbox,
                    statutory_ref=(
                        "MSMED Act, 2006 Sec 15 (45-day written cap); "
                        "Sec 16/23 risk flag; Income-tax Act, 2025 Sec 37(2)(g)"
                    ),
                    counter_offer_en=(
                        "Sir, we want to keep our accounts compliant and smooth. Can we revise "
                        f"the payment term from Net {payment_days} to a written 45-day or 30-day "
                        "schedule from goods acceptance?"
                    ),
                    counter_offer_kn=(
                        f"ಸರ್, ನಮ್ಮ ಲೆಕ್ಕಪತ್ರಗಳು ನಿಯಮಬದ್ಧವಾಗಿರಲು ಪಾವತಿ ಅವಧಿಯನ್ನು ನೆಟ್ {payment_days} ಬದಲು "
                        "ಸರಕು ಸ್ವೀಕರಿಸಿದ 30 ಅಥವಾ 45 ದಿನಗಳಿಗೆ ಲಿಖಿತವಾಗಿ ನಿಗದಿಪಡಿಸಬಹುದೇ?"
                    ),
                    is_handwritten_override=hw,
                    needs_human_review=False,
                )
            )
        elif eligibility == "non_qualifying":
            findings.append(
                Finding(
                    id="quote-payment-long-commercial",
                    category=FindingCategory.NEGOTIATE,
                    is_omission=False,
                    title_en=f"Long Credit Window: Net {payment_days}",
                    title_kn=f"ದೀರ್ಘ ಪಾವತಿ ಅವಧಿ: ನೆಟ್ {payment_days}",
                    summary_en=(
                        f"Net {payment_days} is long for cash flow; statutory MSMED deferral "
                        "does not apply to confirmed non-qualifying supplier profile."
                    ),
                    summary_kn=(
                        f"ನೆಟ್ {payment_days} ದಿನಗಳು ನಗದು ಹರಿವಿಗೆ ದೀರ್ಘವಾಗಿದೆ; "
                        "ಈ ಪೂರೈಕೆದಾರರಿಗೆ MSMED ಸೆಕ್ಷನ್ 15 ನಿಯಮ ಅನ್ವಯಿಸುವುದಿಲ್ಲ."
                    ),
                    explanation_en=(
                        f"Based on {eligibility_reason}, MSMED Act 2006 Sec 15 and Income-tax Act "
                        "2025 Sec 37(2)(g) delayed-payment provisions do not apply to this supplier. "
                        f"However, Net {payment_days} still carries commercial working-capital and "
                        "dispute risk — consider negotiating shorter 30–45 day terms."
                    ),
                    explanation_kn=(
                        f"ದೃಢಪಟ್ಟ ಮಾಹಿತಿಯ ಪ್ರಕಾರ ({eligibility_reason_kn}) ಈ ಪೂರೈಕೆದಾರರಿಗೆ MSMED "
                        f"ಸೆಕ್ಷನ್ 15 ಮತ್ತು ಸೆಕ್ಷನ್ 37(2)(g) ಅನ್ವಯಿಸುವುದಿಲ್ಲ. ಆದರೂ ನೆಟ್ {payment_days} "
                        "ದಿನಗಳು ವ್ಯಾಪಾರದ ನಗದು ಹರಿವಿಗೆ ದೀರ್ಘವಾಗಿದೆ; 30–45 ದಿನಗಳಿಗೆ ಮಾತುಕತೆ ಮಾಡಿ."
                    ),
                    page_number=page,
                    verbatim_quote=quote,
                    bbox=bbox,
                    statutory_ref=None,
                    counter_offer_en=(
                        f"Sir, to keep reconciliation simple for both sides, can we set the "
                        f"written payment term to 30 or 45 days instead of Net {payment_days}?"
                    ),
                    counter_offer_kn=(
                        f"ಸರ್, ಇಬ್ಬರಿಗೂ ಲೆಕ್ಕಪತ್ರ ಸುಲಭವಾಗಲು ಪಾವತಿ ಅವಧಿಯನ್ನು ನೆಟ್ {payment_days} ಬದಲು "
                        "30 ಅಥವಾ 45 ದಿನಗಳಿಗೆ ನಿಗದಿಪಡಿಸಬಹುದೇ?"
                    ),
                    is_handwritten_override=hw,
                    needs_human_review=False,
                )
            )
        else:
            # needs_review — NEVER state a definitive tax/legal conclusion.
            findings.append(
                Finding(
                    id="quote-payment-over-45-review",
                    category=FindingCategory.WALK_AWAY_TRAP,
                    is_omission=False,
                    title_en=f"Net {payment_days} Terms — CA Review Needed",
                    title_kn=f"ನೆಟ್ {payment_days} ಅವಧಿ — ಸಿಎ ಪರಿಶೀಲನೆ ಅಗತ್ಯ",
                    summary_en=(
                        f"Net {payment_days} exceeds 45 days; verify supplier Udyam status "
                        "before confirming MSMED or tax impact."
                    ),
                    summary_kn=(
                        f"ನೆಟ್ {payment_days} ದಿನಗಳು 45 ದಿನ ಮೀರಿದೆ; MSMED/ತೆರಿಗೆ ಪರಿಣಾಮ "
                        "ದೃಢಪಡಿಸಲು ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ್ ಸ್ಥಿತಿ ಪರಿಶೀಲಿಸಿ."
                    ),
                    explanation_en=(
                        f"Net {payment_days} terms{written_caveat_en} exceed the 45-day cap under "
                        "MSMED Act, 2006 Sec 15, which applies only to qualifying registered Micro "
                        "or Small manufacturers/service providers (not Medium enterprises, "
                        f"unregistered units, or pure traders). Because {eligibility_reason}, "
                        "this is NOT a definitive tax or legal conclusion — please verify the "
                        "supplier's Udyam certificate and activity classification with a human/CA "
                        "regarding any Sec 16/23 interest risk or Income-tax Act, 2025 Sec 37(2)(g) "
                        f"deduction deferral.{trigger_note_en}"
                    ),
                    explanation_kn=(
                        f"ನೆಟ್ {payment_days} ದಿನಗಳು MSMED ಸೆಕ್ಷನ್ 15 ರ 45 ದಿನಗಳ ಮಿತಿಯನ್ನು ಮೀರಿದೆ. "
                        "ಆದರೆ ಇದು ಅರ್ಹ ನೋಂದಾಯಿತ ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ಉತ್ಪಾದಕರು ಮತ್ತು ಸೇವಾ ಪೂರೈಕೆದಾರರಿಗೆ "
                        f"ಮಾತ್ರ ಅನ್ವಯಿಸುತ್ತದೆ. ({eligibility_reason_kn}) ಆದ್ದರಿಂದ ಇದು ಅಂತಿಮ ಕಾನೂನು/ತೆರಿಗೆ "
                        "ತೀರ್ಮಾನವಲ್ಲ — ದಯವಿಟ್ಟು ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ್ ಪ್ರಮಾಣಪತ್ರವನ್ನು ಸಿಎ ಜೊತೆ ಪರಿಶೀಲಿಸಿ."
                        f"{trigger_note_kn}"
                    ),
                    page_number=page,
                    verbatim_quote=quote,
                    bbox=bbox,
                    statutory_ref=(
                        "MSMED Act, 2006 Sec 15 (pending verification); "
                        "Income-tax Act, 2025 Sec 37(2)(g) (CA review required)"
                    ),
                    counter_offer_en=(
                        "Sir, please share your Udyam registration category along with this quote, "
                        f"and can we keep written payment terms within 45 days instead of Net "
                        f"{payment_days}?"
                    ),
                    counter_offer_kn=(
                        "ಸರ್, ದಯವಿಟ್ಟು ನಿಮ್ಮ ಉದ್ಯಮ್ ನೋಂದಣಿ ವರ್ಗವನ್ನು ಹಂಚಿಕೊಳ್ಳಿ ಮತ್ತು ಪಾವತಿ ಅವಧಿಯನ್ನು "
                        f"ನೆಟ್ {payment_days} ಬದಲು 45 ದಿನಗಳೊಳಗೆ ಲಿಖಿತವಾಗಿ ನಿಗದಿಪಡಿಸಬಹುದೇ?"
                    ),
                    is_handwritten_override=hw,
                    needs_human_review=True,
                )
            )
    elif payment_days > MSMED_NO_WRITTEN_DAYS and has_written is False:
        # 16..45 days WITHOUT written agreement -> hits 15-day Sec 15 default if qualifying.
        if eligibility == "qualifying":
            findings.append(
                Finding(
                    id="quote-payment-unwritten-over-15-days",
                    category=FindingCategory.WALK_AWAY_TRAP,
                    is_omission=False,
                    title_en=f"{payment_days}-Day Terms Without Written Agreement",
                    title_kn=f"ಲಿಖಿತ ಒಪ್ಪಂದವಿಲ್ಲದೆ {payment_days} ದಿನಗಳ ಪಾವತಿ",
                    summary_en=(
                        "No written agreement triggers the 15-day MSMED Sec 15 default "
                        "for qualifying Micro/Small suppliers."
                    ),
                    summary_kn=(
                        "ಲಿಖಿತ ಒಪ್ಪಂದವಿಲ್ಲದಿದ್ದರೆ ಅರ್ಹ ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ಪೂರೈಕೆದಾರರಿಗೆ 15 ದಿನಗಳ "
                        "MSMED ಮಿತಿ ಅನ್ವಯಿಸುತ್ತದೆ."
                    ),
                    explanation_en=(
                        f"The stated {payment_days}-day payment window is within the 45-day cap "
                        "only when mutually agreed in writing. Without a written agreement, "
                        "MSMED Act, 2006 Sec 15 defaults to 15 days from acceptance or deemed "
                        f"acceptance (based on {eligibility_reason}). Put agreed terms in writing "
                        "to reduce Sec 16/23 interest risk and Income-tax Act, 2025 Sec 37(2)(g) "
                        f"deduction deferral risk.{trigger_note_en} Commercial risk flag only — "
                        "not legal or tax advice."
                    ),
                    explanation_kn=(
                        f"{payment_days} ದಿನಗಳ ಪಾವತಿ ಅವಧಿ ಲಿಖಿತ ಒಪ್ಪಂದವಿದ್ದರೆ ಮಾತ್ರ 45 ದಿನಗಳ ಮಿತಿಯಲ್ಲಿದೆ. "
                        f"ಲಿಖಿತ ಒಪ್ಪಂದವಿಲ್ಲದಿದ್ದರೆ MSMED ಸೆಕ್ಷನ್ 15 ರಂತೆ 15 ದಿನಗಳ ಡಿಫಾಲ್ಟ್ ಅವಧಿ "
                        f"ಅನ್ವಯಿಸುತ್ತದೆ ({eligibility_reason_kn}). ಇದನ್ನು ಲಿಖಿತವಾಗಿ ದೃಢಪಡಿಸಿ."
                        f"{trigger_note_kn}"
                    ),
                    page_number=page,
                    verbatim_quote=quote,
                    bbox=bbox,
                    statutory_ref=(
                        "MSMED Act, 2006 Sec 15 (15-day unwritten default); "
                        "Sec 16/23 risk flag; Income-tax Act, 2025 Sec 37(2)(g)"
                    ),
                    counter_offer_en=(
                        f"Sir, can we sign a short written PO clearly confirming the {payment_days}-day "
                        "payment timeline from acceptance so both sides stay aligned?"
                    ),
                    counter_offer_kn=(
                        f"ಸರ್, ಇಬ್ಬರಿಗೂ ಸ್ಪಷ್ಟತೆ ಇರಲು ಸರಕು ಸ್ವೀಕಾರದಿಂದ {payment_days} ದಿನಗಳ ಪಾವತಿ "
                        "ಅವಧಿಯನ್ನು ಚಿಕ್ಕ ಲಿಖಿತ PO ನಲ್ಲಿ ದೃಢಪಡಿಸಬಹುದೇ?"
                    ),
                    is_handwritten_override=hw,
                    needs_human_review=False,
                )
            )
        elif eligibility == "needs_review":
            findings.append(
                Finding(
                    id="quote-payment-unwritten-review",
                    category=FindingCategory.NEGOTIATE,
                    is_omission=False,
                    title_en=f"Confirm Written Agreement ({payment_days} Days)",
                    title_kn=f"ಲಿಖಿತ ಒಪ್ಪಂದ ದೃಢಪಡಿಸಿ ({payment_days} ದಿನಗಳು)",
                    summary_en=(
                        "Without written terms, a 15-day default may apply if the supplier "
                        "is a qualifying Micro/Small unit."
                    ),
                    summary_kn=(
                        "ಲಿಖಿತ ಒಪ್ಪಂದವಿಲ್ಲದಿದ್ದರೆ ಮತ್ತು ಪೂರೈಕೆದಾರರು ಅರ್ಹರಾಗಿದ್ದರೆ 15 ದಿನಗಳ ನಿಯಮ "
                        "ಅನ್ವಯಿಸಬಹುದು."
                    ),
                    explanation_en=(
                        f"Under MSMED Act, 2006 Sec 15, the 15-day default applies without a "
                        "written agreement (vs. up to 45 days when mutually agreed in writing). "
                        f"Because {eligibility_reason}, please verify supplier status with a "
                        f"human/CA rather than assuming tax applicability.{trigger_note_en}"
                    ),
                    explanation_kn=(
                        "MSMED ಸೆಕ್ಷನ್ 15 ರಂತೆ ಲಿಖಿತ ಒಪ್ಪಂದವಿಲ್ಲದಿದ್ದರೆ 15 ದಿನಗಳ ಡಿಫಾಲ್ಟ್ ಅವಧಿ "
                        f"ಅನ್ವಯಿಸಬಹುದು. ({eligibility_reason_kn}) ಆದ್ದರಿಂದ ಸಿಎ ಜೊತೆ ಪರಿಶೀಲಿಸಿ "
                        f"ಮತ್ತು ಪಾವತಿ ಅವಧಿಯನ್ನು ಲಿಖಿತವಾಗಿ ದೃಢಪಡಿಸಿ.{trigger_note_kn}"
                    ),
                    page_number=page,
                    verbatim_quote=quote,
                    bbox=bbox,
                    statutory_ref="MSMED Act, 2006 Sec 15 (pending verification — CA review required)",
                    counter_offer_en=(
                        f"Sir, could we put the {payment_days}-day payment term in writing on the "
                        "signed quote/PO and share your Udyam classification for our records?"
                    ),
                    counter_offer_kn=(
                        f"ಸರ್, {payment_days} ದಿನಗಳ ಪಾವತಿ ಅವಧಿಯನ್ನು ಲಿಖಿತವಾಗಿ PO ನಲ್ಲಿ ನಮೂದಿಸಿ "
                        "ನಿಮ್ಮ ಉದ್ಯಮ್ ವರ್ಗದ ವಿವರ ನೀಡಬಹುದೇ?"
                    ),
                    is_handwritten_override=hw,
                    needs_human_review=True,
                )
            )
    elif payment_days > MSMED_NO_WRITTEN_DAYS and has_written is None and eligibility != "non_qualifying":
        findings.append(
            Finding(
                id="quote-payment-written-status-unclear",
                category=FindingCategory.NEGOTIATE,
                is_omission=False,
                title_en=f"Record Written Payment Terms ({payment_days} Days)",
                title_kn=f"ಪಾವತಿ ಅವಧಿಯನ್ನು ಲಿಖಿತವಾಗಿ ದಾಖಲಿಸಿ ({payment_days} ದಿನಗಳು)",
                summary_en=(
                    f"{payment_days}-day terms require a written agreement to stay under the "
                    "45-day MSMED cap instead of the 15-day default."
                ),
                summary_kn=(
                    "15 ದಿನಗಳ ಡಿಫಾಲ್ಟ್ ಬದಲು 45 ದಿನಗಳ ಮಿತಿ ಪಡೆಯಲು ಪಾವತಿ ಅವಧಿಯನ್ನು ಲಿಖಿತವಾಗಿ "
                    "ಒಪ್ಪಿಕೊಳ್ಳಬೇಕು."
                ),
                explanation_en=(
                    f"It is unclear whether a mutually agreed written contract backs the "
                    f"{payment_days}-day timeline. Under MSMED Act, 2006 Sec 15, unwritten terms "
                    "default to 15 days from acceptance for qualifying Micro/Small suppliers, "
                    "while written terms allow up to 45 days. Confirm written terms and supplier "
                    f"eligibility with a human/CA.{trigger_note_en}"
                ),
                explanation_kn=(
                    f"{payment_days} ದಿನಗಳ ಅವಧಿಗೆ ಲಿಖಿತ ಒಪ್ಪಂದ ಇದೆಯೇ ಎಂಬುದು ಸ್ಪಷ್ಟವಿಲ್ಲ. "
                    "MSMED ಸೆಕ್ಷನ್ 15 ರಂತೆ ಲಿಖಿತ ಒಪ್ಪಂದವಿದ್ದರೆ ಮಾತ್ರ 45 ದಿನಗಳ ಮಿತಿ ಸಿಗುತ್ತದೆ. "
                    f"ದಯವಿಟ್ಟು ಲಿಖಿತವಾಗಿ ದೃಢಪಡಿಸಿ ಮತ್ತು ಸಿಎ ಜೊತೆ ಪರಿಶೀಲಿಸಿ.{trigger_note_kn}"
                ),
                page_number=page,
                verbatim_quote=quote,
                bbox=bbox,
                statutory_ref="MSMED Act, 2006 Sec 15 (CA review required)",
                counter_offer_en=(
                    f"Sir, can we confirm in writing on the PO that payment is due within "
                    f"{payment_days} days of acceptance?"
                ),
                counter_offer_kn=(
                    f"ಸರ್, ಸರಕು ಸ್ವೀಕರಿಸಿದ {payment_days} ದಿನಗಳಲ್ಲಿ ಪಾವತಿ ಎಂದು PO ನಲ್ಲಿ ಲಿಖಿತವಾಗಿ "
                    "ದೃಢಪಡಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=hw,
                needs_human_review=True,
            )
        )

    # ------------------------------------------------------------------
    # 2. Pricing & Omission Checks
    # ------------------------------------------------------------------
    if extraction.gst_treatment == GstTreatment.UNSPECIFIED:
        # Never fall back to price/total clause when GST is omitted from the quote.
        g_page, g_quote, g_bbox, g_hw = _span_fields(extraction, "gst")
        findings.append(
            Finding(
                id="quote-unspecified-gst",
                category=FindingCategory.MISSING_CLAUSE,
                is_omission=True,
                title_en="GST Inclusivity Not Specified",
                title_kn="GST ಒಳಗೊಂಡಿದೆಯೇ ಎಂಬುದು ತಿಳಿಸಿಲ್ಲ",
                summary_en="Quote does not clarify whether GST is included or extra.",
                summary_kn="ಕೊಟೇಶನ್‌ನಲ್ಲಿ GST ಸೇರಿದೆಯೇ ಅಥವಾ ಹೆಚ್ಚುವರಿಯೇ ಎಂದು ಸ್ಪಷ್ಟವಿಲ್ಲ.",
                explanation_en=(
                    "Kavach did not add GST to the quote total because the document is silent "
                    "on GST inclusivity. An unexpected 12%–18% GST invoice later can wipe out "
                    "your expected margin."
                ),
                explanation_kn=(
                    "GST ಬಗ್ಗೆ ಸ್ಪಷ್ಟತೆ ಇಲ್ಲದ ಕಾರಣ ಕವಚ್ ಒಟ್ಟು ಮೊತ್ತಕ್ಕೆ GST ಸೇರಿಸಿಲ್ಲ. "
                    "ನಂತರ 12%–18% GST ಹೆಚ್ಚುವರಿಯಾಗಿ ಬಂದರೆ ನಿಮ್ಮ ಲಾಭ ಕಡಿಮೆಯಾಗಬಹುದು."
                ),
                page_number=g_page,
                verbatim_quote=g_quote,
                bbox=g_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, please confirm whether these quoted rates include GST and freight, "
                    "or share the GST percentage to be added separately."
                ),
                counter_offer_kn=(
                    "ಸರ್, ಈ ದರಗಳಲ್ಲಿ GST ಮತ್ತು ಸಾಗಾಟ ಶುಲ್ಕ ಸೇರಿದೆಯೇ ಅಥವಾ ಪ್ರತ್ಯೇಕವಾಗಿ ಎಷ್ಟು GST "
                    "ಸೇರುತ್ತದೆ ಎಂದು ತಿಳಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=g_hw,
                needs_human_review=True,
            )
        )

    if extraction.gst_treatment == GstTreatment.EXCLUSIVE and extraction.gst_rate is None:
        # Preserve genuine GST clause evidence only; never fall back to price/total.
        g_page, g_quote, g_bbox, g_hw = _span_fields(extraction, "gst")
        findings.append(
            Finding(
                id="quote-exclusive-gst-rate-missing",
                category=FindingCategory.MISSING_CLAUSE,
                is_omission=True,
                title_en="GST Extra — Rate Not Stated",
                title_kn="GST ಪ್ರತ್ಯೇಕ — ದರ ತಿಳಿಸಿಲ್ಲ",
                summary_en="Quote states GST is extra but omits the exact GST % slab.",
                summary_kn="GST ಪ್ರತ್ಯೇಕ ಎಂದು ತಿಳಿಸಲಾಗಿದೆ, ಆದರೆ ಎಷ್ಟು % GST ಎಂದು ನಮೂದಿಸಿಲ್ಲ.",
                explanation_en=(
                    "Kavach did not assume an 18% GST rate in the confirmed quote total because "
                    "Indian B2B GST slabs vary (5%, 12%, 18%, 28%). Confirm the HSN/SAC code and "
                    "exact GST percentage in writing before placing the order."
                ),
                explanation_kn=(
                    "ಭಾರತೀಯ B2B GST ದರಗಳು (5%, 12%, 18%, 28%) ಬೇರೆ ಬೇರೆಯಾಗಿರುವುದರಿಂದ ಕವಚ್ "
                    "ಸ್ವಯಂಪ್ರೇರಿತವಾಗಿ 18% GST ಸೇರಿಸಿಲ್ಲ. ಆರ್ಡರ್ ನೀಡುವ ಮೊದಲು ನಿಖರ GST ದರವನ್ನು "
                    "ಲಿಖಿತವಾಗಿ ದೃಢಪಡಿಸಿ."
                ),
                page_number=g_page,
                verbatim_quote=g_quote,
                bbox=g_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, please share the exact GST % and HSN/SAC code for these items so "
                    "I can confirm the final landed cost before placing the PO."
                ),
                counter_offer_kn=(
                    "ಸರ್, ಅಂತಿಮ ಮೊತ್ತವನ್ನು ದೃಢಪಡಿಸಲು ದಯವಿಟ್ಟು ಈ ವಸ್ತುಗಳ ನಿಖರ GST % ಮತ್ತು "
                    "HSN/SAC ಕೋಡ್ ತಿಳಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=g_hw,
                needs_human_review=True,
            )
        )

    if extraction.damaged_return_window_days is None:
        # Never fall back to unrelated warranty terms for missing damaged-lot return policy.
        r_page, r_quote, r_bbox, r_hw = _span_fields(extraction, "returns", "damaged_lot")
        findings.append(
            Finding(
                id="quote-missing-damaged-return-window",
                category=FindingCategory.MISSING_CLAUSE,
                is_omission=True,
                title_en="No Damaged-Lot Return Window",
                title_kn="ಹಾನಿಯಾದ ಸರಕು ವಾಪಸ್ ಅವಧಿ ಇಲ್ಲ",
                summary_en="No deadline or policy to replace defective or short-supplied stock.",
                summary_kn="ಹಾನಿಯಾದ ಅಥವಾ ಕಡಿಮೆ ಬಂದ ಸರಕನ್ನು ಬದಲಾಯಿಸುವ ನಿಯಮ ಇಲ್ಲ.",
                explanation_en=(
                    "The quote does not give you a return/replacement window if goods arrive "
                    "damaged, defective, or below the agreed quality. Ask for a clear 3–7 day "
                    "inspection and replacement window after delivery."
                ),
                explanation_kn=(
                    "ಸರಕು ಹಾನಿಯಾಗಿ ಅಥವಾ ಗುಣಮಟ್ಟ ಕಡಿಮೆಯಾಗಿ ಬಂದರೆ ಬದಲಾಯಿಸಲು ಯಾವುದೇ ಗಡುವು ಇಲ್ಲ. "
                    "ತಲುಪಿದ 3–7 ದಿನಗಳೊಳಗೆ ಪರಿಶೀಲಿಸಿ ಬದಲಾಯಿಸುವ ನಿಯಮ ಸೇರಿಸಿ."
                ),
                page_number=r_page,
                verbatim_quote=r_quote,
                bbox=r_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, can we add a simple line allowing 7 days after delivery to report "
                    "and replace any damaged or defective items?"
                ),
                counter_offer_kn=(
                    "ಸರ್, ಸರಕು ತಲುಪಿದ 7 ದಿನಗಳೊಳಗೆ ಹಾನಿಯಾದ ಅಥವಾ ದೋಷಪೂರಿತ ವಸ್ತುಗಳನ್ನು ತಿಳಿಸಿ "
                    "ಬದಲಾಯಿಸುವ ನಿಯಮ ಸೇರಿಸಬಹುದೇ?"
                ),
                is_handwritten_override=r_hw,
            )
        )

    if extraction.advance_pct is not None and extraction.advance_pct > MAX_SAFE_ADVANCE_PCT:
        adv_str = _format_pct(extraction.advance_pct)
        a_page, a_quote, a_bbox, a_hw = _span_fields(extraction, "advance", "delivery")
        if extraction.is_advance_non_refundable is True and extraction.delivery_sla_days is None:
            findings.append(
                Finding(
                    id="quote-high-nonrefundable-advance-no-sla",
                    category=FindingCategory.WALK_AWAY_TRAP,
                    is_omission=False,
                    title_en=f"{adv_str}% Non-Refundable Advance (No SLA)",
                    title_kn=f"{adv_str}% ಮರುಪಾವತಿಯಾಗದ ಮುಂಗಡ (ಡೆಲಿವರಿ ದಿನಾಂಕವಿಲ್ಲ)",
                    summary_en=(
                        f"Asks for {adv_str}% non-refundable advance with no promised "
                        "delivery deadline."
                    ),
                    summary_kn=(
                        f"ಡೆಲಿವರಿ ಗಡುವಿಲ್ಲದೆ {adv_str}% ಮರುಪಾವತಿಯಾಗದ ಮುಂಗಡ ಹಣ ಕೇಳಲಾಗಿದೆ."
                    ),
                    explanation_en=(
                        f"Paying {adv_str}% upfront as non-refundable without a fixed delivery "
                        "timeline puts your cash at full risk if the supplier delays or misses "
                        "the order. Cap advance at 25%–50% and tie it to a written delivery date."
                    ),
                    explanation_kn=(
                        f"ನಿಗದಿತ ಡೆಲಿವರಿ ದಿನಾಂಕವಿಲ್ಲದೆ {adv_str}% ಮರುಪಾವತಿಯಾಗದ ಮುಂಗಡ ನೀಡಿದರೆ "
                        "ಸರಕು ವಿಳಂಬವಾದಾಗ ನಿಮ್ಮ ಹಣ ಅಪಾಯದಲ್ಲಿರುತ್ತದೆ. ಮುಂಗಡವನ್ನು 25%–50% ಕ್ಕೆ ಮಿತಿಗೊಳಿಸಿ."
                    ),
                    page_number=a_page,
                    verbatim_quote=a_quote,
                    bbox=a_bbox,
                    statutory_ref=None,
                    counter_offer_en=(
                        "Sir, I am happy to place the order. Can we start with a 30%–40% "
                        "refundable advance and note a fixed delivery date with full refund if "
                        "delayed?"
                    ),
                    counter_offer_kn=(
                        "ಸರ್, ಆರ್ಡರ್ ನೀಡಲು ನಾನು ಸಿದ್ಧನಿದ್ದೇನೆ. 30%–40% ಮರುಪಾವತಿ ಮಾಡಬಹುದಾದ ಮುಂಗಡ "
                        "ಮತ್ತು ನಿಗದಿತ ಡೆಲಿವರಿ ದಿನಾಂಕದೊಂದಿಗೆ ವಿಳಂಬವಾದರೆ ಮರುಪಾವತಿ ನಿಯಮ ಇಡಬಹುದೇ?"
                    ),
                    is_handwritten_override=a_hw,
                )
            )
        elif extraction.is_advance_non_refundable is True:
            sla = extraction.delivery_sla_days
            findings.append(
                Finding(
                    id="quote-high-nonrefundable-advance",
                    category=FindingCategory.NEGOTIATE,
                    is_omission=False,
                    title_en=f"High Non-Refundable Advance ({adv_str}%)",
                    title_kn=f"ಹೆಚ್ಚಿನ ಮರುಪಾವತಿಯಾಗದ ಮುಂಗಡ ({adv_str}%)",
                    summary_en=(
                        f"Delivery SLA is {sla} days, but {adv_str}% non-refundable advance "
                        "is still steep."
                    ),
                    summary_kn=(
                        f"{sla} ದಿನಗಳ ಡೆಲಿವರಿ ಅವಧಿ ಇದ್ದರೂ {adv_str}% ಮರುಪಾವತಿಯಾಗದ ಮುಂಗಡ ಹೆಚ್ಚಾಗಿದೆ."
                    ),
                    explanation_en=(
                        f"Although a {sla}-day delivery timeline is stated, paying {adv_str}% "
                        "non-refundable upfront limits your leverage if quality falls short. "
                        "Negotiate reducing the advance or making it refundable on missed SLA."
                    ),
                    explanation_kn=(
                        f"{sla} ದಿನಗಳ ಡೆಲಿವರಿ ಅವಧಿ ತಿಳಿಸಿದ್ದರೂ, {adv_str}% ಮರುಪಾವತಿಯಾಗದ ಮುಂಗಡ "
                        "ನೀಡುವುದು ಅಪಾಯಕಾರಿ. ಮುಂಗಡ ಕಡಿಮೆ ಮಾಡಲು ಅಥವಾ ವಿಳಂಬಕ್ಕೆ ಮರುಪಾವತಿ ಸೇರಿಸಲು ಕೇಳಿ."
                    ),
                    page_number=a_page,
                    verbatim_quote=a_quote,
                    bbox=a_bbox,
                    statutory_ref=None,
                    counter_offer_en=(
                        f"Sir, could we reduce the advance below 50% and confirm it is refundable "
                        f"if delivery slips past {sla} days?"
                    ),
                    counter_offer_kn=(
                        f"ಸರ್, ಮುಂಗಡವನ್ನು 50% ಗಿಂತ ಕಡಿಮೆ ಮಾಡಿ {sla} ದಿನ ಮೀರಿದರೆ ಮರುಪಾವತಿ "
                        "ಎಂದು ದೃಢಪಡಿಸಬಹುದೇ?"
                    ),
                    is_handwritten_override=a_hw,
                )
            )
        elif extraction.delivery_sla_days is None:
            findings.append(
                Finding(
                    id="quote-high-advance-missing-sla",
                    category=FindingCategory.MISSING_CLAUSE,
                    is_omission=True,
                    title_en=f"Missing Delivery SLA for {adv_str}% Advance",
                    title_kn=f"{adv_str}% ಮುಂಗಡಕ್ಕೆ ಡೆಲಿವರಿ ಅವಧಿ ಇಲ್ಲ",
                    summary_en=(
                        f"Requests {adv_str}% advance without stating a delivery deadline "
                        "or refundability."
                    ),
                    summary_kn=(
                        f"ಡೆಲಿವರಿ ದಿನಾಂಕ ಅಥವಾ ಮರುಪಾವತಿ ನಿಯಮವಿಲ್ಲದೆ {adv_str}% ಮುಂಗಡ ಕೇಳಲಾಗಿದೆ."
                    ),
                    explanation_en=(
                        f"Before paying {adv_str}% upfront, confirm both the exact delivery date "
                        "and that the advance is refundable if the supplier cannot deliver on time."
                    ),
                    explanation_kn=(
                        f"{adv_str}% ಮುಂಗಡ ಪಾವತಿಸುವ ಮೊದಲು ನಿಗದಿತ ಡೆಲಿವರಿ ದಿನಾಂಕ ಮತ್ತು ಸಮಯಕ್ಕೆ "
                        "ಸರಿಯಾಗಿ ಸರಕು ಬರದಿದ್ದರೆ ಮರುಪಾವತಿ ನಿಯಮವನ್ನು ದೃಢಪಡಿಸಿ."
                    ),
                    page_number=a_page,
                    verbatim_quote=a_quote,
                    bbox=a_bbox,
                    statutory_ref=None,
                    counter_offer_en=(
                        f"Sir, before sending the {adv_str}% advance, could you confirm the "
                        "dispatch/delivery date and refund terms in writing?"
                    ),
                    counter_offer_kn=(
                        f"ಸರ್, {adv_str}% ಮುಂಗಡ ಕಳುಹಿಸುವ ಮೊದಲು ಡೆಲಿವರಿ ದಿನಾಂಕ ಮತ್ತು ಮರುಪಾವತಿ "
                        "ನಿಯಮಗಳನ್ನು ಲಿಖಿತವಾಗಿ ತಿಳಿಸಬಹುದೇ?"
                    ),
                    is_handwritten_override=a_hw,
                )
            )
        elif extraction.is_advance_non_refundable is None:
            sla = extraction.delivery_sla_days
            findings.append(
                Finding(
                    id="quote-high-advance-refundability-unclear",
                    category=FindingCategory.NEGOTIATE,
                    is_omission=False,
                    title_en=f"Confirm Refund Terms for {adv_str}% Advance",
                    title_kn=f"{adv_str}% ಮುಂಗಡದ ಮರುಪಾವತಿ ನಿಯಮ ದೃಢಪಡಿಸಿ",
                    summary_en=(
                        f"Requests {adv_str}% advance (SLA: {sla} days) without stating "
                        "whether it is refundable on delay or defect."
                    ),
                    summary_kn=(
                        f"{sla} ದಿನಗಳ ಡೆಲಿವರಿ ಅವಧಿಯೊಂದಿಗೆ {adv_str}% ಮುಂಗಡ ಕೇಳಲಾಗಿದೆ; "
                        "ಮರುಪಾವತಿ ನಿಯಮ ಸ್ಪಷ್ಟವಾಗಿಲ್ಲ."
                    ),
                    explanation_en=(
                        f"A {sla}-day delivery timeline is noted, but the quote does not state "
                        f"whether your {adv_str}% advance is refundable if delivery slips or "
                        "goods fail inspection. Confirm refund terms in writing before paying."
                    ),
                    explanation_kn=(
                        f"{sla} ದಿನಗಳ ಡೆಲಿವರಿ ಅವಧಿ ಇದ್ದರೂ, ವಿಳಂಬ ಅಥವಾ ಗುಣಮಟ್ಟದ ದೋಷವಿದ್ದಲ್ಲಿ "
                        f"{adv_str}% ಮುಂಗಡ ಹಣ ಮರುಪಾವತಿಯಾಗುತ್ತದೆಯೇ ಎಂಬುದು ತಿಳಿಸಿಲ್ಲ. ಪಾವತಿಸುವ ಮೊದಲು "
                        "ಲಿಖಿತವಾಗಿ ದೃಢಪಡಿಸಿ."
                    ),
                    page_number=a_page,
                    verbatim_quote=a_quote,
                    bbox=a_bbox,
                    statutory_ref=None,
                    counter_offer_en=(
                        f"Sir, before paying the {adv_str}% advance, could we add one line "
                        f"confirming it is refundable if delivery is delayed past {sla} days "
                        "or goods arrive defective?"
                    ),
                    counter_offer_kn=(
                        f"ಸರ್, {adv_str}% ಮುಂಗಡ ಪಾವತಿಸುವ ಮೊದಲು {sla} ದಿನ ಮೀರಿದರೆ ಅಥವಾ ಸರಕು "
                        "ದೋಷಪೂರಿತವಾಗಿದ್ದರೆ ಮುಂಗಡ ಮರುಪಾವತಿ ಎಂದು ಒಂದು ಸಾಲು ಸೇರಿಸಬಹುದೇ?"
                    ),
                    is_handwritten_override=a_hw,
                    needs_human_review=True,
                )
            )

    # ------------------------------------------------------------------
    # 3. Handwritten Numeric Override Traceability Notice
    # ------------------------------------------------------------------
    if quote_cashflow.applied_handwritten_overrides:
        override_evidence_keys: list[str] = []
        evidence_key_map = {
            "quoted_amount": ("quoted_amount", "price", "total"),
            "freight_or_packing_fee": ("freight_or_packing_fee", "freight", "packing"),
        }
        for field_name in quote_cashflow.applied_handwritten_overrides:
            override_evidence_keys.extend(evidence_key_map.get(field_name, (field_name,)))

        fields_en = format_field_list(quote_cashflow.applied_handwritten_overrides, lang="en")
        fields_kn = format_field_list(quote_cashflow.applied_handwritten_overrides, lang="kn")
        hw_page, hw_quote, hw_bbox, _ = _span_fields(extraction, *override_evidence_keys)
        delta_parts_en: list[str] = []
        delta_parts_kn: list[str] = []
        if quote_cashflow.handwritten_base_delta < 0:
            delta_abs = format_inr(abs(quote_cashflow.handwritten_base_delta))
            delta_parts_en.append(
                f" This edit lowers the quoted base by ₹{delta_abs} below the printed figure "
                f"(printed ₹{format_inr(quote_cashflow.breakdown.printed_monthly_cost)})."
            )
            delta_parts_kn.append(
                f" ಈ ಬದಲಾವಣೆಯು ಮೂಲ ಮೊತ್ತವನ್ನು ಮುದ್ರಿತ ಮೊತ್ತಕ್ಕಿಂತ ₹{delta_abs} ಕಡಿಮೆ ಮಾಡುತ್ತದೆ."
            )
        elif quote_cashflow.handwritten_base_delta > 0:
            delta_abs = format_inr(quote_cashflow.handwritten_base_delta)
            delta_parts_en.append(
                f" This edit adds ₹{delta_abs} above the printed base "
                f"(printed ₹{format_inr(quote_cashflow.breakdown.printed_monthly_cost)})."
            )
            delta_parts_kn.append(
                f" ಈ ಬದಲಾವಣೆಯು ಮೂಲ ಮೊತ್ತಕ್ಕೆ ₹{delta_abs} ಹೆಚ್ಚುವರಿ ಮೊತ್ತವನ್ನು ಸೇರಿಸುತ್ತದೆ."
            )
        if quote_cashflow.freight_override_delta != 0:
            fr_dir_en = "increases" if quote_cashflow.freight_override_delta > 0 else "lowers"
            fr_dir_kn = "ಹೆಚ್ಚಿಸುತ್ತದೆ" if quote_cashflow.freight_override_delta > 0 else "ಕಡಿಮೆ ಮಾಡುತ್ತದೆ"
            fr_abs = format_inr(abs(quote_cashflow.freight_override_delta))
            delta_parts_en.append(
                f" Freight/packing {fr_dir_en} by ₹{fr_abs} "
                f"(printed ₹{format_inr(quote_cashflow.printed_freight_or_packing_fee)} → "
                f"₹{format_inr(quote_cashflow.effective_freight_or_packing_fee)})."
            )
            delta_parts_kn.append(
                f" ಸಾಗಾಟ/ಪ್ಯಾಕಿಂಗ್ ಶುಲ್ಕವನ್ನು ₹{fr_abs} {fr_dir_kn}."
            )
        delta_note_en = "".join(delta_parts_en)
        delta_note_kn = "".join(delta_parts_kn)
        findings.append(
            Finding(
                id="quote-handwritten-override",
                category=FindingCategory.NEGOTIATE,
                is_omission=False,
                title_en="Handwritten Price Edit Detected",
                title_kn="ಕೈಬರಹದಲ್ಲಿ ಬದಲಾಯಿಸಿದ ಬೆಲೆ ಪತ್ತೆಯಾಗಿದೆ",
                summary_en=f"Manual edit overrides printed quote text for: {fields_en}.",
                summary_kn=f"ಮುದ್ರಿತ ಮೊತ್ತವನ್ನು ಕೈಬರಹದಲ್ಲಿ ಬದಲಾಯಿಸಲಾಗಿದೆ: {fields_kn}.",
                explanation_en=(
                    f"Handwritten changes were used for {fields_en} in the quote total."
                    f"{delta_note_en} Ask the supplier to countersign and date next to every "
                    "handwritten edit before sending an advance or confirming the order."
                ),
                explanation_kn=(
                    f"ಒಟ್ಟು ಮೊತ್ತದ ಲೆಕ್ಕದಲ್ಲಿ {fields_kn} ಗೆ ಕೈಬರಹದ ಮೊತ್ತವನ್ನು ಬಳಸಲಾಗಿದೆ."
                    f"{delta_note_kn} ಮುಂಗಡ ಹಣ ಕಳುಹಿಸುವ ಮೊದಲು ಪ್ರತಿ ಬದಲಾವಣೆಯ ಪಕ್ಕದಲ್ಲಿ "
                    "ಪೂರೈಕೆದಾರರ ಸಹಿ ಮತ್ತು ದಿನಾಂಕ ಪಡೆಯಿರಿ."
                ),
                page_number=hw_page,
                verbatim_quote=hw_quote,
                bbox=hw_bbox,
                statutory_ref=None,
                counter_offer_en=(
                    "Sir, please share a revised printed quote or initial and date next to "
                    "the handwritten price changes so both our records match."
                ),
                counter_offer_kn=(
                    "ಸರ್, ನಮ್ಮ ಇಬ್ಬರ ಲೆಕ್ಕಪತ್ರ ಸರಿಹೊಂದಲು ಪರಿಷ್ಕೃತ ಮುದ್ರಿತ ಕೊಟೇಶನ್ ನೀಡಿ ಅಥವಾ "
                    "ಕೈಬರಹದ ಬದಲಾವಣೆಗಳ ಪಕ್ಕದಲ್ಲಿ ಸಹಿ ಮತ್ತು ದಿನಾಂಕ ಹಾಕಿ."
                ),
                is_handwritten_override=True,
                needs_human_review=True,
                confidence_level=lookup_confidence_level(
                    field_confs, *quote_cashflow.applied_handwritten_overrides
                ),
            )
        )

    return findings, cost_breakdown

"""Human-readable English and Kannada display labels for rule outputs.

Keeps internal snake_case schema field names and enum values completely out of
user-facing finding titles, summaries, and explanations.
"""

from __future__ import annotations

FIELD_LABELS: dict[str, tuple[str, str]] = {
    "base_monthly_rent": ("monthly base rent", "ಮಾಸಿಕ ಮೂಲ ಬಾಡಿಗೆ"),
    "cam_monthly": ("monthly maintenance (CAM) charge", "ಮಾಸಿಕ ನಿರ್ವಹಣಾ (CAM) ಶುಲ್ಕ"),
    "security_deposit": ("security deposit", "ಭದ್ರತಾ ಠೇವಣಿ"),
    "annual_escalation_pct": ("annual rent escalation", "ವಾರ್ಷಿಕ ಬಾಡಿಗೆ ಏರಿಕೆ"),
    "eviction_notice_days": ("eviction notice period", "ತೆರವು ನೋಟಿಸ್ ಅವಧಿ"),
    "deposit_refund_days": ("deposit refund timeline", "ಠೇವಣಿ ಮರುಪಾವತಿ ಅವಧಿ"),
    "lease_term_months": ("lease duration", "ಒಪ್ಪಂದದ ಅವಧಿ"),
    "lock_in_months": ("minimum lock-in period", "ಕನಿಷ್ಠ ಲಾಕ್-ಇನ್ ಅವಧಿ"),
    "lock_in_scope": ("lock-in applies to", "ಲಾಕ್-ಇನ್ ಅನ್ವಯಿಸುವ ಪಕ್ಷ"),
    "gst_treatment": ("GST inclusivity", "GST ಒಳಗೊಳ್ಳುವಿಕೆ"),
    "gst_rate": ("GST rate", "GST ದರ"),
    "quoted_amount": ("quoted base amount", "ಕೊಟೇಶನ್ ಮೂಲ ಮೊತ್ತ"),
    "freight_or_packing_fee": ("freight and packing fee", "ಸಾಗಾಟ ಮತ್ತು ಪ್ಯಾಕಿಂಗ್ ಶುಲ್ಕ"),
    "payment_days": ("payment timeline", "ಪಾವತಿ ಅವಧಿ"),
    "has_written_agreement": ("written payment agreement", "ಲಿಖಿತ ಪಾವತಿ ಒಪ್ಪಂದ"),
    "payment_trigger": ("payment start trigger", "ಪಾವತಿ ಅವಧಿ ಆರಂಭ"),
    "advance_pct": ("advance percentage", "ಮುಂಗಡ ಶೇಕಡಾವಾರು"),
    "is_advance_non_refundable": ("advance refundability", "ಮುಂಗಡ ಮರುಪಾವತಿ ನಿಯಮ"),
    "delivery_sla_days": ("delivery timeline", "ಡೆಲಿವರಿ ಅವಧಿ"),
    "damaged_return_window_days": ("damaged-lot return window", "ಹಾನಿಯಾದ ಸರಕು ವಾಪಸ್ ಅವಧಿ"),
    "user_role": ("your role (buyer/supplier)", "ನಿಮ್ಮ ಪಾತ್ರ (ಖರೀದಿದಾರರು/ಪೂರೈಕೆದಾರರು)"),
    "supplier_udyam_registered": ("supplier Udyam registration", "ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ್ ನೋಂದಣಿ"),
    "supplier_enterprise_tier": ("supplier enterprise tier", "ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ ಮಟ್ಟ"),
    "supplier_activity_type": ("supplier activity type", "ಪೂರೈಕೆದಾರರ ಚಟುವಟಿಕೆ"),
}

BUSINESS_PROFILE_LABELS: dict[str, tuple[str, str]] = {
    "udyam_micro": ("Udyam Micro enterprise", "ಉದ್ಯಮ್ ಸೂಕ್ಷ್ಮ ಉದ್ಯಮ"),
    "udyam_small": ("Udyam Small enterprise", "ಉದ್ಯಮ್ ಸಣ್ಣ ಉದ್ಯಮ"),
    "udyam_medium": ("Udyam Medium enterprise", "ಉದ್ಯಮ್ ಮಧ್ಯಮ ಉದ್ಯಮ"),
    "trader_unregistered": ("unregistered trader", "ನೋಂದಣಿಯಾಗದ ವ್ಯಾಪಾರಿ"),
}

ENTERPRISE_TIER_LABELS: dict[str, tuple[str, str]] = {
    "micro": ("Micro", "ಸೂಕ್ಷ್ಮ"),
    "small": ("Small", "ಸಣ್ಣ"),
    "medium": ("Medium", "ಮಧ್ಯಮ"),
    "unregistered": ("unregistered", "ನೋಂದಣಿಯಾಗದ"),
    "unknown": ("unconfirmed", "ದೃಢಪಡಿಸದ"),
}

ENTERPRISE_ACTIVITY_LABELS: dict[str, tuple[str, str]] = {
    "manufacturer": ("manufacturer", "ಉತ್ಪಾದಕ"),
    "service_provider": ("service provider", "ಸೇವಾ ಪೂರೈಕೆದಾರ"),
    "pure_trader": ("pure wholesale/retail trader", "ಕೇವಲ ಸಗಟು/ಚಿಲ್ಲರೆ ವ್ಯಾಪಾರಿ"),
    "unknown": ("unconfirmed activity", "ದೃಢಪಡಿಸದ ಚಟುವಟಿಕೆ"),
}


def field_label(field_name: str, lang: str = "en") -> str:
    """Return a plain-language EN or KN label for an extracted numeric field."""
    pair = FIELD_LABELS.get(field_name)
    if pair is None:
        return "amount" if lang == "en" else "ಮೊತ್ತ"
    return pair[0] if lang == "en" else pair[1]


def format_field_list(field_names: list[str], lang: str = "en") -> str:
    """Format one or more field names into a readable EN or KN list."""
    labels = [field_label(name, lang=lang) for name in field_names]
    if not labels:
        return "amount" if lang == "en" else "ಮೊತ್ತ"
    if len(labels) == 1:
        return labels[0]
    conjunction = " and " if lang == "en" else " ಮತ್ತು "
    return ", ".join(labels[:-1]) + conjunction + labels[-1]


def profile_label(profile_value: str, lang: str = "en") -> str:
    """Return a plain-language EN or KN label for a BusinessProfile enum value."""
    pair = BUSINESS_PROFILE_LABELS.get(profile_value)
    if pair is None:
        return "selected business profile" if lang == "en" else "ಆಯ್ಕೆಮಾಡಿದ ವ್ಯಾಪಾರ ವರ್ಗ"
    return pair[0] if lang == "en" else pair[1]


def tier_label(tier_value: str, lang: str = "en") -> str:
    """Return a plain-language EN or KN label for an EnterpriseTier enum value."""
    pair = ENTERPRISE_TIER_LABELS.get(tier_value)
    if pair is None:
        return "unconfirmed" if lang == "en" else "ದೃಢಪಡಿಸದ"
    return pair[0] if lang == "en" else pair[1]


def activity_label(activity_value: str, lang: str = "en") -> str:
    """Return a plain-language EN or KN label for an EnterpriseActivity enum value."""
    pair = ENTERPRISE_ACTIVITY_LABELS.get(activity_value)
    if pair is None:
        return "unconfirmed activity" if lang == "en" else "ದೃಢಪಡಿಸದ ಚಟುವಟಿಕೆ"
    return pair[0] if lang == "en" else pair[1]
